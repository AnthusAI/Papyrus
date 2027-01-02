"""A roundup issue as an Announcement and an email Delivery (features_backend/announcements/roundup-issues-on-the-new-records.feature). The steps run the newsletter plugin's real issue
service over the in-memory records of the records specs and a moto table for the readers' ledger; the shared steps (a site with a weekly roundup, an admin approves, the schedule fires, the
worker handles the queued messages) are those of newsletter_roundup_steps.py."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import records  # noqa: E402
from papyrus_content.newsletter.issue_records import ledger_token, split_words  # noqa: E402
from papyrus_content.newsletter.issues_test import ADMIN, WEEK  # noqa: E402
from papyrus_content.newsletter.store import iso  # noqa: E402

PAUSED = {"pk": {"S": "STATE"}, "sk": {"S": "SITE"}, "paused": {"BOOL": True}}


def row(context) -> dict:
    return context.rig.row(context.issue_id)


@then('the Announcement "{key}" exists and announces {count:d} Story')
def announcement_exists(context, key: str, count: int) -> None:
    assert key == f"roundup:weekly:{WEEK}", key
    decision = context.rig.announcements.by_dedupe_key(key)
    assert decision is not None and decision["id"] == row(context)["announcementId"]
    assert len(context.rig.announcements.stories(decision["id"])) == count


@then('the issue is the one email Delivery of that Announcement, for the list "{list_id}", waiting for a hard approval')
def one_delivery(context, list_id: str) -> None:
    delivery = row(context)
    siblings = context.rig.deliveries.for_announcement(delivery["announcementId"])
    assert [each["id"] for each in siblings] == [context.issue_id]
    assert (delivery["channel"], delivery["audience"], delivery["approval"], delivery.get("approvedVersion")) == ("email", [list_id], "hard", None)


@when("the schedule drafts the roundup again")
def draft_again(context) -> None:
    context.second = context.rig.task("assemble-roundup", listId="weekly")


@then("the roundup catalog holds {announcements:d} Announcement and {deliveries:d} Delivery")
def catalog_holds(context, announcements: int, deliveries: int) -> None:
    assert len(context.rig.backend.rows("AnnouncementDecision")) == announcements
    assert len(context.rig.backend.rows("Delivery")) == deliveries


@then("the second draft names the same issue")
def second_draft(context) -> None:
    assert context.second["status"] == "exists" and context.second["issueId"] == context.issue_id


@then("the issue's words begin with its subject as a heading")
def words_have_subject(context) -> None:
    text = context.rig.words(context.issue_id)
    subject, body = split_words(text, "")
    assert text.startswith(f"# {subject}\n") and subject.startswith("Weekly roundup: ") and body.strip()


@then("the issue's catalog row holds the key and hash of its words and no text")
def row_has_no_text(context) -> None:
    delivery = row(context)
    assert delivery["textKey"] and delivery["contentHash"]
    assert not [name for name in records.TEXT_FIELDS if delivery.get(name)]
    assert "A story" in context.rig.words(context.issue_id) and "A story" not in str(delivery), "the Story's title is in the file, not on the row"


@then('the Delivery is approved by "{who}" for its newest version and goes an hour from now')
def approved(context, who: str) -> None:
    delivery = row(context)
    assert (delivery["approvedBy"], int(delivery["approvedVersion"]), int(delivery["version"])) == (who, 1, 1)
    assert delivery["releaseAt"] == iso(context.rig.now + 3600)


@then("the Delivery has one attempt, which is sent")
def one_attempt(context) -> None:
    attempts = context.rig.attempts(context.issue_id)
    assert [entry["outcome"] for entry in attempts] == ["sent"] and attempts[0]["eventId"] == f"delivery:{context.issue_id}:a1"


@then("the Delivery counts {queued:d} queued and {sent:d} sent")
def counts(context, queued: int, sent: int) -> None:
    ledger = context.rig.counts(context.issue_id)
    delivery = context.rig.delivery_counts(context.issue_id)
    assert (ledger["queued"], ledger["sent"]) == (queued, sent)
    assert (delivery["sent"], delivery["queued"]) == (sent, 0), "nobody is left queued once the attempt is answered"
    assert delivery["failed"] == 0 and delivery["suppressed"] == 0


@then("the Delivery's result address is the archive page")
def result_address(context) -> None:
    url = row(context)["resultUrl"]
    assert url == f"https://news.example.com/roundup/{context.rig.published_items[0]}.html"


@then("the Announcement is released")
def released(context) -> None:
    assert context.rig.announcements.get(row(context)["announcementId"])["state"] == "released"


@then("the newsletter table holds only the issue's counters and one send row for each reader")
def table_keeps_ledger(context) -> None:
    items = context.rig.harness.store.client.scan(TableName="newsletter")["Items"]
    issue_rows = [item for item in items if item["pk"]["S"].startswith(("ISSUE#", "ROUNDUP#"))]
    token = ledger_token(context.issue_id)
    assert {item["pk"]["S"] for item in issue_rows} == {f"ISSUE#{token}"}
    assert sorted(item["sk"]["S"].split("#")[0] for item in issue_rows) == ["META", "SEND", "SEND", "SEND"]


@then("no row of the newsletter table holds the issue's subject, status, approval or words")
def table_holds_no_issue(context) -> None:
    items = context.rig.harness.store.client.scan(TableName="newsletter")["Items"]
    meta = next(item for item in items if item["sk"]["S"] == "META" and item["pk"]["S"].startswith("ISSUE#"))
    assert set(meta) <= {"pk", "sk", "eventId", "counts", "createdAt", "enqueuedAt"}
    assert not [item for item in items if {"subject", "html", "text", "approvedBy", "bodyMarkus"} & set(item)]


@when("one message is handled and then the site is paused")
def pause_part_way(context) -> None:
    rig = context.rig
    batch = list(rig.queue.batches[0])
    context.first_half = batch[:2]
    rig.sender.process(rig.message(context.issue_id, context.first_half))
    rig.harness.store.client.put_item(TableName="newsletter", Item=PAUSED)
    rig.sender.process(rig.message(context.issue_id, batch[2:]))
    rig.queue.batches = []


@when("the site is resumed and an admin approves the issue again")
def resume_and_approve(context) -> None:
    rig = context.rig
    rig.harness.store.client.delete_item(TableName="newsletter", Key={"pk": PAUSED["pk"], "sk": PAUSED["sk"]})
    assert rig.call("issue_approve", ADMIN, issueId=context.issue_id, sendAt=iso(rig.now + 3600))["ok"]


@then("the Delivery has {count:d} attempts, the first refused and the second sent")
def two_attempts(context, count: int) -> None:
    assert [entry["outcome"] for entry in context.rig.attempts(context.issue_id)] == ["refused", "sent"][:count]
