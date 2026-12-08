"""The commands ``stories next-steps`` suggests: for each step still to do, the exact grammar command that does it (PPY-617c64).

Every suggestion is a ``papyrus <group> <verb> ...`` line the grammar parses, built from the Story's own id, version-id and revision. A value only the caller
knows (a reason, the stars, the findings) is not guessed: it is listed in ``needs`` with plain words, and the command ends where that flag goes.
"""
from __future__ import annotations

import shlex
from typing import Any

from .content_item_lifecycle import CONTENT_ITEM_STAGES, RETIRED_STAGE

#: Steps whose own verb is more specific than ``stories complete-step``.
SPECIAL_STEPS = ("draft", "rated", "publish")
#: Review steps a person closes: an agent closes them only on a person's instruction, so the command needs both flags.
PERSON_REVIEW_STEPS = ("review_people", "human_review")
#: A closed step needs nothing more.
CLOSED_STATES = ("done", "skipped", "not_applicable")
#: The stages that are not a step forward on the board: each has its own command or is not a stage a Story moves to.
NOT_A_MOVE = ("held", "spiked", "published", RETIRED_STAGE)

#: Values that make a suggestion complete, for tests and for any caller that wants a runnable example.
SAMPLE_VALUES = {"--reason": "Tighten the opening", "--stars": "3", "--note": "What I found", "--on-instruction-of": "Pat Editor", "--quote": "Go ahead and close it"}


def next_stage_after(stage: str | None) -> str | None:
    """The board stage after ``stage`` that a Story moves to with ``stories move-stage``, or None."""
    ordered = [name for name in CONTENT_ITEM_STAGES if name not in NOT_A_MOVE]
    return ordered[ordered.index(stage) + 1] if stage in ordered and ordered.index(stage) + 1 < len(ordered) else None


def _line(words: str, lineage_id: str, **flags: str) -> str:
    return " ".join(["papyrus", words, shlex.quote(lineage_id), *(f"{name} {shlex.quote(value)}" for name, value in flags.items())])


def suggestions(lineage_id: str, current: dict[str, Any], steps: list[dict[str, Any]], *, next_stage: str | None = None) -> list[dict[str, Any]]:
    """One entry per command worth running now: ``{"step", "command", "needs", "body"}``. ``needs`` maps the flags to add to plain words; ``body`` is true when the
    Story's Markdown goes in the body. ``steps`` are the assessment's rows; only live steps still to do get a suggestion."""
    from .mcp_tools import _revision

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
            found.append({"step": key, "command": _line("stories complete-step", lineage_id, **{"--step": key}), "needs": needs, "body": False})
    if next_stage:
        found.append({"step": None, "command": _line("stories move-stage", lineage_id, **{"--version-id": version, "--revision": revision, "--stage": next_stage}),
                      "needs": {}, "body": False})
    return found
