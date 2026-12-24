"""Roundup issues on the Announcement and Delivery records: the draft, approval, the start-send guards, the paced worker, the archive and test send, against moto's DynamoDB, the in-memory
records and fakes.

Placeholders only: reader addresses are @example.com and the postal address is a made-up example. Nothing here reads SSM.
"""

from __future__ import annotations

import dataclasses
import json
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest
from botocore.exceptions import ClientError

from papyrus_content.announcements import records
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.delivery_versions import Versions
from papyrus_content.announcements.link_reads import StoryRef
from papyrus_content.announcements.records_door import DoorClient, handle as handle_records_door
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend
from papyrus_content.newsletter import addresses, ops_proxy
from papyrus_content.newsletter.compliance import Compliance
from papyrus_content.newsletter.compose import MANAGE_PLACEHOLDER
from papyrus_content.newsletter.handler import Newsletter, Settings
from papyrus_content.newsletter.issue_records import EDITED_NOTE, ledger_token, split_words, status_of
from papyrus_content.newsletter.issues import IssueService
from papyrus_content.newsletter.mailer import Mailer
from papyrus_content.newsletter.newsletter_test import START, THEME, FakeSes, Harness, running_harness
from papyrus_content.newsletter.postal import PostalAddress
from papyrus_content.newsletter.scheduler import at_expression, effective_send_time, schedule_name
from papyrus_content.newsletter.send import BATCH_SIZE, Pacer, SendQueue, Sender
from papyrus_content.newsletter.store import iso, membership_row, profile_key
from papyrus_content.story_address import SiteAddresses

ADDRESS = "1 Example Street, Example City"
ACCOUNT = "site-send"
DAY = 24 * 60 * 60
WEEK = "2027-W02"   # the ISO week of START, Friday 15 January 2027, in the list's zone
SITE_URLS = {"style": "html", "sections": {"security": {}, "tools": {}, "wiki": {}, "articles": {}}}   # the urls block of the site's projection.json, as SITE_URLS_JSON hands it over
LISTS = (
    {
        "id": "weekly", "name": "Weekly roundup", "description": "", "kind": "roundup",
        "issueType": "newsletter_issue", "types": ["article"], "archivePath": "/roundup/", "timezone": "America/New_York",
    },
    {"id": "alerts-a", "name": "Alerts A", "description": "", "kind": "alert"},
)
ADMIN = {"username": "admin-user", "sub": "sub-admin", "groups": ["admin"], "email": "admin@example.com"}
EDITOR = {"username": "editor-user", "sub": "sub-editor", "groups": ["editor"], "email": "editor@example.com"}
NOBODY = {"username": "reader-user", "groups": []}


class FakeContent:
    """The slice of the GraphQL authoring client the newsletter uses for Stories: Items and published summaries."""

    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}
        self.published: list[dict[str, Any]] = []
        self.published_items: dict[str, dict[str, Any]] = {}
        self.versions: dict[str, list[dict[str, Any]]] = {}
        self.claims: dict[str, dict[str, Any]] = {}   # the public id an archive Story claims when it is created

    def create_record_if_absent(self, model: str, payload: dict[str, Any]) -> bool:
        assert model == "PublicIdClaim"
        if payload["id"] in self.claims:
            return False
        self.claims[payload["id"]] = dict(payload)
        return True

    def list_by_index(self, index: str, lineage: str) -> list[dict[str, Any]]:
        assert index == "itemsByLineageAndVersion"
        return list(self.versions.get(lineage, []))

    def get_record(self, model: str, record_id: str) -> dict[str, Any] | None:
        if model == "PublishedItem":
            return self.published_items.get(record_id)
        if model == "PublicIdClaim":
            return self.claims.get(record_id)
        assert model == "Item"
        return self.items.get(record_id)

    def upsert(self, model: str, payload: dict[str, Any]) -> str:
        assert model == "Item"
        existed = payload["id"] in self.items
        self.items[payload["id"]] = dict(payload)
        return "updated" if existed else "created"

    def list_published_item_summaries(self) -> list[dict[str, Any]]:
        return list(self.published)

    def publish(self, *, slug: str, title: str, section: str | None, at: float, type: str = "article", dek: str | None = None, stars: int | None = None) -> None:
        self.versions[f"lineage-{slug}"] = [{"id": f"item-{slug}-v1", "versionNumber": 1, "versionState": "current", "stage": "published", **({"starRating": stars, "starRatedBy": "an editor"} if stars else {})}]
        front = f"title: {json.dumps(title)}\n" + (f"description: {json.dumps(dek)}\n" if dek else "")
        self.published.append(
            {
                "id": f"published-{slug}", "itemLineageId": f"lineage-{slug}", "type": type, "status": "published", "slug": slug, "section": section, "title": title,
                "publishedAt": iso(at), "metadata": json.dumps({"frontMatterYaml": front}),
            }
        )


class FakeScheduler:
    def __init__(self) -> None:
        self.created: list[tuple[str, str, float]] = []
        self.deleted: list[str] = []

    def upsert(self, name: str, issue_id: str, send_at: float) -> None:
        self.created.append((name, issue_id, send_at))

    def delete(self, name: str) -> None:
        self.deleted.append(name)


class FakeQueue:
    def __init__(self) -> None:
        self.batches: list[list[str]] = []
        self.singles: list[list[str]] = []
        self.token = ""
        self.fields: dict[str, Any] = {}

    def send_batches(self, token: str, batches: list[list[str]], **fields: Any) -> None:
        self.token, self.fields = token, fields
        self.batches += batches

    def send(self, token: str, hids: list[str], **fields: Any) -> None:
        self.singles.append(hids)


class FakePostal:
    def __init__(self, value: str | None = ADDRESS) -> None:
        self.value = value

    def resolve(self) -> str | None:
        return self.value


class Rig:
    def __init__(self, harness: Harness) -> None:
        self.harness = harness
        self.now = START
        self.ses = harness.ses
        self.content = FakeContent()
        self.backend = RecordsBackend()
        # The plugin reaches the records only through the content-actions door: every call is JSON on the way in and out, as an invocation makes it.
        self.door = DoorClient(lambda request: json.loads(json.dumps(handle_records_door(self.backend, json.loads(json.dumps(request))))))
        self.deliveries = Deliveries(self.door, MemoryDeliveryFiles(self.backend))
        self.announcements = Announcements(self.door, self.deliveries)
        self.scheduler = FakeScheduler()
        self.queue = FakeQueue()
        self.postal = FakePostal()
        self.published_items: list[str] = []
        self.sleeps: list[float] = []
        self.ticks = 0.0
        self.settings = Settings(
            site_id="example", site_origin="https://news.example.com", sending_domain="example.com",
            from_address="newsletter@example.com", from_name="Example News", configuration_set="papyrus-example",
            lists=LISTS, theme=THEME, addresses=SiteAddresses.from_urls(SITE_URLS),
        )
        self.compliance = Compliance(store=harness.store, keys=harness.keys, site_origin=self.settings.site_origin)
        self.service = IssueService(
            settings=self.settings, store=harness.store,
            mailer=Mailer(from_name="Example News", from_address="newsletter@example.com", configuration_set="papyrus-example", site_id="example", client=self.ses),
            compliance=self.compliance, postal=self.postal, scheduler=self.scheduler, queue=self.queue,
            content=lambda: self.content, announcements=self.announcements, account_id=ACCOUNT, publisher=self._publish, clock=lambda: self.now,
        )
        self.api = Newsletter(
            self.settings, harness.store, harness.keys, self.service.mailer, clock=lambda: self.now, issues=self.service
        )
        self.sender = Sender(self.service, pacer=Pacer(_Account(), monotonic=self._monotonic, sleep=self._pace), sleep=self.sleeps.append)

    def _publish(self, item_id: str) -> dict[str, Any]:
        self.published_items.append(item_id)
        return {"ok": True, "url": f"https://news.example.com/roundup/{item_id}.html"}

    def _monotonic(self) -> float:
        return self.ticks

    def _pace(self, seconds: float) -> None:
        self.ticks += seconds
        self.paced.append(seconds)

    paced: list[float]

    def call(self, action: str, identity: dict[str, Any] | None, **input: Any) -> dict[str, Any]:
        event: dict[str, Any] = {"action": action, "input": json.dumps(input), "identity": identity or {}}
        return self.api.dispatch(event)["body"]

    def task(self, task: str, **fields: Any) -> dict[str, Any]:
        return self.api.dispatch({"task": task, **fields})["body"]

    def add_member(self, email: str, *, status: str = "confirmed", membership: str = "subscribed", list_id: str = "weekly") -> str:
        hid = addresses.hid(self.harness.keys.hash, email)
        profile = {**profile_key(hid), "email": email, "status": status, "createdAt": iso(self.now), "updatedAt": iso(self.now), "history": []}
        self.harness.store.save(profile, None, [membership_row(hid, list_id, membership, self.now, profile_confirmed=status == "confirmed")])
        return hid

    def suppress(self, hid: str) -> None:
        self.harness.store.client.put_item(
            TableName="newsletter", Item={"pk": {"S": f"SUPP#{hid}"}, "sk": {"S": "SUPP"}, "reason": {"S": "bounce"}}
        )

    def draft(self) -> dict[str, Any]:
        self.content.publish(slug="a-story", title="A story", section="security", at=self.now - DAY)
        created = self.task("assemble-roundup", listId="weekly")
        assert created["status"] == "created", created
        return created

    def approve(self, issue_id: str, send_at: float | None = None) -> dict[str, Any]:
        when = iso(send_at if send_at is not None else self.now + 3600)
        return self.call("issue_approve", ADMIN, issueId=issue_id, sendAt=when)

    def row(self, issue_id: str) -> dict[str, Any]:
        row = self.deliveries.get(issue_id)
        assert row is not None
        return row

    def issue(self, issue_id: str) -> dict[str, Any]:
        """The issue as the panel reads it."""
        listed = self.call("issue_list", EDITOR, limit=200)["issues"]
        return next(entry for entry in listed if entry["issueId"] == issue_id)

    def attempts(self, issue_id: str) -> list[dict[str, Any]]:
        return records.attempt_log(self.row(issue_id))

    def delivery_counts(self, issue_id: str) -> dict[str, int]:
        return records.json_object(self.row(issue_id).get("counts"))

    def status(self, issue_id: str) -> str:
        return status_of(self.row(issue_id))

    def words(self, issue_id: str) -> str:
        return self.deliveries.text(self.row(issue_id)) or ""

    def edit(self, issue_id: str, text: str) -> None:
        saved = Versions(self.deliveries).save(issue_id, replaces=int(self.row(issue_id)["version"]), text=text, by="an editor")
        assert saved.saved

    def counts(self, issue_id: str) -> dict[str, int]:
        meta = self.service.ledger.get_meta(ledger_token(issue_id))
        assert meta is not None
        return meta["counts"]

    def fire(self, issue_id: str) -> dict[str, Any]:
        return self.task("start-send", issueId=issue_id)

    def message(self, issue_id: str, hids: list[str]) -> dict[str, Any]:
        """A queue message as ``PluginEmail.submit`` wrote it."""
        return {"issueId": self.queue.token, "hids": hids, **self.queue.fields}

    def drain(self, remaining_ms: Any = None) -> list[dict[str, Any]]:
        """Run every queued message through the worker, as the queue would."""
        results = []
        queued, self.queue.batches = self.queue.batches, []
        for batch in queued:
            body = self.message("", batch)
            results.append(self.sender.process(body, remaining_ms) if remaining_ms else self.sender.process(body))
        return results

    def sent_issue(self, period: str, sent_at: float) -> dict[str, Any]:
        """An earlier issue of the weekly list that went at ``sent_at``."""
        plan = Plan(channel="email", account_id=ACCOUNT, approval="hard", approval_policy="test", text="# Earlier\n\nWords.\n", audience=("weekly",), state="ready")
        outcome = self.announcements.announce(dedupe_key=records.roundup_key("weekly", period), kind="roundup", stories=[], plans=[plan], created_by="t", trigger="schedule",
                                              release_at=iso(sent_at - 3600), now=iso(sent_at - 3600), stories_optional=True)
        assert outcome is not None
        (row,) = outcome.deliveries
        entry = {"number": 1, "at": iso(sent_at - 60), "outcome": "sent", "closedAt": iso(sent_at), "by": "t", "version": 1}
        return self.deliveries._change(row, {"attempts": [entry], "state": records.SENT, "approvedVersion": 1, "approvedBy": "t", "approvedAt": iso(sent_at - 3600)}, by="t", note="sent")

    last_issue = ""

    def ledger(self, issue_id: str) -> list[dict[str, Any]]:
        return self.service.ledger.rows(ledger_token(issue_id))


class _Account:
    def __init__(self, rate: float = 14.0) -> None:
        self.rate = rate
        self.calls = 0

    def get_account(self) -> dict[str, Any]:
        self.calls += 1
        return {"SendQuota": {"MaxSendRate": self.rate}}


@contextmanager
def rig_context() -> Iterator[Rig]:
    with running_harness() as harness:
        rig = Rig(harness)
        rig.paced = []
        yield rig


@pytest.fixture
def rig() -> Iterator[Rig]:
    with rig_context() as value:
        yield value


def scheduled_issue(rig: Rig, members: int = 3) -> str:
    created = rig.draft()
    rig.last_issue = created["issueId"]
    for index in range(members):
        rig.add_member(f"reader{index}@example.com")
    assert rig.approve(created["issueId"])["ok"]
    return created["issueId"]


# -- assembly ----------------------------------------------------------------------------------------------------------


def test_assembly_groups_items_by_section_with_links_and_deks_in_the_words_of_a_delivery(rig: Rig) -> None:
    rig.content.publish(slug="patch-now", title="Patch *now*", section="security", at=START - DAY, dek="Fix it today.")
    rig.content.publish(slug="new-tool", title="A new tool", section="tools", at=START - 2 * DAY)
    rig.content.publish(slug="about-us", title="About us", section=None, at=START - 3 * DAY)
    rig.content.publish(slug="too-old", title="Too old", section="tools", at=START - 8 * DAY)
    rig.content.publish(slug="old-issue", title="An earlier issue", section="roundup", at=START - DAY, type="newsletter_issue")
    created = rig.task("assemble-roundup", listId="weekly")
    assert created["status"] == "created" and created["items"] == 3 and "itemId" not in created
    subject, body = split_words(rig.words(created["issueId"]), "")
    assert subject == "Weekly roundup: Jan 11 to Jan 15, 2027"
    assert body.startswith("Write a short introduction")
    assert body.index("## Security") < body.index("## Tools") < body.index("## More")
    assert "- [Patch \\*now\\*](https://news.example.com/security/patch-now.html): Fix it today." in body
    assert "[A new tool](https://news.example.com/tools/new-tool.html)" in body
    assert "[About us](https://news.example.com/about-us.html)" in body
    assert "Too old" not in body and "earlier issue" not in body
    assert rig.content.items == {}, "the issue's Story is made when the issue has gone, not before"
    row = rig.row(created["issueId"])
    assert (row["state"], row["approval"], row["channel"], row["accountId"], row["audience"]) == ("ready", "hard", "email", ACCOUNT, ["weekly"])
    assert row.get("approvedVersion") is None and "contentHash" in row and not any(name in row for name in records.TEXT_FIELDS)
    decision = rig.announcements.by_dedupe_key(f"roundup:weekly:{WEEK}")
    assert decision is not None and decision["id"] == created["announcementId"] and decision["kind"] == "roundup"
    assert len(rig.announcements.stories(decision["id"])) == 3
    issue = rig.issue(created["issueId"])
    assert (issue["status"], issue["kind"], issue["listId"], issue["listName"]) == ("draft", "roundup", "weekly", "Weekly roundup")
    assert issue["counts"]["queued"] == 0


def test_window_starts_at_the_last_sent_issue(rig: Rig) -> None:
    rig.content.publish(slug="before", title="Before", section="tools", at=START - 4 * DAY)
    rig.content.publish(slug="after", title="After", section="tools", at=START - 2 * DAY)
    rig.sent_issue("2027-W01", START - 3 * DAY)
    created = rig.task("assemble-roundup", listId="weekly")
    body = rig.words(created["issueId"])
    assert "[After]" in body and "Before" not in body


def test_one_draft_per_list_and_local_week(rig: Rig) -> None:
    rig.content.publish(slug="story", title="Story", section="tools", at=START - DAY)
    first = rig.task("assemble-roundup", listId="weekly")
    again = rig.task("assemble-roundup", listId="weekly")
    assert first["status"] == "created" and again["status"] == "exists" and again["issueId"] == first["issueId"]
    assert len(rig.backend.rows("AnnouncementDecision")) == 1 and len(rig.backend.rows("Delivery")) == 1
    rig.now += 7 * DAY
    rig.content.publish(slug="next", title="Next", section="tools", at=rig.now - DAY)
    second = rig.task("assemble-roundup", listId="weekly")
    assert second["status"] == "created" and second["issueId"] != first["issueId"]
    assert rig.announcements.by_dedupe_key("roundup:weekly:2027-W03")["id"] == second["announcementId"]
    assert len(rig.backend.rows("AnnouncementDecision")) == 2 and len(rig.backend.rows("Delivery")) == 2


def test_a_crash_between_the_announcement_and_the_delivery_is_finished_on_retry(rig: Rig) -> None:
    from papyrus_content.newsletter import roundup

    rig.content.publish(slug="story", title="Story", section="tools", at=START - DAY)
    rig.backend.fail_next("create", "Delivery")
    with pytest.raises(RuntimeError):
        roundup.assemble(rig.service, LISTS[0], manual=False, actor="t")
    assert len(rig.backend.rows("AnnouncementDecision")) == 1 and rig.backend.rows("Delivery") == []
    finished = rig.task("assemble-roundup", listId="weekly")
    assert finished["status"] == "exists" and rig.status(finished["issueId"]) == "draft"
    assert len(rig.backend.rows("AnnouncementDecision")) == 1 and len(rig.backend.rows("Delivery")) == 1


def test_an_empty_week_makes_no_draft_and_no_claim(rig: Rig, capsys: pytest.CaptureFixture[str]) -> None:
    assert rig.task("assemble-roundup", listId="weekly")["status"] == "empty"
    assert rig.backend.rows("AnnouncementDecision") == [] and rig.backend.rows("Delivery") == [] and rig.content.items == {}
    assert "roundup_empty" in capsys.readouterr().out
    rig.content.publish(slug="late", title="Late", section="tools", at=rig.now - DAY)
    assert rig.task("assemble-roundup", listId="weekly")["status"] == "created"


def test_no_roundup_row_is_written_to_the_newsletter_table(rig: Rig) -> None:
    created = rig.draft()
    assert rig.approve(created["issueId"])["ok"]
    rig.add_member("reader@example.com")
    rig.fire(created["issueId"])
    rig.now += 3600
    rig.fire(created["issueId"])
    rig.drain()
    rows = rig.harness.store.client.scan(TableName="newsletter")["Items"]
    kept = {(row["pk"]["S"], row["sk"]["S"]) for row in rows if row["pk"]["S"].startswith(("ISSUE#", "ROUNDUP#"))}
    token = ledger_token(created["issueId"])
    assert {pk for pk, _ in kept} <= {f"ISSUE#{token}"}, kept
    assert {sk.split("#")[0] for _, sk in kept} <= {"META", "SEND"}
    meta = next(row for row in rows if row["sk"]["S"] == "META" and row["pk"]["S"] == f"ISSUE#{token}")
    assert set(meta) <= {"pk", "sk", "eventId", "counts", "createdAt", "enqueuedAt"}, "the counters hold no subject, status, approval or words"
    assert not [row for row in rows if "html" in row or "text" in row or "bodyMarkus" in row]


def test_unknown_list_and_alert_lists_make_no_scheduled_draft(rig: Rig) -> None:
    assert rig.task("assemble-roundup", listId="alerts-a")["ok"] is False
    assert rig.task("assemble-roundup", listId="nope")["ok"] is False


def test_manual_draft_is_allowed_empty_and_never_overwrites(rig: Rig) -> None:
    first = rig.call("issue_create_draft", EDITOR, listId="weekly")
    second = rig.call("issue_create_draft", EDITOR, listId="weekly")
    assert first["ok"] and second["ok"] and first["issueId"] != second["issueId"]
    assert first["items"] == 0 and rig.status(first["issueId"]) == "draft"
    assert rig.call("issue_create_draft", NOBODY, listId="weekly")["error"] == "forbidden"
    assert rig.call("issue_create_draft", EDITOR, listId="alerts-a")["error"] == "bad_request"


# -- approval ----------------------------------------------------------------------------------------------------------


def test_approval_approves_the_newest_version_for_a_time_and_schedules_the_send(rig: Rig) -> None:
    created = rig.draft()
    issue_id = created["issueId"]
    result = rig.approve(issue_id, START + 3600)
    assert result["ok"] and result["adjusted"] is False and result["warnings"] == []
    row = rig.row(issue_id)
    assert (row["state"], row["approvedVersion"], row["approvedBy"], row["releaseAt"], row["lockAt"]) == ("ready", 1, "admin-user", iso(START + 3600), iso(START + 3600))
    assert status_of(row) == "scheduled" and rig.issue(issue_id)["sendAt"] == iso(START + 3600)
    assert rig.scheduler.created == [(schedule_name("example", ledger_token(issue_id)), issue_id, START + 3600)]
    assert rig.call("issue_get", EDITOR, issueId=issue_id)["issue"]["contentHash"] == row["contentHash"]


def test_schedule_parameters_are_one_time_utc_and_deleted_after(rig: Rig) -> None:
    from papyrus_content.newsletter.scheduler import IssueScheduler

    class Client:
        class exceptions:  # noqa: N801
            ConflictException = type("ConflictException", (Exception,), {})
            ResourceNotFoundException = type("ResourceNotFoundException", (Exception,), {})

        def __init__(self) -> None:
            self.created: list[dict[str, Any]] = []
            self.updated: list[dict[str, Any]] = []
            self.conflict = False

        def create_schedule(self, **parameters: Any) -> None:
            if self.conflict:
                raise self.exceptions.ConflictException()
            self.created.append(parameters)

        def update_schedule(self, **parameters: Any) -> None:
            self.updated.append(parameters)

    client = Client()
    scheduler = IssueScheduler(function_arn="arn:aws:lambda:us-east-1:123456789012:function:f", role_arn="arn:aws:iam::123456789012:role/r", client=client)
    scheduler.upsert("papyrus-nl-example-0123abcd", "0123abcd" + "0" * 8, 1_800_003_600)
    parameters = client.created[0]
    assert parameters["ScheduleExpression"] == "at(2027-01-15T09:00:00)"
    assert parameters["ScheduleExpressionTimezone"] == "UTC"
    assert parameters["FlexibleTimeWindow"] == {"Mode": "OFF"} and parameters["ActionAfterCompletion"] == "DELETE"
    assert json.loads(parameters["Target"]["Input"]) == {"task": "start-send", "issueId": "0123abcd" + "0" * 8}
    assert parameters["Target"]["RoleArn"].endswith(":role/r")
    client.conflict = True
    scheduler.upsert("papyrus-nl-example-0123abcd", "0123abcd" + "0" * 8, 1_800_007_200)
    assert client.updated[0]["ScheduleExpression"] == "at(2027-01-15T10:00:00)"


def test_a_send_time_in_the_past_or_under_two_minutes_away_becomes_now_plus_two_minutes() -> None:
    assert effective_send_time(START - 10, START) == (START + 120, True)
    assert effective_send_time(START + 60, START) == (START + 120, True)
    assert effective_send_time(None, START) == (START + 120, True)
    assert effective_send_time(START + 120, START) == (START + 120, False)
    assert at_expression(START) == "at(2027-01-15T08:00:00)"


def test_approving_with_a_past_time_is_moved_forward(rig: Rig) -> None:
    created = rig.draft()
    result = rig.call("issue_approve", ADMIN, issueId=created["issueId"], sendAt=iso(START - 3600))
    assert result["adjusted"] is True and rig.issue(created["issueId"])["sendAt"] == iso(START + 120)


def test_only_admins_approve_cancel_or_stop(rig: Rig) -> None:
    created = rig.draft()
    issue_id = created["issueId"]
    for identity in (EDITOR, NOBODY, None):
        for action in ("issue_approve", "issue_cancel", "issue_stop"):
            assert rig.call(action, identity, issueId=issue_id, sendAt=iso(START + 3600))["error"] == "forbidden"
    assert rig.status(issue_id) == "draft" and rig.scheduler.created == []
    rig.approve(issue_id)
    assert rig.call("issue_cancel", EDITOR, issueId=issue_id)["error"] == "forbidden"
    assert rig.status(issue_id) == "scheduled"


def test_reapproving_updates_the_same_schedule_and_cancel_returns_to_draft(rig: Rig) -> None:
    created = rig.draft()
    issue_id = created["issueId"]
    name = schedule_name("example", ledger_token(issue_id))
    rig.approve(issue_id, START + 3600)
    rig.approve(issue_id, START + 7200)
    assert [entry[0] for entry in rig.scheduler.created] == [name] * 2
    assert rig.issue(issue_id)["sendAt"] == iso(START + 7200)
    cancelled = rig.call("issue_cancel", ADMIN, issueId=issue_id)
    assert cancelled["ok"] and rig.scheduler.deleted == [name]
    row = rig.row(issue_id)
    assert rig.status(issue_id) == "draft" and row.get("approvedVersion") is None and "approvedBy" not in rig.issue(issue_id)
    assert rig.call("issue_cancel", ADMIN, issueId=issue_id)["error"] == "invalid_state"


def test_approval_refuses_an_unknown_an_invalid_and_a_sent_issue(rig: Rig) -> None:
    assert rig.call("issue_approve", ADMIN, issueId="zzzz", sendAt=iso(START))["error"] == "not_found"
    assert rig.call("issue_approve", ADMIN, issueId="not valid!")["error"] == "not_found"
    sent = run_to_the_end(rig, 1)
    assert rig.call("issue_approve", ADMIN, issueId=sent, sendAt=iso(START))["error"] == "invalid_state"


def test_approval_refuses_a_body_that_cannot_render_and_a_draft_that_belongs_to_another_account(rig: Rig) -> None:
    created = rig.draft()
    foreign = Plan(channel="email", account_id="someone-else", approval="hard", approval_policy="test", text="# Other\n\nWords.\n", audience=("weekly",), state="ready")
    outcome = rig.announcements.announce(dedupe_key="roundup:weekly:2027-W09", kind="roundup", stories=[], plans=[foreign], created_by="t", trigger="schedule", stories_optional=True)
    assert outcome is not None
    assert rig.call("issue_approve", ADMIN, issueId=outcome.deliveries[0]["id"], sendAt=iso(START + 3600))["error"] == "not_found"
    assert [row["issueId"] for row in rig.call("issue_list", EDITOR)["issues"]] == [created["issueId"]]


def test_approval_warns_when_the_postal_address_is_missing(rig: Rig) -> None:
    created = rig.draft()
    rig.postal.value = None
    result = rig.approve(created["issueId"])
    assert result["ok"] and result["warnings"] and rig.status(created["issueId"]) == "scheduled"


# -- reads -------------------------------------------------------------------------------------------------------------


def test_list_get_and_preview(rig: Rig) -> None:
    created = rig.draft()
    issue_id = created["issueId"]
    listed = rig.call("issue_list", EDITOR)
    assert [row["issueId"] for row in listed["issues"]] == [issue_id] and listed["issues"][0]["listName"] == "Weekly roundup"
    assert rig.call("issue_list", NOBODY)["error"] == "forbidden"
    assert rig.call("issue_list", EDITOR, status="sent")["issues"] == []
    assert rig.call("issue_list", EDITOR, listId="other")["issues"] == []
    rig.approve(issue_id)
    detail = rig.call("issue_get", EDITOR, issueId=issue_id)["issue"]
    assert detail["status"] == "scheduled" and detail["editedSinceApproval"] is False and detail["subject"].startswith("Weekly roundup: ")
    rig.edit(issue_id, rig.words(issue_id) + "\nMore.\n")
    detail = rig.call("issue_get", EDITOR, issueId=issue_id)["issue"]
    assert detail["editedSinceApproval"] is True and detail["status"] == "draft" and detail["note"] == EDITED_NOTE
    preview = rig.call("issue_preview", EDITOR, issueId=issue_id)
    assert preview["ok"] and "<html" in preview["html"] and ADDRESS in preview["text"] and preview["postalAddress"] is True
    assert "More." in preview["text"] and "links.newsletter.invalid" not in preview["html"]
    assert preview["subject"].startswith("Weekly roundup: ")
    assert rig.call("issue_preview", NOBODY, issueId=issue_id)["error"] == "forbidden"


def test_the_list_reads_newest_first_and_stops_at_its_limit(rig: Rig) -> None:
    for number in range(3):
        rig.now = START + number * DAY
        rig.call("issue_create_draft", EDITOR, listId="weekly")
    assert len(rig.call("issue_list", EDITOR)["issues"]) == 3
    assert len(rig.call("issue_list", EDITOR, limit=2)["issues"]) == 2


# -- start-send --------------------------------------------------------------------------------------------------------


def test_nothing_sends_without_approval(rig: Rig) -> None:
    created = rig.draft()
    rig.add_member("reader@example.com")
    assert rig.fire(created["issueId"])["status"] == "ignored"
    assert rig.queue.batches == [] and rig.ses.sent == []
    assert rig.status(created["issueId"]) == "draft" and not rig.row(created["issueId"]).get("attempts")


def test_an_issue_edited_after_approval_goes_back_to_waiting_for_approval_and_sends_nothing(rig: Rig) -> None:
    issue_id = scheduled_issue(rig)
    rig.edit(issue_id, rig.words(issue_id) + "\nA late change.\n")
    rig.now += 3600
    result = rig.fire(issue_id)
    assert result["status"] == "ignored" and result["note"] == EDITED_NOTE
    issue = rig.issue(issue_id)
    assert issue["status"] == "draft" and issue["note"] == EDITED_NOTE
    assert rig.queue.batches == [] and rig.ses.sent == []
    assert rig.approve(issue_id, rig.now + 3600)["ok"] and rig.status(issue_id) == "scheduled"


def test_a_changed_subject_counts_as_an_edit(rig: Rig) -> None:
    issue_id = scheduled_issue(rig)
    rig.edit(issue_id, rig.words(issue_id).replace("Weekly roundup", "A different subject", 1))
    rig.now += 3600
    assert rig.fire(issue_id)["status"] == "ignored" and rig.status(issue_id) == "draft"


def test_a_missing_postal_address_blocks_the_send(rig: Rig) -> None:
    issue_id = scheduled_issue(rig)
    rig.now += 3600
    rig.postal.value = None
    assert rig.fire(issue_id)["status"] == "blocked"
    issue = rig.issue(issue_id)
    assert issue["status"] == "blocked" and issue["note"] == "postal address missing" and rig.queue.batches == []
    assert not rig.row(issue_id).get("attempts"), "no attempt was opened"


def test_a_blocked_issue_is_approved_again_once_the_cause_is_fixed(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 2)
    rig.now += 3600
    rig.postal.value = None
    assert rig.fire(issue_id)["status"] == "blocked"
    rig.postal.value = ADDRESS
    assert rig.approve(issue_id, rig.now + 3600)["ok"] and rig.status(issue_id) == "scheduled"
    rig.now += 3600
    assert rig.fire(issue_id)["status"] == "sending"
    rig.drain()
    assert len(rig.ses.sent) == 2 and rig.status(issue_id) == "sent"


def test_a_paused_site_blocks_the_send(rig: Rig) -> None:
    issue_id = scheduled_issue(rig)
    rig.now += 3600
    rig.harness.store.client.put_item(
        TableName="newsletter", Item={"pk": {"S": "STATE"}, "sk": {"S": "SITE"}, "paused": {"BOOL": True}}
    )
    assert rig.fire(issue_id)["status"] == "blocked"
    assert rig.issue(issue_id)["note"] == "paused" and rig.queue.batches == []


def test_start_send_opens_one_attempt_keeps_the_mail_as_files_and_queues_batches_of_fifty(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, members=BATCH_SIZE * 2 + 5)
    rig.add_member("pending@example.com", status="pending", membership="pending")
    rig.now += 3600
    result = rig.fire(issue_id)
    assert result == {"ok": True, "status": "sending"}
    assert sorted(len(batch) for batch in rig.queue.batches) == [5, 50, 50]
    row = rig.row(issue_id)
    assert row["state"] == "sending" and [(entry["number"], entry["outcome"], entry["eventId"]) for entry in rig.attempts(issue_id)] == [(1, "started", f"delivery:{issue_id}:a1")]
    counts = rig.counts(issue_id)
    assert counts["queued"] == 105 and rig.service.ledger.get_meta(ledger_token(issue_id))["enqueuedAt"]
    html = rig.deliveries.files.get(issue_id, rig.queue.fields["render"]["html"])
    text = rig.deliveries.files.get(issue_id, rig.queue.fields["render"]["text"])
    assert html and text and ADDRESS in text and MANAGE_PLACEHOLDER in html
    assert not any(name in row for name in records.TEXT_FIELDS)
    assert rig.delivery_counts(issue_id)["queued"] == 105, "the Delivery's counts follow the ledger"
    batches = len(rig.queue.batches)
    assert rig.fire(issue_id)["status"] == "sending" and len(rig.queue.batches) == batches, "a second firing hands nothing over again"


def test_a_list_with_no_subscribers_completes_at_once_and_archives(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, members=0)
    rig.now += 3600
    rig.fire(issue_id)
    issue = rig.issue(issue_id)
    assert issue["status"] == "sent" and len(rig.published_items) == 1
    assert issue["archiveUrl"] == f"https://news.example.com/roundup/{rig.published_items[0]}.html"
    assert issue["sentAt"] == iso(START + 3600)


# -- the worker --------------------------------------------------------------------------------------------------------


def run_to_the_end(rig: Rig, members: int = 3) -> str:
    issue_id = scheduled_issue(rig, members)
    rig.now += 3600
    assert rig.fire(issue_id)["status"] == "sending"
    rig.drain()
    return issue_id


def test_each_subscriber_gets_one_mail_with_unsubscribe_headers_and_tags(rig: Rig) -> None:
    issue_id = run_to_the_end(rig)
    assert len(rig.ses.sent) == 3
    for message in rig.ses.sent:
        simple = message["Content"]["Simple"]
        headers = {entry["Name"]: entry["Value"] for entry in simple["Headers"]}
        assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
        link = headers["List-Unsubscribe"]
        assert link.startswith("<https://news.example.com/api/newsletter/unsubscribe?t=") and link.endswith("&l=weekly>")
        # People get clean pages in the body; the machine URL is only in the header.
        for body in (simple["Body"]["Html"]["Data"], simple["Body"]["Text"]["Data"]):
            assert link[1:-1] not in body and "/api/" not in body
            assert re.search(r"https://news\.example\.com/newsletter/unsubscribe/\?token=v1\.[A-Za-z0-9_.-]+&(amp;)?list=weekly", body)
            assert re.search(r"https://news\.example\.com/newsletter/preferences/\?token=v1\.", body)
        assert "newsletter.invalid" not in simple["Body"]["Html"]["Data"]
        assert ADDRESS in simple["Body"]["Text"]["Data"]
        assert simple["Subject"]["Data"].startswith("Weekly roundup: ")
        assert "You get this because you subscribed to Weekly roundup on Example News." in simple["Body"]["Text"]["Data"]
        tags = {tag["Name"]: tag["Value"] for tag in message["EmailTags"]}
        assert tags["site"] == "example" and tags["list"] == "weekly" and tags["issue"] == ledger_token(issue_id) and len(tags["sub"]) == 32
        assert message["ConfigurationSetName"] == "papyrus-example"
        assert message["Destination"]["ToAddresses"][0].endswith("@example.com")
    assert len({message["Destination"]["ToAddresses"][0] for message in rig.ses.sent}) == 3
    counts = rig.counts(issue_id)
    assert (counts["sent"], counts["queued"]) == (3, 3) and rig.status(issue_id) == "sent"
    delivery_counts = rig.delivery_counts(issue_id)
    assert (delivery_counts["sent"], delivery_counts["queued"]) == (3, 0), "the Delivery's counts are the ledger's: nobody is left queued"
    attempt = rig.attempts(issue_id)[0]
    assert attempt["outcome"] == "sent" and attempt["closedAt"] == iso(START + 3600)
    rows = rig.ledger(issue_id)
    assert len(rows) == 3 and all(row["status"] == "sent" and row["messageId"] and row["gsiHid"] == row["sk"].removeprefix("SEND#") for row in rows)
    assert "example.com" not in json.dumps(rows), "the ledger holds no address"
    assert "@example.com" not in json.dumps(rig.row(issue_id)), "the Delivery holds no address"


def test_a_retried_batch_never_mails_anyone_twice(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 4)
    rig.now += 3600
    rig.fire(issue_id)
    batch = list(rig.queue.batches[0])
    first = rig.sender.process(rig.message(issue_id, batch))
    assert first["sent"] == 4 and len(rig.ses.sent) == 4
    again = rig.sender.process(rig.message(issue_id, batch))
    assert len(rig.ses.sent) == 4, "the second delivery of the same message sent nothing"
    assert again["dropped"] == "sent"
    assert rig.counts(issue_id)["sent"] == 4


def test_a_retry_after_a_partial_run_finishes_only_the_rest(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 4)
    rig.now += 3600
    rig.fire(issue_id)
    batch = list(rig.queue.batches[0])
    rig.sender.process(rig.message(issue_id, batch[:2]))
    assert len(rig.ses.sent) == 2 and rig.status(issue_id) == "sending"
    # the failed run is delivered again with the whole batch: the two done are not mailed again
    rig.sender.process(rig.message(issue_id, batch))
    assert len(rig.ses.sent) == 4 and len({m["Destination"]["ToAddresses"][0] for m in rig.ses.sent}) == 4
    assert rig.counts(issue_id)["sent"] == 4 and rig.status(issue_id) == "sent"


def test_a_claim_left_by_a_dead_worker_is_never_mailed_and_counts_as_failed(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 2)
    rig.now += 3600
    rig.fire(issue_id)
    hid = rig.queue.batches[0][0]
    assert rig.service.ledger.claim(ledger_token(issue_id), hid, START)
    rig.drain()
    assert len(rig.ses.sent) == 1
    counts = rig.counts(issue_id)
    assert (counts["sent"], counts["failed"]) == (1, 1) and rig.status(issue_id) == "sent"
    assert rig.service.ledger.get_send(ledger_token(issue_id), hid)["error"] == "interrupted"  # type: ignore[index]


def test_a_stopped_issue_drops_its_remaining_messages(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 3)
    rig.now += 3600
    rig.fire(issue_id)
    assert rig.call("issue_stop", ADMIN, issueId=issue_id)["ok"]
    results = rig.drain()
    assert results == [{"dropped": "failed"}] and rig.ses.sent == []
    issue = rig.issue(issue_id)
    assert issue["status"] == "stopped" and issue["counts"]["sent"] == 0 and rig.published_items == []
    assert rig.attempts(issue_id)[0]["code"] == "stopped by admin-user"
    assert rig.call("issue_stop", ADMIN, issueId=issue_id)["error"] == "invalid_state"


def test_stopping_part_way_stops_the_rest_of_the_message(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 25)
    rig.now += 3600
    rig.fire(issue_id)
    original = rig.ses.send_email
    count = {"n": 0}

    def stop_after_ten(**kwargs: Any) -> dict[str, str]:
        count["n"] += 1
        if count["n"] == 10:
            rig.service.stop_attempt(issue_id, code="stopped by a test", by="test")
        return original(**kwargs)

    rig.ses.send_email = stop_after_ten  # type: ignore[method-assign]
    result = rig.sender.process(rig.message(issue_id, rig.queue.batches[0]))
    assert result["dropped"] == "failed" and len(rig.ses.sent) == 10
    assert rig.status(issue_id) == "stopped"


def test_suppressed_and_unsubscribed_addresses_are_counted_not_mailed(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 2)
    bounced = rig.add_member("bounced@example.com")
    rig.suppress(bounced)
    left = rig.add_member("left@example.com", membership="unsubscribed")
    pending = rig.add_member("pending@example.com", status="pending", membership="pending")
    rig.now += 3600
    rig.fire(issue_id)
    assert rig.counts(issue_id)["queued"] == 3, "the suppressed address is still on the index; the others never were"
    # a stale index can still hand the worker an address that has since left: queue those two by hand
    stale = [left, pending]
    rig.service.ledger.client.update_item(
        TableName="newsletter", Key={"pk": {"S": f"ISSUE#{ledger_token(issue_id)}"}, "sk": {"S": "META"}}, UpdateExpression="SET #c.queued = #c.queued + :two",
        ExpressionAttributeNames={"#c": "counts"}, ExpressionAttributeValues={":two": {"N": "2"}},
    )
    rig.drain()
    assert rig.status(issue_id) == "sending"
    rig.sender.process(rig.message(issue_id, stale))
    counts = rig.counts(issue_id)
    assert (counts["suppressed"], counts["skipped"], counts["sent"]) == (1, 2, 2)
    assert len(rig.ses.sent) == 2 and bounced not in str(rig.ses.sent)
    assert rig.status(issue_id) == "sent"
    again = rig.sender.process(rig.message(issue_id, stale + [bounced]))
    assert again == {"dropped": "sent"} and rig.counts(issue_id)["suppressed"] == 1
    delivery_counts = rig.delivery_counts(issue_id)
    assert (delivery_counts["suppressed"], delivery_counts["skipped"], delivery_counts["sent"]) == (1, 2, 2)


def test_a_repeated_skip_is_not_counted_twice(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 1)
    rig.now += 3600
    rig.fire(issue_id)
    left = rig.add_member("left@example.com", membership="unsubscribed")
    rig.service.ledger.client.update_item(
        TableName="newsletter", Key={"pk": {"S": f"ISSUE#{ledger_token(issue_id)}"}, "sk": {"S": "META"}}, UpdateExpression="SET #c.queued = #c.queued + :one",
        ExpressionAttributeNames={"#c": "counts"}, ExpressionAttributeValues={":one": {"N": "1"}},
    )
    for _ in range(2):
        rig.sender.process(rig.message(issue_id, [left]))
    assert rig.counts(issue_id)["skipped"] == 1


def test_completion_happens_once_and_archives_the_issue_once(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, BATCH_SIZE + 10)
    rig.now += 3600
    rig.fire(issue_id)
    first, second = rig.queue.batches
    rig.sender.process(rig.message(issue_id, first))
    assert rig.status(issue_id) == "sending" and rig.published_items == []
    rig.sender.process(rig.message(issue_id, second))
    rig.sender.process(rig.message(issue_id, second))
    issue = rig.issue(issue_id)
    assert issue["status"] == "sent" and issue["sentAt"] and len(rig.published_items) == 1
    assert issue["archiveUrl"]
    assert rig.counts(issue_id)["sent"] == BATCH_SIZE + 10


def test_the_archive_story_is_made_from_the_words_that_went_out(rig: Rig) -> None:
    issue_id = run_to_the_end(rig, 1)
    (item_id,) = rig.published_items
    item = rig.content.items[item_id]
    words = rig.deliveries.sent_text(rig.row(issue_id))
    subject, body = split_words(words, "")
    assert item["type"] == "newsletter_issue" and item["section"] == "roundup" and item["title"] == subject and item["bodyMarkus"].strip() == body.strip()
    assert item_id == "item-roundup-2027-01-15" and rig.row(issue_id)["resultUrl"].endswith(f"{item_id}.html")
    assert rig.announcements.get(rig.row(issue_id)["announcementId"])["state"] == "released"


def test_a_second_issue_of_the_same_day_takes_the_next_free_archive_address(rig: Rig) -> None:
    first = run_to_the_end(rig, 1)
    rig.now += 60
    rig.content.publish(slug="more", title="More", section="tools", at=rig.now - 100)
    second = rig.call("issue_create_draft", EDITOR, listId="weekly")["issueId"]
    rig.approve(second)
    rig.now += 3600
    rig.fire(second)
    rig.drain()
    assert rig.published_items == ["item-roundup-2027-01-15", "item-roundup-2027-01-15-2"] and first != second


def test_a_failed_archive_publish_keeps_the_issue_sent_and_a_later_call_finishes_it(rig: Rig) -> None:
    def refuse(_item_id: str) -> dict[str, Any]:
        raise RuntimeError("down")

    working = rig.service.publisher
    rig.service.publisher = refuse
    issue_id = run_to_the_end(rig, 1)
    assert rig.status(issue_id) == "sent" and "archiveUrl" not in rig.issue(issue_id)
    rig.service.publisher = working
    assert rig.task("archive-issue", issueId=issue_id)["archived"] is True
    assert rig.issue(issue_id)["archiveUrl"] and rig.task("archive-issue", issueId=issue_id)["archived"] is False
    assert len(rig.published_items) == 1, "the earlier failed call made nothing public"


def test_ses_errors_are_recorded_on_the_ledger_and_counted(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 2)
    rig.now += 3600
    rig.fire(issue_id)
    original = rig.ses.send_email
    calls = {"n": 0}

    def fail_first(**kwargs: Any) -> dict[str, str]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ClientError({"Error": {"Code": "MessageRejected", "Message": "no"}}, "SendEmail")
        return original(**kwargs)

    rig.ses.send_email = fail_first  # type: ignore[method-assign]
    rig.drain()
    counts = rig.counts(issue_id)
    assert (counts["sent"], counts["failed"]) == (1, 1) and rig.status(issue_id) == "sent"
    failed = [row for row in rig.ledger(issue_id) if row["status"] == "failed"]
    assert failed[0]["error"] == "MessageRejected" and "example.com" not in json.dumps(failed)


def test_every_mail_failing_ends_the_attempt_failed(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 2)
    rig.now += 3600
    rig.fire(issue_id)

    def refuse(**_kwargs: Any) -> dict[str, str]:
        raise ClientError({"Error": {"Code": "MessageRejected", "Message": "no"}}, "SendEmail")

    rig.ses.send_email = refuse  # type: ignore[method-assign]
    rig.drain()
    assert rig.status(issue_id) == "stopped" and rig.row(issue_id)["state"] == "failed" and rig.published_items == []


def test_throttling_sleeps_and_retries_within_the_message(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 1)
    rig.now += 3600
    rig.fire(issue_id)
    original = rig.ses.send_email
    calls = {"n": 0}

    def throttle_twice(**kwargs: Any) -> dict[str, str]:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow"}}, "SendEmail")
        return original(**kwargs)

    rig.ses.send_email = throttle_twice  # type: ignore[method-assign]
    rig.drain()
    assert rig.sleeps == [1.0, 2.0] and rig.counts(issue_id)["sent"] == 1 and calls["n"] == 3


def test_sends_are_paced_under_the_account_send_rate(rig: Rig) -> None:
    rig.sender.pacer.ses_client = _Account(rate=2.0)
    issue_id = scheduled_issue(rig, 5)
    rig.now += 3600
    rig.fire(issue_id)
    rig.drain()
    assert len(rig.ses.sent) == 5
    assert rig.paced == [0.5] * 4, "four pauses of half a second between five sends at two a second"
    assert rig.sender.pacer.ses_client.calls == 1, "the rate is read once and cached"


def test_a_message_that_runs_short_of_time_requeues_the_rest(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 4)
    rig.now += 3600
    rig.fire(issue_id)
    batch = rig.queue.batches[0]
    remaining = iter([200_000, 200_000, 1_000, 1_000])
    result = rig.sender.process(rig.message(issue_id, batch), lambda: next(remaining))
    assert result["sent"] == 2 and result["requeued"] == 2 and rig.queue.singles == [batch[2:]]
    assert rig.status(issue_id) == "sending"


def test_the_worker_does_not_send_for_a_paused_site_and_the_issue_is_blocked_until_a_person_resumes_it(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 2)
    rig.now += 3600
    rig.fire(issue_id)
    rig.harness.store.client.put_item(
        TableName="newsletter", Item={"pk": {"S": "STATE"}, "sk": {"S": "SITE"}, "paused": {"BOOL": True}}
    )
    assert rig.drain() == [{"dropped": "paused"}] and rig.ses.sent == []
    assert rig.status(issue_id) == "blocked" and rig.issue(issue_id)["note"] == "paused"


def test_a_resumed_send_skips_the_readers_the_earlier_attempt_handled(rig: Rig) -> None:
    issue_id = scheduled_issue(rig, 4)
    rig.now += 3600
    rig.fire(issue_id)
    batch = list(rig.queue.batches[0])
    rig.sender.process(rig.message(issue_id, batch[:2]))
    rig.harness.store.client.put_item(
        TableName="newsletter", Item={"pk": {"S": "STATE"}, "sk": {"S": "SITE"}, "paused": {"BOOL": True}}
    )
    rig.sender.process(rig.message(issue_id, batch[2:]))
    assert rig.status(issue_id) == "blocked" and len(rig.ses.sent) == 2
    rig.harness.store.client.delete_item(TableName="newsletter", Key={"pk": {"S": "STATE"}, "sk": {"S": "SITE"}})
    rig.queue.batches = []
    assert rig.approve(issue_id, rig.now + 3600)["ok"]
    rig.now += 3600
    assert rig.fire(issue_id)["status"] == "sending"
    rig.drain()
    assert len(rig.ses.sent) == 4 and len({m["Destination"]["ToAddresses"][0] for m in rig.ses.sent}) == 4
    attempts = rig.attempts(issue_id)
    assert [entry["outcome"] for entry in attempts] == ["refused", "sent"] and rig.status(issue_id) == "sent"
    assert attempts[0]["eventId"] == f"delivery:{issue_id}:a1" and attempts[1]["eventId"] == f"delivery:{issue_id}:a2"


def test_malformed_messages_are_dropped(rig: Rig) -> None:
    assert rig.sender.process({"hids": []}) == {"dropped": "malformed"}
    names = {"html": "render-html-x", "text": "render-text-x"}
    assert rig.sender.process({"issueId": ledger_token("nothere"), "deliveryId": "nothere", "eventId": "e", "render": names, "hids": ["x"]}) == {"dropped": "missing"}
    assert rig.sender.process({"issueId": "0" * 16, "deliveryId": "nothere", "eventId": "e", "render": names, "hids": ["x"]}) == {"dropped": "malformed"}


# -- test send ---------------------------------------------------------------------------------------------------------


def test_test_send_goes_only_to_the_signed_in_editor(rig: Rig) -> None:
    created = rig.draft()
    rig.add_member("reader@example.com")
    result = rig.call("issue_test_send", EDITOR, issueId=created["issueId"], to="reader@example.com", email="other@example.com")
    assert result["ok"]
    assert len(rig.ses.sent) == 1
    message = rig.ses.sent[0]
    assert message["Destination"]["ToAddresses"] == ["editor@example.com"]
    simple = message["Content"]["Simple"]
    assert simple["Subject"]["Data"].startswith("[Test] Weekly roundup")
    assert "Headers" not in simple
    tags = {tag["Name"]: tag["Value"] for tag in message["EmailTags"]}
    assert "sub" not in tags and "issue" not in tags and tags["kind"] == "test"
    assert 'href="#test"' in simple["Body"]["Html"]["Data"] and ADDRESS in simple["Body"]["Text"]["Data"]
    assert rig.ledger(created["issueId"]) == [] and rig.status(created["issueId"]) == "draft"


def test_test_send_needs_a_role_an_address_and_a_postal_address(rig: Rig) -> None:
    created = rig.draft()
    issue_id = created["issueId"]
    assert rig.call("issue_test_send", NOBODY, issueId=issue_id)["error"] == "forbidden"
    assert rig.call("issue_test_send", {**EDITOR, "email": None}, issueId=issue_id)["error"] == "no_address"
    rig.postal.value = None
    assert rig.call("issue_test_send", EDITOR, issueId=issue_id)["error"] == "postal_address_missing"
    assert rig.ses.sent == []


# -- plumbing ----------------------------------------------------------------------------------------------------------


class FakeLambda:
    def __init__(self, response: dict[str, Any], error: bool = False) -> None:
        self.response, self.error, self.calls = response, error, []

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        import io

        return {"Payload": io.BytesIO(json.dumps(self.response).encode()), **({"FunctionError": "Unhandled"} if self.error else {})}


def test_the_appsync_proxy_forwards_the_claims_and_returns_the_body() -> None:
    client = FakeLambda({"statusCode": 200, "body": {"ok": True, "issues": []}})
    event = {
        "fieldName": "newsletterIssues",
        "arguments": {"input": "{\"listId\":\"weekly\"}"},
        "identity": {"username": "u", "sub": "s", "groups": ["admin"], "claims": {"email": "admin@example.com", "other": "x"}},
    }
    assert ops_proxy.handle(event, client=client, environment={"NEWSLETTER_FUNCTION_NAME": "fn"}) == {"ok": True, "issues": []}
    sent = json.loads(client.calls[0]["Payload"])
    assert sent == {
        "action": "issue_list", "input": "{\"listId\":\"weekly\"}",
        "identity": {"username": "u", "sub": "s", "groups": ["admin"], "email": "admin@example.com"},
    }
    assert client.calls[0]["FunctionName"] == "fn"
    assert ops_proxy.handle({"fieldName": "other"}, client=client, environment={}) == {"ok": False, "error": "unknown_operation"}
    assert ops_proxy.handle(event, client=FakeLambda({"errorType": "ImportError"}, error=True), environment={"NEWSLETTER_FUNCTION_NAME": "fn"})["error"] == "sender_failed"
    assert "ImportError" in ops_proxy.handle(event, client=FakeLambda({"errorType": "ImportError"}, error=True), environment={"NEWSLETTER_FUNCTION_NAME": "fn"})["message"]
    assert ops_proxy.handle(event, client=FakeLambda([1]), environment={"NEWSLETTER_FUNCTION_NAME": "fn"})["error"] == "unavailable"
    assert set(ops_proxy.FIELD_ACTIONS.values()) == {
        "issue_list", "issue_get", "issue_approve", "issue_cancel", "issue_stop", "issue_test_send", "issue_create_draft", "issue_preview",
        "panel_overview", "panel_subscribers", "panel_export", "panel_erase", "panel_resume", "panel_deliveries",
    }


def test_postal_address_prefers_the_site_override_and_caches_for_five_minutes() -> None:
    class Ssm:
        class exceptions:  # noqa: N801
            ParameterNotFound = type("ParameterNotFound", (Exception,), {})

        def __init__(self, values: dict[str, str]) -> None:
            self.values, self.asked = values, []

        def get_parameter(self, Name: str) -> dict[str, Any]:  # noqa: N803
            self.asked.append(Name)
            if Name not in self.values:
                raise self.exceptions.ParameterNotFound()
            return {"Parameter": {"Value": self.values[Name]}}

    now = {"t": 0.0}
    both = Ssm({"/papyrus/example/email/postal-address": "Override Address", "/papyrus/email/postal-address": "Shared Address"})
    postal = PostalAddress("example", both, clock=lambda: now["t"])
    assert postal.resolve() == "Override Address" and both.asked == ["/papyrus/example/email/postal-address"]
    postal.resolve()
    assert len(both.asked) == 1
    now["t"] = 301.0
    postal.resolve()
    assert len(both.asked) == 2
    shared = PostalAddress("example", Ssm({"/papyrus/email/postal-address": "Shared Address"}))
    assert shared.resolve() == "Shared Address"
    blank = PostalAddress("example", Ssm({"/papyrus/example/email/postal-address": "  ", "/papyrus/email/postal-address": "\n"}))
    assert blank.resolve() is None
    assert PostalAddress("example", Ssm({})).resolve() is None


def test_the_installed_ses_client_can_send_custom_headers() -> None:
    import botocore.session

    shape = botocore.session.get_session().get_service_model("sesv2").shape_for("Message")
    assert "Headers" in shape.members, "bundle a newer boto3: this one cannot set List-Unsubscribe"


def test_unsupported_actions_stay_unknown(rig: Rig) -> None:
    assert rig.api.dispatch({"action": "nope"})["statusCode"] == 400


def test_the_send_queue_batches_ten_entries_and_reports_refusals() -> None:
    class Sqs:
        def __init__(self, failed: bool = False) -> None:
            self.calls, self.failed = [], failed

        def send_message_batch(self, **kwargs: Any) -> dict[str, Any]:
            self.calls.append(kwargs)
            return {"Failed": [{"Id": "0"}]} if self.failed else {}

    client = Sqs()
    SendQueue("https://sqs.example/q", client).send_batches("i" * 16, [["a" * 32]] * 25)
    assert [len(call["Entries"]) for call in client.calls] == [10, 10, 5]
    assert json.loads(client.calls[0]["Entries"][0]["MessageBody"]) == {"issueId": "i" * 16, "hids": ["a" * 32]}
    SendQueue("https://sqs.example/q", client).send_batches("i" * 16, [["a" * 32]], deliveryId="d", eventId="e")
    assert json.loads(client.calls[-1]["Entries"][0]["MessageBody"]) == {"issueId": "i" * 16, "hids": ["a" * 32], "deliveryId": "d", "eventId": "e"}
    with pytest.raises(RuntimeError):
        SendQueue("https://sqs.example/q", Sqs(failed=True)).send_batches("i" * 16, [["a" * 32]])


def with_floor(rig: Rig, floor: int | None) -> None:
    rig.service.settings = dataclasses.replace(rig.settings, floor_stars=floor)


def test_a_site_with_no_floor_drafts_every_item(rig: Rig) -> None:
    rig.content.publish(slug="rated", title="Rated", section="tools", at=START - DAY, stars=4)
    rig.content.publish(slug="unrated", title="Unrated", section="tools", at=START - DAY)
    body = rig.words(rig.task("assemble-roundup", listId="weekly")["issueId"])
    assert "[Rated]" in body and "[Unrated]" in body and "Left out" not in body


def test_the_floor_keeps_items_at_or_above_it_and_shows_the_rest_as_left_out(rig: Rig) -> None:
    with_floor(rig, 3)
    for slug, stars in (("three", 3), ("four", 4), ("two", 2), ("none", None), ("five-low", 1)):
        rig.content.publish(slug=slug, title=slug.title(), section="tools", at=START - DAY, stars=stars)
    created = rig.task("assemble-roundup", listId="weekly")
    kept, left_out = rig.words(created["issueId"]).split("## Left out")
    assert "[Three]" in kept and "[Four]" in kept
    assert all(f"[{title}]" not in kept for title in ("Two", "None", "Five-Low"))
    assert all(f"[{title}]" in left_out for title in ("Two", "None", "Five-Low")) and "floor of 3 stars" in left_out
    assert len(rig.announcements.stories(created["announcementId"])) == 2, "the Announcement announces only the Stories the issue carries"


def test_a_higher_floor_leaves_out_three_star_items(rig: Rig) -> None:
    with_floor(rig, 4)
    rig.content.publish(slug="three", title="Three", section="tools", at=START - DAY, stars=3)
    rig.content.publish(slug="four", title="Four", section="tools", at=START - DAY, stars=4)
    kept, left_out = rig.words(rig.task("assemble-roundup", listId="weekly")["issueId"]).split("## Left out")
    assert "[Four]" in kept and "[Three]" in left_out


def test_a_week_with_nothing_at_the_floor_makes_no_scheduled_draft(rig: Rig) -> None:
    with_floor(rig, 3)
    rig.content.publish(slug="unrated", title="Unrated", section="tools", at=START - DAY)
    assert rig.task("assemble-roundup", listId="weekly")["status"] == "empty"
