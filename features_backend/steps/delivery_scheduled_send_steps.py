"""The scheduled send of a Delivery, through the runner (features_backend/announcements/delivery-scheduled-send.feature, PPY-e2829f).

The site: its Delivery records with the words in memory, its schedule group and wake queue (schedule_fakes), Caducus's x channel with its guard (announcements.fakes), and the
runner over the site backend and agent policy of runner_reads_policy_steps. Each wake the timers put on the queue is handed to the runner as the queue would hand it; the runner's
gate decides, and the procedure it starts is the deliver_due step over these fakes. No network.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import agent_wakes, follow_up_timers as fu, procedure_runner as pr  # noqa: E402
from papyrus_content.agent_definitions import schedules  # noqa: E402
from papyrus_content.announcements import budget, edit_handlers, review_handlers, spend  # noqa: E402
from papyrus_content.announcements.attempts import AccountWorker, Attempts, Wait  # noqa: E402
from papyrus_content.list_cadence import story_wake  # noqa: E402
from papyrus_content.announcements.records import ATTEMPT_REFUSED, BUDGET_CYCLE, BUDGET_REACHED_CODE  # noqa: E402
from papyrus_content.announcements.deliver_due import DeliverServices, deliver_due_run  # noqa: E402
from papyrus_content.announcements.deliveries import Deliveries, Plan  # noqa: E402
from papyrus_content.announcements.delivery_timers import PROCEDURE_KEY, DeliveryTimers  # noqa: E402
from papyrus_content.announcements.fakes import FakeFunctions, FakeX, StoryRecordsBackend  # noqa: E402
from papyrus_content.announcements.guard import SpendGuard  # noqa: E402
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles  # noqa: E402
from papyrus_content.announcements.spend import SpendLedger  # noqa: E402
from papyrus_content.announcements.withdrawals import Withdrawals  # noqa: E402
from papyrus_content.announcements.x_channel import XChannel  # noqa: E402
from papyrus_content.announcements.x_runner import SpendControl, XRunner  # noqa: E402
from papyrus_content.announcements.link_guard import Resource, verify_delivery  # noqa: E402
from papyrus_content.announcements import public_paths  # noqa: E402
from papyrus_content.images.handlers import Caller, execute  # noqa: E402
from papyrus_content.spend_ledger_test import FakeLedgerTable  # noqa: E402
from schedule_fakes import ACCOUNT, ENDPOINT, REGION, TimerScheduler, WakeQueue, utc  # noqa: E402

SITE, ANNOUNCEMENT = "mom", "announcement-1"
TENANT, BUCKET = "alpha", "site-bucket"   # the tenant and bucket of runner_reads_policy_steps, where the runner reads the site's agent policy
SITE_ORIGIN = "https://machines.example"   # the site's public address, which the scheduled run verifies a Story link against
NOW = datetime(2026, 11, 22, 9, 0, tzinfo=timezone.utc)
WORDS = "A look at whether a system can keep a secret from itself.\n\nhttps://machines.example/s"
PRICES = {"createPost": 0.015, "createPostWithUrl": 0.2, "deletePost": 0.01, "readPost": 0.005, "asOf": "2026-11-12"}


class _Account:
    key = "CHANNELACCT#x#mom"


class _Price:
    def __init__(self, amount):
        self.amount = amount


def words(text: str) -> str:
    return text.replace("\\n", "\n")


def delivery(context) -> dict:
    return context.deliveries.get(context.delivery_id)


def x_runner(context) -> XRunner:
    channel = XChannel(context.x, budget_wait_until=lambda: budget.next_cycle_start(budget.cycle_start(NOW, 1), 1).isoformat() + "T00:00:00Z")
    return XRunner(context.deliveries, Withdrawals(context.deliveries, None, removers=lambda row: channel), channel, context.control,
                   link_guard=getattr(context, "link_guard", None))


def door(context) -> dict:
    """The announcements write door's handlers as the image service builds them, holding the site's timers."""
    original = edit_handlers._publication
    edit_handlers._publication = review_handlers._publication = lambda client: SITE   # the publication's key is read from the site's own record, which these specs do not build
    context.add_cleanup(setattr, edit_handlers, "_publication", original)
    context.add_cleanup(setattr, review_handlers, "_publication", original)
    return review_handlers.door_write_handlers(context.records, context.files, context.timers)


# --- the site ---------------------------------------------------------------------------------------------------------------------------------------


@given('X announcements are On for the account "{account}" with a budget of ${amount}')
def x_is_on(context, account, amount):
    context.records = StoryRecordsBackend()
    context.files = MemoryDeliveryFiles(context.records)
    context.functions = FakeFunctions(lambda: NOW.timestamp())
    context.functions.connected = {"connection": "connected", "accountId": account, "handle": f"@{account}_test"}
    context.functions.save({"mode": "on", "rules": [{"storyTypes": ["article"], "minStars": 5}], "budget": float(amount), "billingCycleDay": 1, "prices": PRICES,
                            "labelConfirmed": True}, "connected")
    context.ledger = SpendLedger(FakeLedgerTable(), "site")
    context.control = SpendControl(settings=context.functions, connection=context.functions.status, ledger=context.ledger, now=lambda: NOW)
    context.guard = SpendGuard(context.ledger, context.functions, lambda: NOW)
    context.x = FakeX()
    context.x.guard = context.guard


@given("the site's Deliveries set follow-up timers")
def deliveries_with_timers(context):
    names = schedules.names_for(SITE)
    context.queue = WakeQueue()
    context.scheduler = TimerScheduler(names.group, context.queue)
    # The wake's request is built as the site's own run builds it, from the environment the runner gave that run (its public address included).
    site = {"PAPYRUS_AGENT_PUBLICATION_ID": SITE, "PAPYRUS_AWS_ACCOUNT_ID": ACCOUNT, "AWS_REGION": REGION, "PAPYRUS_TENANT_ID": TENANT,
            "PAPYRUS_SITE_BUCKET": BUCKET, "SITE_ORIGIN": SITE_ORIGIN}
    timers, base = fu.site_follow_ups(site, appsync_endpoint=ENDPOINT, procedure_key=PROCEDURE_KEY, actor_label="Papyrus announcements",
                                      needed_for="a Delivery's release and lock times", client=context.scheduler)
    context.timers = DeliveryTimers(timers, base)
    context.deliveries = Deliveries(context.records, context.files, context.timers)
    context.run_ids = []


def draft(context, approval, drafted, lock, release):
    plan = Plan(channel="x", account_id="mom", approval=approval, approval_policy="publication default", text=getattr(context, "draft_words", WORDS), lock_at=lock, release_at=release)
    context.delivery_id = context.deliveries.create(ANNOUNCEMENT, plan, release_at=release, by="announce", now=drafted)["id"]


@given('an X Delivery drafted at "{drafted}" under "{approval}" review, released and locked at "{release}"')
def drafted_same_time(context, drafted, approval, release):
    draft(context, approval, drafted, release, release)


@given('an X Delivery drafted at "{drafted}" under "{approval}" review, locked at "{lock}" and released at "{release}"')
def drafted_with_lead(context, drafted, approval, lock, release):
    draft(context, approval, drafted, lock, release)


@given("the owner paused announcements")
def owner_paused(context):
    context.functions.manual_pause(True, "ryan")


@given("${amount} is already spent on X this cycle")
def already_spent(context, amount):
    context.guard.charged(_Account(), _Price(amount))


# --- people before the lock ---------------------------------------------------------------------------------------------------------------------------


def through_door(context, name, arguments, who):
    context.envelope = execute(name, arguments, Caller(kind="person", subject=who, is_admin=False), door(context))
    assert context.envelope["ok"], context.envelope


@when('the person "{who}" saves the words "{text}" over version {number:d} through the announcements write door at "{moment}"')
def person_edits(context, who, text, number, moment):
    original = edit_handlers.draft

    def at_moment(*args, **kwargs):   # the door's clock reads the moment of the scenario
        return original(*args, **{**kwargs, "now": moment})

    edit_handlers.EDIT_HANDLERS["announcements_draft"] = at_moment
    context.add_cleanup(edit_handlers.EDIT_HANDLERS.__setitem__, "announcements_draft", original)
    through_door(context, "announcements_draft", {"delivery": context.delivery_id, "replaces": number, "text": words(text)}, who)


@when('the person "{who}" changes the Delivery\'s review to "{approval}" through the announcements write door at "{moment}"')
def person_changes_review(context, who, approval, moment):
    through_door(context, "announcements_delivery_review_set", {"delivery": context.delivery_id, "approval": approval}, who)


@when('the person "{who}" releases the Delivery through the announcements write door at "{moment}"')
def person_releases(context, who, moment):
    through_door(context, "announcements_release", {"delivery": context.delivery_id}, who)


@when('the person "{who}" withdraws the Delivery at "{moment}"')
def person_withdraws(context, who, moment):
    door(context)   # the publication's key, as the door reads it
    # Withdrawing is the signed-in lane's, not the write door's: it holds no timers, so the Delivery's entry stays and its wake finds nothing to wait for.
    review_handlers.withdraw(context.records, {"delivery": context.delivery_id}, Caller(kind="person", subject=who, is_admin=False), None, files=context.files)


@when('the Delivery\'s release moves to "{release}" before the wake runs')
def release_moves(context, release):
    context.deliveries.move_release(delivery(context), release, by="ada", now="2026-11-22T09:59:00Z")


# --- time and the runner ------------------------------------------------------------------------------------------------------------------------------


def site_with_clean_copy_edit(context) -> None:
    patcher = patch("papyrus_content.announcements.x_delivery.copy_edit_for", lambda client: lambda row, posts: list(getattr(context, "copy_edit_problems", [])))
    patcher.start()
    context.add_cleanup(patcher.stop)


def run_wake(context, body: str, moment: str) -> None:
    """Hand one wake to the runner as the queue does; the procedure the gate starts is the deliver_due step over this site."""
    request = agent_wakes.request_from_event({"Records": [{"eventSource": agent_wakes.SQS_SOURCE, "body": body}]})
    send_x = x_runner(context).send_due
    if hasattr(context, "guard_fetches"):
        site_with_clean_copy_edit(context)
        # The real scheduled runner's deliver steps, with only its connection/ledger and public HTTPS reads replaced.
        # The run's environment is the one the runner builds from the wake (procedure_runner.child_environment): the site address comes only from the wake.
        child = pr.child_environment(request, None)
        send_x, _ = story_wake.deliver_steps(context.records, {"SITE_ORIGIN": child.get("SITE_ORIGIN", "")}, context.deliveries, None,
                                            lists=lambda: {}, functions=context.functions, **context.guard_fetches)
    services = DeliverServices(context.deliveries, send_x=send_x)

    def run(workdir, source_path, inputs, **_):
        context.executed.append(request["wakeKey"])
        return {"success": True, "output": deliver_due_run(services, inputs["deliveryId"], inputs["dueAt"], now=moment), "seconds": 1}

    policy = pr.policy_for(request, context.client, lambda: context.s3)
    context.result = pr.run_procedure_request(request, policy=policy, client=context.client, execute=run, seconds_available=900, environment={})
    context.run_ids.append(context.result["runId"])


def race_on_open(context, rival) -> None:
    """The first attempt to open on the Delivery loses the race: ``rival(row)`` is what another writer writes first."""
    original, raced = context.deliveries._change, []

    def change(row, changes, **kwargs):
        if "attempts" in changes and not raced:
            raced.append(row["id"])
            rival(context.deliveries.get(row["id"]))
        return original(row, changes, **kwargs)

    context.deliveries._change = change
    context.add_cleanup(setattr, context.deliveries, "_change", original)


@given("another writer changes the Delivery just as the run opens its attempt")
def another_writer(context):
    race_on_open(context, lambda row: context.deliveries._change(row, {"waitingFor": None}, by="ada", note="another writer", now="2026-11-22T10:00:00Z"))


@given("another run opens the Delivery's attempt just as this run opens its own")
def another_run(context):
    entry = {"number": 1, "at": "2026-11-22T10:00:00Z", "eventId": "delivery:other-run:a1", "outcome": "started", "by": "deliver", "version": 1}
    race_on_open(context, lambda row: context.deliveries._change(row, {"attempts": [entry], "state": "sending", "nextAttemptAt": None, "waitingFor": None},
                                                                by="deliver", note="attempt 1 started", now="2026-11-22T10:00:00Z"))


@then("the deliver run did not fail")
def run_did_not_fail(context):
    stored = last_run(context)
    assert stored["outcome"] != "failed" and stored.get("runStatus") == "completed", stored


@when('the time "{moment}" arrives and each wake reaches the runner')
def time_arrives(context, moment):
    context.scheduler.fire_until(utc(moment))
    while (message := context.queue.receive()) is not None:
        run_wake(context, message.body, moment)
        context.queue.delete(message)


@given('the Delivery links to "{url}"')
def delivery_link(context, url):
    context.draft_words = f"The story's verified finding.\n\n{url}"


@given("the site's sitemap lists \"{path}\" for Story \"{slug}\" and its page answers HTTP {status:d}")
def sitemap_and_page_status(context, path, slug, status):
    public_paths._cache.clear()
    origin = "https://machines.example"
    canonical = origin + path
    image_url = origin + "/assets/cover.jpg"
    page_body = f'<link rel="canonical" href="{canonical}"><meta property="og:image" content="{image_url}">'.encode()
    relation_index = "semanticRelationsBySubjectState"
    relation_key = f"announcement#{ANNOUNCEMENT}#current"
    original_list_by_index = context.records.list_by_index
    context.records.list_by_index = lambda index, partition, **kwargs: ([{"predicate": "announces", "objectLineageId": "story-lineage"}]
        if index == relation_index and partition == relation_key else original_list_by_index(index, partition, **kwargs))
    context.checks = []

    def read_page(url, allowed, limit):
        context.checks.append(url)
        return Resource(status, url, "text/html", page_body if status == 200 else b"")

    context.guard_fetches = dict(
        fetch_sitemap=lambda url: f"<urlset><url><loc>{canonical}</loc></url></urlset>",
        fetch_page=read_page,
        fetch_image=lambda url, allowed, limit: Resource(200, image_url, "image/jpeg", b"\xff\xd8\xfftest image"),
        story_loader=lambda *args, **kwargs: SimpleNamespace(slug=slug, path=f"/security/{slug}.html"),
    )
    context.link_guard = lambda row, text: verify_delivery(context.records, row, text, site_origin=origin, **context.guard_fetches)
    context.add_cleanup(setattr, spend, "ledger_from_environment", spend.ledger_from_environment)
    context.add_cleanup(setattr, story_wake, "remote_broadcaster", story_wake.remote_broadcaster)
    spend.ledger_from_environment = lambda environ: context.ledger
    story_wake.remote_broadcaster = lambda environ: context.x


@given('its timer fired at "{moment}" and the wake waits on the queue')
def timer_fired(context, moment):
    context.scheduler.fire_until(utc(moment))
    assert len(context.queue.messages) == 1


@when('the wake on the queue reaches the runner at "{moment}"')
def queued_wake_runs(context, moment):
    message = context.queue.receive()
    run_wake(context, message.body, moment)
    context.queue.delete(message)


@when("the hygiene agent sends the Delivery's wake again with its timer's key")
def resent(context):
    request = context.timers.wake_request(delivery(context))
    assert request["wakeKey"] == fu.follow_up_key("deliver", context.delivery_id, delivery(context)["dueAt"])
    run_wake(context, agent_wakes.message_body(request), "2026-11-22T12:00:00Z")


@when("Caducus runs its x queue and the deliver side reads what it recorded")
def caducus_runs(context):
    for event in list(context.x.events):
        if context.x.deliveries[event]["status"] == "queued":
            context.x.deliver(event)
    x_runner(context).settle(context.delivery_id, now="2026-11-22T10:01:00Z")


# --- what came of it ----------------------------------------------------------------------------------------------------------------------------------


def last_run(context) -> dict:
    return context.client.records[context.run_ids[-1]]


@then('the deliver run was acted with the reason "{reason}" and names no responsibility and no rung')
def run_acted(context, reason):
    stored = last_run(context)
    assert (stored["outcome"], stored["outcomeReason"]) == ("acted", reason), stored
    assert not any(stored.get(key) for key in ("responsibility", "rung", "policyVersion", "automationId")), stored


@then('the deliver run asked a person with the reason "{reason}"')
def run_asked(context, reason):
    stored = last_run(context)
    assert (stored["outcome"], stored["outcomeReason"]) == ("asked", reason), stored


@then('the deliver run says nothing to do with the reason "{reason}"')
def run_nothing(context, reason):
    stored = last_run(context)
    assert (stored["outcome"], stored["outcomeReason"]) == ("nothing", reason), stored


@then('the Delivery\'s timer is set for "{moment}"')
def one_entry(context, moment):
    (entry,) = context.scheduler.entries.values()
    assert TimerScheduler.at_of(entry) == utc(moment), entry["ScheduleExpression"]


@then("the Delivery has no timer")
def no_entry(context):
    assert context.scheduler.entries == {}, list(context.scheduler.entries.values())


@then('the Delivery was approved by the policy at "{moment}" and locked with version {number:d}')
def approved_by_policy(context, moment, number):
    row = delivery(context)
    assert (row["approvedBy"], row["approvedAt"], row["lockedAt"], int(row["lockedVersion"])) == ("system", moment, moment, number), row


@then("Caducus was handed the drafted words")
def handed_drafted(context):
    assert [event["text"] for event in context.x.events.values()] == [WORDS], context.x.events


@then('Caducus was handed the words "{text}"')
def handed_words(context, text):
    assert [event["text"] for event in context.x.events.values()] == [words(text)], context.x.events


@then("Caducus was handed nothing")
def handed_nothing(context):
    assert context.x.events == {}, context.x.events


@given('the copy edit holds the words with the problem "{problem}"')
def copy_edit_holds(context, problem):
    context.copy_edit_problems = [problem]


@then("the Delivery is held by the copy edit")
def held_by_the_copy_edit(context):
    row = delivery(context)
    assert row["state"] == "blocked" and str(row.get("blockedReason") or "").startswith("copy edit found problems"), row
    assert len(json.loads(row["attempts"]) if isinstance(row["attempts"], str) else row["attempts"]) == 1, row


@then("the Delivery is ready and approved and has a time for its next attempt")
def ready_approved_and_due(context):
    row = delivery(context)
    assert row["state"] == "ready" and row.get("approvedVersion") == row["version"] and row.get("nextAttemptAt") and row.get("dueAt") == row["nextAttemptAt"], row


@then('the Delivery is "{state}"')
def delivery_state(context, state):
    assert delivery(context)["state"] == state, delivery(context)


@then('the Delivery is still due at "{moment}"')
def still_due(context, moment):
    row = delivery(context)
    assert row["dueAt"] == moment and row["state"] == "ready" and not row.get("lockedAt"), row


@then("exactly one flag is open for the Delivery")
def one_flag(context):
    flags = [row for row in context.records.rows("ReviewRequest") if row.get("mode") == "flag" and json.loads(row["subject"])["id"] == context.delivery_id]
    assert len(context.records.rows("ReviewRequest")) == 1 and len(flags) == 1, context.records.rows("ReviewRequest")


@then('the Delivery is blocked with the reason "{reason}"')
def blocked(context, reason):
    row = delivery(context)
    assert (row["state"], row.get("blockedReason")) == ("blocked", reason), row


@then("the Delivery is blocked because its post URL is not the canonical Story URL")
def stale_link_blocked(context):
    row = delivery(context)
    assert row["state"] == "blocked" and "not the Story's canonical published URL" in row["blockedReason"], row
    assert len(context.records.rows("ReviewRequest")) == 1


@then("the Delivery is blocked because its published page answered HTTP 404")
def missing_page_blocked(context):
    row = delivery(context)
    assert row["state"] == "blocked" and "HTTP 404" in row["blockedReason"], row
    assert len(context.records.rows("ReviewRequest")) == 1


@then("the Delivery is sending")
def delivery_is_sending(context):
    assert delivery(context)["state"] == "sending", delivery(context)


@then("nothing was posted to X")
def nothing_posted(context):
    assert all(entry["status"] != "sent" for entry in context.x.deliveries.values()), context.x.deliveries


@then("announcements are paused because the budget was reached")
def paused_for_budget(context):
    settings = context.control.current()
    assert settings["paused"] and settings["pauseKind"] == "budget", settings


@then("Caducus was handed the canonical Story URL")
def handed_canonical_url(context):
    events = list(context.x.events.values())
    assert len(events) == 1, context.x.events
    assert events[0]["url"] == "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement", events

@when("a sender opens a locked attempt but stops before handing it over")
def interrupted_before_handoff(context):
    Attempts(context.deliveries, context.ledger).open(context.delivery_id, by="deliver", now="2026-11-22T10:00:00Z")


@when("the sender settles the attempt")
def settle_attempt(context):
    x_runner(context).settle(context.delivery_id, now="2026-11-22T10:01:00Z")


@when("a pre-lock edit switches to the stale security link between the run's first read and the attempt lock")
def race_with_edit(context):
    original = AccountWorker._mine

    def edit_before_mine(worker, delivery_id):
        person_edits(context, "ada", "Updated words.\n\n" + context.draft_words.split("\n\n", 1)[-1].replace("/articles/", "/security/").replace("/?", ".html?"),
                     1, "2026-11-22T09:59:59Z")
        return original(worker, delivery_id)

    context.add_cleanup(setattr, AccountWorker, "_mine", original)
    AccountWorker._mine = edit_before_mine
    x_runner(context).send(context.delivery_id, now="2026-11-22T10:00:00Z")


@then("the attempt is locked to the second version")
def locked_to_v2(context):
    assert delivery(context)["lockedVersion"] == 2, delivery(context)


@then("the published page was checked exactly once")
def checked_once(context):
    assert len(context.checks) == 1, context.checks


@given("a previous attempt was refused by the budget with a new attempt due an hour later")
def budget_wait(context):
    worker = Attempts(context.deliveries, context.ledger)
    _, entry = worker.open(context.delivery_id, by="deliver", now="2026-11-22T10:00:00Z")
    worker.close(context.delivery_id, entry["number"], ATTEMPT_REFUSED, by="deliver", now="2026-11-22T10:00:00Z",
                 code=BUDGET_REACHED_CODE, wait=Wait(BUDGET_CYCLE, "2026-11-22T11:00:00Z"))
