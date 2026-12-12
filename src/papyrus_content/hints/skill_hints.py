"""Skill hints: an answer names the packaged skill that covers this moment, from the skill's own front matter (PPY-6be1f1, epic PPY-439a1a).

A skill owns its triggers. Its ``SKILL.md`` front matter holds ``metadata.summary`` (one sentence, at most 140 characters: the hint's why) and ``metadata.when``,
a list of entry points:

- ``step: KEY``: the Story procedure step that has become next (``stories procedure show``, and a Story write's next step);
- ``group: NAME``: the group's help ends with ``Skill: papyrus skills show NAME``;
- ``after: WORDS``: after that command succeeds; ``unless: CONDITION`` leaves the hint out when the call shows the skill is already in use; ``file: PATH`` points
  at one part of the skill (``papyrus skills show NAME --file PATH``).

The server cannot know a skill was loaded, so a skill hint fires at entry points only and is one line among at most three. No skill name is written in a
handler or in the hint table.
"""
from __future__ import annotations

import shlex
from dataclasses import dataclass
from functools import lru_cache

from .select import Facts

TRIGGER_KEYS = ("step", "group", "after")
ENTRY_KEYS = frozenset({"step", "group", "after", "unless", "file"})


@dataclass(frozen=True)
class Trigger:
    skill: str
    audience: str
    summary: str
    kind: str          # step, group or after
    value: str
    unless: str | None = None
    file: str | None = None

    @property
    def command(self) -> str:
        return f"papyrus skills show {self.skill}" + (f" --file {shlex.quote(self.file)}" if self.file else "")


def triggers_of(name: str, metadata: dict) -> list[Trigger]:
    """The triggers one skill's ``metadata`` declares. Malformed entries are left out here; ``trigger_problems`` names them."""
    found = []
    for entry in metadata.get("when") or ():
        if not isinstance(entry, dict):
            continue
        kinds = [key for key in TRIGGER_KEYS if key in entry]
        if len(kinds) != 1:
            continue
        found.append(Trigger(name, str(metadata.get("audience", "")), " ".join(str(metadata.get("summary", "")).split()), kinds[0], str(entry[kinds[0]]),
                             entry.get("unless"), entry.get("file")))
    return found


@lru_cache(maxsize=1)
def packaged_triggers() -> tuple[Trigger, ...]:
    from ..skills import front_matter, skill_names

    found: list[Trigger] = []
    for name in skill_names():
        found.extend(triggers_of(name, (front_matter(name).get("metadata") or {})))
    return tuple(found)


def next_step(facts: Facts) -> str | None:
    """The key of the Story procedure step that is next, from ``stories procedure show`` or a Story write's ``nextSteps``."""
    result = facts.result if isinstance(facts.result, dict) else {}
    for holder in (result.get("procedure"), result.get("nextSteps")):
        following = (holder or {}).get("next") if isinstance(holder, dict) else None
        if isinstance(following, dict) and following.get("key"):
            return str(following["key"])
    return None


def _fires(trigger: Trigger, facts: Facts, step: str | None) -> bool:
    if trigger.kind == "after":
        return trigger.value == facts.words
    if trigger.kind == "step":
        return step is not None and trigger.value == step
    return False


def skill_hints(facts: Facts, triggers: tuple[Trigger, ...] | None = None) -> list[dict]:
    """The skill hints for one answer. Over MCP only skills served to editors are named. A condition that raises leaves its hint out."""
    from .conditions import CONDITIONS

    if facts.error is not None:
        return []
    step = next_step(facts)
    found, seen = [], set()
    for trigger in packaged_triggers() if triggers is None else triggers:
        if trigger.skill in seen or not _fires(trigger, facts, step):
            continue
        if facts.surface == "mcp" and trigger.audience != "editor":
            continue
        try:
            if trigger.unless and CONDITIONS[trigger.unless](facts):
                continue
        except Exception:   # noqa: BLE001 - advice never breaks the answer
            continue
        seen.add(trigger.skill)
        hint = {"id": f"skill.{trigger.skill}", "kind": "skill", "skill": trigger.skill, "command": trigger.command}
        if trigger.file:
            hint["file"] = trigger.file
        if facts.surface == "mcp":
            hint["tool"] = "papyrus"
        hint.update(needs={}, body=False, why=trigger.summary)
        found.append(hint)
    return found


def help_lines(kind: str, value: str) -> list[str]:
    """The ``Skill:`` lines a help page ends with: for a group (``kind="group"``) or a command (``kind="after"``). Only skills served to editors."""
    lines = []
    for trigger in packaged_triggers():
        if trigger.kind == kind and trigger.value == value and trigger.audience == "editor":
            line = f"Skill: {trigger.command}"
            if line not in lines:
                lines.append(line)
    return lines


def trigger_problems(name: str, metadata: dict) -> list[str]:
    """What is wrong with one skill's ``summary`` and ``when``, one sentence each naming the skill and the entry."""
    from ..command_registry import BY_PATH, GROUPS
    from ..newsroom_process import STEP_BY_KEY
    from .checks import BANNED_WORDS
    from .conditions import CONDITIONS
    from .select import WHY_LENGTH

    when = metadata.get("when")
    if when is None:
        return []
    label = f"Skill {name}"
    problems = []
    summary = " ".join(str(metadata.get("summary", "")).split())
    if not summary:
        problems.append(f"{label}: metadata.when needs metadata.summary, the one sentence a skill hint shows")
    elif len(summary) > WHY_LENGTH:
        problems.append(f"{label}: metadata.summary has {len(summary)} characters; at most {WHY_LENGTH}")
    import re

    problems += [f"{label}: metadata.summary says {word!r}" for word in BANNED_WORDS if re.search(rf"\b{re.escape(word)}\b", summary, re.IGNORECASE)]
    if not isinstance(when, list):
        return problems + [f"{label}: metadata.when is a list of entries"]
    groups = {group.name for group in GROUPS}
    for entry in when:
        shown = entry if not isinstance(entry, dict) else ", ".join(f"{key}: {value}" for key, value in entry.items())
        if not isinstance(entry, dict) or len([key for key in TRIGGER_KEYS if key in entry]) != 1 or set(entry) - ENTRY_KEYS:
            problems.append(f"{label}: when entry `{shown}` needs exactly one of step, group or after, and only unless and file beside it")
            continue
        if "step" in entry and entry["step"] not in STEP_BY_KEY:
            problems.append(f"{label}: when entry `{shown}` names no Story procedure step")
        if "group" in entry and entry["group"] not in groups:
            problems.append(f"{label}: when entry `{shown}` names no group")
        if "after" in entry and tuple(str(entry["after"]).split()) not in BY_PATH:
            problems.append(f"{label}: when entry `{shown}` names no command")
        if entry.get("unless") and entry["unless"] not in CONDITIONS:
            problems.append(f"{label}: when entry `{shown}` names no condition")
        if entry.get("file"):
            from ..skills import UnknownSkill, supporting_file

            try:
                missing = supporting_file(name, str(entry["file"])) is None
            except UnknownSkill:
                missing = False   # a skill that is not packaged (a check's sample) has no folder to look in
            if missing:
                problems.append(f"{label}: when entry `{shown}` names a file the skill's folder does not hold")
    return problems
