"""The commands ``stories procedure show`` suggests: for each step still to do, the exact grammar command that does it (PPY-617c64).

Every suggestion is a ``papyrus <group> <verb> ...`` line the grammar parses, built from the Story's own id, version-id and revision. A value only the caller
knows (a reason, the stars, the findings) is not guessed: it is listed in ``needs`` with plain words, and the command ends where that flag goes.
"""
from __future__ import annotations

import shlex
from typing import Any

from .content_item_lifecycle import CONTENT_ITEM_STAGES, RETIRED_STAGE

#: Steps whose own verb is more specific than ``stories steps complete``.
SPECIAL_STEPS = ("draft", "rated", "publish")
#: Review steps a person closes: an agent closes them only on a person's instruction, so the command needs both flags.
PERSON_REVIEW_STEPS = ("review_people", "human_review")
#: A closed step needs nothing more.
CLOSED_STATES = ("done", "skipped", "not_applicable")
#: The stages that are not a step forward on the board: each has its own command or is not a stage a Story moves to.
NOT_A_MOVE = ("held", "spiked", "published", RETIRED_STAGE)

#: Values that make a suggestion complete, for tests and for any caller that wants a runnable example.
SAMPLE_VALUES = {"--reason": "Tighten the opening", "--stars": "3", "--note": "What I found", "--on-instruction-of": "Pat Editor", "--quote": "Go ahead and close it"}


def follow_up(client: Any, lineage_id: str) -> dict[str, Any]:
    """What a write that changes a Story's text or stage leaves to say: its stored checklist brought up to date (a new template step opens, evidence marks a step done;
    a problem never fails the write) and the next step with the commands that do it, as ``stories procedure show`` suggests them. ``{}`` when the facts cannot be read."""
    from .newsroom_process import reminder_assessment
    from .story_reporting import current_story_version

    assessment = reminder_assessment(client, lineage_id, sync_checklist=True)
    if assessment is None:
        return {}
    following = assessment["next"]
    try:
        suggest = suggestions(lineage_id, current_story_version(client, lineage_id), assessment["steps"], next_stage=next_stage_after(assessment["stage"]))
    except Exception:   # noqa: BLE001 - the reminder is advice; the write it follows has happened
        suggest = []
    return {"nextSteps": {"stage": assessment["stage"], "next": {"key": following["key"], "title": following["title"]} if following else None,
                          "skipped": [{"key": row["key"], "title": row["title"]} for row in assessment["skipped"]], "suggest": suggest}}


def follow_up_lines(result: dict[str, Any]) -> list[str]:
    """The tab-separated lines of a result's ``nextSteps`` (the ones ``stories procedure show`` prints), or none."""
    steps = result.get("nextSteps")
    if not steps:
        return []
    if steps.get("error"):
        return [f"next\tnot computed\t{steps['error']}"]
    following = steps.get("next")
    lines = ["\t".join(["next", following["key"], " ".join(str(following["title"]).split())]) if following else "next\tnothing: every live step is closed"]
    lines += ["\t".join(["skipped", row["key"], " ".join(str(row["title"]).split())]) for row in steps.get("skipped") or []]
    for suggestion in steps.get("suggest") or []:
        needs = "".join(f"\tadd {flag} ({words})" for flag, words in (suggestion.get("needs") or {}).items())
        body = "\tgive the Markdown with --body-file" if suggestion.get("body") else ""
        lines.append(f"suggest\t{suggestion.get('step') or 'stage'}\t{suggestion['command']}{needs}{body}")
    return lines


def next_stage_after(stage: str | None) -> str | None:
    """The board stage after ``stage`` that a Story moves to with ``stories set-stage``, or None."""
    ordered = [name for name in CONTENT_ITEM_STAGES if name not in NOT_A_MOVE]
    return ordered[ordered.index(stage) + 1] if stage in ordered and ordered.index(stage) + 1 < len(ordered) else None


def suggestion_words(command: str) -> str:
    """The grammar words of a suggested ``papyrus <words> <id> ...`` line, as ``available_commands`` lists them: ``stories save-revision``."""
    from .command_registry import BY_PATH

    tokens = shlex.split(command)[1:]
    for size in (3, 2):
        if tuple(tokens[:size]) in BY_PATH:
            return " ".join(tokens[:size])
    return " ".join(tokens[:2])


def _line(words: str, lineage_id: str, **flags: str) -> str:
    return " ".join(["papyrus", words, shlex.quote(lineage_id), *(f"{name} {shlex.quote(value)}" for name, value in flags.items())])


def suggestions(lineage_id: str, current: dict[str, Any], steps: list[dict[str, Any]], *, next_stage: str | None = None) -> list[dict[str, Any]]:
    """One entry per command worth running now: ``{"step", "command", "needs", "body"}``. ``needs`` maps the flags to add to plain words; ``body`` is true when the
    Story's Markdown goes in the body. ``steps`` are the assessment's rows; only live steps still to do get a suggestion."""
    from .command_runner import _revision

    version, revision = current["id"], _revision(current) or ""
    found: list[dict[str, Any]] = []
    for row in steps:
        if row.get("status", "live") != "live" or row["state"] in CLOSED_STATES:
            continue
        key = row["key"]
        if key == "draft":
            found.append({"step": key, "command": _line("stories save-revision", lineage_id, **{"--version-id": version}), "needs": {"--reason": "why the text changed"}, "body": True})
        elif key == "rated":
            found.append({"step": key, "command": _line("stories set-rating", lineage_id, **{"--version-id": version, "--revision": revision}),
                          "needs": {"--stars": "the rating, 1 to 5"}, "body": False})
        elif key == "publish":
            found.append({"step": key, "command": _line("stories request-publish", lineage_id, **{"--version-id": version}), "needs": {}, "body": False})
            found.append({"step": key, "command": _line("stories publish", lineage_id, **{"--version-id": version}), "needs": {}, "body": False})
        elif row.get("manual"):
            needs = {"--note": "what you found"}
            if key in PERSON_REVIEW_STEPS:
                needs |= {"--on-instruction-of": "the person who asked for this", "--quote": "their words"}
            found.append({"step": key, "command": _line("stories steps complete", lineage_id, **{"--step": key}), "needs": needs, "body": False})
    if next_stage:
        found.append({"step": None, "command": _line("stories set-stage", lineage_id, **{"--version-id": version, "--revision": revision, "--stage": next_stage}),
                      "needs": {}, "body": False})
    return found
