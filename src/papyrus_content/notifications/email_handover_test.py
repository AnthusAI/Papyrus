"""The site's side of an email Delivery's send, piece by piece. The whole path is features_backend/announcements/newsletter-send-path.feature."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from botocore.exceptions import ClientError, ConnectTimeoutError, ReadTimeoutError

from papyrus_content.announcements.attempts import Attempts, HandoffBlocked
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.fakes import StoryRecordsBackend, story_documents
from papyrus_content.announcements.records import HARD, NONE, READY, SENT, attempt_log
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.announcements.remote_broadcaster import function_name_for
from papyrus_content.announcements.remote_email import site_email as remote_site_email
from papyrus_content.graphql_authoring import GET_DEFINITIONS, INDEX_DEFINITIONS
from papyrus_content.list_cadence.alert_text import alert_facts
from papyrus_content.notifications import email_handover
from papyrus_content.notifications.handler import broadcast_with, flush_with
from papyrus_content.notifications.notifications_test import Site
from papyrus_content.notifications.sending import OutcomeUnknown, SiteMailer
from papyrus_content.tenancy import tenant_scoped_index

REPO_ROOT = Path(__file__).resolve().parents[3]
NOW, RELEASE = "2026-11-23T09:05:00Z", "2026-11-23T09:00:00Z"
STORY_URL = "https://alpha.example.test/news/agents"
WEEKLY = {"weekly": {"name": "The weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "template": "roundup"}}


class Room:
    """A site, its records, and one weekly issue whose attempt is open."""

    def __init__(self, *, approval: str = HARD, approved_by: str | None = "ryan"):
        self.backend = StoryRecordsBackend()
        self.backend.add_story("agents", stars=4, title="Agents", deck="d", body="b", published_at="2026-11-17T15:00:00Z", rated_at="2026-11-17T15:00:00Z")
        self.deliveries = Deliveries(self.backend, MemoryDeliveryFiles(self.backend), documents=story_documents(self.backend))
        self.site = Site(readers=0, lists=({"id": "weekly", "name": "The weekly", "description": "", "rule": {}, "approval": "admin"},))
        self.rt = self.site.runtime
        plan = Plan(channel="email", account_id="alpha", approval=approval, approval_policy="test", text=f"[Agents]({STORY_URL}) words", audience=["weekly"], state=READY)
        announcement = Announcements(self.backend, self.deliveries).announce(dedupe_key="roundup:weekly:2026-W48", kind="roundup", plans=[plan], stories=(), created_by="assembler", trigger="test", release_at=RELEASE,
                                                                           now="2026-11-17T15:00:00Z", stories_optional=True)
        self.id = announcement.deliveries[0]["id"]
        row = self.deliveries.get(self.id)
        head = {**json.loads(row["versions"])[-1], "stories": {STORY_URL: "agents"}} if isinstance(row["versions"], str) else {**row["versions"][-1], "stories": {STORY_URL: "agents"}}
        row = self.deliveries._change(row, {"versions": [head]}, by="test", note="slots", now=NOW)
        if approved_by:
            self.deliveries.approve(row, version=1, by=approved_by, now=NOW)

    def open(self):
        return Attempts(self.deliveries).open(self.id, by="deliver", now=NOW)

    def event(self, entry, **changes):
        channel = remote_site_email(function_name_for("alpha"), lambda: WEEKLY, alert_facts, lambda name, payload: broadcast_with(self.rt, payload, lambda: self.deliveries))
        row = self.deliveries.get(self.id)
        return {**channel.event_of(row, self.deliveries.sent_text(row), entry["eventId"]), **changes}

    def submit(self, event, *, revision=1, now=NOW, sleep=lambda seconds: None):
        email_handover.submit(self.rt, self.deliveries, self.id, revision, event, now=now, sleep=sleep)


def test_an_open_approved_attempt_is_queued_once_however_often_it_is_handed_over():
    room = Room()
    _, entry = room.open()
    for _ in range(3):
        room.submit(room.event(entry))
    assert [body["fanout"] for _, body in room.site.queues.sent] == [entry["eventId"]]


@pytest.mark.parametrize("changes, reason", [
    ({"lists": ["weekly", "weekly"]}, "own lists"), ({"site": "beta"}, "not this site's"), ({"kind": "story.announce"}, "not this site's"),
])
def test_an_event_that_is_not_the_deliverys_is_refused(changes, reason):
    room = Room()
    _, entry = room.open()
    with pytest.raises(HandoffBlocked, match=reason):
        room.submit(room.event(entry, **changes))
    assert room.site.queues.sent == [] and room.rt.marks.waiting() == []


def test_an_event_for_another_delivery_or_an_attempt_that_is_not_open_is_refused():
    room = Room()
    _, entry = room.open()
    with pytest.raises(HandoffBlocked, match="names another Delivery"):
        room.submit(room.event(entry, eventId="delivery:other:a1"))
    with pytest.raises(HandoffBlocked, match="not open"):
        room.submit(room.event(entry, eventId=f"delivery:{room.id}:a2"))
    assert room.site.queues.sent == []


def test_an_issue_under_review_needs_a_person_and_its_release_time():
    room = Room(approved_by="system")
    _, entry = room.open()
    with pytest.raises(HandoffBlocked, match="no person approved it"):
        room.submit(room.event(entry))
    early = Room()
    _, entry = early.open()
    with pytest.raises(HandoffBlocked, match="release time has not come"):
        early.submit(early.event(entry), now="2026-11-23T08:00:00Z")
    assert room.site.queues.sent == early.site.queues.sent == []


def test_a_read_that_lags_the_runners_write_is_repeated_and_then_given_up_in_words():
    room = Room()
    written, entry = room.open()
    waited = []
    with pytest.raises(HandoffBlocked, match="could not read the attempt"):
        room.submit(room.event(entry), revision=int(written["revision"]) + 1, sleep=waited.append)
    assert len(waited) == email_handover.READS - 1 and room.site.queues.sent == []
    room.submit(room.event(entry), revision=int(written["revision"]))
    assert len(room.site.queues.sent) == 1


def test_an_email_a_list_sends_by_policy_goes_and_one_a_person_let_go_needs_that_person():
    policy = Room(approval=NONE, approved_by=None)
    _, entry = policy.open()
    policy.submit(policy.event(entry))
    assert len(policy.site.queues.sent) == 1
    row = {"channel": "email", "approval": NONE, "approvalPolicy": "set for this Delivery by ryan"}
    assert Deliveries.released_by_person(row) and not Deliveries.released_by_person({**row, "approvalPolicy": "list weekly"}) and not Deliveries.released_by_person({**row, "channel": "x"})


def test_an_audience_of_several_pages_is_finished_only_after_the_last_one():
    room = Room()
    room.site.store.page_size = 1
    room.site.clock.now = room.site.clock.now.replace(year=2026, month=11, day=1)
    for name in ("ann", "bo", "cy"):
        room.site.join(f"{name}@example.test", ["weekly"])
    room.site.mailer.calls.clear()
    _, entry = room.open()
    assert room.rt.pages.finished(entry["eventId"]) is None
    room.submit(room.event(entry))
    seen, original = [], room.rt.router.fan_out_page

    def page(body):
        seen.append(email_handover.site_email(room.rt).delivery(entry["eventId"]))
        return original(body)

    room.rt.router.fan_out_page = page
    room.site.play_queue()
    assert len(seen) >= 3 and all(answer.status == "queued" for answer in seen), seen
    assert room.rt.pages.finished(entry["eventId"]) is True
    assert flush_with(room.rt, lambda: room.deliveries, now=NOW)["settled"] == 1
    assert room.deliveries.get(room.id)["state"] == SENT and len(room.site.mailer.calls) == 3


def test_a_change_during_a_settling_is_settled_at_the_next_one_and_a_quiet_mark_costs_nothing():
    room = Room()
    marks = room.rt.marks
    marks.change("delivery:d:a1")
    (mark,) = marks.waiting()
    marks.change("delivery:d:a1")
    marks.lift(mark)
    (again,) = marks.waiting()
    marks.lift(again)
    assert marks.waiting() == []
    marks.change("audience.confirmation:x")
    assert marks.waiting() == [] and flush_with(room.rt, lambda: pytest.fail("nothing to settle, so no record is opened"), now=NOW) == {"sent": 0, "settled": 0}


def test_one_failed_settling_does_not_hold_back_another_and_is_raised():
    room = Room()
    _, entry = room.open()
    room.submit(room.event(entry))
    room.rt.marks.change("delivery:broken:a1")

    class Broken:
        client = room.backend

        def get(self, row_id):
            if row_id == "broken":
                raise RuntimeError("network is down")
            return room.deliveries.get(row_id)

        def __getattr__(self, name):
            return getattr(room.deliveries, name)

    with pytest.raises(RuntimeError, match="network is down"):
        flush_with(room.rt, Broken, now=NOW)
    assert [mark["sk"] for mark in room.rt.marks.waiting()] == ["delivery:broken:a1"]


def test_settling_hands_nothing_over_when_caducus_has_no_record():
    room = Room()
    room.open()
    room.rt.marks.change(f"delivery:{room.id}:a1")
    flush_with(room.rt, lambda: room.deliveries, now=NOW)
    assert attempt_log(room.deliveries.get(room.id))[-1]["outcome"] == "started" and room.site.queues.sent == [] and room.rt.marks.waiting() == []


@pytest.mark.parametrize("error, unknown", [
    (ReadTimeoutError(endpoint_url="https://email.example.test"), True), (ConnectTimeoutError(endpoint_url="https://email.example.test"), False),
    (ClientError({"Error": {"Code": "InternalFailure"}, "ResponseMetadata": {"HTTPStatusCode": 500}}, "SendEmail"), True),
    (ClientError({"Error": {"Code": "MessageRejected"}, "ResponseMetadata": {"HTTPStatusCode": 400}}, "SendEmail"), False),
])
def test_a_public_message_with_no_clear_answer_is_unknown_and_is_asked_for_once(error, unknown):
    class Once:
        asked = 0

        def send(self, **message):
            self.asked += 1
            raise error

    once = Once()
    message = {"to_address": "x", "subject": "s", "text": "t", "html": "h", "tags": {}}
    with pytest.raises(OutcomeUnknown if unknown else type(error)):
        SiteMailer(object(), "alpha", once=once).send(**message, headers={"List-Unsubscribe": "<https://x>"})   # type: ignore[arg-type]
    assert once.asked == 1
    with pytest.raises(type(error)):
        SiteMailer(once, "alpha").send(**message)   # type: ignore[arg-type]   # a confirmation keeps its old retry


class Recorder:
    """The site's API as a function calls it: the GraphQL field of every read and write, as ``PapyrusGraphQLAuthoringClient`` asks for it in a tenant's site."""

    def __init__(self, backend, fields):
        self._backend, self._fields = backend, fields

    def __getattr__(self, name):
        found = getattr(self._backend, name)
        if name not in ("get_record", "list_by_index", "iterate_newest_first", "update_record_if", "update_record", "create_record", "upsert"):
            return found

        def called(subject, *arguments, **options):
            if name in ("list_by_index", "iterate_newest_first"):
                self._fields.add("Query/fields/" + INDEX_DEFINITIONS[tenant_scoped_index("alpha", subject, "k")[0]]["field"])
            else:
                if name != "create_record":
                    self._fields.add("Query/fields/" + GET_DEFINITIONS[subject]["field"])   # an update in a tenant's site reads the row first
                if name in ("create_record", "upsert"):
                    self._fields.add(f"Mutation/fields/create{subject}")
                if name in ("update_record", "update_record_if", "upsert"):
                    self._fields.add(f"Mutation/fields/update{subject}")
            return found(subject, *arguments, **options)
        return called


class RecordedFiles(MemoryDeliveryFiles):
    fields: set

    def put(self, *arguments, **options):
        self.fields |= {"Mutation/fields/createModelAttachmentUpload", "Mutation/fields/completeModelAttachmentUpload"}
        return super().put(*arguments, **options)

    def get(self, *arguments, **options):
        self.fields |= {"Query/fields/listModelAttachmentsByOwnerRoleAndSortKey", "Mutation/fields/createModelAttachmentDownload"}
        return super().get(*arguments, **options)


def granted(name):
    plugin = (REPO_ROOT / "amplify/plugins/notifications/papyrus.plugin.ts").read_text()
    return set(re.findall(r'"((?:Query|Mutation)/fields/\w+)"', re.search(rf"export const {name} = \[(.*?)\] as const", plugin, re.S).group(1)))


def test_each_function_calls_only_the_api_fields_its_role_is_granted():
    room = Room()
    room.site.clock.now = room.site.clock.now.replace(year=2026, month=11, day=1)
    room.site.join("ann@example.test", ["weekly"])
    _, entry = room.open()
    plan = Plan(channel="email", account_id="alpha", approval=HARD, approval_policy="test", text=f"[Agents]({STORY_URL}) words\n\nmore", audience=["weekly"], state=READY)
    later = Announcements(room.backend, room.deliveries).announce(dedupe_key="roundup:weekly:2026-W49", kind="roundup", plans=[plan], stories=(), created_by="assembler", trigger="test", release_at="2026-11-30T09:00:00Z",
                                                               now="2026-11-20T15:00:00Z", stories_optional=True).deliveries[0]
    head = dict((json.loads(later["versions"]) if isinstance(later["versions"], str) else later["versions"])[-1], stories={STORY_URL: "agents"})
    room.deliveries._change(later, {"versions": [head]}, by="test", note="slots", now=NOW)

    def recorded(fields):
        files = RecordedFiles(room.backend)
        files.__dict__.update({key: value for key, value in room.deliveries.files.__dict__.items()})
        files.fields = fields
        return Deliveries(Recorder(room.backend, fields), files, documents=story_documents(room.backend))

    handed, settled = set(), set()
    email_handover.submit(room.rt, recorded(handed), room.id, 1, room.event(entry), now=NOW)
    room.site.play_queue()
    flush_with(room.rt, lambda: recorded(settled), now=NOW)
    assert room.deliveries.get(room.id)["state"] == SENT and int(room.deliveries.get(later["id"])["version"]) == 2, "the issue went, and its Story left the next one"
    assert handed == granted("EMAIL_HAND_OVER_FIELDS")
    assert settled == granted("EMAIL_SETTLE_FIELDS")
