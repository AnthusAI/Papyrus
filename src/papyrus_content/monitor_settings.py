"""The data API of monitors: list, show, create, update, enable and disable any monitor type, as data in the monitoring table (PPY-596f35, Ryan 2026-12-14).

A monitor is its records in the shared monitoring table: ``MONITOR#<id>`` / ``CONFIG`` (what it collects and when), ``CONFIG#router`` (which publications it routes to and how) and
the roster row ``MONITORS`` / ``MONITOR#<id>`` that says it exists. This module is the one place they are written from a person's or an agent's session. It runs inside the site's
``monitoringView`` function (the signed-in data API the CLI, the MCP and the console all use), so the caller is an editor or admin of one site and ``site_endpoint`` is that site.

Who may change what:

* A **site-owned** monitor (``ownerPublication`` is the caller's publication) is changed by that site's editors and admins: settings, routing, enable and disable.
* A **shared** monitor (no owner: Hacker News, feeds, papers) is changed by a site only in its own routing entry. Its source settings (a feed address, a query, a type's setting) and
  enabling or disabling it change it for every site, so they need an admin who asks for the whole pipeline (``scope: "all"``), as ``monitors list --scope all`` already does.
* ``binding`` and ``xRead`` (the X account, the read cap, the billing cycle day and the prices) are spend limits. They used to be stack parameters that nothing in a request could change
  ("never derive spend limits from editable monitor data"). Now that they are data, the safeguard is this: only a site admin may write them, every value is validated, every change is
  audited with its before and after (``AUDIT#`` rows of the monitor, never deleted by this module), and the collector still reserves each call against the cap before it is made.

Every refusal lists every problem it found. The settings of each type come from ``monitor_types.TYPES``; the values are checked by the collector's own validator.
"""
from __future__ import annotations

import copy
import re
import uuid
from datetime import datetime, timezone
from typing import Mapping

from . import monitor_types
from .monitor_roster import Roster
from .monitoring import SOURCE_TYPES

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
EDITORS = {"editor", "admin"}
OPS = ("create", "update", "enable", "disable", "run")
SITE_DELIVERY_OPS = {"pause-site": True, "resume-site": False}
SPEND_KEYS = ("binding", "xRead")
HINTS = {
    "create": "The monitor is created disabled. Check it with `papyrus monitors show <id>`, then `papyrus monitors enable <id>`. Schedules stay off until Always-on is ready: run it by hand with `papyrus monitors run <id>`.",
    "update": "Check the result with `papyrus monitors show <id>`. A monitor runs on the settings it has when it next runs.",
    "enable": "Enabling lets the monitor run when the shared schedule wakes it (the schedules are off until Always-on is ready) or when you run it by hand.",
    "run": "The run started in the background. Read `papyrus monitors status <id>` in a minute for its result; an X monitor's calls are counted against the site's X budget first.",
    "disable": "A disabled monitor is skipped, even by a manual run, until it is enabled again.",
    "prime-rubric": "This is exactly the text that would be sent, and nothing was sent. A site admin sends it with `papyrus monitors prime-rubric <monitorId> --send --reason ...`.",
    "prime-rubric-writing": "The rubric is being written from the site's texts (one model call, counted against the site's budget). Run the same command again in a minute: it then shows the saved text, which is also what --send sends.",
    "prime-rubric-supplied": "This is exactly the text you gave, and nothing was written by a model. A site admin sends it with the same command and --send --reason ...",
    "prime-rubric-send": "Sent. Cyclotron decides what it does (`outcome`: filled, replaced, primed or hint); nothing is retrained and no live decision changes.",
    "pause-site": "The router leaves this site out of the monitor from its next run. Nothing already stored is deleted: deliveries still waiting stay as they are and carry on when the site is resumed with `papyrus monitors resume`.",
    "resume-site": "The router includes this site again from its next run, and carries on with the deliveries it was holding.",
}


class MonitorSettingsError(Exception):
    """A refusal in plain words. ``code`` is stable (``forbidden``, ``invalid``, ``not_found``, ``exists``, ``conflict``); ``problems`` lists every problem found."""

    def __init__(self, code: str, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.code, self.message, self.problems = code, message, problems or []

    def as_dict(self) -> dict:
        return {"error": self.code, "message": self.message, "problems": self.problems}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Caller:
    def __init__(self, groups, site_endpoint: str | None, actor: str, *, scope: str = "publication", now=_now):
        self.groups, self.site_endpoint, self.actor, self.scope, self.now = set(groups or ()), site_endpoint, actor or "unknown", scope, now
        if not self.groups & EDITORS:
            raise MonitorSettingsError("forbidden", "Monitors are changed by editors and admins.")
        if scope not in ("publication", "all"):
            raise MonitorSettingsError("invalid", "scope is publication or all.")
        if scope == "all" and "admin" not in self.groups:
            raise MonitorSettingsError("forbidden", "The whole pipeline (--scope all) is for admins.")

    @property
    def admin(self) -> bool:
        return "admin" in self.groups

    @property
    def whole_pipeline(self) -> bool:
        return self.admin and self.scope == "all"


def own_entry(router: Mapping | None, caller: Caller) -> dict | None:
    return next((p for p in (router or {}).get("publications") or [] if caller.site_endpoint and p.get("appsyncEndpoint") == caller.site_endpoint), None)


def type_problems(source_type: str, settings: Mapping, named: Mapping | None = None) -> list[str]:
    """Every problem with a monitor's settings against its type's declared table: unknown settings and missing needed ones. ``named`` is what the caller asked to set: only those
    names are checked as known, so a stored record that still carries a field its type no longer declares (the hn record's ``limit`` and ``sourceUrl``) can be changed in what it does declare."""
    declared = {name: needed for name, _, needed, _ in monitor_types.settings_of(source_type)}
    problems = [f"{name} is not a setting of a {source_type} monitor" for name in sorted(set(settings if named is None else named) - set(declared))]
    problems += [f"{name} is needed by a {source_type} monitor" for name, needed in declared.items() if needed and settings.get(name) is None and name != "intervalSeconds"]
    return problems


def check_settings(source_type: str, settings: Mapping, named: Mapping | None = None) -> dict:
    """The settings as the collector will read them, or a refusal that lists every problem. ``named`` is what an update asked to set (see ``type_problems``)."""
    from .monitoring_cloud import _validate_config

    if source_type not in SOURCE_TYPES:
        raise MonitorSettingsError("invalid", f"{source_type!r} is not a monitor type.", [f"the types are {', '.join(sorted(SOURCE_TYPES))}"])
    problems = type_problems(source_type, settings, named)
    candidate = {"intervalSeconds": 43_200, **settings, "sourceType": source_type}
    if source_type != "x-news":
        candidate.setdefault("sourceUrl", f"https://{SOURCE_TYPES[source_type]['host']}" if SOURCE_TYPES[source_type]["host"] else None)
    try:
        _validate_config(candidate)
    except ValueError as error:
        problems += [part.strip() for part in str(error).removeprefix("Refused: ").split(";") if part.strip()]
    if problems:
        raise MonitorSettingsError("invalid", f"The settings were refused: {len(problems)} problem{'s' if len(problems) != 1 else ''}.", problems)
    return candidate


def _audit(roster: Roster, caller: Caller, monitor_id: str, op: str, before: Mapping | None, after: Mapping | None, reason: str | None, changed: list[str]) -> None:
    stamp = caller.now()
    roster.put(monitor_id, f"AUDIT#{stamp}#{uuid.uuid4().hex[:8]}", {"op": op, "actor": caller.actor, "groups": sorted(caller.groups), "scope": caller.scope, "reason": reason, "changed": changed,
                                                                  "spend": [k for k in changed if k in SPEND_KEYS], "before": _redact(before), "after": _redact(after)})


def _redact(config: Mapping | None) -> dict | None:
    if config is None:
        return None
    return {k: ({"set": True} if k == "binding" else v) for k, v in config.items() if k not in ("pk", "sk")}


def _may_edit_source(config: Mapping, caller: Caller, own: dict | None) -> None:
    owner = config.get("ownerPublication")
    mine = bool(owner and own and own.get("publicationId") == owner)
    if not (mine or caller.whole_pipeline):
        raise MonitorSettingsError("forbidden", "This monitor's source is shared, so changing it changes it for every site. A site changes its own routing entry; the source needs an admin asking for the whole pipeline (--scope all)." if not owner
                                   else "This monitor belongs to another site.")


def _routing_entry(entry: Mapping, caller: Caller) -> dict:
    from .monitoring_router import validate_router_publications

    forced = {**entry, "appsyncEndpoint": caller.site_endpoint} if not caller.whole_pipeline else dict(entry)
    if not forced.get("appsyncEndpoint"):
        raise MonitorSettingsError("invalid", "The routing entry needs this site's API endpoint, which the site's own function supplies.")
    try:
        return validate_router_publications({"publications": [forced]})[0]
    except ValueError as error:
        raise MonitorSettingsError("invalid", "The routing entry was refused.", [str(error)]) from None


def change(roster: Roster, caller: Caller, request: Mapping, invoke=None) -> dict:
    """One create, update, enable or disable. Returns ``{"monitor": ..., "changed": [...], "hint": ...}``."""
    op, monitor_id = request.get("op"), str(request.get("id") or "")
    if op not in OPS:
        raise MonitorSettingsError("invalid", f"op is one of {', '.join(OPS)}.")
    if not ID_PATTERN.fullmatch(monitor_id):
        raise MonitorSettingsError("invalid", "A monitor id is lower-case letters, digits and hyphens, starting with a letter or digit.")
    reason = request.get("reason")
    settings, routing = request.get("settings"), request.get("routing")
    for name, value in (("settings", settings), ("routing", routing)):
        if value is not None and not isinstance(value, dict):
            raise MonitorSettingsError("invalid", f"{name} is an object.")
    config, router = roster.get(monitor_id, "CONFIG"), roster.get(monitor_id, "CONFIG#router")
    own = own_entry(router, caller)
    if op == "create":
        if config is not None:
            raise MonitorSettingsError("exists", f"{monitor_id} already exists; use update.")
        source_type = request.get("sourceType")
        checked = check_settings(str(source_type), settings or {})
        owner = None
        if not caller.whole_pipeline:
            if not routing or not routing.get("publicationId"):
                raise MonitorSettingsError("invalid", "A site's monitor needs a routing entry naming its publication (routing.publicationId).")
            owner = routing["publicationId"]
        if checked.get("binding") or checked.get("xRead"):
            _need_admin(caller)
        stored = {**{k: v for k, v in (settings or {}).items()}, "sourceType": source_type, "intervalSeconds": checked["intervalSeconds"], "enabled": False, **({"ownerPublication": owner} if owner else {})}
        if routing:
            entry = _routing_entry(routing, caller)
            roster.put(monitor_id, "CONFIG#router", {"enabled": False, "mode": "dry-run", "decisions": "cyclotron", "publications": [entry], **{k: v for k, v in (request.get("routerSettings") or {}).items()}})
        roster.put(monitor_id, "CONFIG", stored)
        roster.register(monitor_id, source_type, owner)
        _audit(roster, caller, monitor_id, op, None, stored, reason, sorted(stored))
        return {"monitor": _show(roster, monitor_id, caller), "changed": sorted(stored), "hint": HINTS[op]}
    if config is None:
        raise MonitorSettingsError("not_found", f"There is no monitor {monitor_id}.")
    if op == "run":
        return _run(roster, caller, monitor_id, config, own, request, invoke)
    before, changed = copy.deepcopy(config), []
    updated = dict(config)
    if op in ("enable", "disable"):
        if config.get("ownerPublication") or caller.whole_pipeline:
            _may_edit_source(config, caller, own)
            updated["enabled"] = op == "enable"
            changed.append("enabled")
        else:   # a shared monitor: a site pauses or resumes it for itself, in its own routing entry (the router leaves a paused site out)
            if own is None:
                raise MonitorSettingsError("forbidden", "This monitor does not route to your site, so there is nothing of yours to pause or resume.")
            entry = _routing_entry({**own, "paused": op == "disable"}, caller)
            publications = [p for p in (router or {}).get("publications") or [] if p.get("publicationId") != entry["publicationId"]] + [entry]
            roster.put(monitor_id, "CONFIG#router", {**{k: v for k, v in router.items() if k not in ("pk", "sk")}, "publications": publications})
            changed.append("routing.paused")
    else:
        if settings:
            _may_edit_source(config, caller, own)
            merged = {k: v for k, v in config.items() if k not in ("pk", "sk", "sourceType", "ownerPublication")}
            merged.update(settings)
            if set(settings) & set(SPEND_KEYS):
                _need_admin(caller)
            check_settings(monitor_types.type_of(config), merged, settings)
            updated.update(settings)
            changed += sorted(k for k in settings if settings[k] != config.get(k))
        if routing:
            if not caller.whole_pipeline and not own and not (config.get("ownerPublication") and routing.get("publicationId") == config["ownerPublication"]):
                raise MonitorSettingsError("forbidden", "This monitor does not route to your site, and a shared monitor's routing to a new site is added by an admin asking for the whole pipeline (--scope all).")
            if {"paused", "mode", "primeCyclotronRubric", "sendTextToCyclotron"} & set(routing) and not caller.admin:
                raise MonitorSettingsError("forbidden", "A site's routing mode (dry-run or live) is set by a site admin. Pausing the monitor for your site is `monitors disable`.")
            base = own
            if caller.whole_pipeline:
                named = routing.get("publicationId")
                if not named:
                    raise MonitorSettingsError("invalid", "With --scope all, --routing names the publication it changes (routing.publicationId), so no other site's entry is rewritten from yours.")
                base = next((p for p in (router or {}).get("publications") or [] if p.get("publicationId") == named), None)
            routing = _routing_with_auto_accept_merged(routing, base, caller, request)
            entry = _routing_entry({**(base or {}), **routing}, caller)
            publications = [p for p in (router or {}).get("publications") or [] if p.get("publicationId") != entry["publicationId"]] + [entry]
            roster.put(monitor_id, "CONFIG#router", {**{k: v for k, v in (router or {"enabled": False, "mode": "dry-run", "decisions": "cyclotron"}).items() if k not in ("pk", "sk")}, "publications": publications})
            changed.append("routing")
            if "agreementOverride" in (routing.get("autoAccept") or {}):
                changed += _follow_agreement_override_on_the_site(roster, caller, monitor_id, entry["autoAccept"]["agreementOverride"], reason)
        if not changed:
            return {"monitor": _show(roster, monitor_id, caller), "changed": [], "hint": "Nothing changed."}
    if "enabled" in changed or settings:
        updated["sourceType"] = monitor_types.type_of(config)   # a record written before records had a type is given its type by its first change
        roster.put(monitor_id, "CONFIG", updated)   # a shared monitor's own enabled flag is untouched by a site's pause
        roster.register(monitor_id, updated["sourceType"], config.get("ownerPublication"))   # the roster row follows the record (one that was registered with no type is mended)
    _audit(roster, caller, monitor_id, op, before, updated, reason, changed)
    return {"monitor": _show(roster, monitor_id, caller), "changed": changed, "hint": HINTS[op]}


def _routing_with_auto_accept_merged(routing: Mapping, own: Mapping | None, caller: Caller, request: Mapping) -> dict:
    """A routing change that names ``autoAccept`` changes only the keys it names there: the rest of the block (and the rest of the routing entry) stays. Naming
    ``agreementOverride`` is an admin's choice for the whole site, and the settings function writes who chose it: the signed-in account, the time and, if an agent
    entered it, the agent."""
    if not isinstance(routing.get("autoAccept"), dict):
        return dict(routing)
    merged = {**((own or {}).get("autoAccept") or {}), **routing["autoAccept"]}
    override = routing["autoAccept"].get("agreementOverride")
    if "agreementOverride" in routing["autoAccept"] and override is not None:
        if not caller.admin:
            raise MonitorSettingsError("forbidden", "Lifting the hold for low editor agreement is a site admin's choice: it lets a site accept automatically although editors have not agreed enough.")
        if not isinstance(override, dict):
            raise MonitorSettingsError("invalid", "autoAccept.agreementOverride is an object with by and reason.")
        stamped = {key: value for key, value in override.items() if key in ("by", "reason", "agent")}
        merged["agreementOverride"] = {**stamped, "account": caller.actor, "at": caller.now()}
    return {**routing, "autoAccept": merged}


def _follow_agreement_override_on_the_site(roster: Roster, caller: Caller, changed_monitor: str, override: Mapping | None, reason: str | None) -> list[str]:
    """The override is the site's, not one monitor's: every other monitor that routes to this site gets the same choice (or the same removal), each with its own audit row."""
    followed = []
    for monitor_id in roster.ids():
        router = roster.get(monitor_id, "CONFIG#router")
        entry = own_entry(router, caller)
        if monitor_id == changed_monitor or entry is None:
            continue
        auto_accept = {key: value for key, value in (entry.get("autoAccept") or {}).items() if key != "agreementOverride"}
        if override is not None:
            auto_accept["agreementOverride"] = dict(override)
        if auto_accept == (entry.get("autoAccept") or {}):
            continue
        publications = [p for p in router.get("publications") or [] if p.get("publicationId") != entry["publicationId"]] + [{**entry, "autoAccept": auto_accept}]
        roster.put(monitor_id, "CONFIG#router", {**{k: v for k, v in router.items() if k not in ("pk", "sk")}, "publications": publications})
        _audit(roster, caller, monitor_id, "update", None, {"routing": {"autoAccept": {"agreementOverride": override}}}, reason, ["routing.autoAccept.agreementOverride"])
        followed.append(f"routing.autoAccept.agreementOverride:{monitor_id}")
    return followed


def prime_rubric(roster: Roster, caller: Caller, request: Mapping, invoke_prime_rubric) -> dict:
    """Preview, or with ``send`` send, the rubric that primes one publication's classifier. The site is the caller's own routing entry on the named monitor, never a name the caller gives;
    a monitor that does not route to the caller's site is refused. A preview reads only and is for editors and admins; sending is an admin's, checked here on the server."""
    monitor_id = str(request.get("id") or "")
    send = request.get("send") is True
    supplied_text = request.get("text")
    if supplied_text is not None and (not isinstance(supplied_text, str) or not supplied_text.strip()):
        raise MonitorSettingsError("invalid", "The rubric text to send is empty: give the exact text in the body.")
    if send and not caller.admin:
        raise MonitorSettingsError("forbidden", "Sending a rubric to the classifier is a site admin's. A preview (no --send) is for editors and admins.")
    if supplied_text is not None and not caller.admin:
        raise MonitorSettingsError("forbidden", "Naming the exact rubric text is a site admin's, even to preview it.")
    if request.get("replaces") is not None and supplied_text is None:
        raise MonitorSettingsError("invalid", "--replaces names the fingerprint the supplied text is meant to replace, so it goes with a text in the body.")
    if send and not str(request.get("reason") or "").strip():
        raise MonitorSettingsError("invalid", "Say why (--reason): it is recorded with who sent the rubric.")
    router = roster.get(monitor_id, "CONFIG#router")
    if router is None:
        raise MonitorSettingsError("not_found", f"There is no monitor {monitor_id} routing to a site.")
    own = own_entry(router, caller)
    if own is None:
        raise MonitorSettingsError("forbidden", "This monitor does not route to your site, so there is no classifier of yours to prime from it.")
    if invoke_prime_rubric is None:
        raise MonitorSettingsError("invalid", "Priming a classifier is not configured for this site.")
    prime_event = {"monitorId": monitor_id, "publicationId": own["publicationId"], "send": send}
    if supplied_text is not None:
        prime_event["suppliedRubric"] = supplied_text
        if request.get("replaces") is not None:
            prime_event["expectedReplacedFingerprint"] = str(request["replaces"]).strip()
    answer = invoke_prime_rubric(prime_event)
    if not isinstance(answer, dict) or answer.get("error"):
        raise MonitorSettingsError("invalid", str((answer or {}).get("error") or "The rubric could not be prepared."))
    if answer.get("state") in ("needs_writing", "working"):
        if answer["state"] == "needs_writing":
            invoke_prime_rubric({"monitorId": monitor_id, "publicationId": own["publicationId"], "send": False, "write": True}, wait=False)
        return {"monitor": monitor_id, "publication": own["publicationId"], "sent": False, "rubricState": "writing", "hint": HINTS["prime-rubric-writing"]}
    if send:
        _audit(roster, caller, monitor_id, "prime-rubric", None, {"outcome": answer.get("outcome"), "revision": answer.get("revision"), **({"fingerprint": answer.get("fingerprint"), "suppliedText": True} if supplied_text is not None else {})}, request.get("reason"), ["primeRubric"])
    return {"monitor": monitor_id, "publication": own["publicationId"], "sent": send, **({"rubricState": answer["state"]} if "state" in answer else {}), **{key: answer.get(key) for key in ("rubric", "characters", "fingerprint", "wouldSend", "outcome", "revision", "labOutcome", "reason") if key in answer},
            "hint": HINTS["prime-rubric-send" if send else "prime-rubric-supplied" if supplied_text is not None else "prime-rubric"]}


def _site_delivery_plan(roster: Roster, caller: Caller, publication_id: str, monitor_id: str | None) -> list[dict]:
    plans = []
    for candidate in ([monitor_id] if monitor_id else roster.ids()):
        router = roster.get(candidate, "CONFIG#router")
        entries = (router or {}).get("publications") or []
        position = next((n for n, entry in enumerate(entries) if entry.get("publicationId") == publication_id), None)
        if position is None:
            if monitor_id:
                raise MonitorSettingsError("not_found", f"The monitor {monitor_id} does not route to {publication_id}.")
            continue
        entry = entries[position]
        if not caller.whole_pipeline and entry.get("appsyncEndpoint") != caller.site_endpoint:
            raise MonitorSettingsError("forbidden", f"{publication_id} is another site's. Changing another site's deliveries is an admin's, asking for the whole pipeline (--scope all).")
        plans.append({"monitorId": candidate, "router": router, "position": position, "entry": entry})
    if not plans:
        raise MonitorSettingsError("not_found", f"No monitor routes to {publication_id}.")
    return plans


def set_site_deliveries(roster: Roster, caller: Caller, op: str, request: Mapping) -> dict:
    """Pause or resume the deliveries of one named publication, on one named monitor or on every monitor that holds it. Only ``paused`` of that publication's routing entry changes: the entry is read first,
    copied as stored with that one key set, and put back in its place in the monitor's list; every other entry and every other key of the router record stay exactly as they were. A site admin may do it for
    their own site and an admin asking for the whole pipeline (``--scope all``) for any site, the same rights that changing a routing entry already needs. Every change is audited with who and why."""
    paused = SITE_DELIVERY_OPS[op]
    publication_id = str(request.get("publication") or "").strip()
    if not publication_id:
        raise MonitorSettingsError("invalid", "Name the publication (its publicationId).")
    if not caller.admin:
        raise MonitorSettingsError("forbidden", "Pausing or resuming a site's deliveries is a site admin's.")
    dry_run, reason = request.get("dryRun") is True, str(request.get("reason") or "").strip()
    if not dry_run and not reason:
        raise MonitorSettingsError("invalid", "Say why (--reason): it is recorded with who made the change. A dry run needs none.")
    plans = _site_delivery_plan(roster, caller, publication_id, str(request.get("monitor") or "").strip() or None)
    outcomes = []
    for plan in plans:
        unchanged = plan["entry"].get("paused") is paused
        outcomes.append({"monitor": plan["monitorId"], "was": "paused" if plan["entry"].get("paused") is True else "receiving", "state": "unchanged" if unchanged else ("would change" if dry_run else "changed")})
        if unchanged or dry_run:
            continue
        publications = list(plan["router"].get("publications") or [])
        publications[plan["position"]] = {**plan["entry"], "paused": paused}
        roster.put(plan["monitorId"], "CONFIG#router", {**{k: v for k, v in plan["router"].items() if k not in ("pk", "sk")}, "publications": publications})
        _audit(roster, caller, plan["monitorId"], op, plan["entry"], publications[plan["position"]], reason, ["routing.paused"])
    return {"publication": publication_id, "paused": paused, "dryRun": dry_run, "monitors": outcomes, "changed": [o["monitor"] for o in outcomes if o["state"] == "changed"], "hint": HINTS[op]}


def _run(roster: Roster, caller: Caller, monitor_id: str, config: Mapping, own: dict | None, request: Mapping, invoke) -> dict:
    """Run now: ask the collector to run this monitor once, ignoring a mode's interval. Allowed as editing the monitor's source is: its own site's editors for a site monitor, an admin asking
    for the whole pipeline for a shared one (a run changes what is collected for every site). A disabled monitor is refused here, in words, instead of being skipped by the collector."""
    _may_edit_source(config, caller, own)
    if config.get("enabled") is False:
        raise MonitorSettingsError("invalid", f"{monitor_id} is disabled. Enable it first with `papyrus monitors enable {monitor_id}`.")
    modes = request.get("modes")
    if modes is not None and (monitor_types.type_of(config) != "x-news" or not isinstance(modes, list) or not set(modes) <= {"sections", "searches", "trends"}):
        raise MonitorSettingsError("invalid", "modes names X news modes (sections, searches, trends) and applies only to an X news monitor.")
    if invoke is None:
        raise MonitorSettingsError("invalid", "Running a monitor is not configured for this site.")
    invoke({"monitorId": monitor_id, "force": True, **({"modes": modes} if modes else {})})
    _audit(roster, caller, monitor_id, "run", None, None, request.get("reason"), ["run"])
    return {"monitor": _show(roster, monitor_id, caller), "changed": ["run"], "hint": HINTS["run"]}


def _need_admin(caller: Caller) -> None:
    if not caller.admin:
        raise MonitorSettingsError("forbidden", "The X account binding and the read allowance (the cap, the billing cycle day and the prices) are spend settings: only an admin changes them.")


def _show(roster: Roster, monitor_id: str, caller: Caller) -> dict:
    config = roster.get(monitor_id, "CONFIG") or {}
    router = roster.get(monitor_id, "CONFIG#router") or {}
    state = roster.get(monitor_id, "STATE") or {}
    own = own_entry(router, caller)
    owner = config.get("ownerPublication")
    mine = bool(owner and own and own.get("publicationId") == owner)
    visible = bool(mine or own or caller.whole_pipeline)
    settings = {k: v for k, v in config.items() if k not in ("pk", "sk", "sourceType", "ownerPublication") and (caller.admin or k not in SPEND_KEYS)}
    if "binding" in settings:
        settings["binding"] = {k: v for k, v in settings["binding"].items() if k not in ("accountId", "endpoint", "tenantId")}
    source_type = monitor_types.type_of(config) if config else None
    shown = {"id": monitor_id, "sourceType": source_type, "enabled": config.get("enabled") is not False, "shared": not owner, "yours": mine, "paused": bool(own and own.get("paused") is True), "siteMode": (own or {}).get("mode"),
             "settings": settings, "routing": [own] if own and not caller.whole_pipeline else (router.get("publications") or []),
             "routerMode": router.get("mode"), "routerEnabled": router.get("enabled"), "decisions": router.get("decisions"),
             "status": {"lastStatus": state.get("lastStatus"), "lastFinishedAt": state.get("lastFinishedAt"), "nextDueAt": state.get("nextDueAt")}}
    if source_type == "x-news":
        from .announcements.x_news import status_of, validate_modes

        shown["newsModes"] = status_of(validate_modes(config.get("newsModes")), state.get("modes"))
    return shown if visible else {"id": monitor_id, "sourceType": source_type, "shared": not owner, "yours": False, "routing": []}


def list_monitors(roster: Roster, caller: Caller) -> dict:
    """Every monitor this caller can see: its own, those routed to its site, and (an admin asking for the whole pipeline) all of them."""
    rows = [_show(roster, monitor_id, caller) for monitor_id in roster.ids()]
    return {"monitors": [r for r in rows if r.get("yours") or r.get("routing") or caller.whole_pipeline], "types": sorted(SOURCE_TYPES)}


def show(roster: Roster, caller: Caller, monitor_id: str) -> dict:
    if roster.get(monitor_id, "CONFIG") is None:
        raise MonitorSettingsError("not_found", f"There is no monitor {monitor_id}.")
    return {"monitor": _show(roster, monitor_id, caller), "types": {name: [list(s) for s in monitor_types.settings_of(name)] for name in [monitor_types.type_of(roster.get(monitor_id, "CONFIG"))]}}


def types() -> dict:
    """Every monitor type with what it collects, what it costs and its settings, from the one declared table: the console form and the guides are made from this answer."""
    return {"types": {name: {"label": SOURCE_TYPES[name]["name"], "collects": monitor_types.TYPES[name]["collects"], "cost": monitor_types.TYPES[name]["cost"],
                             "settings": [{"name": n, "kind": k, "needed": needed, "help": text} for n, k, needed, text in monitor_types.settings_of(name)]}
                      for name in sorted(SOURCE_TYPES)}}


def handle(roster: Roster, caller: Caller, op: str, request: Mapping, invoke=None, invoke_prime_rubric=None) -> dict:
    """The resolver's one entry: ``list``, ``show`` or a change. A refusal comes back as ``{"error", "message", "problems"}``."""
    try:
        if op == "types":
            return types()
        if op == "list":
            return list_monitors(roster, caller)
        if op == "show":
            return show(roster, caller, str(request.get("id") or ""))
        if op == "prime-rubric":
            return prime_rubric(roster, caller, request, invoke_prime_rubric)
        if op in SITE_DELIVERY_OPS:
            return set_site_deliveries(roster, caller, op, request)
        return change(roster, caller, {**request, "op": op}, invoke)
    except MonitorSettingsError as error:
        return error.as_dict()
