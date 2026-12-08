"""Help for the papyrus grammar, in three layers, and the workflow guides.

Layer 1 lists the groups under newsroom-job headings, layer 2 a group's commands under workflow-stage headings, layer 3 one command's usage, arguments
and examples. A command the site does not offer is left out of all three. Guides are Markdown files in ``data/guides`` that ship in the package.
"""
from __future__ import annotations

import difflib
from importlib import resources
from typing import Callable

from .command_grammar import CommandLineError, _flag_items, _positional_label, _range, usage_line
from .command_registry import BY_PATH, GRAMMAR, GROUPS, GROUPS_BY_NAME, JOBS, Verb

INTRO = "Papyrus: one command per call. Reads run on papyrus, writes on papyrus_write."
SYSTEM = (("help", "This list; papyrus <group> --help for a group."), ("guide", "Workflow recipes: papyrus guide --list."))


def _groups_with_verbs(runnable: Callable[[Verb], bool]):
    return [group for group in GROUPS if any(runnable(verb) for verb in GRAMMAR if verb.noun == group.name)]


def _layer_1(runnable: Callable[[Verb], bool]) -> str:
    groups = _groups_with_verbs(runnable)
    width = max(len(name) for name in [group.name for group in groups] + [name for name, _ in SYSTEM])
    lines = [INTRO]
    for job in JOBS:
        entries = [(group.name, group.summary) for group in groups if group.job == job]
        if job == "System & Navigation":
            entries += list(SYSTEM)
        if entries:
            lines += ["", job, *(f"  {name.ljust(width)}  {summary}" for name, summary in entries)]
    return "\n".join([*lines, "", "Next: papyrus <group> --help"])


def _layer_2(path: tuple[str, ...], runnable: Callable[[Verb], bool]) -> str:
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
                words = " ".join([*([verb.sub_noun] if verb.sub_noun and not sub else []), verb.verb, *(_positional_label(item) for item in verb.positionals)])
                lines += [f"  {words}  [{verb.access}]", f"    {verb.summary}"]
    return "\n".join([*lines, "", f"Flags and examples: papyrus {' '.join(path[:1])} <command> --help"])


def _describe(verb: Verb, name: str, rule: dict, required: bool) -> str:
    if rule["type"] == "boolean":
        kind = "true or false"
    elif rule["type"] == "integer":
        kind = _range(rule)
    elif "enum" in rule:
        kind = "one of " + ", ".join(rule["enum"])
    else:
        kind = {"object": "a JSON object"}.get(rule["type"], "text")
    suffix = " (or the tool's body field)" if name == verb.body else ""
    return f"{kind}{suffix}, {'required' if required else 'optional'}"


def _layer_3(verb: Verb) -> str:
    tool = "papyrus" if verb.access == "read" else "papyrus_write"
    schema = verb.command.schema_for(False)
    lines = [usage_line(verb), f"[{verb.access}] Run with {tool}. Lane: {verb.lane}.", "", verb.help, "", "Arguments:"]
    for item in verb.positionals:
        lines.append(f"  {_positional_label(item)}  {_describe(verb, item.name, schema['properties'][item.name], True)}; also --{item.label}")
    for name, rule in schema["properties"].items():
        if name in verb.fixed or any(item.name == name for item in verb.positionals):
            continue
        required = name in schema["required"] or name in verb.required
        lines.append(f"  --{verb.flag_name(name)}  {_describe(verb, name, rule, required)}")
    return "\n".join([*lines, "", "Examples:", *(f"  {example}" for example in verb.examples)])


def render_help(path: tuple[str, ...], runnable: Callable[[Verb], bool]) -> str:
    if not path:
        return _layer_1(runnable)
    verb = BY_PATH.get(path)
    if verb is None:
        return _layer_2(path, runnable)
    if not runnable(verb):
        raise CommandLineError("unavailable", f"papyrus {verb.words} is not available on this site.", usage_line(verb))
    return _layer_3(verb)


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


def guide_topics() -> list[dict]:
    topics = []
    for name, text in sorted(_guide_files().items()):
        title, summary = _title_and_summary(text)
        topics.append({"name": name, "title": title, "summary": summary})
    return topics


def guide_topic(name: str) -> dict:
    files = _guide_files()
    if name not in files:
        close = difflib.get_close_matches(name, list(files), n=1, cutoff=0.6)
        raise CommandLineError("unknown_topic", f"No guide named '{name}'.{f' Did you mean {chr(39)}{close[0]}{chr(39)}?' if close else ''}", "papyrus guide --list")
    return {"topic": name, "title": _title_and_summary(files[name])[0], "text": files[name]}
