"""What the announce agent does when a Story's page goes live or its rating changes (PPY-e3bb2b, design section 13.3 change A).

Two facts start an Announcement, and both are changes to the Story's own record, so the Item change feed (``item_change_feed.py``) delivers them as wakes through the
site's wake queue and nothing else does:

``stage_entered`` with ``stage=published``
    **The record that marks "the page is live" is the Story's Item row entering the ``published`` stage.** ``publish_item`` writes that stage on the Item in the same
    update that makes the version the lineage's current one, so the change feed sees it whoever published (the console, the command line, an agent, a scheduled
    publish). Nothing else is written for the feed's sake: a publish writes only its own records, so its latency does not change. The page's files are projected
    after that write, within seconds, by the projection the publish started or its scheduled retry. An Announcement is a decision, and its Delivery waits for its
    release time, its review and its send, so the worker does not hand a reader a link before the page serves it by being quick. The worker still checks the
    ``PublishedItem`` row (the published copy the pages are made from) before it decides anything, so a Story that was unpublished since the wake is not announced.
``rated``
    The Story's star rating was set, changed or cleared in place. A Story that qualifies only after a person rates it is announced at that moment.

A wake only says that something happened. The worker **re-reads the Story and re-checks everything** as it is now: that the page is live, the Story's rating, the lists'
rules and the site policy's rung. It decides from those and never from the wake, so a late, duplicated or out-of-order wake changes nothing it should not. What it makes
is the same either way (``announce.announce_story``): one Announcement, whose once-only key is ``story-published:<lineage>``, and one email Delivery for the every-item
lists that carry the Story. A second wake for the same Story (a republish, a rating changed again, a stream record delivered twice, a retry after a crash) finds that
Announcement and makes no second one. A rating change on a Story that was already announced is therefore harmless, and a rating change on a Story that did not qualify
before is what makes it eligible.

The wake key is ``<agent>|<lineage>|<version>|<what>`` (``wake_keys.py``): the run record made from it is the claim, so a redelivered wake starts no second run, and
the once-only key is the second line of defence for the decision itself. The agent runs one wake at a time (``serialBy: agent`` in its definition), because every wake
may spend from one account's budget and write to one account's Deliveries.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import Any, Callable, Collection, Mapping

from papyrus_content import agent_run_writes as writes
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.link_reads import StoryRef
from papyrus_content.announcements.records import EMAIL, RecordError
from papyrus_content.announcements.x_announce import XAnnouncer, XServices
from papyrus_content.run_outcomes import OUTCOME_KEY, REASON_KEY
from papyrus_content import story_address

from .alert_text import alert_drafter, alert_facts
from .roundup_email import message_facts
from .announce import STORY_PUBLISHED, Candidate, Drafter, Result
from .store import ListState
from .wake import run_story_change

AGENT = RESPONSIBILITY = "announce"
#: The Announcement's ``trigger`` words: what started the decision that made it.
PAGE_LIVE, RATING_CHANGED = "page_live", "rating_changed"
#: Why a run made nothing, as the run record's reason code.
NOT_LIVE_CODE, TRANSLATION_CODE = "story_not_published", "story_is_translation"
PUBLISHED = "published"
CHANGE_STAGE_ENTERED, CHANGE_RATED = "stage_entered", "rated"
TENANT_ENVIRONMENT, BUCKET_ENVIRONMENT = "PAPYRUS_TENANT_ID", "PAPYRUS_SITE_BUCKET"


class StoryWakeError(ValueError):
    """A wake that is not a Story's page going live or its rating changing, or a run that cannot be set up. Nothing is made."""


@dataclass(frozen=True)
class StoryWake:
    lineage: str
    version: str
    change: str
    trigger: str


def story_wake(request: Mapping[str, Any]) -> StoryWake:
    """What the wake says happened, and nothing more. A wake for another change or another stage is refused: a definition that listens for one is mistaken."""
    given = request.get("input") or {}
    lineage, version, change = given.get("story"), given.get("version"), given.get("change")
    if not lineage or not version:
        raise StoryWakeError("The wake names no Story and version: the announce agent is woken by a change to a Story.")
    if change == CHANGE_STAGE_ENTERED and given.get("stage") == PUBLISHED:
        return StoryWake(str(lineage), str(version), change, PAGE_LIVE)
    if change == CHANGE_RATED:
        return StoryWake(str(lineage), str(version), change, RATING_CHANGED)
    raise StoryWakeError(f"The announce agent is woken when a Story enters the published stage or its rating changes; this wake is {change!r} ({given.get('what')!r}).")


def not_live(lineage: str) -> Result:
    return Result(None, f"Story {lineage} is not published now, so nothing is announced", code=NOT_LIVE_CODE)


def run_story_wake(request: Mapping[str, Any], state: ListState, announcements: Announcements, *, read_story: Callable[[str], Candidate | None], draft: Drafter,
                   policy_rung: Callable[[str], str], account_id: str, by: str = AGENT, now: str | None = None, x: XAnnouncer | None = None,
                   also: tuple[XAnnouncer, ...] = (), edit_settings: Mapping[str, Any] | Callable[[], Mapping[str, Any]] | None = None) -> Result:
    """One wake. ``read_story(lineage)`` reads the Story as it is now: its published copy and its rating, or None when the page is not live. The wake's own words are
    used only to say which of the two things happened.

    ``x`` is the X part (``x_announce.XAnnouncer``), None where the site has none wired. It asks whether the Story qualifies on X now (a site with X off is asked nothing it
    can act on), and the Delivery it builds is written with the Announcement in the same call, or added to the Announcement an earlier wake made. ``edit_settings`` is the
    announcement settings document, whose edit windows give each Delivery its release and lock times."""
    found = story_wake(request)
    candidate = read_story(found.lineage)
    if candidate is None:
        return not_live(found.lineage)
    if candidate.translation:
        return Result(None, f"Story {found.lineage} is a translation, not a new Story: its readers were told when the original published", code=TRANSLATION_CODE)
    announcers = [announcer for announcer in (x, *also) if announcer is not None]
    considerations = [(announcer, announcer.consider(found.lineage)) for announcer in announcers]
    result = run_story_change(candidate, state, announcements, draft=draft, policy_rung=policy_rung, account_id=account_id, by=by, now=now, trigger=found.trigger,
                              extra_plans=[plan for _, considered in considerations for plan in considered.plans], edit_settings=edit_settings)
    if not considerations:
        return result
    notes: list[str] = []
    worked = False
    for announcer, considered in considerations:
        channel_notes, channel_worked = announcer.finished(considered, result.outcome, now=now)
        notes.extend(channel_notes)
        worked = worked or channel_worked
    return replace(result, notes=tuple(notes), worked=worked)


# --- the procedure's tool: the real services ----------------------------------------------------------------------------------------------------------


@dataclass
class Services:
    """Everything the run reaches outside itself for. A test replaces each one."""

    state: Callable[[], ListState]
    announcements: Announcements
    read_story: Callable[[str], Candidate | None]
    draft: Drafter
    account_id: str
    #: The X part (None: this site's run has none).
    x: XServices | None = None
    #: The LinkedIn part (None: this site's run has none). It drafts and checks like X's, under LinkedIn's own mode, connection and post shape.
    linkedin: XServices | None = None
    #: The announcement settings document, whose edit windows give each Delivery its release and lock times.
    edit_settings: Callable[[], Mapping[str, Any]] = lambda: {}
    #: The deliver step for X: ``now -> the Deliveries sent`` (``announcements.x_delivery.send_due`` over the site's Broadcaster). None where the site has no X part. It raises
    #: ``ChannelNotAvailable`` when the site is set to On and has no Caducus ``x`` channel wired.
    send_x: Callable[[str | None], list[dict[str, Any]]] | None = None
    #: The deliver step for email: ``now -> the Deliveries handed to Caducus`` (``announcements.email_delivery.send_due_email``). None in a run with no deliver step.
    send_email: Callable[[str | None], list[dict[str, Any]]] | None = None
    #: The deliver step for LinkedIn (``announcements.linkedin_delivery.send_due_linkedin``). None where the site has no LinkedIn part.
    send_linkedin: Callable[[str | None], list[dict[str, Any]]] | None = None
    #: The invariant check of one Announcement (``announcements.invariants.check``): ``announcement id -> the report``. Run for each Announcement a wake is about, before anything is sent.
    invariants: Callable[[str], Any] | None = None


def invariant_check(client: Any, deliveries: Any) -> Callable[[str], Any]:
    """The invariant check of a real run: finishes what a crashed correction left and flags the rest (``announcements.invariants``), with the attempt guard's own test for a Delivery's words."""
    from papyrus_content.announcements.attempts import Attempts
    from papyrus_content.announcements.invariants import check

    attempts = Attempts(deliveries)
    return lambda announcement: check(deliveries, announcement, words_problem=attempts.words_refusal)


def checked_announcements(services: "Services", story: str, announced: str | None) -> list[dict[str, Any]]:
    """Check every Announcement a Story's wake is about (the one this wake made, and any an earlier wake made) and return each report for the run record. One index read finds the
    Announcements of a Story. Nothing to check where the run has no invariant check wired."""
    if services.invariants is None:
        return []
    from papyrus_content.announcements.link_reads import announcements_of_story

    found = {link["subjectId"] for link in announcements_of_story(services.announcements.client, story)}
    if announced:
        found.add(announced)
    return [services.invariants(announcement).as_record() for announcement in sorted(found)]


def read_candidate(client: Any, lineage: str, issue_types: Collection[str] = ()) -> Candidate | None:
    """The Story as a list's rule sees it, read now: the published copy (the pages are made from it) and the rating on the lineage's current record. None when the
    Story is not published. ``issue_types`` are the Story types of the site's issue Stories, which no list announces."""
    from papyrus_content.item_front_matter import front_matter
    from papyrus_content.item_language import localization_original
    from papyrus_content.item_stars import effective_rating
    from .alert_text import tags_of
    from papyrus_content.publishing import published_item_id_for

    published = client.get_record("PublishedItem", published_item_id_for(lineage))
    if not published or published.get("status") != PUBLISHED:
        return None
    head = next((row for row in client.list_by_index("itemsByLineageAndVersion", lineage) if row.get("versionState") == "current" and row.get("stage") == PUBLISHED), None)
    if head is None:
        return None
    version = int(published.get("versionNumber") or 1)
    return Candidate(story=StoryRef(lineage, head["id"], version), section=published.get("section") or None, story_type=published.get("type"), issue=published.get("type") in issue_types,
                     tags=tags_of(front_matter(published)), stars=int(effective_rating(head)["stars"]),
                     translation=localization_original(published, getattr(client, "tenant_id", None)) is not None)


def issue_types_of(document: Mapping[str, Any]) -> set[str]:
    """The Story types the site's lists write their issue Stories as."""
    return {entry["issueType"] for entry in document["lists"].values() if entry.get("issueType")}


def default_services(environ: Mapping[str, str]) -> Services:
    """The services of a real run. The site's own store and sending account are named by the runner's environment (``procedure_runner.child_environment``); a run that
    does not have them stops, and never guesses where a site's settings are. The email channel's one sending account is the site's own, named by its tenant."""
    import boto3

    from papyrus_content.agent_policy.run_gate import SiteCatalogue
    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.site_store import SiteStore

    from .store import ListSettingsStore

    tenant, bucket = (environ.get(TENANT_ENVIRONMENT) or "").strip(), (environ.get(BUCKET_ENVIRONMENT) or "").strip()
    if not tenant or not bucket:
        raise StoryWakeError(f"The announce agent needs the site's tenant and bucket ({TENANT_ENVIRONMENT} and {BUCKET_ENVIRONMENT}) from the runner, so it can read the lists' settings.")
    client, _ = create_authoring_client()
    settings = ListSettingsStore(SiteStore(boto3.client("s3"), bucket, SiteCatalogue(client)))

    from papyrus_content.announcements.deliveries import Deliveries
    from papyrus_content.announcements.eligibility import load_story
    from papyrus_content.announcements.handlers import ORIGIN_ENV, Functions, linkedin_services, x_services
    from papyrus_content.story_address import from_environment

    def origin() -> str:
        value = (environ.get(ORIGIN_ENV) or "").strip()
        if not value:
            raise StoryWakeError(f"Set {ORIGIN_ENV} to the site's public address so the alert can link to the Story.")
        return value

    draft = alert_drafter(lambda lineage: load_story(client, lineage, addresses=from_environment(environ)), origin)
    functions = Functions(client)
    # Every Delivery this run writes sets its follow-up timer, so a Delivery that may not go yet (its edit window, its review) is sent at its time with nobody looking (deliver_due.py).
    deliveries = Deliveries(client, timers=site_delivery_timers(environ, client))
    announcements = Announcements(client, deliveries)
    send_x, send_email = deliver_steps(client, environ, deliveries, announcements, lists=lambda: settings.read(tenant).document["lists"], functions=functions)
    return Services(state=lambda: settings.read(tenant), announcements=announcements, read_story=lambda lineage: read_candidate(client, lineage, issue_types_of(settings.read(tenant).document)), draft=draft,
                    account_id=tenant, x=x_services(client, environ, model=True, functions=functions),
                    linkedin=linkedin_services(client, environ, model=True, functions=functions), edit_settings=functions.read,
                    send_x=send_x, send_email=send_email, send_linkedin=linkedin_deliver_step(client, environ, deliveries, functions), invariants=invariant_check(client, deliveries))


def linkedin_deliver_step(client: Any, environ: Mapping[str, str], deliveries: Any, functions: Any) -> Callable[[str | None], list[dict[str, Any]]]:
    """``now -> the LinkedIn Deliveries handed over``: every due LinkedIn Delivery, through the site's LinkedIn sender, only while LinkedIn's own mode is On."""
    from papyrus_content.announcements.linkedin_delivery import send_due_linkedin
    from papyrus_content.announcements.remote_broadcaster import site_linkedin_broadcaster

    def send(now: str | None) -> list[dict[str, Any]]:
        status = functions.linkedin_status()
        if (status.get("mode") or "off") != "on":
            return []
        return send_due_linkedin(deliveries, lambda: status, site_linkedin_broadcaster(environ), now, site_origin=(environ.get("SITE_ORIGIN") or "").strip(),
                                 addresses=story_address.from_environment(environ))

    return send


def site_delivery_timers(environ: Mapping[str, str], client: Any) -> Any:
    """The site's follow-up timers for its Deliveries (``delivery_timers.DeliveryTimers``), named by the runner's environment (``procedure_runner.child_environment``). A run that
    writes Deliveries without them would leave a Delivery that nobody sends at its time, so a run that does not have them stops."""
    from papyrus_content.announcements.delivery_timers import DeliveryTimers
    from papyrus_content.follow_up_timers import SiteNotNamed

    try:
        return DeliveryTimers.from_environment(environ, appsync_endpoint=client.endpoint)
    except SiteNotNamed as missing:
        raise StoryWakeError(str(missing)) from missing


def deliver_steps(client: Any, environ: Mapping[str, str], deliveries: Any, announcements: Announcements, *, lists: Callable[[], Mapping[str, Any]],
                  functions: Any = None, fetch_page: Any = None, fetch_image: Any = None, fetch_sitemap: Any = None, story_loader: Any = None, invoke: Any = None) -> tuple[Callable[[str | None], list[dict[str, Any]]], Callable[[str | None], list[dict[str, Any]]]]:
    """The deliver steps of a real run, X then email, over ``deliveries`` (which hold the site's timers): ``now -> the Deliveries handed over``. The announce agent runs them after it
    decides, and the engine's ``deliver_due`` run when a Delivery's time comes. ``lists`` reads the lists' settings, which only the email channel needs; ``invoke`` calls the site's
    broadcast function (a spec passes its own)."""
    from papyrus_content.announcements.handlers import Functions
    from papyrus_content.announcements.spend import ledger_from_environment
    from papyrus_content.announcements.x_delivery import send_due
    from papyrus_content.announcements.x_runner import SpendControl
    from papyrus_content.announcements.email_channel import CaducusEmail
    from papyrus_content.announcements.email_delivery import send_due_email
    from papyrus_content.announcements.records import EMAIL
    from papyrus_content.announcements.remote_broadcaster import ENVIRONMENT
    from papyrus_content.announcements.remote_email import site_email
    from . import issue_page, late_issue
    from .quiet_hours import latest_quiet_end
    from papyrus_content.notifications.runtime import build_runtime

    functions = functions or Functions(client)
    control = SpendControl(settings=functions, connection=functions.status, ledger=ledger_from_environment(environ))
    # The site's Broadcaster is the one its config provides (the notifications function's X queue); a site without one has None, and a site set to On without it refuses to run.
    wired = build_runtime(environ) if environ.get("EMAIL_QUEUE_URL") else None
    broadcaster = wired.broadcaster if wired is not None else remote_broadcaster(environ)
    # Email goes to Caducus through the site's own notifications functions: over their router and delivery log where this process holds the site's wiring, else through the site's broadcast
    # function (``remote_email``), asked only when an email Delivery is due. A site that sends no email this way has no email channel, and its Deliveries wait.
    def email() -> Any:
        if wired is None:
            return site_email((environ.get(ENVIRONMENT) or "").strip() or None, lists, alert_facts, invoke)
        base = f"/{wired.settings.base_path}" if wired.settings.base_path else ""
        facts_of = message_facts(lists, wired.settings.from_name, wired.settings.site_origin.rstrip("/") + base + "/", alert_facts)   # an issue of a roundup list is read as an issue
        return CaducusEmail(wired.router, wired.log, wired.settings.site_id, facts_of, lists=lists(), fanned_out=wired.pages.finished)
    send_args = {"site_origin": (environ.get("SITE_ORIGIN") or "").strip(),
                 "addresses": story_address.from_environment(environ),
                 "fetch_page": fetch_page, "fetch_image": fetch_image, "fetch_sitemap": fetch_sitemap}
    if story_loader is not None:
        send_args["story_loader"] = story_loader
    return (lambda now: send_due(deliveries, announcements, control, broadcaster, now, **send_args)), (lambda now: send_due_email(deliveries, email, now, settings=functions.read, posts=control.ledger.for_channel(EMAIL),
                                                                                                   quiet_until=lambda row, moment: latest_quiet_end(lists(), row.get("audience") or (), moment),
                                                                                                   too_late=late_issue.guard(deliveries, lists=lists),
                                                                                                   before_send=issue_page.gate(client, deliveries, origin=send_args["site_origin"], lists=lists, fetch_sitemap=fetch_sitemap)))


def remote_broadcaster(environ: Mapping[str, str]) -> Any:
    """In the shared procedure runner, which holds none of the site's Caducus wiring: the site's broadcast function, named by the runner (``X_BROADCAST_FUNCTION``). None elsewhere."""
    from papyrus_content.announcements.remote_broadcaster import ENVIRONMENT, RemoteBroadcaster

    name = (environ.get(ENVIRONMENT) or "").strip()
    return RemoteBroadcaster(name) if name else None


#: The Delivery change feed's change when a person approved a version: the run sends what is due and decides nothing (PPY-1de948).
APPROVED = "approved"


def writes_of(result: Result | None, sent: list[Mapping[str, Any]], story: str = "") -> list[dict[str, Any]]:
    """What a wake wrote, for the run record (``agent_run_writes.py``): each Delivery it made (with its Announcement, or added to one a person may already have seen), each
    Announcement it cancelled, and each Delivery that went out. A Delivery that went is listed once, as sent: nothing can recall it."""
    went = {row["id"]: row for row in sent}
    listed: list[dict[str, Any]] = []
    outcome = result.outcome if result is not None else None
    if outcome is not None:
        wanted = None if outcome.created else set(result.added)   # a new Announcement made all of its Deliveries; an old one only the channels added to it
        listed += [writes.entry(writes.DELIVERY_CREATED, row["id"], "announce", announcement=outcome.announcement["id"], channel=row.get("channel"), version=row.get("version"))
                   for row in outcome.deliveries if row["id"] not in went and (wanted is None or row.get("channel") in wanted)]
    for key in (result.cancelled if result is not None else ()):
        listed.append(writes.not_reversible(key, "announce", f"Cancelled the earlier issue {key}, which never went, so its items carry forward; no operation un-cancels an Announcement."))
    if result is not None and result.worked and not result.added and not (outcome is not None and outcome.created):
        listed.append(writes.not_reversible(story, "announce", "Re-checked a blocked X Delivery: drafted it again (the earlier version of its words stays in its version history) or put it back to ready after the site's address changed."))
    return listed + [writes.entry(writes.DELIVERY_SENT, row["id"], "announce", channel=row.get("channel")) for row in went.values()]


def send_only(services: Services, now: str | None = None) -> dict[str, Any]:
    """A Delivery's approval: send every Delivery that is due (its approval is now in place) and report what went. No Story is read and nothing is decided."""
    sent = services.send_x(now) if services.send_x is not None else []
    emailed = services.send_email(now) if services.send_email is not None else []
    linked = services.send_linkedin(now) if services.send_linkedin is not None else []
    went = [row["id"] for row in sent] + [row["id"] for row in emailed] + [row["id"] for row in linked]
    return {"story": "", "x_sent": [row["id"] for row in sent], "email_sent": [row["id"] for row in emailed], "linkedin_sent": [row["id"] for row in linked], "lists": [], "notes": [], "announcement": None, "created": False,
            "summary": f"Sent {len(went)} approved Delivery(ies)." if went else "An approval woke the agent; nothing was due to send.",
            "run_outcome": "acted" if went else "nothing", "run_outcome_reason": "sent" if went else "nothing_due"}


def policy_rung_of(run: Any) -> Callable[[str], str]:
    """The site policy's rung of the announce responsibility for one list's email Deliveries, as the run was started under it (``agent_policy.resolve``)."""
    from papyrus_content.agent_policy.resolve import effective

    def rung(list_id: str) -> str:
        return effective(run.policy, RESPONSIBILITY, {"channel": EMAIL, "kind": STORY_PUBLISHED, "list": list_id}).rung

    return rung


def announce_story(story: str, version: str, change: str, what: str = "", stage: str = "", environ: Mapping[str, str] | None = None, services: Services | None = None,
                   now: str | None = None) -> dict[str, Any]:
    """The procedure's work for one wake: re-read the Story and decide. Returns the run's output, with ``run_outcome`` and ``run_outcome_reason`` for the runner."""
    from papyrus_content.agent_gate.run_context import from_environment

    environment = os.environ if environ is None else environ
    run = from_environment(environment)
    if run is None or run.responsibility != RESPONSIBILITY:
        raise StoryWakeError('The announce agent runs only on an agent\'s wake, adopted as the responsibility "announce": it needs the policy the runner read for the run.')
    services = services or default_services(environment)
    if change == APPROVED or not story:
        return send_only(services, now)
    request = {"input": {"story": story, "version": version, "change": change, "what": what, "stage": stage or None}}
    x = XAnnouncer(services.x, services.announcements, run.policy) if services.x is not None else None
    also = (XAnnouncer(services.linkedin, services.announcements, run.policy),) if services.linkedin is not None else ()
    try:
        result = run_story_wake(request, services.state(), services.announcements, read_story=services.read_story, draft=services.draft,
                                policy_rung=policy_rung_of(run), account_id=services.account_id, now=now, x=x, also=also, edit_settings=services.edit_settings)
    except RecordError as error:
        raise StoryWakeError(str(error)) from error
    declared = result.declaration()
    checked = checked_announcements(services, story, result.outcome.announcement["id"] if result.outcome else None)   # before anything is sent: a half-finished correction is finished first
    sent = services.send_x(now) if services.send_x is not None else []
    emailed = services.send_email(now) if services.send_email is not None else []
    linked = services.send_linkedin(now) if services.send_linkedin is not None else []
    return {"story": story, "x_sent": [row["id"] for row in sent], "email_sent": [row["id"] for row in emailed], "linkedin_sent": [row["id"] for row in linked], "summary": result.reason + (" (" + "; ".join(result.notes) + ")" if result.notes else ""), "lists": list(result.list_ids), "notes": list(result.notes), "announcement": result.outcome.announcement["id"] if result.outcome else None,
            "created": bool(result.outcome and result.outcome.created), **({"invariants": checked} if checked else {}),
            writes.KEY: [*writes_of(result, [*sent, *emailed, *linked], story), *writes.invariant_writes(checked)], "run_outcome": declared.get(OUTCOME_KEY, "acted"), "run_outcome_reason": declared.get(REASON_KEY, "announced")}
