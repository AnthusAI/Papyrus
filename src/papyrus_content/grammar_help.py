"""Help for the papyrus grammar, in three layers, and the workflow guides.

Layer 1 lists the groups under newsroom-job headings, layer 2 a group's commands under workflow-stage headings, layer 3 one command's usage, arguments
and examples. A command the site does not offer is left out of all three. Guides are Markdown files in ``data/guides`` that ship in the package.
"""
from __future__ import annotations

import difflib
from importlib import resources
from typing import Callable

from .command_grammar import CommandLineError, _flag_items, _positional_label, _range, positional_is_optional, usage_line, verb_schema
from .help_context import Withheld
from .command_registry import BY_PATH, CLI_ANY, GRAMMAR, GROUPS, GROUPS_BY_NAME, JOBS, OPERATOR_WRITE, Verb

INTRO = "Papyrus: one command per call. Reads run on papyrus, writes on papyrus_write."
# --- CLI front end (PPY-6326a5 slice): the papyrus CLI surface of the same help ---
CLI_INTRO = "Papyrus: one command per line: papyrus <group> [<sub-noun>] <verb> [<id>] [--flag value]. [read] commands only read; [write] commands change the site."
# --- end CLI front end ---
SYSTEM = (("help", "This list; papyrus <group> --help for a group."), ("guide", "Workflow recipes: papyrus guide --list."))


def _groups_with_verbs(runnable: Callable[[Verb], bool]):
    return [group for group in GROUPS if any(runnable(verb) for verb in GRAMMAR if verb.noun == group.name)]


def _layer_1(runnable: Callable[[Verb], bool], surface: str = "mcp") -> str:
    groups = _groups_with_verbs(runnable)
    width = max(len(name) for name in [group.name for group in groups] + [name for name, _ in SYSTEM])
    lines = [CLI_INTRO if surface == "cli" else INTRO]
    for job in JOBS:
        entries = [(group.name, group.summary) for group in groups if group.job == job]
        if job == "System & Navigation":
            entries += list(SYSTEM)
        if entries:
            lines += ["", job, *(f"  {name.ljust(width)}  {summary}" for name, summary in entries)]
    lines += ["", "Next: papyrus <group> --help"]
    if surface == "mcp":
        lines += ["New here: papyrus guide getting-started", *(["Skills: papyrus skills list"] if runnable(BY_PATH[("skills", "list")]) else [])]
    return "\n".join(lines)


def _under(path: tuple[str, ...]) -> list[Verb]:
    return [verb for verb in GRAMMAR if verb.noun == path[0] and (len(path) < 2 or verb.sub_noun == path[1])]


def _elsewhere(path: tuple[str, ...], runnable: Callable[[Verb], bool], withheld: Callable[[Verb], Withheld]) -> str:
    """The commands of a group this connection does not run, each with why and what to run here instead."""
    lines = [f"papyrus {' '.join(path)}: commands not offered on this connection"]
    for verb in _under(path):
        if not runnable(verb):
            lines += [f"  {' '.join(verb.path[len(path):]) or verb.verb}  [{verb.access}]", f"    {verb.summary}", f"    {withheld(verb).words()}"]
    return "\n".join([*lines, "", f"Usage: papyrus {path[0]} <command> --help"] if len(lines) > 1 else [f"This connection offers every command of papyrus {' '.join(path)}."])


def _layer_2(path: tuple[str, ...], runnable: Callable[[Verb], bool], surface: str = "mcp", withheld: Callable[[Verb], Withheld] | None = None) -> str:
    group = GROUPS_BY_NAME[path[0]]
    sub = path[1] if len(path) > 1 else ""
    verbs = [verb for verb in GRAMMAR if verb.noun == group.name and (not sub or verb.sub_noun == sub) and runnable(verb)]
    if not verbs:
        raise CommandLineError("unavailable", f"papyrus {' '.join(path)} is not available on this site.", "papyrus help")
    summary = group.sub_nouns[sub] if sub else group.summary
    lines = [f"papyrus {' '.join(path)} — {summary}"]
    for stage in group.stages:
        staged = [verb for verb in verbs if verb.stage == stage]
        if staged:
            lines += ["", stage]
            for verb in staged:
                words = " ".join([*([verb.sub_noun] if verb.sub_noun and not sub else []), verb.verb,
                                  *(_positional_label(item, positional_is_optional(verb, item)) for item in verb.positionals)])
                lines += [f"  {words}  [{verb.access}]", f"    {verb.summary}"]
    lines += ["", f"Flags and examples: papyrus {' '.join(path[:1])} <command> --help"]
    hidden = sum(not runnable(verb) for verb in _under(path)) if withheld else 0
    if hidden:
        lines.append(f"{hidden} more {'command is' if hidden == 1 else 'commands are'} not offered on this connection: papyrus {' '.join(path)} --help --elsewhere")
    if group.guide and not sub:
        lines.append(f"Recipe: papyrus guide {group.guide}")
    if not sub:
        lines += _skill_lines("group", group.name)
    return "\n".join(lines)


def _skill_lines(kind: str, value: str) -> list[str]:
    """``Skill: papyrus skills show NAME`` for each editor skill whose front matter names this group or command (``metadata.when``)."""
    from .hints.skill_hints import help_lines

    return help_lines(kind, value)


def _describe(verb: Verb, name: str, rule: dict, required: bool, surface: str = "mcp") -> str:
    if rule["type"] == "boolean":
        kind = "true or false"
    elif rule["type"] == "integer":
        kind = _range(rule)
    elif rule["type"] == "number":   # ranked discovery (PPY-388a28): --min-prediction
        kind = f"a number from {rule['minimum']} to {rule['maximum']}" if "minimum" in rule and "maximum" in rule else "a number"
    elif "enum" in rule:
        kind = "one of " + ", ".join(rule["enum"])
    else:
        kind = {"object": "a JSON object"}.get(rule["type"], "text")
    suffix = (" (or --body-file PATH; - reads standard input)" if surface == "cli" else " (or the tool's body field)") if name == verb.body else ""
    if name == "frontMatter" and surface == "cli":
        suffix = " (or --front-matter-file PATH: the YAML in a file, as stories export-files writes it)"
    return f"{kind}{suffix}, {'required' if required else 'optional'}"


def _cli_lane(verb: Verb) -> str:
    action = "Reads only." if verb.access == "read" else "Changes the site."
    lane = f"operator-write (AWS credentials: papyrus --auth iam)" if verb.lane == OPERATOR_WRITE else verb.lane
    if verb.lane == CLI_ANY:   # PPY-50ce3b
        lane = "command line only (signed in with papyrus login, or AWS credentials with papyrus --auth iam)"
    if verb.sign_in_only:   # PPY-7ddedb
        lane = f"{lane}, sign-in only (papyrus login)"
    return f"[{verb.access}] {action} Lane: {lane}."


def _layer_3(verb: Verb, surface: str = "mcp") -> str:
    cli = surface == "cli"
    tool = "papyrus" if verb.access == "read" else "papyrus_write"
    schema = verb_schema(verb, cli)
    if verb.cli_function and verb.options is None:
        return "\n".join([usage_line(verb), _cli_lane(verb), "", verb.help, "", "Flags: run with --help.", "", "Examples:", *(f"  {example}" for example in verb.examples), *_recipe(verb)])
    lines = [usage_line(verb, cli), _cli_lane(verb) if cli else f"[{verb.access}] Run with {tool}. Lane: {verb.lane}.", "", verb.help, "", "Arguments:"]
    for item in verb.positionals:
        optional = positional_is_optional(verb, item)
        lines.append(f"  {_positional_label(item)}  {_describe(verb, item.name, schema['properties'][item.name], not optional, surface)}; also --{item.label}")
    for name, rule in schema["properties"].items():
        if name in verb.fixed or any(item.name == name for item in verb.positionals):
            continue
        required = name in schema["required"] or name in verb.required or (cli and name in verb.required_files)
        spelling = verb.cli_flags[name] if cli and name in verb.cli_flags else verb.flag_name(name)
        lines.append(f"  --{spelling}  {_describe(verb, name, rule, required, surface)}{' (command line only, never the hosted tools)' if cli and name in verb.cli_flags else ''}")
    return "\n".join([*lines, "", "Examples:", *(f"  {example}" for example in verb.examples), *_recipe(verb)])


def _recipe(verb: Verb) -> list[str]:
    """The closing lines that point a command to the workflow guide it is a step of and to the skill that covers it, the same on the command line and on the hosted tools."""
    lines = [f"Recipe: papyrus guide {verb.guide}"] if verb.guide else []
    lines += _skill_lines("after", verb.words)
    return ["", *lines] if lines else []


def render_help(path: tuple[str, ...], runnable: Callable[[Verb], bool], *, surface: str = "mcp", withheld: Callable[[Verb], Withheld] | None = None, elsewhere: bool = False) -> str:
    """``surface`` is ``mcp`` (the hosted tools) or ``cli`` (the papyrus command line, which words reads, writes and bodies for a shell). With ``withheld`` (the hosted tools:
    ``help_context.withheld_for``), a command this connection does not offer shows its reference, the same as everywhere, then why it is not offered and what to run instead;
    ``elsewhere`` lists every such command of a group."""
    if not path:
        return _layer_1(runnable, surface)
    verb = BY_PATH.get(path)
    if verb is None:
        return _elsewhere(path, runnable, withheld) if elsewhere and withheld else _layer_2(path, runnable, surface, withheld)
    if not runnable(verb) and withheld:
        return "\n".join([_layer_3(verb, "cli"), "", "On this connection:", f"  {withheld(verb).words()}"])
    if not runnable(verb):
        raise CommandLineError("unavailable", f"papyrus {verb.words} is not available on this site.", usage_line(verb, surface == "cli"))
    return _layer_3(verb, surface)


# --- guides ------------------------------------------------------------------------------------------------------------------------------------

def _guide_files() -> dict[str, str]:
    root = resources.files(__package__).joinpath("data", "guides")
    return {entry.name[:-3]: entry.read_text(encoding="utf-8") for entry in root.iterdir() if entry.name.endswith(".md")}


def _title_and_summary(text: str) -> tuple[str, str]:
    lines = text.strip().splitlines()
    title = lines[0].lstrip("# ").strip()
    paragraph: list[str] = []
    for line in lines[1:]:
        if line.strip():
            paragraph.append(line.strip())
        elif paragraph:
            break
    return title, " ".join(paragraph)


def _guide_verbs(text: str) -> list[Verb]:
    """The grammar verbs a guide's examples run: each line of its code blocks that starts with ``papyrus``, read by the longest command path it begins with."""
    found: list[Verb] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("```"):
            inside = not inside
        elif inside and line.startswith("papyrus "):
            words = [word for word in line.split()[1:] if not word.startswith("-")]
            verb = next((BY_PATH[tuple(words[:size])] for size in (3, 2, 1) if tuple(words[:size]) in BY_PATH), None)
            if verb is not None and verb not in found:
                found.append(verb)
    return found


def _offered(text: str, runnable: Callable[[Verb], bool] | None) -> bool:
    """A guide is offered where the site runs at least one command it teaches, so the guides a site lists follow the commands it lists. A guide that names no command is
    always offered. ``runnable`` is None where every command is (the command line)."""
    if runnable is None:
        return True
    verbs = _guide_verbs(text)
    return not verbs or any(runnable(verb) for verb in verbs)


def guide_topics(runnable: Callable[[Verb], bool] | None = None) -> list[dict]:
    topics = []
    for name, text in sorted(_guide_files().items()):
        if _offered(text, runnable):
            title, summary = _title_and_summary(text)
            topics.append({"name": name, "title": title, "summary": summary})
    return topics


def guide_topic(name: str, runnable: Callable[[Verb], bool] | None = None) -> dict:
    files = _guide_files()
    if name not in files:
        close = difflib.get_close_matches(name, list(files), n=1, cutoff=0.6)
        raise CommandLineError("unknown_topic", f"No guide named '{name}'.{f' Did you mean {chr(39)}{close[0]}{chr(39)}?' if close else ''}", "papyrus guide --list")
    if not _offered(files[name], runnable):
        raise CommandLineError("unavailable", f"The guide '{name}' teaches commands this site does not offer.", "papyrus guide --list")
    return {"topic": name, "title": _title_and_summary(files[name])[0], "text": files[name]}
