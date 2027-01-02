"""The checks that keep skills, guides and Story procedure notes true (PPY-7e0f78, epic PPY-439a1a).

An agent connected only over MCP reads the same skills and guides as one with a checkout. A text that sends it to a command that does not exist, to a command it
cannot run without saying so, to a file it cannot open or to a tool that is gone, misleads it. Each problem is one sentence naming the text and the words.

What is read:
- every ``papyrus ...`` line in a fenced block (it must parse, flags and all);
- every inline code span that starts ``papyrus `` (its words must name a command, a group, ``help`` or a packaged guide);
- for text served over MCP (an ``editor`` skill, a guide, a step note): a command the hosted tools never run must be followed by the words
  ``(command line only)``; no link to ``agent-cli-guide.md`` or ``../``; no tool name other than ``papyrus`` and ``papyrus_write``.
"""
from __future__ import annotations

import re
import shlex
from functools import lru_cache

MARK = "(command line only)"
_FENCED = re.compile(r"```[^\n]*\n(.*?)```", re.S)
_INLINE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
_LINK = re.compile(r"\]\(([^)\s]+)\)")
#: A word in a step note that starts a command: ``papyrus`` and up to three command words.
_NOTE_COMMAND = re.compile(r"\bpapyrus((?: [a-z][a-z0-9-]*){1,3})")
#: The prefixes of the per-command MCP tools that were removed (``site_update_live``, ``image_profile_get``): a span like these names a tool that does not exist.
_TOOL_PREFIXES = ("site", "sites", "image", "images", "figure", "figures", "story", "stories", "reference", "references", "guideline", "guidelines", "knowledge",
                  "procedure", "procedures", "monitor", "monitors", "announcement", "announcements", "review", "reviews", "assignment", "assignments", "idea",
                  "ideas", "edition", "editions", "video", "videos", "reader", "readers", "skill", "skills", "system", "papyrus")
_TOOL_NAME = re.compile(rf"^(?:{'|'.join(_TOOL_PREFIXES)})_(?:[a-z_]+|\*)$")
_ALLOWED_TOOLS = {"papyrus_write"}
#: Words on the line that say a span is meant as a tool (a step key or an error code such as ``image_type_unknown`` is not).
_TOOL_CONTEXT = re.compile(r"\b(tool|tools|MCP)\b")
#: Flags the papyrus command takes before any group.
_GLOBAL_FLAGS = {"--site": True, "--auth": True, "--backend": True, "--version": False, "--json": False}
_HEADING = re.compile(r"^(#{1,6})\s")


#: How an old command word began (``show-design-system``, ``save-version``): a bare span that starts like this and is no word of the grammar names a command that is gone.
_COMMAND_PREFIXES = ("show-", "save-", "list-", "create-", "set-", "add-", "check-", "run-", "diff-", "export-", "import-", "move-", "link-", "write-", "update-")
_BARE = re.compile(r"^[a-z][a-z0-9-]*$")


@lru_cache(maxsize=1)
def known_words() -> frozenset[str]:
    """Every word a reader may see in a span without ``papyrus``: the words of every command, the groups, the guides and the skills."""
    from .command_registry import GRAMMAR, GROUPS
    from .skills import skill_names

    words = {word for verb in GRAMMAR for word in verb.path} | {group.name for group in GROUPS} | set(skill_names()) | {"help", "guide"}
    return frozenset(words | packaged_guides())


def _bare_problem(label: str, span: str) -> list[str]:
    """A span with no ``papyrus`` that reads like an old command: ``show-design-system``, ``pull DIR``, ``push DIR --reason TEXT``."""
    tokens = span.split()
    first = tokens[0] if tokens else ""
    if not _BARE.match(first) or first in known_words():
        return []
    placeholder = (len(tokens) > 1 and tokens[1].isalpha() and tokens[1].isupper() and len(tokens[1]) > 1
                   and (len(tokens) == 2 or any(token.startswith("--") for token in tokens)))   # pull DIR, push DIR --reason TEXT; not an output line such as `finding SCOPE CHECK`
    looks_like_command = first.startswith(_COMMAND_PREFIXES) or placeholder
    return [f"{label}: `{span}` reads like a command and is no word of the papyrus grammar"] if looks_like_command else []


@lru_cache(maxsize=1)
def served_anywhere() -> frozenset[str]:
    """The words of every verb the hosted tools run on some site: every switch on, one publication, and the system reads for an admin."""
    from .hosted_commands import hosted_commands
    from .staff_system import SYSTEM_READ_COMMANDS

    switches = {"PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED": "true", "PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT": "true",
                "PAPYRUS_IMAGE_ROUNDS_ENABLED": "true", "PAPYRUS_AGENT_PUBLICATION_ID": "site", "PAPYRUS_GRAPHQL_ENDPOINT": "https://site", "PAPYRUS_IMAGE_KEY_PARAMETERS": '{"openai": "/key"}'}
    return hosted_commands(switches, tenant=None, single_publication=True, shared_stack=False) | SYSTEM_READ_COMMANDS


def packaged_guides() -> set[str]:
    from .grammar_help import _guide_files

    return set(_guide_files())


def _words(text: str) -> list[str]:
    """The words after ``papyrus``, with the flags it takes before a group left out."""
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    tokens = tokens[1:] if tokens and tokens[0] == "papyrus" else tokens
    while tokens and tokens[0] in _GLOBAL_FLAGS:
        tokens = tokens[2:] if _GLOBAL_FLAGS[tokens[0]] else tokens[1:]
    return tokens


def resolve(text: str) -> tuple[str, object]:
    """What a ``papyrus ...`` mention names: ``("verb", Verb)``, ``("group", name)``, ``("help", None)``, ``("guide", name)``, or ``("unknown", words)``."""
    from .command_registry import BY_PATH, GROUPS

    words = [word for word in _words(text) if not word.startswith("-")]
    if words and (words[0].startswith(("<", "...", "…")) or words[0].isupper()):   # a placeholder: papyrus <group> <command> --help, papyrus GROUP --help
        return "help", None
    if len(words) > 1 and words[0] in {group.name for group in GROUPS} and (words[1].startswith(("<", "...", "…")) or words[1].isupper()):
        return "group", words[0]
    if not words or words[0] == "help":
        return "help", None
    if words[0] == "guide":
        return ("guide", words[1]) if len(words) > 1 and not words[1].startswith("<") and not words[1].isupper() else ("help", None)
    for size in (3, 2, 1):
        if len(words) >= size and tuple(words[:size]) in BY_PATH:
            return "verb", BY_PATH[tuple(words[:size])]
    if len(words) == 1 and words[0] in {group.name for group in GROUPS}:
        return "group", words[0]
    return "unknown", " ".join(words[:3])


def _mention_problems(label: str, mention: str, after: str, *, served: bool) -> list[str]:
    """Problems with one ``papyrus ...`` mention; ``after`` is the rest of its line, where the mark goes."""
    kind, found = resolve(mention)
    if kind == "unknown":
        return [f"{label}: `{mention}` names no papyrus command"]
    if kind == "guide" and found not in packaged_guides():
        return [f"{label}: `{mention}` names the guide {found!r}, which is not served over MCP" if served else f"{label}: `{mention}` names no packaged guide"]
    if kind == "verb" and served and (found.words not in served_anywhere()) and MARK not in after:
        return [f"{label}: `{mention}` runs only on the command line; say so with the words {MARK} after it"]
    return []


def _fenced(text: str):
    """``(command, comment)`` for each ``papyrus ...`` line in a fenced block, a command run on over several lines joined."""
    for block in _FENCED.findall(text):
        joined = re.sub(r"\\\n\s*", "", block)
        for line in joined.splitlines():
            if line.startswith("papyrus "):
                command, _, comment = line.partition(" #")
                yield command.rstrip(), comment


def _parse_problem(label: str, line: str, *, served: bool) -> list[str]:
    """A fenced command must parse, flags and all. Optional parts written as ``[--flag VALUE]`` are usage notation and are left out first."""
    from .command_grammar import CommandLineError, parse_command
    from .grammar_cli import _strip_cli_flags, _wrapped_words

    words = _words(re.sub(r"\s\[[^\]]*\](?:\])?", "", line))
    if not words:
        return []
    if not _wrapped_words(words):   # a command that wraps a command-line function keeps --body-file and --json as its own flags
        words = _strip_cli_flags(words)[0]
    failures = []
    for body in (None, "Text"):   # a command that takes its text in the body parses once a body is given
        try:
            parse_command(words, body=body, cli=True)
            return []
        except CommandLineError as error:
            failures.append(error)
    return [f"{label}: `{line}` is not a papyrus command ({failures[0].message})"]


def _exempt_lines(text: str) -> set[int]:
    """The numbers of the lines under a heading that carries the mark: a whole section that runs only on the command line says so once."""
    exempt, level = set(), None
    for number, line in enumerate(text.splitlines()):
        heading = _HEADING.match(line)
        if heading:
            depth = len(heading.group(1))
            if level is not None and depth <= level:
                level = None
            if MARK in line:
                level = depth
        if level is not None:
            exempt.add(number)
    return exempt


def _without_fences(text: str) -> str:
    """The text with each fenced block's lines blanked, so line numbers still match."""
    return _FENCED.sub(lambda match: "\n" * match.group(0).count("\n"), text)


def text_problems(label: str, text: str, *, served: bool) -> list[str]:
    """Every problem in a skill's or a guide's Markdown. ``served`` is true for text an MCP agent reads (an editor skill, a guide)."""
    problems: list[str] = []
    exempt = _exempt_lines(text)
    lines = text.splitlines()
    for match in _FENCED.finditer(text):
        first = text.count("\n", 0, match.start())
        marked = served and first in exempt
        for command, comment in _fenced(match.group(0)):
            problems += _parse_problem(label, command, served=served) or _mention_problems(label, command, MARK if marked else comment, served=served)
    for number, line in enumerate(_without_fences(text).splitlines()):
        tail_mark = MARK if number in exempt else ""
        for match in _INLINE.finditer(line):
            span = match.group(1).strip()
            if span.startswith("papyrus "):
                problems += _mention_problems(label, span, line[match.end():] + tail_mark, served=served)
            elif served and _bare_problem(label, span):
                problems += _bare_problem(label, span)
            elif (served and _TOOL_NAME.match(span) and span not in _ALLOWED_TOOLS
                  and (span.endswith("*") or _TOOL_CONTEXT.search(line))):
                problems.append(f"{label}: `{span}` names an MCP tool that does not exist; the tools are papyrus and papyrus_write")
        if served:
            for target in _LINK.findall(line):
                if "agent-cli-guide.md" in target or target.startswith("../"):
                    problems.append(f"{label}: the link {target} points to a file an MCP agent cannot open; name a papyrus guide or skill")
            if "agent-cli-guide.md" in line and not _LINK.search(line):
                problems.append(f"{label}: names agent-cli-guide.md, a file an MCP agent cannot open")
    del lines
    return problems


def note_problems(label: str, text: str) -> list[str]:
    """Problems in a Story procedure step's note: an MCP agent reads it in ``stories procedure show``. Commands there are written in plain text."""
    problems: list[str] = []
    for match in _NOTE_COMMAND.finditer(text):
        mention = "papyrus" + match.group(1)
        kind, found = resolve(mention)
        if kind == "unknown":
            problems.append(f"{label}: `{mention}` names no papyrus command")
        elif kind == "guide" and found not in packaged_guides():
            problems.append(f"{label}: `{mention}` names the guide {found!r}, which is not served over MCP")
    if "src/papyrus_content/" in text or "SKILL.md" in text:
        problems.append(f"{label}: names a file path an MCP agent cannot open; name papyrus skills show NAME or a guide")
    return problems
