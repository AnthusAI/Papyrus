"""Undo one run: ``agents undo --run`` and the newsroom's Undo (PPY-e6f31e, slice H3; the operation table's ``agents_undo`` and ``agents_run_writes``).

A run's record lists what it wrote (``agent_run_writes.py``). Undo reads that list, goes through it in the order the run wrote, and for each entry does one of four
things, each said in words:

* ``restored``: the record stood as the run left it, and now it does not carry the run's change. A rating suggestion is taken off the Story, a Story is taken out of
  the day's review (the review is withdrawn when none is left), a Delivery that had not gone is withdrawn (its Announcement is cancelled when none of its Deliveries
  is left standing). Nothing is deleted: each record keeps its own history, which names who undid it.
* ``already_undone``: the record does not carry the run's change now, so there is nothing to do. Undo is safe to run again.
* ``changed_since``: somebody has changed the record since the run, so the change is not the run's alone to take back. A person rated the Story, a later run suggested
  other stars, a review was answered, a correction replaced the Delivery. It is left exactly as it is, and the answer says what changed.
* ``cannot_undo``: nothing here can take it back, so it is listed and not attempted. A Delivery that went out (an email cannot be recalled, a post is deleted with the
  channel's own withdraw), an Announcement that was cancelled, a write the run record does not describe.

A reversal is a conditional write that holds only while the record is still as the run left it, so a person's edit between the check and the write wins. Who undid the run
and why are kept on the run record (``output.undo``), as who paused and why are kept on the policy version; no text of the run is stored.

A run that recorded no list of writes (it did not finish, or its agent does not list them yet) is refused in words and nothing is changed: undo never guesses from the
records it might have touched.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from . import agent_run_writes as writes
from . import run_bodies
from .agent_poke_in import PokeInError, utc_now
from .agent_policy.document import PolicyError
from .images.handlers import Caller

RUN_MODEL = "ProcedureRun"
COMPLETED = "completed"
RESTORED, ALREADY_UNDONE, CHANGED_SINCE, CANNOT_UNDO = "restored", "already_undone", "changed_since", "cannot_undo"
STATUSES = (RESTORED, ALREADY_UNDONE, CHANGED_SINCE, CANNOT_UNDO)
UNDO_KEY = "undo"


@dataclass
class Context:
    """What a reversal needs: the site's client, who is undoing which run, and the Stories whose suggestions this undo has taken back or found taken back (so the
    review that lists them is taken out of next)."""

    client: Any
    run_id: str
    by: str
    at: str
    cleared: set[str] = field(default_factory=set)


Reversal = tuple[str, str]   # (status, in words)


# --- the reversals, one for each kind of write -----------------------------------------------------------------------------------------------------


def _suggestion(context: Context, write: Mapping[str, Any]) -> Reversal:
    from . import rating_suggestions
    from .item_stars import item_stars
    from .story_reporting import current_story_version

    story = str(write["id"])
    try:
        item_id = current_story_version(context.client, story)["id"]
    except ValueError:
        return CHANGED_SINCE, f"{story} has no working record now, so there is no suggestion to take back."
    row = rating_suggestions.read_suggestion_row(context.client, item_id)
    suggestion = rating_suggestions.suggestion_of(row)
    if suggestion is None:
        context.cleared.add(story)
        return ALREADY_UNDONE, f"{story} has no suggestion now."
    if suggestion["run"] != context.run_id:
        return CHANGED_SINCE, f"{story} carries a suggestion of {suggestion['stars']} stars from another run ({suggestion['run'] or 'none named'}); it is left as it is."
    rated = item_stars(row)
    if rated is not None:
        return CHANGED_SINCE, f"A person rated {story} {rated} stars since; their rating stands and the suggestion stays as the record of what was suggested."
    if rating_suggestions.clear_suggestion(context.client, item_id, context.run_id):
        context.cleared.add(story)
        return RESTORED, f"Took the {suggestion['stars']}-star suggestion off {story}."
    return CHANGED_SINCE, f"{story} changed while its suggestion was being taken back; nothing was removed. Undo the run again."


def _review(context: Context, write: Mapping[str, Any]) -> Reversal:
    from . import rating_suggestions

    request_id = str(write["id"])
    mine = [story for story in write.get("stories") or [] if story in context.cleared]
    left = [story for story in write.get("stories") or [] if story not in context.cleared]
    taken = rating_suggestions.take_out_of_daily_review(context.client, request_id, mine, by=context.by) if mine else {"state": "open", "removed": []}
    state, removed = taken["state"], taken["removed"]
    held = f" {len(left)} {'Story keeps' if len(left) == 1 else 'Stories keep'} its row because its suggestion was not taken back." if left else ""
    if state == "gone":
        return ALREADY_UNDONE, f"Review {request_id} is not there now."
    if state == "withdrawn":
        return (RESTORED, f"Withdrew review {request_id}: every suggestion in it was taken back.") if removed else (ALREADY_UNDONE, f"Review {request_id} is already withdrawn.")
    if state == "changed":
        return CHANGED_SINCE, f"Review {request_id} changed while it was being updated; nothing was removed. Undo the run again."
    if state != "open":
        return CHANGED_SINCE, f"Review {request_id} is {state.replace('_', ' ')}; it records what people decided and is left as it is."
    if removed:
        return RESTORED, f"Took {len(removed)} {'Story' if len(removed) == 1 else 'Stories'} out of review {request_id}.{held}"
    return (CHANGED_SINCE, f"Review {request_id} keeps its rows.{held}") if left else (ALREADY_UNDONE, f"Review {request_id} lists none of the run's Stories now.")


def _delivery(context: Context, write: Mapping[str, Any]) -> Reversal:
    from .announcements.decisions import Announcements
    from .announcements.deliveries import Deliveries
    from .announcements.records import DELIVERY_WITHDRAWN, SENT, SENDING, SUPERSEDED, RecordError
    from .announcements.withdrawals import Withdrawals

    delivery_id = str(write["id"])
    deliveries = Deliveries(context.client)
    row = deliveries.get(delivery_id)
    if row is None:
        return CHANGED_SINCE, f"Delivery {delivery_id} is not there now."
    state = row.get("state")
    if state == DELIVERY_WITHDRAWN:
        return ALREADY_UNDONE, f"Delivery {delivery_id} is already withdrawn."
    if state == SUPERSEDED or row.get("supersededBy"):
        return CHANGED_SINCE, f"A correction ({row.get('supersededBy')}) replaced Delivery {delivery_id}; withdraw the correction, not this one."
    if state in (SENT, SENDING):
        return CANNOT_UNDO, f"Delivery {delivery_id} went out on {row.get('channel')} and is not recalled; undo did not touch it."
    announcements = Announcements(context.client, deliveries)
    try:
        Withdrawals(deliveries, announcements).withdraw(delivery_id, by=context.by)
    except RecordError as refused:
        return CHANGED_SINCE, f"Delivery {delivery_id} was not withdrawn: {refused}"
    announcement = (announcements.get(row["announcementId"]) or {}).get("state")
    ended = f", and its Announcement is {announcement}" if announcement in ("cancelled", "withdrawn") else ""
    return RESTORED, f"Withdrew Delivery {delivery_id} ({row.get('channel')}); it had not gone, so nothing public changed{ended}."


def _sent(context: Context, write: Mapping[str, Any]) -> Reversal:
    return CANNOT_UNDO, (f"Delivery {write['id']} went out on {write.get('channel')}. A message that was sent is not recalled; undo did not touch it. "
                         "A post on X is deleted with `papyrus announcements withdraw`, where the site's own X channel is held.")


def _listed_only(context: Context, write: Mapping[str, Any]) -> Reversal:
    return CANNOT_UNDO, f"{writes.says(write)} Undo did not touch it."


REVERSALS: dict[str, Callable[[Context, Mapping[str, Any]], Reversal]] = {
    writes.RATING_SUGGESTION: _suggestion, writes.RATING_REVIEW: _review, writes.DELIVERY_CREATED: _delivery, writes.DELIVERY_SENT: _sent,
    writes.STORY_WRITE: _listed_only, writes.NOT_REVERSIBLE: _listed_only, writes.UNRECORDED: _listed_only,
}
assert set(REVERSALS) == set(writes.KINDS), "every kind of write says how it is undone, or that it cannot be"


# --- the run and its writes ------------------------------------------------------------------------------------------------------------------------


def read_run(client: Any, tenant_id: str | None, run_id: str) -> dict[str, Any]:
    """The run's record, of this site. A run of another site is not found."""
    from .tenancy import rows_for_tenant

    row = client.get_record(RUN_MODEL, run_id)
    if not row or not rows_for_tenant(RUN_MODEL, tenant_id, [row]):
        raise PokeInError("not_found", f"There is no run {run_id} on this site.")
    try:
        return run_bodies.with_body(client, row)   # what the run wrote is listed in its stored output
    except run_bodies.RunBodyMissing as error:
        raise PokeInError("not_found", str(error)) from error


def recorded_writes(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The writes a completed run listed. A run that did not complete, or that listed none, is refused: nothing is guessed from the records it might have changed."""
    if row.get("runStatus") != COMPLETED:
        raise PokeInError("constraint_conflict", f"Run {row.get('id')} is {row.get('runStatus')}, not completed, so it has not recorded what it wrote. Undo it once it has completed.")
    found = writes.of_run(row)
    if found is None:
        raise PokeInError("constraint_conflict", f"Run {row.get('id')} recorded no list of what it wrote (its agent does not list its writes, or it ended before it could), "
                                                 "so undo cannot say which changes were its own. Nothing was changed.")
    return found


def subject_label(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"agent": row.get("automationId"), "subject": row.get("subjectId"), "outcome": row.get("outcome")}


def run_writes(client: Any, tenant_id: str | None, *, run_id: str) -> dict[str, Any]:
    """``agents_run_writes``: what one run wrote, in order and in words. Changes nothing."""
    row = read_run(client, tenant_id, run_id)
    listed = recorded_writes(row)
    return {"runId": run_id, **subject_label(row), "writes": [{"kind": write["kind"], "id": write["id"], "operation": write["operation"], "says": writes.says(write)} for write in listed],
            "undone": [{key: attempt.get(key) for key in ("by", "at", "reason")} for attempt in _attempts(row)]}


def _attempts(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    output = row.get("output")
    output = json.loads(output) if isinstance(output, str) else output
    return [dict(attempt) for attempt in (output or {}).get(UNDO_KEY) or [] if isinstance(attempt, dict)]


def undo(client: Any, tenant_id: str | None, caller: Caller, *, run_id: str, reason: str, at: str | None = None) -> dict[str, Any]:
    """``agents_undo``: take back what one run wrote, where it can be, and list what cannot be. A person's request; the record keeps who and why."""
    if caller.kind != "person":
        raise PolicyError("human_required", "Undoing a run is a person's request; an agent asks a person.")
    if not reason.strip():
        raise PolicyError("invalid_input", "Say why the run is undone.")
    row = read_run(client, tenant_id, run_id)
    listed = recorded_writes(row)
    by = caller.subject or "a person"
    moment = at or utc_now()
    context = Context(client, run_id, by, moment)
    changes = []
    for write in listed:
        status, said = REVERSALS[write["kind"]](context, write)
        changes.append({"kind": write["kind"], "id": write["id"], "status": status, "says": said})
    counts = {status: sum(1 for change in changes if change["status"] == status) for status in STATUSES}
    result = {"runId": run_id, **subject_label(row), "undoneBy": by, "reason": reason.strip(), "changes": changes, "counts": counts,
              "says": summary(counts, len(changes))}
    _keep(client, row, {"by": by, "at": moment, "reason": reason.strip(), "changes": [{"kind": c["kind"], "id": c["id"], "status": c["status"]} for c in changes]})
    return result


def summary(counts: Mapping[str, int], total: int) -> str:
    if not total:
        return "The run wrote nothing, so there is nothing to undo."
    parts = [f"{counts[RESTORED]} restored", f"{counts[ALREADY_UNDONE]} already undone", f"{counts[CHANGED_SINCE]} left alone because they changed since", f"{counts[CANNOT_UNDO]} cannot be undone"]
    return f"Of {total} {'write' if total == 1 else 'writes'}: " + ", ".join(parts) + "."


def _keep(client: Any, row: Mapping[str, Any], attempt: dict[str, Any]) -> None:
    """Who undid the run, when and why, and what came of each write, on the run record: one entry for each time a person asked. The rest of the output is as the run left it."""
    output = row.get("output")
    output = json.loads(output) if isinstance(output, str) else dict(output or {})
    output[UNDO_KEY] = [*(output.get(UNDO_KEY) or []), attempt]
    run_bodies.update_run_body(client, row["id"], {"output": output}, now=str(attempt["at"]))
