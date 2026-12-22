"""The facts the next-step hints of a Story are built from (PPY-617c64; folded into hints by decision 3 of epic PPY-439a1a).

``stories procedure show`` and the writes that change a Story's text or stage answer with the next step and, for the hints, the Story's id, version-id and
revision, the board stage after this one and the live steps still open. The commands themselves are hints (``data/hints/stories.yaml``): each is a
``papyrus <group> <verb> ...`` line the grammar parses, and a value only the caller knows (a reason, the stars, the findings) is listed under ``needs``.
"""
from __future__ import annotations

from typing import Any

from .content_item_lifecycle import CONTENT_ITEM_STAGES, DEVELOPMENT_STAGE, RETIRED_STAGE, REVIEW_STAGE

#: Review steps a person closes: an agent closes them only on a person's instruction, so the command needs both flags.
PERSON_REVIEW_STEPS = ("review_people", "human_review")
#: A closed step needs nothing more.
CLOSED_STATES = ("done", "skipped", "not_applicable")
#: The stages that are not a step forward on the board: each has its own command or is not a stage a Story moves to.
NOT_A_MOVE = ("held", "spiked", "published", RETIRED_STAGE)



def follow_up(client: Any, lineage_id: str) -> dict[str, Any]:
    """What a write that changes a Story's text or stage leaves to say: its stored checklist brought up to date (a new template step opens, evidence marks a step done;
    a problem never fails the write), the next step, and the facts the next-step hints are built from. ``{}`` when the facts cannot be read."""
    from .newsroom_process import reminder_assessment
    from .story_reporting import current_story_version

    assessment = reminder_assessment(client, lineage_id, sync_checklist=True)
    if assessment is None:
        return {}
    following = assessment["next"]
    steps = {"stage": assessment["stage"], "next": {"key": following["key"], "title": following["title"]} if following else None,
             "skipped": [{"key": row["key"], "title": row["title"]} for row in assessment["skipped"]]}
    try:
        steps.update(hint_facts(lineage_id, current_story_version(client, lineage_id), assessment["steps"], next_stage=next_stage_after(assessment["stage"])))
    except Exception:   # noqa: BLE001 - the hints are advice; the write it follows has happened
        pass
    return {"nextSteps": steps}


def hint_facts(lineage_id: str, current: dict[str, Any], steps: list[dict[str, Any]], *, next_stage: str | None = None) -> dict[str, Any]:
    """The facts the next-step hints read: the Story, its version-id and revision, the board stage after this one, and each live step still open."""
    from .command_runner import _revision

    open_steps = [{"key": row["key"], "manual": bool(row.get("manual")), "personReview": row["key"] in PERSON_REVIEW_STEPS, **({"optional": True} if row.get("optional") else {})}
                  for row in steps if row.get("status", "live") == "live" and row["state"] not in CLOSED_STATES]
    if next_stage == REVIEW_STAGE and any(row.get("stage") == DEVELOPMENT_STAGE and not row.get("optional") and row.get("status", "live") == "live"
                                          and row["state"] not in CLOSED_STATES for row in steps):
        next_stage = None   # the move into review is refused while a development step is open: the open step is the next thing, not the move
    return {"lineageId": lineage_id, "versionId": current["id"], "revision": _revision(current) or "", "nextStage": next_stage, "open": open_steps}


def follow_up_lines(result: dict[str, Any]) -> list[str]:
    """The tab-separated lines of a result's ``nextSteps`` (the next step and those skipped), or none. The commands to run are the answer's hint lines."""
    steps = result.get("nextSteps")
    if not steps:
        return []
    if steps.get("error"):
        return [f"next\tnot computed\t{steps['error']}"]
    following = steps.get("next")
    lines = ["\t".join(["next", following["key"], " ".join(str(following["title"]).split())]) if following else "next\tnothing: every live step is closed"]
    return lines + ["\t".join(["skipped", row["key"], " ".join(str(row["title"]).split())]) for row in steps.get("skipped") or []]


def next_stage_after(stage: str | None) -> str | None:
    """The board stage after ``stage`` that a Story moves to with ``stories set-stage``, or None."""
    ordered = [name for name in CONTENT_ITEM_STAGES if name not in NOT_A_MOVE]
    return ordered[ordered.index(stage) + 1] if stage in ordered and ordered.index(stage) + 1 < len(ordered) else None
