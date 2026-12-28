"""The walkthroughs of the newsletter use cases (features_backend/announcements/walkthrough-*.feature, PPY-00817a; docs/design/always-on-agents-architecture.md, section 15).

One newsroom with one clock. The clock moves on and everything due in between happens in order, through the functions the site runs: the list's schedule entry wakes the assembler
(``assembler.assemble_issue``), a Story going live wakes the assembler and the announce agent (``story_wake.announce_story``), and a Delivery's follow-up timer wakes the engine's
``deliver_due`` run. An email goes the way it goes on a site (``list_cadence.story_wake.deliver_steps``): the run asks the site's broadcast function, which checks its own record and hands the
attempt to Caducus, and the site's flush function closes the send from Caducus's record each minute. The records are the real Announcement, Delivery, Story and relation code over the in-memory backend; readers, consent, suppression, fan-out and the themed
email are the real Caducus and notifications code. Fakes stand only at the provider's edge: the mailer records what it is given, and the public page of a sent issue is recorded
and not projected. What differs between the walkthroughs is the lists table and the rung, which is the point."""
from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import publishing, run_outcomes, today  # noqa: E402
from papyrus_content.agent_gate.run_context import to_environment  # noqa: E402
from papyrus_content.agent_policy.resolve import PolicyState  # noqa: E402
from papyrus_content.announcements import corrections, issue_story, records  # noqa: E402
from papyrus_content.announcements.assembly import Assembly  # noqa: E402
from papyrus_content.announcements.decisions import Announcements  # noqa: E402
from papyrus_content.announcements.deliver_due import DeliverServices, deliver_due_run  # noqa: E402
from papyrus_content.announcements.deliveries import Deliveries  # noqa: E402
from papyrus_content.announcements.eligibility import load_story  # noqa: E402
from papyrus_content.announcements.email_delivery import send_due_email  # noqa: E402
from papyrus_content.announcements.fakes import StoryRecordsBackend, story_documents  # noqa: E402
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles  # noqa: E402
from papyrus_content.announcements.remote_broadcaster import function_name_for  # noqa: E402
from papyrus_content.announcements.remote_email import site_email  # noqa: E402
from papyrus_content.list_cadence import assembler, story_wake  # noqa: E402
from papyrus_content.list_cadence.alert_text import alert_drafter, alert_facts  # noqa: E402
from papyrus_content.list_cadence.period import next_period_start  # noqa: E402
from papyrus_content.list_cadence.quiet_hours import latest_quiet_end  # noqa: E402
from papyrus_content.list_cadence.settings import PERIODIC, validate_document  # noqa: E402
from papyrus_content.list_cadence.store import ListState  # noqa: E402
from papyrus_content.notifications import email_handover  # noqa: E402
from papyrus_content.notifications.handler import broadcast_with, flush_with  # noqa: E402
from papyrus_content.notifications.notifications_test import Site  # noqa: E402
from papyrus_content.story_address import from_environment  # noqa: E402

RULE = {"sections": [], "types": ["article", "post"], "tags": [], "minStars": 3}


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _words(moment: datetime) -> str:
    return records.utc(moment)


class _Timers:
    """The Deliveries' follow-up timers: one for each Delivery, at its earliest pending time (``delivery_timers.DeliveryTimers.sync``)."""

    def __init__(self):
        self.due: dict[str, str] = {}

    def sync(self, row):
        if row.get("dueAt"):
            self.due[row["id"]] = row["dueAt"]
        else:
            self.due.pop(row["id"], None)


class _TodayClient:
    """What Today reads: the runs of the day and the announcement records by index."""

    tenant_id = None

    def __init__(self, backend, runs):
        self.backend, self.runs = backend, runs

    def list_by_index(self, index, key, *, sort_condition=None, **options):
        if index == "procedureRunsByStatus":
            low, high = (sort_condition or {}).get("between", ("", "~"))
            return [dict(run) for run in self.runs if run["runStatus"] == key and low <= run["requestedAt"] <= high]
        return [] if index == "procedureRunsByAttention" else self.backend.list_by_index(index, key, sort_condition=sort_condition, **options)

    def list_schedule(self, state, start=None, end=None):
        return []

    def list_tenant_rows(self, model, fields, **_):
        return []


@contextmanager
def frozen(moment: datetime):
    """The hour the site's function reads from its own clock."""
    original, email_handover.now_iso = email_handover.now_iso, lambda: _words(moment)
    try:
        yield
    finally:
        email_handover.now_iso = original


class Newsroom:
    def __init__(self, name: str, moment: str, lists: dict, rung: str):
        self.name, self.now, self.rung = name, _utc(moment), rung
        self.origin = f"https://{name}.example.test"
        self.lists = validate_document({"schemaVersion": 1, "lists": lists})["lists"]
        self.backend, self.timers = StoryRecordsBackend(), _Timers()
        self.backend.tenant_id = None
        self.deliveries = Deliveries(self.backend, MemoryDeliveryFiles(self.backend), timers=self.timers, documents=story_documents(self.backend))
        self.announcements = Announcements(self.backend, self.deliveries)
        self.site = Site(name, readers=0, lists=tuple({"id": list_id, "name": entry["name"], "description": "", "rule": {}, "approval": "admin"} for list_id, entry in self.lists.items()))
        self.runs, self.history, self.published, self.mailer_down = [], [], [], False
        self.set_clock(self.now)

    # --- the clock --------------------------------------------------------------------------------------------------------------------------

    def set_clock(self, moment: datetime) -> None:
        self.now = self.site.clock.now = moment

    def moves_to(self, until: datetime) -> None:
        """Everything due up to ``until``, in the order it is due. At one moment the list's own tick comes before the Delivery's timer: the harder order, since the tick opens the next
        issue while this one is still about to go."""
        while True:
            ticks = [(next_period_start(entry, self.now), 0, list_id) for list_id, entry in self.lists.items() if entry["cadence"] in PERIODIC]
            timers = [(max(_utc(at), self.now), 1, delivery) for delivery, at in self.timers.due.items() if (delivery, at) not in self.history]
            coming = [event for event in ticks + timers if event[0] <= until]
            if not coming:
                break
            at, kind, subject = min(coming)
            self.set_clock(at)
            if kind == 0:
                self.assembler_wakes()
                for delivery, due in [(delivery, due) for delivery, due in self.timers.due.items() if _utc(due) <= at and (delivery, due) not in self.history]:
                    self.timer_fires(delivery, due)
            else:
                self.timer_fires(subject, self.timers.due[subject])
        self.set_clock(until)

    # --- the runs ---------------------------------------------------------------------------------------------------------------------------

    def _ran(self, responsibility: str, output: dict) -> None:
        finished = run_outcomes.finished_outcome(True, {key: output[key] for key in (run_outcomes.OUTCOME_KEY, run_outcomes.REASON_KEY) if key in output}, None)
        at = self.now.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        self.runs.append({"id": f"run-{len(self.runs) + 1}", "procedureKey": responsibility, "runStatus": finished["runStatus"], "outcome": finished["outcome"], "outcomeReason": finished["outcomeReason"],
                          "responsibility": responsibility, "automationId": responsibility, "requestedAt": at, "finishedAt": at, "costUsd": 0.0, "output": output})

    def _environment(self, responsibility: str) -> dict:
        policy = PolicyState(1, {"schemaVersion": 1, "agents": {responsibility: {"rung": self.rung}, "announce": {"rung": self.rung}}})
        return {**to_environment("run", responsibility, policy, None), "SITE_ORIGIN": self.origin, "SITE_URLS_JSON": '{"style": "clean"}'}

    def _state(self) -> ListState:
        return ListState(1, {"schemaVersion": 1, "lists": self.lists})

    def assembler_wakes(self) -> None:
        settings = type("Settings", (), {"read": lambda _self, _tenant: self._state()})()
        environment = self._environment("newsletter")
        services = assembler.services_for(self.backend, environment, settings=settings, tenant=self.name, deliveries=self.deliveries, edit_settings=lambda: {})
        self._ran("newsletter", assembler.assemble_issue(environ=environment, services=services, now=_words(self.now)))

    def announcer_wakes(self, story: str = "", change: str = story_wake.APPROVED) -> None:
        environment = self._environment("announce")
        services = story_wake.Services(
            state=self._state, announcements=self.announcements, account_id=self.name, read_story=lambda lineage: story_wake.read_candidate(self.backend, lineage),
            draft=alert_drafter(lambda lineage: load_story(self.backend, lineage, addresses=from_environment(environment)), lambda: self.origin), send_email=self.sends_due)
        self._ran("announce", story_wake.announce_story(story, f"{story}-v1", change, stage="published", environ=environment, services=services, now=_words(self.now)))
        self.caducus_works()

    def timer_fires(self, delivery: str, due: str) -> None:
        self.history.append((delivery, due))
        self._ran("deliver_due", deliver_due_run(DeliverServices(self.deliveries, send_email=self.sends_due), delivery, due, now=_words(self.now)))
        self.caducus_works()

    def sends_due(self, now):
        return send_due_email(self.deliveries, self.channel, now, quiet_until=lambda row, at: latest_quiet_end(self.lists, row.get("audience") or (), at))

    def channel(self):
        """The runner's email channel: the site's broadcast function behind the JSON a Lambda call carries, over the site's own Delivery records."""
        channel = site_email(function_name_for(self.name), lambda: self.lists, alert_facts, self.broadcast_function)
        channel.clock = self.site.clock
        return channel

    def broadcast_function(self, name: str, payload: dict) -> dict:
        assert name == function_name_for(self.name), name
        with frozen(self.now):
            return json.loads(json.dumps(broadcast_with(self.site.runtime, json.loads(json.dumps(payload)), lambda: self.deliveries)))

    def caducus_works(self) -> None:
        """The site's email function works through its queue, and its flush function, which runs each minute, settles each Delivery whose record at Caducus changed."""
        self.site.play_queue()
        with self._pages_recorded():
            flush_with(self.site.runtime, lambda: self.deliveries, now=_words(self.now))

    @contextmanager
    def _pages_recorded(self):
        def record(client, item_id, **kwargs):
            self.published.append((item_id, kwargs.get("approved_by")))
            client.update_record("Item", {"id": item_id, "stage": "published", "status": "published"})

        original, publishing.publish_item = publishing.publish_item, record
        try:
            yield
        finally:
            publishing.publish_item = original

    # --- the issue ---------------------------------------------------------------------------------------------------------------------------

    def delivery(self, key: str) -> dict:
        found = [row for row in self.backend.rows("Delivery") if row["announcementId"] == records.announcement_id(key)]
        assert found, f"there is no issue {key}: {[row['dedupeKey'] for row in self.backend.rows('AnnouncementDecision')]}"
        return dict(self.deliveries.get(max(found, key=lambda row: int(row["generation"]))["id"]))

    def document(self, key: str) -> tuple[Assembly, str]:
        """The issue's working document: the issue Story of a Story list, the Delivery's own words of any other."""
        row = self.delivery(key)
        lineage = issue_story.working_story_of(row)
        return (Assembly(versions=self.deliveries.documents), lineage) if lineage else (Assembly(self.deliveries), row["id"])

    def held(self, key: str) -> list[str]:
        assembly, document = self.document(key)
        return [slot["story"] for slot in assembly.slots(document)]

    def mail(self) -> list[dict]:
        return [call for call in self.site.mailer.calls if "Confirm" not in call["subject"]]


# --- the newsroom and its readers ---------------------------------------------------------------------------------------------------------------------


@given('the newsroom "{name}" at "{moment}", whose lists work at the rung "{rung}"')
def newsroom(context, name, moment, rung):
    lists = {}
    for row in context.table:
        entry = {"name": row["name"], "cadence": row["cadence"], "rule": dict(RULE), "workingDocument": row["working document"], "template": "roundup", "agent": "assembler", "rung": rung}
        if row["cadence"] in PERIODIC:
            day, _, time = row["sent"].rpartition(" ")
            entry.update(sendAt={"time": time, **({"day": day} if day else {})}, timeZone="America/New_York")
        if row["working document"] == "story":
            entry["issueType"] = "roundup_issue"
        lists[row["list"]] = entry
    context.newsroom = Newsroom(name, moment, lists, rung)


@given('the readers "{names}" confirmed the list "{list_id}"')
@when('the readers "{names}" confirmed the list "{list_id}"')
def readers(context, names, list_id):
    for name in names.split(", "):
        context.newsroom.site.join(f"{name}@example.test", [list_id])


@given('the reader "{name}" complained about an earlier message')
def complained(context, name):
    audience = context.newsroom.site.runtime.audience
    assert audience.provider_event(audience._keys.recipient(f"{name}@example.test"), "complained") == "suppressed"


# --- what happens -------------------------------------------------------------------------------------------------------------------------------------


@given('the Story "{story}" goes live with {stars:d} stars at "{moment}"')
@when('the Story "{story}" goes live with {stars:d} stars at "{moment}"')
def goes_live(context, story, stars, moment):
    room = context.newsroom
    room.moves_to(_utc(moment))
    title = story.replace("-", " ").capitalize()
    room.backend.add_story(story, stars=stars, title=title, deck=f"What we know about {story.replace('-', ' ')}.", body=f"{title} in full.", published_at=moment, rated_at=moment)
    room.backend.rate(story, stars, by="ellie", at=moment)
    room.backend.items[f"{story}-v1"]["updatedAt"] = moment
    room.assembler_wakes()
    room.announcer_wakes(story, story_wake.CHANGE_STAGE_ENTERED)


@given('the clock moves on to "{moment}"')
@when('the clock moves on to "{moment}"')
def moves_on(context, moment):
    context.newsroom.moves_to(_utc(moment))


@given('"{who}" approves the issue "{key}"')
@when('"{who}" approves the issue "{key}"')
def approves(context, who, key):
    room = context.newsroom
    row, now = room.delivery(key), _words(room.now)
    if issue_story.working_story_of(row):
        issue_story.approve(room.deliveries, room.deliveries.documents, row["id"], by=who, now=now)
    else:
        room.deliveries.approve(row, version=int(row["version"]), by=who, now=now)
    room.announcer_wakes()   # the Delivery change feed wakes the announce agent for an approval: it sends what is due and decides nothing


@when('the editor "{who}" writes the entry of "{story}" in "{key}" as "{words}"')
def writes_entry(context, who, story, key, words):
    room = context.newsroom
    assembly, document = room.document(key)
    url = next(slot["url"] for slot in assembly.slots(document) if slot["story"] == story)
    assembly.rewrite(document, story, f"[{words}]({url})", replaces=int(assembly.versions.row(document)["version"]), by=who, url=url, now=_words(room.now))


@when('the editor "{who}" takes "{story}" out of "{key}" because "{reason}"')
def takes_out(context, who, story, key, reason):
    room = context.newsroom
    assembly, document = room.document(key)
    assembly.drop(document, story, replaces=int(assembly.versions.row(document)["version"]), by=who, reason=reason, now=_words(room.now))


@when('"{who}" stops the issue "{key}"')
def stops(context, who, key):
    room = context.newsroom
    room.announcements.cancel(room.announcements.by_dedupe_key(key), by=who, now=_words(room.now))


@when('"{who}" corrects the email of "{key}", saying "{words}"')
def corrects(context, who, key, words):
    room = context.newsroom
    old, now = room.delivery(key), _words(room.now)
    room.corrected = corrections.correct(room.deliveries, old, words, [{"name": "words", "passed": True}], by=who, drafted_by=who, now=now)


@when('"{who}" corrects the email of "{key}", saying the Story\'s title is "{title}"')
def corrects_alert(context, who, key, title):
    """A message about one Story keeps its shape: the title as a link, the words and the way to the page."""
    room = context.newsroom
    url = f"{room.origin}/{key.split(':', 1)[1]}"
    corrects(context, who, key, f"## [Correction: {title}]({url})\n\nThe first message had the title wrong.\n\n[Read it]({url})\n")


@when("every wake so far is delivered again")
def delivered_again(context):
    room = context.newsroom
    for delivery, due in list(room.history):
        room.timer_fires(delivery, due)
    room.assembler_wakes()
    for story in [row["lineageId"] for row in list(room.backend.items.values()) if row["type"] != "roundup_issue"]:
        room.announcer_wakes(story, story_wake.CHANGE_STAGE_ENTERED)


# --- what the newsroom and the readers see ------------------------------------------------------------------------------------------------------------


@given('the issue "{key}" holds "{stories}"')
@then('the issue "{key}" holds "{stories}"')
def holds(context, key, stories):
    assert context.newsroom.held(key) == stories.split(", "), context.newsroom.held(key)


@then('there is no issue "{key}"')
def no_issue(context, key):
    assert context.newsroom.announcements.by_dedupe_key(key) is None


@then('the issue "{key}" is a draft Story on the board')
def on_board(context, key):
    head = next(row for row in context.newsroom.backend.items.values() if row["lineageId"] == issue_story.issue_lineage(key) and row["versionState"] in ("current", "draft"))
    assert head["type"] == "roundup_issue" and head["stage"] != "published", head


@then('the issue "{key}" has no Story on the board')
def not_on_board(context, key):
    assert not [row for row in context.newsroom.backend.items.values() if row["type"] == "roundup_issue"]


@then('the page of the issue "{key}" is published once, on the approval of "{who}"')
def page_published(context, key, who):
    published = context.newsroom.published
    assert len(published) == 1 and published[0][0].startswith(issue_story.issue_lineage(key)) and published[0][1] == who, published


@then("nobody was mailed")
def nobody_mailed(context):
    assert context.newsroom.mail() == [], [(call["to"], call["subject"]) for call in context.newsroom.mail()]


@then('the readers "{names}" were each mailed "{subjects}" and nothing else')
def each_mailed(context, names, subjects):
    room = context.newsroom
    got = {}
    for call in room.mail():
        got.setdefault(call["to"].split("@")[0], []).append(call["subject"])
    assert got == {name: subjects.split("; ") for name in names.split(", ")}, got


@then('the last email says "{words}"')
def last_says(context, words):
    assert words.lower() in context.newsroom.mail()[-1]["text"].lower(), context.newsroom.mail()[-1]["text"]


@then('the last email does not say "{words}"')
def last_does_not_say(context, words):
    assert words.lower() not in context.newsroom.mail()[-1]["text"].lower(), context.newsroom.mail()[-1]["text"]


@then('the issue "{key}" is cancelled because "{reason}"')
def cancelled(context, key, reason):
    row = context.newsroom.announcements.by_dedupe_key(key)
    assert row["state"] == "cancelled" and records.json_list(row["history"])[-1]["note"] == reason, row
    assert context.newsroom.delivery(key)["state"] == "withdrawn"


@then('the issue "{key}" was approved by "{who}" at its lock time')
def approved_by(context, key, who):
    row = context.newsroom.delivery(key)
    assert row["approvedBy"] == who and row["lockedVersion"] == row["approvedVersion"] and row["lockedAt"] == row["lockAt"], row


@then("the first email is superseded by the correction, and stays sent to its readers")
def superseded(context):
    room = context.newsroom
    old = room.deliveries.get(room.corrected["supersedesId"]) if room.corrected.get("supersedesId") else next(
        row for row in room.backend.rows("Delivery") if row["announcementId"] == room.corrected["announcementId"] and int(row["generation"]) == int(room.corrected["generation"]) - 1)
    assert old["state"] == "superseded" and records.attempt_log(old)[-1]["outcome"] == "sent", old


# --- Today --------------------------------------------------------------------------------------------------------------------------------------------


def _today(context, day):
    room = context.newsroom
    return today.today_overview(_TodayClient(room.backend, room.runs), day=day, time_zone="America/New_York", now=room.now.astimezone(timezone.utc) + timedelta(seconds=1))


@then('Today for "{day}" says "{line}"')
def today_says(context, day, line):
    shown = today.render(_today(context, day))
    assert any(line in text for text in shown), "\n".join(shown)


@then('Today for "{day}" shows no send')
def today_no_send(context, day):
    assert _today(context, day)["sends"] == [], _today(context, day)["sends"]


@then('Today for "{day}" has the issue "{key}" Overdue, waiting for a person\'s approval, with one flag')
def today_overdue(context, day, key):
    room = context.newsroom
    delivery = room.delivery(key)["id"]
    (entry,) = [entry for entry in _today(context, day)["overdue"] if entry["id"] == delivery]
    flags = [row for row in room.backend.rows("ReviewRequest") if delivery in str(row.get("subject")) and row.get("state") == "open" and "has no picture" not in str(row.get("reason"))]
    assert entry["awaitingPerson"] and "waiting for a person's approval" in entry["shown"] and len(flags) == 1, (entry, flags)
