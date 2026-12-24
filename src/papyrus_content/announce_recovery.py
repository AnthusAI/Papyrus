"""Announce runs that failed and were never run again (PPY-26fe9d).

A run of the announce agent that ended ``failed`` leaves its Story with no Announcement, and the wake that started it is spent: the run record is the claim, so the same wake is
never repeated. The daily hygiene sweep sends the failed run's own wake again, under a key made from the failed run's id, so each failed run is tried again once. The run that
follows reads the Story as it is now and decides as every run does: the star rule, the account's budget, the post spacing and the checks on the words and the link all stand,
and a Story that already has an Announcement is not announced again.

Only a recent run is tried again: a Story whose announcing wake is more than 48 hours old is news no longer, and is left for a person (``announcements/recovery_window.py``). At most
``MAXIMUM_STORIES_PER_SWEEP`` Stories are woken in one sweep, the newest first.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from . import agent_poke_in, run_attention
from .announcements.decisions import Announcements
from .announcements.recovery_window import within_recovery_window
from .announcements.records import story_published_key, utc

RESPONSIBILITY = "announce"
POKE_KIND = "recover"
MAXIMUM_STORIES_PER_SWEEP = 3
RECOVERED_BY = "operations-hygiene"
RUN_WAKE_FIELDS = "wake requestedAt"
REASON = "the announce run for this Story failed and was never run again"


def failed_announce_runs(attention_runs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [run for run in attention_runs if run.get("outcome") == "failed" and RESPONSIBILITY in (run.get("responsibility"), run.get("automationId"))]


def candidates(client: Any, announcements: Announcements, attention_runs: Sequence[Mapping[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """The failed announce runs worth another try, newest first and at most one for each Story: ``{"run", "story", "wake", "requestedAt"}``. Nothing is sent or written."""
    found: dict[str, dict[str, Any]] = {}
    for run in failed_announce_runs(attention_runs):
        row = client.get_record_with_fields("ProcedureRun", run["id"], RUN_WAKE_FIELDS) or {}
        wake = agent_poke_in.kept_wake(row)
        story = ((wake or {}).get("input") or {}).get("story")
        if not wake or not story or not within_recovery_window(row.get("requestedAt"), now):
            continue
        if announcements.by_dedupe_key(story_published_key(str(story))) is not None:
            continue
        better = found.get(story)
        if better is None or str(row.get("requestedAt")) > better["requestedAt"]:
            found[story] = {"run": run["id"], "story": str(story), "wake": wake, "requestedAt": str(row.get("requestedAt"))}
    return sorted(found.values(), key=lambda entry: entry["requestedAt"], reverse=True)


def recover(client: Any, *, announcements: Announcements, attention_runs: Sequence[Mapping[str, Any]], send: Callable[..., Any], now: datetime | None = None,
            maximum: int = MAXIMUM_STORIES_PER_SWEEP) -> list[dict[str, Any]]:
    """Wake again the Stories whose announce run failed, at most ``maximum`` of them, and take each failed run off the attention list: it was tried again, and a run that fails
    again is a new record of its own. Returns one entry per Story woken: its run, its new wake key."""
    moment = now or datetime.now(timezone.utc)
    stamp = utc(moment)
    woken = []
    for entry in candidates(client, announcements, attention_runs, moment)[:maximum]:
        again = agent_poke_in.sent_again(entry["wake"], marker=f"recovered-{entry['run'][-16:]}", poke=POKE_KIND, by=RECOVERED_BY, reason=REASON, at=stamp)
        send(again)
        run_attention.acknowledge(client, entry["run"], RECOVERED_BY, stamp)
        woken.append({"kind": "announce_recovered", "story": entry["story"], "failedRun": entry["run"], "wakeKey": again["wakeKey"]})
    return woken
