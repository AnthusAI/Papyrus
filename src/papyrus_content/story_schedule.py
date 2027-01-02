"""Scheduled publishing: a Story goes live at a chosen moment (docs/scheduled-publishing.md; plan: docs/plans/scheduled-publishing-and-announcements.md).

The schedule belongs to the Story and publishes its newest saved version (Ryan, 2026-12-15: "If we tweak a scheduled article then we're going to want our tweaks to be
published when it's published on schedule. It is incorrect for a schedule to point to a specific version and ignore later updates."). It is stored on the Item row of
the Story's newest version: ``scheduledPublishAt`` (a UTC instant), ``scheduledBy``, ``scheduledAt``, ``scheduleName`` (the EventBridge Scheduler schedule) and
``scheduleState`` (``scheduled``, ``publishing`` or ``blocked``; present only while a schedule exists, so the index ``scheduleState`` + ``scheduledPublishAt`` stays
sparse). Each scheduled Story has one one-off Scheduler schedule that invokes content-actions at that moment with
``{"projectionTask": {"task": "publish-scheduled", "itemId", "scheduledPublishAt"}}``; ``itemId`` is only the version the schedule was made on.

* **Follows the Story.** Every save of a Story moves its schedule to the new version (``carry_forward``, called by ``save_story_version``, the one door every save
  path goes through), so the board, the calendar, Today and ``stories scheduled list`` read the Story's newest version without looking anything up. The run does not
  rely on that: it reads the Story's lineage, finds the schedule wherever it sits (the event's ``itemId`` may be an older version, as for a schedule made before this
  rule) and publishes the newest version at that moment.
* **Exactly once.** The run first claims the row with a conditional update (``scheduled`` at exactly the time the event names -> ``publishing``). A duplicate run, or a
  run for a time the editor has since changed, fails the condition and stops without touching anything. A save that lands while a run holds the claim does not move it.
* **The normal publish gate decides at that time.** If the newest version cannot publish (a rewrite left review steps open), the row becomes ``blocked`` and the site's
  editors get a review request in the Notification Center that names what is open.
* **Time zones.** Only the UTC instant is stored. A time typed without an offset is read in the publication's time zone; a wall-clock time that does not exist
  (the spring-forward gap) is refused and one that happens twice (fall back) asks which.

The operations ``OPERATIONS`` are the one table the content-actions Lambda, the ``papyrus stories schedule`` / ``schedule-list`` commands and the MCP tools
``stories_schedule`` / ``stories_schedule_list`` all use.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .content_item_lifecycle import UNTYPED_ITEM_TYPE, is_story_item_type
from .follow_up_timers import OneShotSchedules

log = logging.getLogger(__name__)

SCHEDULE_FIELDS = ("scheduledPublishAt", "scheduledBy", "scheduledAt", "scheduleState", "scheduleName")
SCHEDULED, PUBLISHING, BLOCKED = "scheduled", "publishing", "blocked"
STATES = (SCHEDULED, PUBLISHING, BLOCKED)
OVERDUE = "overdue"
#: How many times a run reads the schedule again when a save moves it between the read and the claim.
CLAIM_ATTEMPTS = 3
#: The task the Scheduler event carries (inside ``projectionTask``, as every other scheduled content-actions task does).
TASK_NAME = "publish-scheduled"
ZONE_ENV = "PAPYRUS_PUBLICATION_TIME_ZONE"
FUNCTION_ARN_ENV = "PAPYRUS_SCHEDULE_FUNCTION_ARN"
ROLE_ARN_ENV = "PAPYRUS_SCHEDULER_ROLE_ARN"
DEAD_LETTER_ARN_ENV = "PAPYRUS_SCHEDULER_DEAD_LETTER_ARN"
NAME_PREFIX_ENV = "PAPYRUS_SCHEDULE_NAME_PREFIX"
#: Who may schedule: the groups that may call ``publishItem`` (amplify/data/schema.ts ``contentWriteGroups``).
PUBLISH_GROUPS = ("editor", "admin")
BLOCKED_MESSAGE = "This was not published at its scheduled time. The review request says why; fix that, then schedule it again or publish it."
UNRATED_NOTE = "Unrated: it will publish but will not be listed or announced until it is rated."
REQUIRED_RATING_NOTE = ("This site requires a rating before a Story publishes: rate it (papyrus stories set-rating) before the scheduled time, "
                        "or the publish is refused and it shows as overdue.")
REVIEW_REQUEST_RAISED_BY = "scheduled-publishing"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


class ScheduleError(Exception):
    """A refusal the caller is told in plain words. ``code`` is stable; ``details`` carries machine-readable extras (the two choices of an ambiguous time)."""

    def __init__(self, code: str, message: str, details: Mapping[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details or {})

    def to_response(self) -> dict[str, Any]:
        return {"ok": False, "errors": [{"code": self.code, "message": self.message, **self.details}]}


# --- time -------------------------------------------------------------------------------------------------------------------------------------------


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime(TIME_FORMAT)


def parse_utc(text: str) -> datetime:
    return datetime.strptime(text, TIME_FORMAT).replace(tzinfo=timezone.utc)


def zone_of(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ScheduleError("bad-time-zone", f"{name!r} is not a time zone name (for example America/New_York).") from error


def place_name(zone_name: str) -> str:
    """``America/New_York`` -> ``New York``: how a refusal names the publication's place."""
    return zone_name.split("/")[-1].replace("_", " ")


def _day_text(moment: datetime) -> str:
    return f"{moment.day} {MONTHS[moment.month - 1]}"


def _offset_text(moment: datetime) -> str:
    offset = moment.utcoffset() or timezone.utc.utcoffset(None)
    total = int(offset.total_seconds() // 60)
    sign = "+" if total >= 0 else "-"
    return f"{sign}{abs(total) // 60:02d}:{abs(total) % 60:02d}"


def resolve_instant(text: str, zone_name: str) -> datetime:
    """The UTC instant a typed time means. A time with an offset (or ``Z``) is that instant. A time without one is a wall-clock time in ``zone_name``:
    one that does not exist there is refused, and one that happens twice is refused with both choices (type it again with an offset)."""
    typed = (text or "").strip()
    if not typed:
        raise ScheduleError("bad-time", "Give the time to publish at, for example 2026-11-13 09:00 or 2026-11-13T09:00-05:00.")
    try:
        parsed = datetime.fromisoformat(typed.replace("Z", "+00:00"))
    except ValueError as error:
        raise ScheduleError("bad-time", f"{typed!r} is not a time. Use 2026-11-13 09:00 (the publication's time zone) or 2026-11-13T14:00:00Z.") from error
    if parsed.tzinfo is not None:
        return parsed.astimezone(timezone.utc)
    zone = zone_of(zone_name)
    candidates: dict[Any, datetime] = {}
    for fold in (0, 1):
        local = parsed.replace(tzinfo=zone, fold=fold)
        instant = local.astimezone(timezone.utc)
        if instant.astimezone(zone).replace(tzinfo=None) == parsed:   # the wall-clock time survives the round trip, so it exists
            candidates[instant] = local
    if not candidates:
        raise ScheduleError("nonexistent-time", f"That time does not exist on {_day_text(parsed)} in {place_name(zone_name)}. Pick another time.")
    if len(candidates) > 1:
        choices = [{"label": f"{local.strftime('%H:%M')} {local.tzname()}", "offset": _offset_text(local), "at": utc_text(instant)} for instant, local in sorted(candidates.items())]
        raise ScheduleError(
            "ambiguous-time",
            f"That time happens twice on {_day_text(parsed)} in {place_name(zone_name)}: {choices[0]['label']} and {choices[1]['label']}. "
            f"Say which by typing the offset, for example {parsed.strftime('%Y-%m-%dT%H:%M:%S')}{choices[0]['offset']}.",
            {"choices": choices},
        )
    return next(iter(candidates))


def local_view(instant_text: str, zone_name: str | None) -> dict[str, str]:
    """The stored instant in the publication's zone: ``local`` (ISO with offset), ``label`` (``Fri 13 Nov 2026, 09:00 EST``) and the zone's name."""
    if not zone_name:
        return {}
    local = parse_utc(instant_text).astimezone(zone_of(zone_name))
    return {"local": local.isoformat(), "label": f"{local.strftime('%a')} {local.day} {local.strftime('%b %Y, %H:%M %Z')}", "zone": zone_name}


# --- the Scheduler -----------------------------------------------------------------------------------------------------------------------------------


def schedule_name(prefix: str, item_id: str) -> str:
    """``papyrus-pub-<siteId>-<digest>``: a digest of the version id, because version ids share long prefixes (the plan's 8 characters would collide)."""
    return prefix + hashlib.sha256(item_id.encode("utf-8")).hexdigest()[:16]


class EventBridgeScheduler:
    """One one-off schedule per scheduled version (``at()`` in UTC, deleted by the service after it runs), delivering to content-actions through the
    scheduler role. An undeliverable event goes to the dead letter queue the site's alarm watches."""

    def __init__(self, *, function_arn: str, role_arn: str, dead_letter_arn: str, name_prefix: str, client: Any = None) -> None:
        self.function_arn = function_arn
        self.role_arn = role_arn
        self.dead_letter_arn = dead_letter_arn
        self.name_prefix = name_prefix
        self.timers = OneShotSchedules(client)   # the one helper every one-shot entry goes through (follow_up_timers.py), in the account's default group

    @property
    def client(self) -> Any:
        return self.timers.client

    def name_for(self, item_id: str) -> str:
        return schedule_name(self.name_prefix, item_id)

    def upsert(self, name: str, item_id: str, at: str, tenant_id: str | None = None) -> None:
        """Create the schedule, or move it to the new time (rescheduling keeps its name)."""
        self.timers.set(name, at, {
            "Arn": self.function_arn,
            "RoleArn": self.role_arn,
            "Input": json.dumps({"projectionTask": {"task": TASK_NAME, "itemId": item_id, "scheduledPublishAt": at, **({"tenantId": tenant_id} if tenant_id else {})}}),
            "DeadLetterConfig": {"Arn": self.dead_letter_arn},
        })

    def delete(self, name: str) -> None:
        self.timers.clear(name)


def scheduler_from_environment(environment: Mapping[str, str] | None = None, *, invoked_function_arn: str | None = None, client: Any = None) -> EventBridgeScheduler | None:
    """The site's scheduler, or None when the site has not turned scheduling on (no time zone in its publication settings)."""
    env = os.environ if environment is None else environment
    if not (env.get(ZONE_ENV) or "").strip():
        return None
    missing = [name for name in (ROLE_ARN_ENV, DEAD_LETTER_ARN_ENV, NAME_PREFIX_ENV) if not (env.get(name) or "").strip()]
    function_arn = (env.get(FUNCTION_ARN_ENV) or invoked_function_arn or "").strip()
    if missing or not function_arn:
        raise ScheduleError("scheduling-misconfigured", "This site has a publication time zone but its scheduler is not wired (missing " + ", ".join(missing or ["the function ARN"]) + "). Deploy the backend again.")
    return EventBridgeScheduler(function_arn=function_arn, role_arn=env[ROLE_ARN_ENV].strip(), dead_letter_arn=env[DEAD_LETTER_ARN_ENV].strip(),
                                name_prefix=env[NAME_PREFIX_ENV].strip(), client=client)


# --- rows --------------------------------------------------------------------------------------------------------------------------------------------


def clearing_update(row: Mapping[str, Any], now: str) -> dict[str, Any]:
    """The update that removes a schedule from its row. A null removes the attribute, so the row leaves the sparse index. Every schedule write stamps
    ``updatedAt`` with ``now``, so the newsroom board's refresh picks the card up."""
    return {"id": row["id"], **{name: None for name in SCHEDULE_FIELDS}, "updatedAt": now}


def effective_state(row: Mapping[str, Any], now: datetime) -> str:
    """``overdue`` when the time has passed and the version is still ``scheduled`` or ``publishing``; otherwise the stored state."""
    state = str(row.get("scheduleState") or "")
    if state in (SCHEDULED, PUBLISHING) and row.get("scheduledPublishAt") and str(row["scheduledPublishAt"]) < utc_text(now):
        return OVERDUE
    return state


def _title(row: Mapping[str, Any]) -> str:
    return str(row.get("headline") or row.get("title") or row.get("slug") or row.get("lineageId") or row["id"])


def scheduled_versions(client: Any, lineage_id: str) -> list[dict[str, Any]]:
    """The versions of a Story that carry a schedule, read with one query of its lineage."""
    return [row for row in client.list_by_index("itemScheduleByLineage", lineage_id) if row.get("scheduleState")]


def carry_forward(client: Any, record: Mapping[str, Any], now: str | None = None) -> bool:
    """A Story's schedule follows its newest version: ``record`` is a version that was just saved, and the Story's schedule moves onto it from the version that holds it.
    Called by ``save_story_version``, the one door every save path (command line, tools, console, pictures, agents) goes through.

    Only a ``scheduled`` or ``blocked`` row moves. A row a run is publishing (``publishing``) stays: the run holds its claim and reads the newest version itself. The
    old row is cleared only if it is still in the state it was read in; if a run claimed it in between, the copy is taken off the new version again, so one run is
    the only thing that can publish the schedule. A failure leaves the schedule where it was, which is still correct: the run finds it by the Story, not by the version.
    Returns whether the schedule moved."""
    lineage_id = str(record.get("lineageId") or record["id"])
    holders = [row for row in scheduled_versions(client, lineage_id) if row["id"] != record["id"] and row.get("scheduleState") in (SCHEDULED, BLOCKED)]
    if not holders:
        return False
    stamp = now or utc_text(datetime.now(timezone.utc))
    holders.sort(key=lambda row: int(row.get("versionNumber") or 0))
    holder = holders[-1]
    client.update_record("Item", {"id": record["id"], **{name: holder[name] for name in SCHEDULE_FIELDS if holder.get(name)}, "updatedAt": stamp})
    if not client.update_record_if("Item", clearing_update(holder, stamp), {"scheduleState": {"eq": holder["scheduleState"]}}):
        client.update_record("Item", clearing_update(record, stamp))
        return False
    for older in holders[:-1]:   # a Story has one schedule; an older rule could leave a second row, and it goes
        client.update_record("Item", clearing_update(older, stamp))
    return True


def carry_forward_quietly(client: Any, record: Mapping[str, Any]) -> bool:
    """``carry_forward`` for the save path: the version is already saved, so a failure is logged and never fails the save."""
    try:
        return carry_forward(client, record)
    except Exception:   # noqa: BLE001 - the schedule stays on its earlier version, where the run still finds it
        log.warning(json.dumps({"event": "papyrus_schedule_carry_failed", "itemId": record.get("id")}), exc_info=True)
        return False


def save_note(client: Any, record: Mapping[str, Any], environment: Mapping[str, str] | None = None) -> str | None:
    """What an editor should hear in the answer to a save: the Story is scheduled and the normal publish gate would refuse this version at that time, in the gate's own
    words. None when the Story is not scheduled or the version can publish. Reads only, and never fails the save."""
    try:
        held = [row for row in scheduled_versions(client, str(record.get("lineageId") or record["id"])) if row.get("scheduleState") in (SCHEDULED, BLOCKED)]
        if not held:
            return None
        from .story_checklist import ChecklistError, require_checklist_closed

        try:
            require_checklist_closed(client, dict(record))
        except ChecklistError as error:
            env = os.environ if environment is None else environment
            at = str(held[-1].get("scheduledPublishAt"))
            zone_name = (env.get(ZONE_ENV) or "").strip() or None
            when = (local_view(at, zone_name).get("label") if zone_name else None) or f"{at} UTC"
            return f"This Story is scheduled for {when}, and this version would not publish then: {error} Close those steps before then or the schedule is blocked."
    except Exception:   # noqa: BLE001 - a note never fails a save
        log.warning(json.dumps({"event": "papyrus_schedule_save_note_failed", "itemId": record.get("id")}), exc_info=True)
    return None


# --- the service ---------------------------------------------------------------------------------------------------------------------------------------


@dataclass
class Caller:
    """Who is asking: ``actor`` labels the schedule, ``person`` is the signed-in person's id (None for an IAM or direct caller), ``groups`` their Cognito groups
    (None when the call carries no identity, as a direct invocation)."""

    actor: str
    person: str | None = None
    groups: tuple[str, ...] | None = None

    def require_may_publish(self) -> None:
        if self.groups is not None and not set(self.groups) & set(PUBLISH_GROUPS):
            raise ScheduleError("not-allowed", "You can't publish on this site, so you can't schedule.")


class ScheduleService:
    def __init__(self, client: Any, *, zone_name: str | None, scheduler: EventBridgeScheduler | None, now: Callable[[], datetime] | None = None,
                 cadence: Any = None) -> None:
        self.client = client
        #: The publication's publishing rhythm (publication_cadence.CadenceStore), or None where there is no lock table to keep it in.
        self.cadence = cadence
        self.zone_name = (zone_name or "").strip() or None
        self.scheduler = scheduler
        self._now = now or (lambda: datetime.now(timezone.utc))

    # reads

    def now(self) -> datetime:
        return self._now().astimezone(timezone.utc).replace(microsecond=0)

    def lineage_rows(self, lineage_id: str) -> list[dict[str, Any]]:
        """Every version of the Story with its schedule fields, oldest first (one read of the lineage partition)."""
        return sorted(self.client.list_by_index("itemScheduleByLineage", lineage_id), key=lambda row: int(row.get("versionNumber") or 0))

    def _lineage_of(self, arguments: Mapping[str, Any]) -> tuple[str, str | None]:
        item_id, lineage_id = arguments.get("itemId"), arguments.get("storyLineageId")
        if not item_id and not lineage_id:
            raise ScheduleError("story-required", "Name the Story: storyLineageId (or itemId for one version).")
        if item_id:
            row = self.client.get_record("Item", str(item_id))
            if row is None:
                raise ScheduleError("not-found", f"No version {item_id} in this site.")
            return str(row.get("lineageId") or row["id"]), str(item_id)
        return str(lineage_id), None

    def _require_zone(self) -> str:
        if not self.zone_name:
            raise ScheduleError("scheduling-off", "This site has not turned scheduling on: set publication.timeZone in the site's backend settings and deploy.")
        return self.zone_name

    def _require_scheduler(self) -> EventBridgeScheduler:
        if self.scheduler is None:
            self._require_zone()
            raise ScheduleError("scheduling-misconfigured", "This site's scheduler is not wired. Deploy the backend again.")
        return self.scheduler

    def rating_notes(self, item: Mapping[str, Any]) -> list[str]:
        """What scheduling will and will not do for a Story with no rating: the one place these words are written (the console shows them as they are)."""
        from .item_stars import effective_rating

        if effective_rating(item)["stars"] != 0:
            return []
        from .story_rating import read_required

        return [REQUIRED_RATING_NOTE if read_required(self.client) else UNRATED_NOTE]

    def checklist_notes(self, item: Mapping[str, Any]) -> list[str]:
        """What the publish gate would refuse this version for right now, in its own words, so an editor hears it when scheduling and not at the slot. Reads only."""
        from .story_checklist import ChecklistError, require_checklist_closed

        try:
            require_checklist_closed(self.client, dict(item))
        except ChecklistError as error:
            return [f"This version would not publish now: {error} Close those steps before the scheduled time or the schedule is blocked."]
        except Exception:   # noqa: BLE001 - a note never fails a schedule
            log.warning(json.dumps({"event": "papyrus_schedule_checklist_note_failed", "itemId": item.get("id")}), exc_info=True)
        return []

    def entry(self, row: Mapping[str, Any]) -> dict[str, Any]:
        state = effective_state(row, self.now())
        found = {
            "itemId": row["id"], "lineageId": row.get("lineageId") or row["id"], "versionNumber": row.get("versionNumber"), "title": _title(row),
            "state": state, "storedState": row.get("scheduleState"), "scheduledPublishAt": row.get("scheduledPublishAt"),
            "scheduledBy": row.get("scheduledBy"), "scheduledAt": row.get("scheduledAt"),
            **(local_view(str(row["scheduledPublishAt"]), self.zone_name) if row.get("scheduledPublishAt") else {}),
        }
        if state == BLOCKED:
            found["message"] = BLOCKED_MESSAGE
        if state == OVERDUE:
            found["message"] = "Overdue: this should have gone live at the scheduled time. Publish it now or schedule it again."
        return found

    # operations

    def schedule(self, arguments: Mapping[str, Any], caller: Caller) -> dict[str, Any]:
        """Pin a version of a Story to a moment (``at``), or remove the Story's schedule (``clear``). ``dryRun`` checks everything and writes nothing."""
        caller.require_may_publish()
        wants_clear, at_text = bool(arguments.get("clear")), arguments.get("at")
        if wants_clear == bool(at_text):
            raise ScheduleError("one-of", "Give either at (the time to publish) or clear (remove the schedule), not both and not neither.")
        lineage_id, pinned_id = self._lineage_of(arguments)
        rows = self.lineage_rows(lineage_id)
        if not rows:
            raise ScheduleError("not-found", f"No Story {lineage_id} in this site.")
        dry_run = bool(arguments.get("dryRun"))
        if wants_clear:
            return self._clear(lineage_id, rows, dry_run)
        return self._set(lineage_id, rows, pinned_id, str(at_text), caller, dry_run)

    def _set(self, lineage_id: str, rows: list[dict[str, Any]], pinned_id: str | None, at_text: str, caller: Caller, dry_run: bool) -> dict[str, Any]:
        zone_name = self._require_zone()
        scheduler = self._require_scheduler()
        newest = rows[-1]
        row = next((candidate for candidate in rows if candidate["id"] == pinned_id), newest) if pinned_id else newest
        if row["id"] != newest["id"]:   # itemId only checks that the caller read the newest version; the schedule is the Story's and publishes whatever is newest then
            raise ScheduleError("not-newest", f"Version {row.get('versionNumber')} is not the newest version of this Story. Read version {newest.get('versionNumber')}, then schedule the Story.")
        if not is_story_item_type(row.get("type")):
            raise ScheduleError("not-a-story", "Only Stories can be scheduled.")
        if row.get("type") == UNTYPED_ITEM_TYPE:
            raise ScheduleError("type-required", "This story has no type yet. Choose its type, then schedule it: the site decides where a page lives from it.")
        instant = resolve_instant(at_text, zone_name)
        if instant <= self.now():
            raise ScheduleError("time-passed", "That time has passed.")
        at = utc_text(instant)
        if any(other.get("scheduleState") == PUBLISHING for other in rows):
            raise ScheduleError("publishing", "This Story is being published right now.")
        item = self.client.get_record("Item", row["id"]) or row
        from .publish_gate import ensure_publish_approval
        from .publishing import PublishError

        replaced = [other for other in rows if other["id"] != row["id"] and other.get("scheduleState")]
        result: dict[str, Any] = {
            "ok": True, "scheduled": not dry_run, "dryRun": dry_run, "itemId": row["id"], "lineageId": lineage_id, "versionNumber": row.get("versionNumber"),
            "title": _title(row), "scheduledPublishAt": at, "scheduledBy": caller.actor, "replaced": [other["id"] for other in replaced], "timeZone": zone_name, **local_view(at, zone_name),
        }
        notes = self.rating_notes(item) + self.checklist_notes(item)
        if notes:
            result["notes"] = notes
        if dry_run:
            return result
        try:
            ensure_publish_approval(self.client, item, approved_by=caller.person, actor=caller.actor)
        except PublishError as error:
            raise ScheduleError(error.code, error.message) from error
        for other in replaced:   # a Story has one schedule: scheduling this version replaces the earlier one
            self._remove(other)
        name = row.get("scheduleName") or scheduler.name_for(row["id"])   # a Story already scheduled keeps its one Scheduler entry, moved to the new time
        scheduler.upsert(name, row["id"], at, self.client.tenant_id)   # the timer first: a timer without a row fires harmlessly, a row without a timer would never fire
        written = self.client.update_record_if(
            "Item",
            {"id": row["id"], "scheduledPublishAt": at, "scheduledBy": caller.actor, "scheduledAt": utc_text(self.now()), "scheduleState": SCHEDULED, "scheduleName": name,
             "updatedAt": utc_text(self.now())},
            {"or": [{"scheduleState": {"attributeExists": False}}, {"scheduleState": {"ne": PUBLISHING}}]},
        )
        if not written:
            raise ScheduleError("publishing", "This Story started publishing while you were scheduling it.")
        return result

    def _clear(self, lineage_id: str, rows: list[dict[str, Any]], dry_run: bool) -> dict[str, Any]:
        scheduled = [row for row in rows if row.get("scheduleState")]   # the schedule is the Story's, wherever it sits
        if not scheduled:
            raise ScheduleError("not-scheduled", "This Story has no schedule.")
        busy = [row for row in scheduled if row.get("scheduleState") == PUBLISHING]
        if busy:
            raise ScheduleError("publishing", "This Story is being published right now.")
        if not dry_run:
            for row in scheduled:
                self._remove(row)
        return {"ok": True, "cleared": not dry_run, "dryRun": dry_run, "lineageId": lineage_id, "timeZone": self.zone_name, "itemIds": [row["id"] for row in scheduled]}

    def _remove(self, row: Mapping[str, Any]) -> None:
        """Delete the row's Scheduler schedule, then its fields (a timer that outlives its row only fires harmlessly)."""
        if row.get("scheduleName"):
            self._require_scheduler().delete(str(row["scheduleName"]))
        self.client.update_record("Item", clearing_update(row, utc_text(self.now())))

    def clear_through(self, lineage_id: str, version_number: int | None = None) -> list[str]:
        """Remove the schedules a publish or a takedown makes meaningless: every version's up to ``version_number`` (all of them when None). Returns the version ids."""
        removed: list[str] = []
        for row in self.lineage_rows(lineage_id):
            if row.get("scheduleState") and (version_number is None or int(row.get("versionNumber") or 0) <= version_number):
                self._remove(row)
                removed.append(row["id"])
        return removed

    def listing(self, arguments: Mapping[str, Any]) -> dict[str, Any]:
        """The schedules, soonest first: of one Story, or (read from the index, one query per stored state and range) of the site between ``from`` and ``to``.
        ``states`` keeps the effective states asked for (``overdue`` is a scheduled or publishing version whose time has passed); the default is all four."""
        wanted = list(arguments.get("states") or (*STATES, OVERDUE))
        unknown = [state for state in wanted if state not in (*STATES, OVERDUE)]
        if unknown:
            raise ScheduleError("bad-state", f"Unknown state {unknown[0]!r}; use scheduled, publishing, blocked or overdue.")
        head: dict[str, Any] | None = None
        if arguments.get("storyLineageId"):
            versions = self.lineage_rows(str(arguments["storyLineageId"]))
            head = versions[-1] if versions else None
            found = [row for row in versions if row.get("scheduleState")]
        else:
            zone_name = self.zone_name or "UTC"
            start = utc_text(resolve_instant(str(arguments["from"]), zone_name)) if arguments.get("from") else None
            end = utc_text(resolve_instant(str(arguments["to"]), zone_name)) if arguments.get("to") else None
            if start and end and start > end:
                raise ScheduleError("bad-range", "from is after to.")
            stored = [state for state in STATES if state in wanted or (state != BLOCKED and OVERDUE in wanted)]
            found = [row for state in stored for row in self.client.list_schedule(state, start, end)]
        entries = [self.entry(row) for row in sorted(found, key=lambda row: str(row.get("scheduledPublishAt")))]
        if head is not None:   # one Story's read has every version: the schedule is the Story's, so it is shown with the newest version (a schedule made before it followed saves may still sit on an earlier one)
            for entry in entries:
                if head["id"] != entry["itemId"]:
                    entry.update({"itemId": head["id"], "versionNumber": head.get("versionNumber"), "title": _title(head)})
            if entries:   # what scheduling does for this Story's rating, read from its newest version (the one an editor would schedule)
                notes = self.rating_notes(self.client.get_record("Item", head["id"]) or head)
                for entry in entries:
                    entry["notes"] = notes
        return {"ok": True, "timeZone": self.zone_name, "now": utc_text(self.now()), "schedules": [entry for entry in entries if entry["state"] in wanted]}

    def settings(self) -> dict[str, Any]:
        """Whether this site schedules, and in which zone: the one place the publication's time zone is read from (the site's backend settings)."""
        return {"ok": True, "enabled": self.zone_name is not None, "timeZone": self.zone_name, "now": utc_text(self.now())}

    def suggest(self, arguments: Mapping[str, Any]) -> dict[str, Any]:
        """Read only. The next time the publication's own rhythm suggests for a scheduled Story, or why there is none (``suggestion`` is null and ``reason`` says it).
        The Story named by ``storyLineageId`` is left out of "the latest scheduled time", since its own schedule is what an editor is about to move."""
        from .publication_cadence import NO_HISTORY, suggest_time

        zone_name = self._require_zone()
        cadence = self.cadence.read() if self.cadence is not None else None
        if cadence is None:
            return {"ok": True, "suggestion": None, "reason": NO_HISTORY, "timeZone": zone_name}
        now = self.now()
        own = str(arguments["storyLineageId"]) if arguments.get("storyLineageId") else None
        upcoming = [row for state in (SCHEDULED, PUBLISHING) for row in self.client.list_schedule(state, utc_text(now), None) if str(row.get("lineageId") or row.get("id")) != own]
        latest = max((parse_utc(str(row["scheduledPublishAt"])) for row in upcoming), default=None)
        picked = suggest_time(cadence, now=now, latest_scheduled=latest, zone_name=zone_name)
        at = utc_text(picked.at)
        return {"ok": True, "suggestion": {"at": at, **local_view(at, zone_name), "publications": picked.publications, "meanGapHours": picked.mean_gap_hours,
                                           "latestScheduledAt": utc_text(latest) if latest else None}, "timeZone": zone_name}

    # the run at the scheduled time

    def run_scheduled_publish(self, item_id: str, scheduled_at: str, publish: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
        """What the Scheduler's event does. ``publish(row)`` publishes the Story's newest version (the normal publish path) and returns its answer.

        ``item_id`` is the version the schedule was made on, which may be an older version: the run reads the Story's lineage, finds the schedule wherever it sits now and
        publishes the newest version at this moment."""
        # The Item read leaves the schedule fields out (they are not in ITEM_FIELDS), so ask for them: without them every run reads a row that "is not scheduled".
        anchor = self.client.get_record_with_fields("Item", item_id, " ".join(SCHEDULE_FIELDS))
        if anchor is None:
            return self._skip(item_id, None, scheduled_at, "the version no longer exists")
        lineage_id = str(anchor.get("lineageId") or item_id)
        holder: dict[str, Any] | None = None
        for _attempt in range(CLAIM_ATTEMPTS):   # a save moves the schedule to its new version between the read and the claim: read again
            rows = self.lineage_rows(lineage_id)
            holder = self._holder(rows, scheduled_at)
            if holder is None:
                scheduled = [row for row in rows if row.get("scheduleState")]
                if not scheduled:
                    return self._skip(item_id, None, scheduled_at, "the Story has no schedule (it was published, taken down or cleared)")
                return self._skip(item_id, scheduled[-1], scheduled_at, self._skip_reason(scheduled[-1], scheduled_at) or "the schedule changed")
            if self.client.update_record_if(
                "Item", {"id": holder["id"], "scheduleState": PUBLISHING, "updatedAt": utc_text(self.now())},
                {"scheduleState": {"eq": SCHEDULED}, "scheduledPublishAt": {"eq": scheduled_at}},
            ):
                break
            holder = None
        if holder is None:
            return self._skip(item_id, None, scheduled_at, "another run claimed it or the schedule changed")
        # The claim is held, so a save no longer moves the schedule; the newest version is read now and is what publishes.
        newest = max(self.lineage_rows(lineage_id), key=lambda row: int(row.get("versionNumber") or 0))
        target = {**newest, "scheduledBy": holder.get("scheduledBy"), "scheduledPublishAt": holder.get("scheduledPublishAt")}
        from .publishing import PublishError

        try:
            answer = publish(target)
        except PublishError as error:
            # The normal publish gate refuses this version (review steps open, an unrendered page): repeating the run cannot change that, so the schedule is blocked and the
            # editors are told what is open.
            self.client.update_record_if("Item", {"id": holder["id"], "scheduleState": BLOCKED, "updatedAt": utc_text(self.now())}, {"scheduleState": {"eq": PUBLISHING}})
            self._tell_editors_blocked(holder, newest, error.message)
            return {"ok": True, "published": False, "blocked": True, "reason": error.message, "code": error.code, "itemId": newest["id"]}
        except Exception:
            # Nothing was published (or the publish is safe to repeat): hand the schedule back so the retry can claim it. It stays overdue until it publishes.
            self.client.update_record_if(
                "Item", {"id": holder["id"], "scheduleState": SCHEDULED, "updatedAt": utc_text(self.now())}, {"scheduleState": {"eq": PUBLISHING}}
            )
            raise
        self.clear_through(lineage_id, int(newest.get("versionNumber") or 0))
        return {"ok": True, "published": True, "itemId": newest["id"], "publish": answer}

    @staticmethod
    def _holder(rows: list[dict[str, Any]], scheduled_at: str) -> dict[str, Any] | None:
        """The row that holds the schedule this event is for: ``scheduled`` at exactly the time the event names. The newest wins if an older rule left two."""
        due = [row for row in rows if row.get("scheduleState") == SCHEDULED and row.get("scheduledPublishAt") == scheduled_at]
        return max(due, key=lambda row: int(row.get("versionNumber") or 0)) if due else None

    def _skip_reason(self, row: Mapping[str, Any] | None, scheduled_at: str) -> str | None:
        """Why this run has nothing to publish, in plain words, or None when the row is scheduled for exactly this time."""
        if row is None:
            return "the version no longer exists"
        if not row.get("scheduleState"):
            return "the version has no schedule (it was published, taken down or cleared)"
        if row.get("scheduleState") != SCHEDULED:
            return f"the Story's schedule is {row.get('scheduleState')}, not scheduled"
        if row.get("scheduledPublishAt") != scheduled_at:
            return f"the Story is scheduled for {row.get('scheduledPublishAt')}, not for {scheduled_at}"
        return None

    def _skip(self, item_id: str, row: Mapping[str, Any] | None, scheduled_at: str, reason: str) -> dict[str, Any]:
        """A run that publishes nothing says why: in the log always, and to the editors when the version is still waiting past its time (an overdue schedule
        must not go quiet)."""
        overdue = row is not None and row.get("scheduleState") == SCHEDULED and effective_state(row, self.now()) == OVERDUE
        log.log(logging.ERROR if overdue else logging.WARNING, json.dumps({"event": "papyrus_scheduled_publish_skipped", "itemId": item_id, "scheduledPublishAt": scheduled_at,
                                                                         "reason": reason, "overdue": overdue}))
        if overdue:
            self._tell_editors_overdue(row, reason)
        return {"ok": True, "published": False, "reason": f"no longer scheduled for this time: {reason}", "itemId": item_id}

    def _tell_editors_overdue(self, row: Mapping[str, Any], reason: str) -> None:
        """The flag for a schedule whose time passed with the version still waiting. One request per version and time (raising it again returns the same one)."""
        from . import review_requests as rr

        digest = hashlib.sha256(f"{row['id']}\n{row.get('scheduledPublishAt')}".encode("utf-8")).hexdigest()[:20]
        label = local_view(str(row.get("scheduledPublishAt")), self.zone_name).get("label") or str(row.get("scheduledPublishAt"))
        rr.raise_review(
            self.client, request_id=f"rr-schedule-overdue-{digest}", subject={"type": "story", "id": str(row.get("lineageId") or row["id"])}, mode="flag",
            reason=f"Not published as scheduled: {_title(row)}",
            ask=f"Version {row.get('versionNumber')} was scheduled for {label} and has not gone live: {reason}. Publish it now or schedule it again.",
            raised_by=REVIEW_REQUEST_RAISED_BY, links=[{"type": "story", "id": str(row["id"]), "label": f"version {row.get('versionNumber')}"}],
        )

    def _tell_editors_blocked(self, row: Mapping[str, Any], newest: Mapping[str, Any], reason: str) -> None:
        """A flag in the Notification Center: the schedule did not publish because the normal publish gate refused the newest version, and the reason names what is
        open. One request per Story and time (raising it again returns the same one)."""
        from . import review_requests as rr

        lineage_id = str(newest.get("lineageId") or newest["id"])
        digest = hashlib.sha256(f"{lineage_id}\n{row.get('scheduledPublishAt')}".encode("utf-8")).hexdigest()[:20]
        label = local_view(str(row.get("scheduledPublishAt")), self.zone_name).get("label") or str(row.get("scheduledPublishAt"))
        rr.raise_review(
            self.client, request_id=f"rr-schedule-blocked-{digest}", subject={"type": "story", "id": lineage_id}, mode="flag",
            reason=f"Not published as scheduled: {_title(newest)}",
            ask=f"The Story was scheduled for {label}, but version {newest.get('versionNumber')} could not be published: {reason} "
                "Fix that, then schedule it again or publish it.",
            raised_by=REVIEW_REQUEST_RAISED_BY, links=[{"type": "story", "id": str(newest["id"]), "label": f"version {newest.get('versionNumber')}"}],
        )


# --- the operation table ---------------------------------------------------------------------------------------------------------------------------------


def _closed(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


_STR = {"type": "string"}
_TIME = {"type": "string", "description": "A time with an offset or Z (2026-11-13T09:00:00-05:00), or without one (2026-11-13 09:00), which is read in the publication's time zone."}


@dataclass(frozen=True)
class Operation:
    name: str                       # the operation key in the scheduleItem mutation
    cli: str                        # the `papyrus stories ...` command
    writes: bool
    summary: str
    schema: dict[str, Any]


OPERATIONS: dict[str, Operation] = {
    "schedule": Operation(
        "schedule", "schedule", True,
        "Schedules a Story for a time (at), or removes the Story's schedule (clear). The Story's newest version at that time is published by the normal publish path, once, "
        "so a version saved after scheduling is the one that goes live; a time without an offset is read in the publication's time zone; a time that does not exist there "
        "is refused and one that happens twice asks which. If the newest version cannot publish then (review steps open), nothing is published and the editors are told what is open. "
        "dryRun checks and writes nothing.",
        _closed({"storyLineageId": _STR, "itemId": {"type": "string", "description": "A check that you read the newest version: the id of the Story's newest version, refused if it is not. It pins nothing; storyLineageId names the Story instead."},
                 "at": _TIME, "clear": {"type": "boolean"}, "dryRun": {"type": "boolean"}}),
    ),
    "schedule_settings": Operation(
        "schedule_settings", "", False,
        "Read only. Whether the site schedules and its publication time zone (an IANA name): the one source of that fact. Every schedule answer carries the same timeZone.",
        _closed({}),
    ),
    "schedule_suggest": Operation(
        "schedule_suggest", "schedule-suggest", False,
        "Read only. The next time to schedule a Story, learned from the publication's own history: the earliest hour after now and after the latest scheduled time plus the "
        "mean gap between first publications, in the hour of the following day the publication has used most. storyLineageId leaves that Story's own schedule out. "
        "With no publishing history the answer has no suggestion and says why.",
        _closed({"storyLineageId": _STR}),
    ),
    "schedule_list": Operation(
        "schedule_list", "schedule-list", False,
        "Read only. The scheduled, publishing, blocked and overdue Stories soonest first (one schedule for each Story, with its newest version), from the schedule index: of one Story (storyLineageId) or of the site between from and to. "
        "Each carries the stored state, the effective state (overdue when the time passed and it has not published), the UTC time and the publication-zone time.",
        _closed({"storyLineageId": _STR, "from": _TIME, "to": _TIME, "states": {"type": "array", "items": {"type": "string", "enum": [*STATES, OVERDUE]}}}),
    ),
}


def validate_arguments(operation: Operation, arguments: Mapping[str, Any]) -> None:
    properties = operation.schema["properties"]
    unknown = sorted(set(arguments) - set(properties))
    if unknown:
        raise ScheduleError("bad-input", f"Unknown input {unknown[0]!r}; {operation.name} takes {', '.join(sorted(properties))}.")
    for name, value in arguments.items():
        kind = properties[name].get("type")
        ok = {"string": isinstance(value, str), "boolean": isinstance(value, bool), "array": isinstance(value, list)}.get(kind, True)
        if not ok:
            raise ScheduleError("bad-input", f"{name} must be a {kind}.")


def run_operation(name: str, arguments: Mapping[str, Any], service: ScheduleService, caller: Caller) -> dict[str, Any]:
    """Run one operation of the table. A refusal comes back as ``{"ok": False, "errors": [...]}``; nothing raises for a refusal."""
    operation = OPERATIONS.get(name)
    if operation is None:
        return ScheduleError("unknown-operation", f"Unknown schedule operation {name!r}; use {', '.join(OPERATIONS)}.").to_response()
    try:
        validate_arguments(operation, arguments)
        if name == "schedule":
            return service.schedule(arguments, caller)
        if name == "schedule_settings":
            return service.settings()
        if name == "schedule_suggest":
            return service.suggest(arguments)
        return service.listing(arguments)
    except ScheduleError as error:
        return error.to_response()


def call_remote(client: Any, name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """The CLI's and the MCP tools' door: ask the site's ``scheduleItem`` mutation (content-actions) to run one operation of the table."""
    from .story_provenance import current_provenance
    inputs = {"operation": name, "arguments": dict(arguments)}
    if name == "schedule" and current_provenance() is not None:
        inputs["provenance"] = current_provenance()
    data = client.graphql("mutation Schedule($input: AWSJSON!) { scheduleItem(input: $input) }", {"input": json.dumps(inputs)})
    response = data.get("scheduleItem")
    return json.loads(response) if isinstance(response, str) else (response or {})


def call_remote_operation(client: Any, name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Run one schedule operation on the site and return its answer; a refusal is raised as a ValueError carrying the site's message."""
    response = call_remote(client, name, arguments)
    if response.get("ok") is False:
        raise ValueError(refused_message(response))
    return response


def refused_message(response: Mapping[str, Any]) -> str:
    return "; ".join(f"[{error.get('code')}] {error.get('message')}" for error in response.get("errors") or []) or "the request was refused"
