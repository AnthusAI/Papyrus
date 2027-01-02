"""Choose the hints an answer carries (epic PPY-439a1a, PPY-2270fc).

A hint is advice about what to do after this answer: a real ``papyrus ...`` command with this answer's values filled in, one sentence saying why, and never an
action. The words live in the packaged table, ``data/hints/<group>.yaml``, one entry a hint; whether an entry applies is decided by a named condition in
``conditions.py``. Nothing here reads the backend, and nothing here can change the answer: an entry whose condition fails, or whose command cannot be built,
is left out.
"""
from __future__ import annotations

import shlex
import string
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Mapping

import yaml

TABLE_DIRECTORY = Path(__file__).resolve().parent.parent / "data" / "hints"
#: In the order an answer lists them: what the work needs first.
KINDS = ("required", "recommended", "related", "skill")
#: Who does a step that is not the caller's: the hint then gives words, not a command to try.
FOR = ("person", "admin", "command-line")
MAX_HINTS = 3
WHY_LENGTH = 140
_FIELDS = {"id", "after", "on", "error", "when", "kind", "command", "needs", "body", "why", "elsewhere", "learn", "for", "skill", "file"}
_PLACEHOLDERS = {"person": "(a person)", "admin": "(an admin)", "command-line": "(the command line)"}


@dataclass(frozen=True)
class Entry:
    """One row of the hint table. ``command`` and ``why`` are templates whose ``{name}`` fields the condition fills; ``elsewhere`` is the sentence shown,
    with no command, where the caller cannot run ``command`` (over MCP, a command this server does not run for this caller)."""
    id: str
    after: str | tuple[str, ...]
    when: str
    kind: str
    why: str
    on: str = "success"
    error: str | None = None
    command: str | None = None
    needs: Mapping[str, str] = field(default_factory=dict)
    body: bool = False
    elsewhere: str | None = None
    learn: str | None = None
    for_: str | None = None
    skill: str | None = None
    file: str | None = None
    source: str = ""


@dataclass(frozen=True)
class Facts:
    """What a condition may look at: the command, its arguments, its result or refusal, and the caller. Nothing else, and no read of the backend.

    ``surface`` is ``cli`` or ``mcp``; ``runnable`` says whether this server runs a verb for this caller (over MCP); ``staff`` is the site adapter the command
    ran with, for the facts it already holds."""
    words: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    result: Any = None
    error: str | None = None
    surface: str = "cli"
    runnable: Callable[[Any], bool] | None = None
    is_agent: bool = False
    staff: Any = None


def _entry(row: Any, source: str) -> Entry:
    if not isinstance(row, dict):
        raise ValueError(f"{source}: each hint is a mapping, not {row!r}")
    unknown = sorted(set(row) - _FIELDS)
    if unknown:
        raise ValueError(f"{source}: hint {row.get('id')!r} has unknown fields {', '.join(unknown)}")
    missing = [name for name in ("id", "after", "when", "kind", "why") if not row.get(name)]
    if missing:
        raise ValueError(f"{source}: hint {row.get('id')!r} lacks {', '.join(missing)}")
    if row["kind"] not in KINDS:
        raise ValueError(f"{source}: hint {row['id']} has kind {row['kind']!r}; kinds are {', '.join(KINDS)}")
    if row.get("on", "success") not in ("success", "refusal", "either"):
        raise ValueError(f"{source}: hint {row['id']} fires on success, refusal or either, not {row['on']!r}")
    if row.get("for") is not None and row["for"] not in FOR:
        raise ValueError(f"{source}: hint {row['id']} is for {', '.join(FOR)}, not {row['for']!r}")
    after = tuple(row["after"]) if isinstance(row["after"], list) else row["after"]
    return Entry(id=row["id"], after=after, when=row["when"], kind=row["kind"], why=" ".join(str(row["why"]).split()), on=row.get("on", "success"),
                 error=row.get("error"), command=row.get("command"), needs=dict(row.get("needs") or {}), body=bool(row.get("body")),
                 elsewhere=" ".join(str(row["elsewhere"]).split()) if row.get("elsewhere") else None, learn=row.get("learn"), for_=row.get("for"),
                 skill=row.get("skill"), file=row.get("file"), source=source)


def load_table(directory: Path = TABLE_DIRECTORY) -> tuple[Entry, ...]:
    """Every entry of every ``*.yaml`` file in ``directory``, in file and row order."""
    entries: list[Entry] = []
    for path in sorted(directory.glob("*.yaml")):
        rows = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        if not isinstance(rows, list):
            raise ValueError(f"{path.name}: the file is a list of hints")
        entries.extend(_entry(row, path.name) for row in rows)
    return tuple(entries)


_TABLE: tuple[Entry, ...] | None = None


def packaged_table() -> tuple[Entry, ...]:
    global _TABLE
    if _TABLE is None:
        _TABLE = load_table()
    return _TABLE


def template_fields(template: str) -> list[str]:
    """The ``{name}`` fields of a template, in order."""
    return [name for _, name, _, _ in string.Formatter().parse(template) if name]


def fill_command(template: str, values: Mapping[str, Any]) -> str:
    """The command line with each field replaced by its value, quoted for a shell."""
    return template.format_map({name: shlex.quote(str(values[name])) for name in template_fields(template)})


def fill_words(template: str, values: Mapping[str, Any]) -> str:
    return template.format_map({name: str(values[name]) for name in template_fields(template)})


def verb_of(command: str):
    """The grammar verb a ``papyrus <words> ...`` line names (the longest words that are a verb), or None."""
    from ..command_registry import BY_PATH

    tokens = shlex.split(command)
    if not tokens or tokens[0] != "papyrus":
        return None
    words = [token for token in tokens[1:4]]
    for size in (3, 2, 1):
        found = BY_PATH.get(tuple(words[:size]))
        if found is not None and len(words) >= size:
            return found
    return None


def _learn(entry: Entry, verb, facts: Facts) -> str | None:
    """The one guide or skill to read for more: the entry's own, else the guide that teaches the hint's command. Over MCP a guide is named only when this
    server serves it."""
    if entry.learn:
        return entry.learn
    if verb is None:
        return None
    from ..guide_pointers import GUIDE_OF_COMMAND

    guide = GUIDE_OF_COMMAND.get(verb.words)
    if guide is None:
        return None
    if facts.surface == "mcp":
        from ..grammar_help import guide_topics

        if guide not in {topic["name"] for topic in guide_topics(facts.runnable)}:
            return None
    return f"papyrus guide {guide}"


def build(entry: Entry, values: Mapping[str, Any], facts: Facts) -> dict | None:
    """The hint for one entry whose condition held, or None when it says nothing this caller can use."""
    hint: dict[str, Any] = {"id": entry.id, "kind": entry.kind}
    if entry.skill:
        hint["skill"] = entry.skill
    if entry.command is None:
        hint["why"] = fill_words(entry.why, values)
        if entry.for_:
            hint["for"] = entry.for_
        return hint
    command = fill_command(entry.command, values)
    verb = verb_of(command)
    if facts.surface == "mcp" and (verb is None or facts.runnable is None or not facts.runnable(verb)):
        if not entry.elsewhere:
            return None
        hint["why"] = fill_words(entry.elsewhere, values)
        hint["for"] = "command-line"
        return hint
    hint["command"] = command
    if facts.surface == "mcp":
        hint["tool"] = "papyrus_write" if verb.access == "write" else "papyrus"
    hint["needs"] = dict(entry.needs)
    hint["body"] = entry.body
    hint["why"] = fill_words(entry.why, values)
    learn = _learn(entry, verb, facts)
    if learn:
        hint["learn"] = learn
    if entry.for_:
        hint["for"] = entry.for_
    return hint


def _applies(entry: Entry, facts: Facts) -> bool:
    if facts.words not in ((entry.after,) if isinstance(entry.after, str) else entry.after):
        return False
    if entry.on == "either" and facts.error is None:
        return True
    if entry.on in ("refusal", "either"):
        return facts.error is not None and (entry.error is None or entry.error == facts.error)
    return facts.error is None


def select(facts: Facts, table: tuple[Entry, ...] | None = None, conditions: Mapping[str, Callable[[Facts], Any]] | None = None) -> list[dict]:
    """The hints for one answer: at most three, required first, one for each id. Empty when there is nothing to say.

    A condition returns None or False when its entry does not apply, True or a mapping of template values when it does. A condition that raises, or an
    entry whose command cannot be filled, adds nothing: advice never changes the answer it follows."""
    from .conditions import CONDITIONS

    conditions = CONDITIONS if conditions is None else conditions
    found: list[dict] = []
    seen: set[str] = set()
    for entry in packaged_table() if table is None else table:
        if entry.id in seen or not _applies(entry, facts):
            continue
        try:
            values = conditions[entry.when](facts)
            if values is None or values is False:
                continue
            hint = build(entry, {} if values is True else values, facts)
        except Exception:   # noqa: BLE001 - a hint is advice; the answer it follows stands
            continue
        if hint is not None:
            seen.add(entry.id)
            found.append(hint)
    if table is None:   # the packaged table goes with the packaged skills' own triggers (skill_hints.py)
        from .skill_hints import skill_hints

        try:
            found += [hint for hint in skill_hints(facts) if hint["id"] not in seen]
        except Exception:   # noqa: BLE001 - advice never breaks the answer
            pass
    found.sort(key=lambda hint: KINDS.index(hint["kind"]))
    return found[:MAX_HINTS]


def for_refusal(error: BaseException, facts: Facts) -> list[dict]:
    """The hints a refusal carries: the entries whose ``error`` is the refusal's own code (``ToolError.refusal`` where the site names one the envelope does not), or
    ``stale_revision`` for a conditional write that lost, however the site worded it. Empty when nothing applies."""
    code = getattr(error, "refusal", None) or getattr(error, "code", None)
    if code is None and ("stale_revision" in str(error) or "stale_version" in str(error)):
        code = "stale_revision"
    if not isinstance(code, str):
        return []
    try:
        return select(replace(facts, error=code))
    except Exception:   # noqa: BLE001 - a hint is advice; the refusal stands without it
        return []


def attach(envelope: dict, facts: Facts, **options: Any) -> dict:
    """The envelope with its ``hints`` beside ``result`` or ``error``, or unchanged when there is nothing to say (the key is then absent, never empty)."""
    try:
        found = select(facts, **options)
    except Exception:   # noqa: BLE001 - a broken table is caught by the tests; at run time the answer stands without hints
        return envelope
    if found:
        envelope["hints"] = found
    return envelope


def text_lines(hints: list[dict]) -> list[str]:
    """One tab-separated line a hint, for text output: ``hint``, the kind, the command (or who does the step), the why, then the flags to add."""
    lines = []
    for hint in hints or ():
        target = hint.get("command") or _PLACEHOLDERS.get(hint.get("for") or "person", "(a person)")
        needs = "".join(f"\tadd {flag} ({words})" for flag, words in (hint.get("needs") or {}).items())
        body = "\tgive the Markdown with --body-file" if hint.get("body") else ""
        lines.append("\t".join(["hint", hint["kind"], target, hint["why"]]) + needs + body)
    return lines
