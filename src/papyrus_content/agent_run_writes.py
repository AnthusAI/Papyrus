"""What an agent's run wrote, as the run record keeps it (PPY-e6f31e, slice H3, for ``agents undo --run``; slice J3, PPY-e0c85a, proves conduct from the same list).

A run's output carries ``writes`` in its ``result`` (the tool's answer the procedure hands the runner): one entry for each record the run changed, in the order it changed them. An entry names, never quotes:

* ``kind``, the sort of change (``rating_suggestion``, ``rating_review``, ``delivery_created``, ``delivery_sent``, ``not_reversible``, ``unrecorded``);
* ``id``, the record it changed (a Story's lineage, a review request, a Delivery);
* ``operation``, the row of the operation table (or the agent's own step) that wrote it;
* a few small facts that let the change be found and checked again later (a rating's stars, the review's Stories, a Delivery's channel).

No text is kept: not a draft, not a reason, not a title. The record being changed is the history; the run names which change was the run's. Undoing a run reads this
list and reverses each entry only where the record still stands as the run left it (``agent_run_undo.py``).

Every write an agent makes through the one gate is added here as it is made (``GateRun.wrote``, called by ``images.handlers.execute``): an operation this module has no
witness for is listed as ``unrecorded``, so a write is never missing from the list, only unreversed, and the list says so. The announce agent writes through its own
records and names its writes from what its wake did (``list_cadence/story_wake.py``).

A run's result has ``writes`` only when the run completed: a run that failed or was interrupted records none, and undo says that instead of guessing.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

KEY = "writes"
RATING_SUGGESTION, RATING_REVIEW = "rating_suggestion", "rating_review"
DELIVERY_CREATED, DELIVERY_SENT = "delivery_created", "delivery_sent"
NOT_REVERSIBLE, UNRECORDED = "not_reversible", "unrecorded"
KINDS = (RATING_SUGGESTION, RATING_REVIEW, DELIVERY_CREATED, DELIVERY_SENT, NOT_REVERSIBLE, UNRECORDED)


def entry(kind: str, record_id: str, operation: str, **facts: Any) -> dict[str, Any]:
    """One write: what sort, which record, by which operation, and the small facts that find it again."""
    assert kind in KINDS, kind
    return {"kind": kind, "id": record_id, "operation": operation, **{name: value for name, value in facts.items() if value is not None}}


def not_reversible(record_id: str, operation: str, why: str) -> dict[str, Any]:
    """A change the agent made that nothing here can take back, with the reason in words: undo lists it and does not touch it."""
    return entry(NOT_REVERSIBLE, record_id, operation, why=why)


def witness(operation: str, arguments: Mapping[str, Any], result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The writes one successful call of a table operation made, from what it was asked and what it answered. An operation with no witness here is
    ``unrecorded``: it wrote something this list cannot describe."""
    if operation == "ratings_suggest":
        return [entry(RATING_SUGGESTION, str(result["lineageId"]), operation, stars=int(result["stars"]))]
    if operation == "ratings_suggestions_review":
        stories = [str(suggestion["story"]) for suggestion in arguments.get("suggestions") or []]
        return [entry(RATING_REVIEW, str(result["request"]), operation, stories=stories)]
    return [entry(UNRECORDED, str(result.get("id") or result.get("lineageId") or ""), operation)]


def of_run(row: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """The writes a run record lists, or None when the run recorded none (it did not finish, or its agent does not list its writes yet). An empty list means it wrote nothing."""
    output = row.get("output")
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            return None
    result = output.get("result") if isinstance(output, dict) else None
    writes = result.get(KEY) if isinstance(result, dict) else None
    return [dict(write) for write in writes if isinstance(write, dict)] if isinstance(writes, list) else None


def says(write: Mapping[str, Any]) -> str:
    """One write in the words a person reads."""
    kind, record_id = write.get("kind"), write.get("id")
    if kind == RATING_SUGGESTION:
        return f"Suggested {write.get('stars')} stars for {record_id}."
    if kind == RATING_REVIEW:
        count = len(write.get("stories") or [])
        return f"Put {count} {'Story' if count == 1 else 'Stories'} in review {record_id}."
    if kind == DELIVERY_CREATED:
        return f"Drafted Delivery {record_id} ({write.get('channel')}); nothing had gone."
    if kind == DELIVERY_SENT:
        return f"Delivery {record_id} went out on {write.get('channel')}."
    if kind == NOT_REVERSIBLE:
        return str(write.get("why") or f"Changed {record_id}.")
    return f"{write.get('operation')} changed something this record does not describe."
