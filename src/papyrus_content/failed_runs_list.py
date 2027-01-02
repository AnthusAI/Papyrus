"""The daily list of failed runs, and the one bulk acknowledgement of old failures that makes its first day readable.

**The daily list.** Once a day a site can tell the people it names which runs failed yesterday and still need a person, grouped by cause with Today's own grouping
(``today_attention.failure_groups``), so there is one definition of a failed run and of a cause. A clean day says that nothing failed. Each site has its own settings,
kept beside its other site settings: whether the list is sent at all, who receives it, and the hour of the site's day after which it goes. Nothing stored means
switched off, so a site sends nothing until a person turns it on. ``send_daily_list`` is safe to call every hour: it sends at most once for a day, and it marks the day
before it mails, so a crash costs that day's list and never sends one twice.

This module decides what the list says and whether it goes. It does not own a mailer: the caller passes one (``mail(to_address=, subject=, text=)``), so the function
that holds the site's sending rights stays the only one that sends.

**The bulk acknowledgement.** A site that never cleared its old failures would receive them all on the first day. ``acknowledge_failed_runs_before`` takes every failed
run that finished before a given moment off the attention list in one step, with a reason, and keeps a record of what it took: who, when, why, the groups by cause and
every run id. A run whose outcome is unknown is never included, because settling one means reading what it wrote. Each run stays in the history with who acknowledged it.
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from . import run_attention
from .newsletter import addresses
from .today_attention import failure_groups, site_time_zone

SETTINGS_MODEL = "EditorialCheckSettings"
LIST_SETTINGS_ID = "failed-runs-list"
ACKNOWLEDGEMENTS_ID = "failed-run-acknowledgements"
DEFAULT_HOUR_OF_THE_SITES_DAY = 7
TIME_ZONE_WHEN_THE_SITE_NAMES_NONE = "UTC"
ACKNOWLEDGEMENTS_KEPT = 5
RUN_IDS_KEPT_FOR_ONE_ACKNOWLEDGEMENT = 1000
CAUSE_CHARACTERS_IN_A_LINE = 200

SWITCHED_OFF = "switched off"
NO_RECIPIENTS = "no recipients"
BEFORE_THE_HOUR = "before the hour"
ALREADY_SENT = "already sent for that day"


class FailedRunsListError(ValueError):
    """A setting or a request was given a value it cannot take."""


# --- the site's settings -----------------------------------------------------------------------------------------------------------------------------


def _stored_json(client: Any, record_id: str) -> dict[str, Any]:
    row = client.get_record(SETTINGS_MODEL, record_id)
    stored = row.get("settings") if row else None
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            stored = {}
    return stored if isinstance(stored, dict) else {}


def read_settings(client: Any) -> dict[str, Any]:
    """The stored settings with defaults. Nothing stored means switched off with nobody to tell."""
    stored = _stored_json(client, LIST_SETTINGS_ID)
    hour = stored.get("hour")
    return {
        "enabled": stored.get("enabled") is True,
        "recipients": [address for address in stored.get("recipients") or [] if addresses.is_valid(address)],
        "hour": hour if isinstance(hour, int) and 0 <= hour <= 23 else DEFAULT_HOUR_OF_THE_SITES_DAY,
        "lastSentForDay": stored.get("lastSentForDay") or None,
        "updatedBy": stored.get("updatedBy"), "updatedAt": stored.get("updatedAt"),
    }


def recipients_from(given: Sequence[str]) -> list[str]:
    cleaned = []
    for address in given:
        normalized = addresses.normalize(str(address))
        if not addresses.is_valid(normalized):
            raise FailedRunsListError(f"{address!r} is not an email address the list can be sent to.")
        if normalized not in cleaned:
            cleaned.append(normalized)
    return cleaned


def change_settings(client: Any, *, enabled: bool | None = None, recipients: Sequence[str] | None = None, hour: int | None = None, by: str, now: datetime,
                    apply: bool = True) -> dict[str, Any]:
    """Change the settings that were named and leave the others as they were. The list cannot be switched on with nobody to receive it."""
    before = read_settings(client)
    after = dict(before)
    if recipients is not None:
        after["recipients"] = recipients_from(recipients)
    if hour is not None:
        if not 0 <= hour <= 23:
            raise FailedRunsListError("the hour is an hour of the site's day, from 0 to 23.")
        after["hour"] = hour
    if enabled is not None:
        after["enabled"] = enabled
    if after["enabled"] and not after["recipients"]:
        raise FailedRunsListError("the list cannot be switched on with nobody to receive it: name its recipients.")
    changed = any(before[name] != after[name] for name in ("enabled", "recipients", "hour"))
    if apply and changed:
        after.update({"updatedBy": by, "updatedAt": _iso(now)})
        _store_list_settings(client, after)
    return {"before": {name: before[name] for name in ("enabled", "recipients", "hour")}, "after": {name: after[name] for name in ("enabled", "recipients", "hour")},
            "changed": changed, "written": bool(apply and changed)}


def _store_list_settings(client: Any, settings: Mapping[str, Any]) -> None:
    kept = {name: settings.get(name) for name in ("enabled", "recipients", "hour", "lastSentForDay", "updatedBy", "updatedAt")}
    client.upsert(SETTINGS_MODEL, {"id": LIST_SETTINGS_ID, "settings": json.dumps(kept)})


# --- which runs, and what the list says --------------------------------------------------------------------------------------------------------------


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _moment(value: Any) -> datetime:
    text = str(value).strip()
    moment = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def time_zone_of(environment: Mapping[str, str]) -> str:
    return site_time_zone(environment) or TIME_ZONE_WHEN_THE_SITE_NAMES_NONE


def when_it_failed(run: Mapping[str, Any]) -> str | None:
    """The same time Today's grouping reads for a failed run."""
    found = run.get("finishedAt") or run.get("dueAt") or run.get("requestedAt")
    return str(found) if found else None


def failed_runs_that_need_a_person(client: Any) -> list[dict[str, Any]]:
    return [run for run in run_attention.list_attention(client) if run.get("outcome") == "failed" and run_attention.needs_attention(run)]


def day_before(now: datetime, time_zone: str) -> date:
    return now.astimezone(ZoneInfo(time_zone)).date() - timedelta(days=1)


def bounds_of_the_day(day: date, time_zone: str) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=ZoneInfo(time_zone))
    return start, datetime.combine(day + timedelta(days=1), time.min, tzinfo=ZoneInfo(time_zone))


def runs_that_failed_on(runs: Sequence[Mapping[str, Any]], day: date, time_zone: str) -> list[Mapping[str, Any]]:
    start, end = bounds_of_the_day(day, time_zone)
    return [run for run in runs if when_it_failed(run) and start <= _moment(when_it_failed(run)) < end]


def runs_that_failed_before(runs: Sequence[Mapping[str, Any]], before: datetime) -> list[Mapping[str, Any]]:
    return [run for run in runs if when_it_failed(run) and _moment(when_it_failed(run)) < before]


def list_for_the_day(client: Any, day: date, time_zone: str) -> dict[str, Any]:
    """The failed runs of one day of the site that still need a person, grouped by cause, and how many older ones wait beside them."""
    waiting = failed_runs_that_need_a_person(client)
    of_the_day = runs_that_failed_on(waiting, day, time_zone)
    older = runs_that_failed_before(waiting, bounds_of_the_day(day, time_zone)[0])
    return {"day": day.isoformat(), "timeZone": time_zone, "failed": len(of_the_day), "groups": failure_groups(of_the_day, time_zone, day.isoformat()), "olderStillWaiting": len(older)}


def _count_of(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def words_of_the_list(site_name: str, the_list: Mapping[str, Any]) -> tuple[str, str]:
    """The subject and the plain text of the day's list. A clean day says so in the subject, so nobody has to open it."""
    day_words = date.fromisoformat(the_list["day"]).strftime("%A %-d %B")
    groups = the_list["groups"]
    if not groups:
        subject = f"{site_name}: nothing failed on {day_words}"
        lines = [f"No run failed on {day_words} ({the_list['timeZone']})."]
    else:
        subject = f"{site_name}: {_count_of(the_list['failed'], 'run')} failed on {day_words} ({_count_of(len(groups), 'cause')})"
        lines = [f"{_count_of(the_list['failed'], 'run')} failed on {day_words} ({the_list['timeZone']}) and still need a person, newest cause first.", ""]
        for group in groups:
            times = group["lastLocal"] if group["count"] == 1 else f"{group['firstLocal']} to {group['lastLocal']}"
            lines += [f"{group['count']} x {group['title']}", f"  Cause: {str(group['cause'])[:CAUSE_CHARACTERS_IN_A_LINE]}", f"  When: {times}",
                      f"  Look at the newest: {group['command']}", ""]
        lines.append("Each run stays under Needs attention on Today until someone acknowledges it there, or with papyrus procedures acknowledge-run --run RUN_ID.")
    if the_list["olderStillWaiting"]:
        lines += ["", f"{_count_of(the_list['olderStillWaiting'], 'older failed run')} from before that day still need a person (papyrus procedures list-attention)."]
    return subject, "\n".join(lines).rstrip() + "\n"


# --- sending, at most once for a day ------------------------------------------------------------------------------------------------------------------


def send_daily_list(client: Any, *, environment: Mapping[str, str], now: datetime, site_name: str, mail: Callable[..., Any]) -> dict[str, Any]:
    """Send yesterday's list when the site switched it on, its hour has come and the day has no list yet. Otherwise say why nothing was sent.

    The day is marked before the first message leaves, so calling again, or a crash half way, never sends a second list for the same day."""
    settings = read_settings(client)
    time_zone = time_zone_of(environment)
    day = day_before(now, time_zone)
    not_sent = {"sent": False, "day": day.isoformat(), "recipients": 0}
    if not settings["enabled"]:
        return {**not_sent, "reason": SWITCHED_OFF}
    if not settings["recipients"]:
        return {**not_sent, "reason": NO_RECIPIENTS}
    if now.astimezone(ZoneInfo(time_zone)).hour < settings["hour"]:
        return {**not_sent, "reason": BEFORE_THE_HOUR}
    if settings["lastSentForDay"] == day.isoformat():
        return {**not_sent, "reason": ALREADY_SENT}
    the_list = list_for_the_day(client, day, time_zone)
    subject, text = words_of_the_list(site_name, the_list)
    _store_list_settings(client, {**settings, "lastSentForDay": day.isoformat()})
    for address in settings["recipients"]:
        mail(to_address=address, subject=subject, text=text)
    return {"sent": True, "day": day.isoformat(), "recipients": len(settings["recipients"]), "failed": the_list["failed"], "causes": len(the_list["groups"]), "reason": None}


# --- the bulk acknowledgement of old failures ----------------------------------------------------------------------------------------------------------


def moment_before_which(given: str, time_zone: str) -> datetime:
    """``--before`` as a moment: a full time as given, or a bare date as the start of that day of the site."""
    text = str(given or "").strip()
    try:
        if len(text) == 10:
            return datetime.combine(date.fromisoformat(text), time.min, tzinfo=ZoneInfo(time_zone))
        return _moment(text)
    except ValueError as error:
        raise FailedRunsListError("--before is a date (2027-01-01, the start of that day of the site) or a full time (2027-01-01T05:00:00Z).") from error


def _group_kept(group: Mapping[str, Any]) -> dict[str, Any]:
    return {name: group.get(name) for name in ("title", "procedureKey", "reason", "cause", "count", "firstAt", "lastAt", "lastRunId")}


def acknowledge_failed_runs_before(client: Any, *, before: datetime, reason: str, by: str, now: datetime, time_zone: str, apply: bool) -> dict[str, Any]:
    """Take every failed run that finished before ``before`` off the attention list, and keep a record of what was taken and why. A dry run names the same runs
    and groups and writes nothing. A run whose outcome is unknown is never taken. The record is written before the first run is taken, so no run leaves the list
    without a record that says why."""
    why = " ".join(str(reason or "").split())
    if not why:
        raise FailedRunsListError("a bulk acknowledgement needs a reason: say why these failures need nobody any more.")
    if before > now:
        raise FailedRunsListError("--before is in the future: a run that has not failed yet cannot be acknowledged.")
    taken = runs_that_failed_before(failed_runs_that_need_a_person(client), before)
    at = _iso(now)
    record = {"id": f"acknowledged-{at}", "at": at, "by": by, "reason": why, "before": _iso(before), "count": len(taken),
              "groups": [_group_kept(group) for group in failure_groups(taken, time_zone, now.astimezone(ZoneInfo(time_zone)).date().isoformat())],
              "runIds": [str(run["id"]) for run in taken][:RUN_IDS_KEPT_FOR_ONE_ACKNOWLEDGEMENT]}
    if len(taken) > RUN_IDS_KEPT_FOR_ONE_ACKNOWLEDGEMENT:
        raise FailedRunsListError(f"{len(taken)} runs is more than one acknowledgement records ({RUN_IDS_KEPT_FOR_ONE_ACKNOWLEDGEMENT}): give an earlier --before and repeat.")
    if apply and taken:
        kept = [*read_acknowledgements(client), record][-ACKNOWLEDGEMENTS_KEPT:]
        client.upsert(SETTINGS_MODEL, {"id": ACKNOWLEDGEMENTS_ID, "settings": json.dumps({"acknowledgements": kept})})
        for run in taken:
            run_attention.acknowledge(client, str(run["id"]), by, at)
    return {**record, "dryRun": not apply, "written": bool(apply and taken)}


def read_acknowledgements(client: Any) -> list[dict[str, Any]]:
    """The bulk acknowledgements the site keeps, oldest first."""
    found = _stored_json(client, ACKNOWLEDGEMENTS_ID).get("acknowledgements")
    return [entry for entry in found if isinstance(entry, dict)] if isinstance(found, list) else []


# --- the commands ------------------------------------------------------------------------------------------------------------------------------------


def _who_is_asking() -> tuple[str, bool]:
    import os

    from .story_provenance import cli_declaration

    provenance = cli_declaration()
    is_agent = provenance["actorKind"] == "agent"
    label = os.environ.get("PAPYRUS_ACTOR_LABEL") or (provenance.get("modelName") if is_agent else "papyrus-cli")
    return f"{provenance['actorKind']}: {label}", is_agent


def _client_and_zone() -> tuple[Any, str]:
    import os

    from .graphql_authoring import create_authoring_client

    return create_authoring_client()[0], time_zone_of(os.environ)


def _print(as_json: bool, payload: Mapping[str, Any], lines: Sequence[str]) -> None:
    print(json.dumps({"ok": True, **payload}, indent=2, default=str) if as_json else "\n".join(lines))


def list_failed_runs_command(argv: list[str]) -> None:
    """`papyrus procedures list-failed-runs [--day YYYY-MM-DD] [--json]`: what the daily list would say, for yesterday or a named day. It reads only."""
    from .options import parse_options

    options = parse_options(argv, values={"day": "a date such as 2027-01-01"})
    client, time_zone = _client_and_zone()
    try:
        day = date.fromisoformat(str(options["day"])) if options.get("day") else day_before(datetime.now(timezone.utc), time_zone)
    except ValueError as error:
        raise FailedRunsListError("--day is a date such as 2027-01-01.") from error
    the_list = list_for_the_day(client, day, time_zone)
    subject, text = words_of_the_list("This site", the_list)
    _print(bool(options.get("json")), {"command": "procedures list-failed-runs", **the_list, "settings": read_settings(client)}, [subject, "", text.rstrip()])


def set_failed_runs_list_command(argv: list[str]) -> None:
    """`papyrus procedures set-failed-runs-list [--enabled true|false] [--recipients a@x,b@y] [--hour 0-23] [--dry-run] [--json]`: the site's settings for the
    daily list; with no setting named it shows them. Only a person switches the list on, because it sends email."""
    from .options import parse_boolean_option, parse_options, resolve_mutation_apply

    options = parse_options(argv, values={"enabled": "true or false", "recipients": "email addresses separated by commas", "hour": "an hour from 0 to 23"})
    as_json = bool(options.get("json"))
    client, _ = _client_and_zone()
    named = [name for name in ("enabled", "recipients", "hour") if options.get(name) is not None]
    if not named:
        settings = read_settings(client)
        _print(as_json, {"command": "procedures set-failed-runs-list", "settings": settings},
               [f"failed-runs-list\t{'on' if settings['enabled'] else 'off'}\thour {settings['hour']}\trecipients {', '.join(settings['recipients']) or 'none'}"])
        return
    apply = bool(resolve_mutation_apply(options, "procedures set-failed-runs-list"))
    by, is_agent = _who_is_asking()
    enabled = parse_boolean_option(options.get("enabled"), False, "--enabled") if options.get("enabled") is not None else None
    if enabled and is_agent:
        raise FailedRunsListError("only a person switches the daily list on, because it sends email: ask the person to run this.")
    try:
        hour = int(str(options["hour"])) if options.get("hour") is not None else None
    except ValueError as error:
        raise FailedRunsListError("--hour is an hour of the site's day, from 0 to 23.") from error
    recipients = [part for part in str(options["recipients"]).split(",") if part.strip()] if options.get("recipients") is not None else None
    result = change_settings(client, enabled=enabled, recipients=recipients, hour=hour, by=by, now=datetime.now(timezone.utc), apply=apply)
    after = result["after"]
    _print(as_json, {"command": "procedures set-failed-runs-list", "dryRun": not apply, **result},
           [f"failed-runs-list\t{'on' if after['enabled'] else 'off'}\thour {after['hour']}\trecipients {', '.join(after['recipients']) or 'none'}\t"
            + ("written" if result["written"] else "nothing to change" if not result["changed"] else "dry run (nothing written)")])


def acknowledge_failed_runs_command(argv: list[str]) -> None:
    """`papyrus procedures acknowledge-failed-runs --before DATE --reason WHY [--dry-run] [--json]`: take every failed run that finished before DATE off the
    attention list, with a record of what was taken. Run it with --dry-run first."""
    from .options import parse_options, resolve_mutation_apply

    options = parse_options(argv, values={"before": "a date or a full time", "reason": "why these failures need nobody any more"})
    apply = bool(resolve_mutation_apply(options, "procedures acknowledge-failed-runs"))
    client, time_zone = _client_and_zone()
    by, _ = _who_is_asking()
    if not isinstance(options.get("before"), str):
        raise FailedRunsListError("papyrus procedures acknowledge-failed-runs needs --before <date or time>.")
    result = acknowledge_failed_runs_before(client, before=moment_before_which(options["before"], time_zone), reason=str(options.get("reason") or ""), by=by,
                                            now=datetime.now(timezone.utc), time_zone=time_zone, apply=apply)
    lines = [f"{group['count']}\t{group['title']}\t{group['firstAt']}\t{group['lastAt']}\t{str(group['cause'])[:CAUSE_CHARACTERS_IN_A_LINE]}" for group in result["groups"]]
    lines.append(f"{result['count']} failed run(s) before {result['before']}: " + (f"acknowledged, recorded as {result['id']}" if result["written"] else
                                                                                   "dry run, nothing written" if not apply else "nothing to acknowledge"))
    _print(bool(options.get("json")), {"command": "procedures acknowledge-failed-runs", **result}, lines)


def list_acknowledgements_command(argv: list[str]) -> None:
    """`papyrus procedures list-acknowledgements [--id ID] [--json]`: the bulk acknowledgements the site keeps; with --id, every run one of them took. It reads only."""
    from .options import parse_options

    options = parse_options(argv, values={"id": "an acknowledgement's id"})
    client, _ = _client_and_zone()
    kept = read_acknowledgements(client)
    if options.get("id"):
        kept = [entry for entry in kept if entry.get("id") == options["id"]]
        if not kept:
            raise FailedRunsListError(f"no bulk acknowledgement {options['id']} is kept on this site.")
    lines = []
    for entry in kept:
        lines.append(f"{entry.get('id')}\t{entry.get('count')} run(s) before {entry.get('before')}\tby {entry.get('by')}\t{entry.get('reason')}")
        if options.get("id"):
            lines += [f"  {group.get('count')}\t{group.get('title')}\t{str(group.get('cause'))[:CAUSE_CHARACTERS_IN_A_LINE]}" for group in entry.get("groups") or []]
            lines += [f"  run\t{run_id}" for run_id in entry.get("runIds") or []]
    lines.append(f"{len(kept)} bulk acknowledgement(s)")
    _print(bool(options.get("json")), {"command": "procedures list-acknowledgements", "acknowledgements": kept}, lines)
