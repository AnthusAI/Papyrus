"""What editors and owners do with the announcement settings and X, as plain functions over ``Services``. The console routes, the ``papyrus announcements`` commands and the MCP tools
all call these through the one operation table (``handlers.py``); nothing here prints or reads arguments.

The Announcements a person looks at are read by ``where``, ``recent`` and ``explain`` (``lines.py``, ``list_handlers.py``): the old list and show of the X row shape are gone with it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Mapping

from papyrus_content import console_links

from . import blocked_drafts
from . import budget as budget_module
from . import link_reads, thread
from .channel import reported
from .deliveries import Deliveries
from .drafting import DraftRefused, draft_announcement
from .eligibility import verdict
from .post import tagged_link
from .records import ATTEMPT_SENT, BLOCKED, attempt_log
from .rules import OFF, SettingsIncomplete, money
from .x_account import NOT_CONNECTED, AnnouncementError, has_media_permission
from .x_runner import SpendControl, resume_blocked

if TYPE_CHECKING:   # the X part imports the review policy, which imports the operation table that imports this module's handlers
    from .x_announce import XServices


@dataclass
class Services:
    client: Any
    x: "XServices"
    control: SpendControl
    deliveries: Deliveries


def current(services: Services) -> dict[str, Any]:
    return services.control.current()


def _release(services: Services, by: str) -> list[dict[str, Any]]:
    """Put back the X Deliveries a pause or the budget held, once the guard has lifted. It writes only the Deliveries' own state: the worker that sends them is the deliver side's."""
    return resume_blocked(services.deliveries, services.control, by=by)


def edited_rules(current: list[dict[str, Any]], changes: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rule list after the changes. ``rules`` replaces the whole list and is given alone; otherwise ``changeRules`` and ``removeRules`` name rules by their number in ``current``
    (as ``settings show`` lists them), and are applied as changes, then removals, then ``addRules`` at the end. A number that is not a rule is refused in words, nothing is guessed."""
    if "rules" in changes:
        if any(name in changes for name in ("addRules", "changeRules", "removeRules")):
            raise AnnouncementError("rules_invalid", "Give the whole list of rules on its own, or give changes to it (add, change, remove), not both.")
        return list(changes["rules"] or [])
    rules = [dict(rule) for rule in current]

    def numbered(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= len(current):
            known = f"the rules are numbered 1 to {len(current)}" if current else "there are no rules yet"
            raise AnnouncementError("rule_not_found", f"There is no rule {value!r}: {known}.")
        return value

    for change in changes.get("changeRules") or []:
        number = numbered(change.get("rule"))
        rules[number - 1] = {**rules[number - 1], **{name: value for name, value in change.items() if name != "rule"}}
    removed = {numbered(number) for number in changes.get("removeRules") or []}
    kept = [rule for number, rule in enumerate(rules, 1) if number not in removed]
    return kept + [dict(rule) for rule in changes.get("addRules") or []]


def proposed_settings(services: Services, changes: Mapping[str, Any]) -> dict[str, Any]:
    """The whole settings document the changes ask for, not yet checked or saved."""
    document = services.control.settings.read()
    proposed = dict(document)
    if any(name in changes for name in ("rules", "addRules", "changeRules", "removeRules")):
        proposed["rules"] = edited_rules(document["rules"], changes)
    for name in ("mode", "billingCycleDay", "labelConfirmed", "prices", "editWindows", "requireReviewedSource", "requireNativeImage", "articleThreads"):
        if name in changes:
            proposed[name] = changes[name]
    if "spacing" in changes:
        # Each account named is set; a null takes its spacing away. Accounts not named keep theirs.
        merged = dict(document.get("spacing") or {})
        for account, minutes in (changes["spacing"] or {}).items():
            if minutes is None:
                merged.pop(account, None)
            else:
                merged[account] = minutes
        proposed["spacing"] = merged
    if "budget" in changes:
        amount = money(changes["budget"])
        if amount is None:
            raise AnnouncementError("budget_invalid", "The budget is an amount of money, zero or more, per X billing cycle.")
        proposed["budget"] = float(amount)
    return proposed


def _check_native_image_connection(services: Services, proposed: Mapping[str, Any]) -> None:
    """Do not enable native image delivery until the existing OAuth grant includes upload scope."""
    if not proposed.get("requireNativeImage"):
        return
    connection = services.control.connection()
    if not reported(connection, "nativeImageUpload"):
        raise AnnouncementError("native_image_unsupported", "The installed Caducus release cannot attach required native cover images yet. No post was sent.")
    scopes = set(connection.get("scopes") or ())
    if not has_media_permission(scopes):
        raise AnnouncementError("media_scope_needed", "Reconnect the connected X account and grant it permission to upload media before requiring native cover images. No post was sent.")


def _check_thread_connection(services: Services, proposed: Mapping[str, Any]) -> None:
    """Do not turn illustrated threads on, with announcements On, until the Caducus that sends (the backend's, as its X status reports it) can post one and the existing OAuth grant
    includes upload scope. The caller's own install is never asked: it is not the sender."""
    connection = services.control.connection()
    refusal = thread.setting_refusal(proposed, connection.get("scopes") or (), reported(connection, "articleThreads"))
    if refusal:
        raise AnnouncementError(*refusal)


def check_settings(services: Services, changes: Mapping[str, Any]) -> dict[str, Any]:
    """The settings the changes would make, every rule checked and each rule's ``effectiveFrom`` set as a save would set it; nothing is written (``settings check``, ``settings set --dry-run``)."""
    proposed = proposed_settings(services, changes)
    _check_native_image_connection(services, proposed)
    _check_thread_connection(services, proposed)
    return services.control.settings.checked(proposed, services.control.connection().get("connection") or NOT_CONNECTED)


def update_settings(services: Services, changes: Mapping[str, Any], *, by: str) -> dict[str, Any]:
    """Apply flat changes to the settings document, which checks every rule (``settings.AnnouncementSettings.save``) and raises ``AnnouncementError`` with a plain
    sentence. Deliveries that waited on a guard are put back when the change lifts it (a bigger budget, a connected account, a billing cycle day)."""
    proposed = proposed_settings(services, changes)
    _check_native_image_connection(services, proposed)
    _check_thread_connection(services, proposed)
    services.control.settings.save(proposed, services.control.connection().get("connection") or NOT_CONNECTED)
    return {"settings": services.control.settings.read(), "released": _release(services, by)}


def pause_announcements(services: Services, *, by: str, reason: str | None = None) -> dict[str, Any]:
    return services.control.settings.manual_pause(True, by, reason)


def resume_announcements(services: Services, *, by: str, reason: str | None = None) -> dict[str, Any]:
    document = services.control.settings.manual_pause(False, by, reason)
    return {"released": _release(services, by), "settings": document}


def preview(services: Services, lineage_id: str) -> dict[str, Any]:
    """The exact post a Story would get, from the same drafting and checks, writing nothing and sending nothing. Spends one model call."""
    settings = current(services)
    story = services.x.story(lineage_id)
    decision = verdict(story, {**settings, "mode": settings["mode"] if settings["mode"] != OFF else "dry_run"})
    eligible, reason = decision.eligible, decision.reason
    link = tagged_link(services.x.site_origin().rstrip("/") + story.path)
    learned = services.x.learned() if services.x.learned is not None else None
    try:
        if thread.enabled(settings, story):
            draft = thread.draft_thread(story, link, guidelines=services.x.guidelines_for(story), llm=services.x.llm, judge=services.x.judge, rule_lane=services.x.rule_lane,
                                        model=services.x.model, prices=settings["prices"])
        else:
            draft = draft_announcement(story, link, guidelines=services.x.guidelines_for(story), llm=services.x.llm, judge=services.x.judge, rule_lane=services.x.rule_lane,
                                       model=services.x.model, learned=learned.prompt if learned else "",
                                       hashtags=services.x.hashtags(story.lineage_id) if services.x.hashtags else None, activity=services.x.activity,
                                       previous=services.x.said(story) if services.x.said else None)
    except DraftRefused as refused:
        return {"lineageId": lineage_id, "eligible": eligible, "reason": reason, "ruleWords": decision.words, "text": "", "post": "", "link": link, "weight": 0, "checks": [], "passed": False,
                "failures": [str(refused)], "sent": False}
    return {"lineageId": lineage_id, "eligible": eligible, "reason": reason, "ruleWords": decision.words, "text": draft.text, "post": draft.post, "link": link,
            "weight": draft.weight, "checks": draft.checks, "passed": draft.passed, "failures": draft.failures, "sent": False, "hashtags": draft.hashtags,
            **({"thread": [{"kind": post.kind, "text": post.text, "picture": post.picture} for post in draft.posts]} if isinstance(draft, thread.ThreadDraft) else {})}


#: The window the budget suggestion reads: the site's own pace over the last two months (the design's "last two months").
SUGGESTION_WINDOW_DAYS = 60


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pace_and_posts(services: Services, settings: Mapping[str, Any]) -> dict[str, Any]:
    """From the account's own Deliveries, newest first, stopping at the edge of the window (never the whole table): how many Announcements the account has had in the window (one
    for each eligibility event, however many generations or states they went through) and how many posts it sent this billing cycle (every attempt that was sent, a post
    later deleted included, because X charged for it). ``postCount`` is our count; X's own daily usage count is read beside it by the page, not here."""
    now = services.control.now()
    window_start = _iso(now - timedelta(days=SUGGESTION_WINDOW_DAYS))
    cycle = budget_module.cycle_start(now, int(settings["billingCycleDay"])) if settings.get("billingCycleDay") is not None else None
    cycle_start = f"{cycle.isoformat()}T00:00:00Z" if cycle else None
    eligible: set[str] = set()
    posts = 0
    for row in services.deliveries.for_account("x", settings["accountId"]):
        if str(row.get("createdAt") or "") < window_start:
            break
        eligible.add(str(row["announcementId"]))
        posts += sum(1 for entry in attempt_log(row) if entry.get("outcome") == ATTEMPT_SENT and cycle_start and str(entry.get("at") or "") >= cycle_start)
    return {"eligibleCount": len(eligible), "postCount": posts if cycle_start else None}


def account_status(services: Services) -> dict[str, Any]:
    """Mode, pause, the cycle's spend against the budget, our post count this cycle, the budget suggestion from the site's own pace, and the connected account."""
    settings = current(services)
    report: dict[str, Any] = {"mode": settings["mode"], "paused": settings["paused"], "pausedBy": settings["pausedBy"], "pausedAt": settings["pausedAt"],
                              "pauseReason": settings["pauseReason"], "accountId": settings["accountId"], "accountHandle": settings["accountHandle"],
                              "connection": settings["connectionStatus"], "pricesAsOf": (settings["prices"] or {}).get("asOf")}
    if settings["budget"] is not None and settings["billingCycleDay"] is not None:
        report["standing"] = services.control.standing(settings).sentence()
    if settings["accountId"]:
        counted = pace_and_posts(services, settings)
        if counted["postCount"] is not None:
            report["postCount"] = counted["postCount"]
        try:
            report["suggestion"] = budget_module.suggestion(counted["eligibleCount"], SUGGESTION_WINDOW_DAYS, settings)
        except SettingsIncomplete:
            pass   # no price entered yet: there is nothing to suggest, and the page already asks for the prices
    return report


def blocked_stories(services: Services) -> list[dict[str, Any]]:
    """The Stories that qualified and are waiting, with the reason in the Delivery's own words (paused, budget reached, account needs reconnecting, a failed check): one entry for
    each blocked X Delivery of the connected account, newest first. Nothing that never qualified is listed; why a Story did not qualify is ``explain``."""
    settings = current(services)
    if not settings["accountId"]:
        return []
    waiting = []
    for row in services.deliveries.for_account("x", settings["accountId"]):
        if row.get("state") != BLOCKED:
            continue
        stories = [{"lineageId": link["objectLineageId"]} for link in link_reads.stories_of_announcement(services.client, row["announcementId"])]
        waiting.append({"delivery": row["id"], "announcementId": row["announcementId"], "stories": stories, "reason": row.get("blockedReason") or "", "words": f"Blocked: {row.get('blockedReason') or 'waiting'}",
                        "nextStep": blocked_drafts.next_step(row), "since": row.get("updatedAt")})
    return waiting


def account_connect_link(base: str) -> dict[str, str]:
    """Connecting the X account is a browser step (OAuth); the command line only says where."""
    return {"url": console_links.announcements_url(base), "words": "Open this page in the newsroom and choose Connect X account. Connecting needs the browser; no secret is ever typed here."}


def retry_delivery(services: Services, delivery: str, *, by: str) -> dict[str, Any]:
    """A person decided a failed Delivery should be tried again: it goes back to ready, and the next try is the next attempt. The attempts so far stay in its log."""
    row = services.deliveries.get(delivery)
    if row is None:
        raise ValueError(f"There is no Delivery {delivery}.")
    return services.deliveries.retry(row, by=by)
