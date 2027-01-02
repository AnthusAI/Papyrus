"""The desired-state record that starts a translation run (docs/plans/multilingual-publishing.md, "Once per change, no O(N)").

One ``LocalizationRequest`` row per language group and language (id ``{languageGroupId}#{language}``), holding the newest source version that
should be translated. Whoever wants a translation writes it: ``papyrus stories localizations create`` today, the English publish next (M2, PPY-251157).
A newer request overwrites the older one (coalescing); a run reads the row before it translates and stops, writing nothing, when the row
names a newer source than the one it was started for, so an out-of-order run never replaces newer work. The run records its outcome on the row
(``state``: wanted, started, saved, waiting, failed, stopped, unchanged, published; ``runKey``; ``reason``), so the row also answers "where does the
Chinese translation of this Story stand". The row is also the queue of the automatic trigger (``auto.py``, ``dispatch.py``): ``wanted`` rows are the
runs still to start (the ``localizationRequestsByState`` index finds them without reading the table), ``automationId`` names the Automation that runs
them and ``publish`` says the run's clean result is published when it is saved.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:   # as publishing.utc_now_iso, kept here so the dispatcher's small bundle does not import the publish path
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


MODEL = "LocalizationRequest"
STATES = ("wanted", "started", "saved", "waiting", "failed", "stopped", "unchanged", "published")
#: States of a request whose translation exists for the source it names (the run finished, whatever came after): nothing is left to run.
DONE_STATES = ("saved", "unchanged", "published")


def request_id(language_group: str, language: str) -> str:
    return f"{language_group}#{language}"


def _record(source: dict[str, Any], language: str, requested_by: str, now: str, **fields: Any) -> dict[str, Any]:
    return {"id": request_id(source["lineageId"], language), "languageGroupId": source["lineageId"], "language": language,
            "sourceVersionId": source["id"], "sourceVersionNumber": int(source.get("versionNumber") or 0),
            "sourceContentHash": str(source.get("contentHash") or ""), "requestedBy": requested_by, "requestedAt": now, "updatedAt": now, **fields}


def want(client, *, source: dict[str, Any], language: str, requested_by: str, automation_id: str | None = None, publish: bool = False,
         now: str | None = None) -> dict[str, Any]:
    """Writes (or overwrites) the request for ``source`` (the published primary version) in ``language``. ``automation_id`` names the Automation that runs
    it (the automatic trigger and the dispatcher read it); ``publish`` asks for a clean result to be published when the run saves it."""
    from ..authored_editions import require_translation_owned
    require_translation_owned(client, source["lineageId"], language)
    now = now or utc_now_iso()
    record = _record(source, language, requested_by, now, state="wanted", runKey=None, reason=None, automationId=automation_id, publish=publish)
    client.upsert(MODEL, record)
    return record


def settled(client, *, source: dict[str, Any], language: str, requested_by: str, state: str, run_key: str, reason: str | None = None,
            now: str | None = None) -> dict[str, Any]:
    """Writes the request for ``source`` and ``language`` already finished (``saved``), for a translation that was not made by a run: finished
    copy a person or an agent wrote (``import_copy``). The request names no automation and never asks for a publish, so the dispatcher leaves it alone, and
    ``papyrus stories localizations create --all`` counts the language of this Story as up to date for exactly this source text."""
    if state != "saved":
        raise ValueError("A request settled without a run is saved.")
    now = now or utc_now_iso()
    record = _record(source, language, requested_by, now, state=state, runKey=run_key, reason=(reason or None) and reason[:1000], automationId=None, publish=False)
    client.upsert(MODEL, record)
    return record


def current(client, language_group: str, language: str) -> dict[str, Any] | None:
    return client.get_record(MODEL, request_id(language_group, language))


def stale_reason(record: dict[str, Any] | None, source: dict[str, Any]) -> str | None:
    """Why a run for ``source`` must not translate: no request exists, or the request names a newer source. None when it may run."""
    if record is None:
        return "no translation is requested for this Story and language (papyrus stories localizations create writes the request)"
    if int(record.get("sourceVersionNumber") or 0) > int(source.get("versionNumber") or 0):
        return f"a newer source (version {record['sourceVersionNumber']}) is requested; this run was for version {source.get('versionNumber')}"
    return None


def record_outcome(client, record: dict[str, Any], *, state: str, run_key: str | None = None, reason: str | None = None) -> bool:
    """Records where the request stands, unless it has moved on: a request that now names a newer source belongs to the newer run, and an older run
    must not mark it saved. Returns whether the outcome was written."""
    if state not in STATES:
        raise ValueError(f"state must be one of {', '.join(STATES)}.")
    latest = client.get_record(MODEL, record["id"])
    if latest is not None and int(latest.get("sourceVersionNumber") or 0) != int(record.get("sourceVersionNumber") or 0):
        return False
    client.update_record(MODEL, {"id": record["id"], "state": state, "runKey": run_key, "reason": (reason or None) and reason[:1000],
                                 "updatedAt": utc_now_iso()})
    return True


def requeue(client, record: dict[str, Any], *, run_key: str | None, reason: str, automation_id: str | None = None) -> bool:
    """A run that stopped itself safely, before the runner's time limit, puts its request back to ``wanted`` with a new ``requestedAt``: the change wakes the dispatcher,
    which starts the next wake of the same automation, and that run continues from the turns the first one stored. The publish choice stays as it was. The dispatcher
    starts only a request that names an automation, so a run that had none (a person's in-process run) names ``automation_id`` here, the one that continues it; the
    record's own automation is never replaced. Returns whether it was written (a request that has moved on to a newer source belongs to the newer run)."""
    latest = client.get_record(MODEL, record["id"])
    if latest is not None and int(latest.get("sourceVersionNumber") or 0) != int(record.get("sourceVersionNumber") or 0):
        return False
    now = utc_now_iso()
    fields = {"id": record["id"], "state": "wanted", "runKey": run_key, "reason": (reason or None) and reason[:1000], "requestedAt": now, "updatedAt": now}
    if automation_id and not (latest or record).get("automationId"):
        fields["automationId"] = automation_id
    client.update_record(MODEL, fields)
    return True


def taken_over(read_at_start: dict[str, Any] | None, latest: dict[str, Any] | None) -> bool:
    """Whether someone else wrote the request while a run worked on it: the row is not as the run read it (its state, the time it was touched, the text it was written for).
    Only a run writes its own request, so a change means a person or an import settled the translation meanwhile, and what the run made is not to replace it."""
    if read_at_start is None or latest is None:
        return False
    return any(latest.get(name) != read_at_start.get(name) for name in ("state", "updatedAt", "runKey", "sourceContentHash"))


#: The longest a run may take, ``automations.MAX_TIMEOUT_SECONDS`` (840), and the 120 s grace. Written out here because the dispatcher's small bundle must not import ``automations``.
SECONDS_A_RUN_MAY_TAKE_WITH_GRACE = 840 + 120


def never_reported(record: dict[str, Any] | None, now: float) -> bool:
    """A request left ``started`` by a run that never reported back: it has not been touched for longer than the longest a run may take (the automation's own deadline, as
    ``automation_gate`` counts a run in flight) plus the grace. A run that is working puts its request back or ends it within that time, so nothing is working on this one."""
    from ..automation_gate import _epoch

    if record is None or record.get("state") != "started":
        return False
    started = _epoch(record.get("updatedAt") or record.get("requestedAt"))
    return started is not None and now - started > SECONDS_A_RUN_MAY_TAKE_WITH_GRACE


def started(client) -> list[dict[str, Any]]:
    """The requests whose run was started and has not ended, from the state index: the runs a limit of runs at a time must count, oldest first."""
    return sorted(client.list_by_index("localizationRequestsByState", "started"), key=_place_in_line)


def _place_in_line(row: dict[str, Any]) -> tuple[str, str]:
    return str(row.get("requestedAt") or ""), str(row.get("id") or "")


def places_ahead_of(client, row: dict[str, Any]) -> list[dict[str, Any]]:
    """The started requests of the same automation that are ahead of ``row`` in line: the ones that count against its automation's limit. Of two overlapping batches that each
    claimed a request, only the one behind in line sees the other, so one starts and the other waits for a run to end, and neither ever starts more than the limit allows."""
    return [other for other in started(client)
            if other.get("automationId") == row.get("automationId") and other.get("id") != row.get("id") and _place_in_line(other) < _place_in_line(row)]


def wanted(client) -> list[dict[str, Any]]:
    """The requests whose run has not started, oldest first, read from the state index (never the whole table)."""
    return sorted(client.list_by_index("localizationRequestsByState", "wanted"), key=lambda row: str(row.get("requestedAt") or ""))
