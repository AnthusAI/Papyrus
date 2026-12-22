"""The checks that keep the hint table true (PPY-e84595).

A hint is advice an agent acts on, so a hint that names a command, flag, guide or skill that does not exist is worse than none. These checks make the table
safe to edit as data: every command, filled with sample values, parses in the grammar; every pointer resolves; every sentence is short and plain; and every
entry has an example row in the guidance features.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Iterable, Mapping

from .select import WHY_LENGTH, Entry, fill_command, template_fields

FEATURES_DIRECTORY = Path(__file__).resolve().parents[3] / "features_backend" / "guidance"
#: Words an agent-facing sentence never uses: filler, and the newsroom word Papyrus replaced with "section".
BANNED_WORDS = ("consider", "you may want", "simply", "feel free", "desk")
#: A value for each template field the packaged table uses, so a filled command can be parsed.
SAMPLE_FIELDS = {"folder": "./flow", "story": "story-1", "slug": "flow", "version_id": "v-1", "revision": "2026-12-11T00:00:00Z", "image_type": "cover-photo",
                 "use": "cover", "section": "news", "version": "1", "name": "figures", "file": "references/save.md", "step": "fact_check", "stage": "illustration", "request": "rr-publish-1", "lead": "lead-0123456789ab", "agent": "rate", "rung": "observe", "reason": "Watch it", "reference": "ref-9"}
#: A value for a flag the caller adds (``needs``); a flag not listed gets a plain word.
SAMPLE_FLAGS = {"--role": "cited", "--metadata": '{"slug": "flow"}', "--stars": "3", "--rung": "observe", "--limit": "5", "--version": "1"}   # any other flag gets a plain word


def _parse(command: str, body: bool):
    """Parse a filled command line as the command line would, with a body when the command takes one. Returns the error, or None when it parses."""
    from ..command_grammar import CommandLineError, parse_command
    from ..grammar_cli import _strip_cli_flags

    failure = None
    for text in ((None, "Text") if not body else ("Text",)):
        try:
            parse_command(_strip_cli_flags(shlex.split(command))[0], body=text, cli=True)
            return None
        except CommandLineError as error:
            failure = error
    return failure


def _pointer_problem(entry: Entry, pointer: str) -> str | None:
    """A ``learn`` value must be ``papyrus guide NAME`` for a packaged guide, or ``papyrus skills show NAME`` for a skill served to editors."""
    from ..grammar_help import _guide_files
    from ..skills import UnknownSkill, skill_summary

    words = pointer.split()
    if words[:2] == ["papyrus", "guide"] and len(words) == 3:
        return None if words[2] in _guide_files() else f"hint {entry.id}: learn names the guide {words[2]!r}, which is not a packaged guide"
    if words[:3] == ["papyrus", "skills", "show"] and len(words) >= 4:
        try:
            audience = skill_summary(words[3])["audience"]
        except UnknownSkill:
            return f"hint {entry.id}: learn names the skill {words[3]!r}, which does not exist"
        return None if audience == "editor" else f"hint {entry.id}: learn names the skill {words[3]!r}, whose audience is {audience}, so it is not served over MCP"
    return f"hint {entry.id}: learn is {pointer!r}; it must be papyrus guide NAME or papyrus skills show NAME"


def _wording(entry: Entry, label: str, text: str | None) -> list[str]:
    if not text:
        return []
    problems = [f"hint {entry.id}: {label} has {len(text)} characters; at most {WHY_LENGTH}"] if len(text) > WHY_LENGTH else []
    problems += [f"hint {entry.id}: {label} says {word!r}" for word in BANNED_WORDS if re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE)]
    return problems


def _has_example(entry: Entry, features: str) -> bool:
    return re.search(rf"^\s*\|.*\|\s*{re.escape(entry.id)}\s*\|", features, re.MULTILINE) is not None or re.search(rf"^\s*\|\s*{re.escape(entry.id)}\s*\|", features, re.MULTILINE) is not None


def entry_problems(entry: Entry, *, conditions: Mapping[str, object], features: str) -> list[str]:
    """What is wrong with one entry, one sentence each naming the entry."""
    from ..command_registry import BY_PATH

    problems: list[str] = []
    for after in ((entry.after,) if isinstance(entry.after, str) else entry.after):
        if tuple(after.split()) not in BY_PATH:
            problems.append(f"hint {entry.id}: after names {after!r}, which is not a command")
    if entry.when not in conditions:
        problems.append(f"hint {entry.id}: when names {entry.when!r}, which is not a condition")
    if entry.command:
        unknown = [name for name in template_fields(entry.command) if name not in SAMPLE_FIELDS]
        if unknown:
            problems.append(f"hint {entry.id}: the command's field {{{unknown[0]}}} has no sample value in hints/checks.py")
        else:
            filled = fill_command(entry.command, SAMPLE_FIELDS)
            needs = " ".join(f"{flag} {shlex.quote(SAMPLE_FLAGS.get(flag, 'sample'))}" for flag in entry.needs)
            failure = _parse(f"{filled} {needs}".strip(), entry.body)
            if failure is not None:
                problems.append(f"hint {entry.id}: `{filled}` does not parse: {failure.message}")
        problems += surface_problems(entry)
    elif entry.needs or entry.body:
        problems.append(f"hint {entry.id}: needs and body describe a command, and this hint has none")
    if entry.learn:
        problem = _pointer_problem(entry, entry.learn)
        if problem:
            problems.append(problem)
    problems += _wording(entry, "why", entry.why) + _wording(entry, "elsewhere", entry.elsewhere)
    if not _has_example(entry, features):
        problems.append(f"hint {entry.id}: no example row names it in features_backend/guidance")
    return problems


def surface_runnable(surface: str):
    """What a surface's help lists: on the command line every group's verbs; over MCP what the hosted tools run on some site (``guidance_checks.served_anywhere``)."""
    from ..command_registry import CLI_GROUPS
    from ..guidance_checks import served_anywhere

    if surface == "cli":
        return lambda verb: verb.noun in CLI_GROUPS
    return lambda verb: verb.words in served_anywhere()


def surface_problems(entry: Entry) -> list[str]:
    """On each surface, the hint names only a command that surface's help lists; over MCP a command the hosted tools do not run must become words for a
    person (``elsewhere``), never a command to try and never silence."""
    from .select import Facts, build, verb_of

    if any(name not in SAMPLE_FIELDS for name in template_fields(entry.command or "")):
        return []
    problems: list[str] = []
    after = entry.after if isinstance(entry.after, str) else entry.after[0]
    words = {name: "1" for name in [*template_fields(entry.why), *template_fields(entry.elsewhere or "")]}
    for surface in ("cli", "mcp"):
        runnable = surface_runnable(surface)
        hint = build(entry, {**words, **SAMPLE_FIELDS}, Facts(after, surface=surface, runnable=runnable))
        if hint is None:
            problems.append(f"hint {entry.id}: on {surface} it names {fill_command(entry.command, SAMPLE_FIELDS)!r}, which that surface does not offer, and has no elsewhere words for a person")
            continue
        verb = verb_of(hint["command"]) if hint.get("command") else None
        if hint.get("command") and (verb is None or not runnable(verb)):
            problems.append(f"hint {entry.id}: on {surface} it names {hint['command']!r}, which that surface's help does not list")
    return problems


def guidance_features(directory: Path = FEATURES_DIRECTORY) -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(directory.glob("*.feature")))


def table_problems(table: Iterable[Entry], *, conditions: Mapping[str, object] | None = None, features: str | None = None) -> list[str]:
    """Every problem in the table: each entry's, and an id used twice."""
    from .conditions import CONDITIONS

    conditions = CONDITIONS if conditions is None else conditions
    features = guidance_features() if features is None else features
    problems: list[str] = []
    seen: set[str] = set()
    for entry in table:
        if entry.id in seen:
            problems.append(f"hint {entry.id}: the id is used twice")
        seen.add(entry.id)
        problems += entry_problems(entry, conditions=conditions, features=features)
    return problems
