"""The issue Story as a list's working document (the behaviour is features_backend/announcements/list-working-document.feature, PPY-2c29e5)."""
from __future__ import annotations

import pytest

from papyrus_content import story_reporting as sr
from papyrus_content.announcements import delivery_lock, issue_story, records
from papyrus_content.announcements.assembly import Assembly, Pick
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries
from papyrus_content.announcements.delivery_versions import NotEditable, StaleVersion
from papyrus_content.announcements.fakes import StoryRecordsBackend, story_documents
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.list_cadence.settings import validate_document
from papyrus_content.list_cadence.story_issue import make_issue

KEY = "roundup:weekly:2026-W48"
SEND = "2026-11-23T09:00:00Z"
BEFORE_LOCK, AT_LOCK = "2026-11-20T09:00:00Z", "2026-11-23T09:00:00Z"


def entry(**changes):
    base = {"name": "Weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
            "workingDocument": "story", "issueType": "roundup_issue", "template": "roundup", "agent": "assembler", "rung": "prepare", **changes}
    return validate_document({"schemaVersion": 1, "lists": {"weekly": base}})["lists"]["weekly"]


class Site:
    def __init__(self, **changes):
        self.backend = StoryRecordsBackend()
        self.deliveries = Deliveries(self.backend, MemoryDeliveryFiles(self.backend), documents=story_documents(self.backend))
        self.announcements = Announcements(self.backend, self.deliveries)
        self.documents = self.deliveries.documents
        self.entry = entry(**changes)
        outcome, self.delivery, self.lineage = make_issue(self.announcements, self.entry, KEY, "prepare", SEND, list_id="weekly", account_id="site-one", by="assembler", now=BEFORE_LOCK,
                                                          trigger="schedule")
        self.assembly = Assembly(versions=self.documents)

    def row(self):
        return self.deliveries.get(self.delivery["id"])

    def fill(self, *names, now=BEFORE_LOCK):
        picks = [Pick(story=name, url=f"https://machines.example/{name}", blurb=f"[{name}](https://machines.example/{name}) About {name}.", stars=4) for name in names]
        return self.assembly.fill(self.lineage, picks, by="assembler", now=now)

    def edit_in_the_story_editor(self, body=None, title=None, now=BEFORE_LOCK):
        """A person saves the Story with the ordinary Story editor: a new Story version that knows nothing of the issue's blocks."""
        head = self.documents.row(self.lineage)
        sr.save_story_version(self.backend, self.lineage, front_matter_yaml=f'title: "{title or head["_title"]}"\n', body_markus=body if body is not None else head["_body"], actor="ada",
                              change_reason="edited", now=now, expected_current_id=head["_head"],
                              atomic_persist=lambda lineage, current, following: self.documents.persist(lineage, current, following, head["_updated_at"]))


def test_one_issue_story_is_made_per_period_and_a_retry_makes_no_second_one():
    site = Site()
    again = make_issue(site.announcements, site.entry, KEY, "prepare", SEND, list_id="weekly", account_id="site-one", by="assembler", now=BEFORE_LOCK, trigger="schedule")
    assert again[2] == site.lineage == issue_story.issue_lineage(KEY) and again[0].created is False
    assert [row["id"] for row in site.backend.items.values() if row["lineageId"] == site.lineage] == [f"{site.lineage}-v1"]
    assert issue_story.working_story_of(site.row()) == site.lineage and site.row()["state"] == "ready"


def test_two_writers_against_one_version_leave_one_winner_and_the_loser_is_told_who_replaced_it():
    site = Site()
    version = int(site.documents.row(site.lineage)["version"])
    site.fill("tide-tables")
    with pytest.raises(StaleVersion, match="replaced version 1"):
        site.assembly.versions._write(site.lineage, replaces=version, by="bo", owner="human", compose=lambda *args: None, note="late")


def test_a_person_editing_in_the_story_editor_owns_what_they_changed_and_a_refill_never_changes_it():
    site = Site()
    site.fill("tide-tables")
    body = site.documents.row(site.lineage)["_body"]
    site.edit_in_the_story_editor(body="My own introduction.\n\n" + body)
    flags = site.assembly.versions.row(site.lineage)["versions"][-1]["blocks"]
    assert [(b["owner"], b["pinned"]) for b in flags] == [("human", True), ("machine", False)]
    site.fill("slow-water")
    text = site.documents.row(site.lineage)["_body"]
    assert text.startswith("My own introduction.") and "slow-water" in text


def test_a_removal_needs_a_reason_and_the_story_is_never_added_back_to_this_issue():
    site = Site()
    site.fill("tide-tables", "slow-water")
    version = int(site.documents.row(site.lineage)["version"])
    with pytest.raises(Exception, match="reason"):
        site.assembly.drop(site.lineage, "slow-water", replaces=version, by="ada", reason=" ")
    site.assembly.drop(site.lineage, "slow-water", replaces=version, by="ada", reason="off topic this week")
    refill = site.fill("tide-tables", "slow-water")
    assert refill.left_out["slow-water"] == "a person removed it from this issue" and [slot["story"] for slot in site.assembly.slots(site.lineage)] == ["tide-tables"]
    (record,) = site.assembly.removed(site.lineage)
    assert (record["by"], record["reason"]) == ("ada", "off topic this week")


def test_the_delivery_is_the_story_rendered_and_its_words_are_not_edited_as_a_delivery():
    site = Site()
    site.fill("tide-tables")
    row = issue_story.sync(site.deliveries, site.documents, site.delivery["id"], by="assembler", now=BEFORE_LOCK)
    story = site.documents.row(site.lineage)
    assert site.deliveries.text(row) == issue_story.render(story["_title"], story["_body"]) and "[tide-tables]" in site.deliveries.text(row)
    from papyrus_content.announcements.delivery_versions import Versions

    with pytest.raises(NotEditable, match="edit the Story"):
        Versions(site.deliveries).save(row["id"], replaces=int(row["version"]), text="Other words.", by="ada")


def test_an_issue_with_no_entries_cannot_be_approved():
    site = Site()
    with pytest.raises(records.RecordError, match="no entries"):
        issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)


def test_approval_names_a_story_version_and_an_edit_after_it_takes_the_approval_back():
    site = Site()
    site.fill("tide-tables")
    approved = issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)
    assert site.deliveries.is_approved(approved) and issue_story.paused(site.deliveries, approved)
    site.edit_in_the_story_editor(body="A new intro.\n\n" + site.documents.row(site.lineage)["_body"], now="2026-11-21T09:00:00Z")
    after = issue_story.sync(site.deliveries, site.documents, site.delivery["id"], by="assembler", now="2026-11-21T09:05:00Z")
    assert after.get("approvedVersion") is None and not issue_story.paused(site.deliveries, after) and "A new intro." in site.deliveries.text(after)


def test_at_the_lock_time_the_delivery_is_rendered_from_the_story_and_an_unapproved_hard_issue_waits_for_a_person():
    site = Site()
    site.fill("tide-tables")
    site.edit_in_the_story_editor(body="Late intro.\n\n" + site.documents.row(site.lineage)["_body"], now="2026-11-22T09:00:00Z")
    outcome = delivery_lock.lock_at_time(site.deliveries, site.delivery["id"], now=AT_LOCK)
    assert outcome.action == delivery_lock.WAITING_FOR_PERSON and "Late intro." in site.deliveries.text(site.row()) and not site.row().get("lockedAt")


def test_an_approved_unchanged_issue_locks_the_story_version_that_was_approved():
    site = Site()
    site.fill("tide-tables")
    issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)
    outcome = delivery_lock.lock_at_time(site.deliveries, site.delivery["id"], now=AT_LOCK)
    assert outcome.locked and site.row()["lockedVersion"] == site.row()["approvedVersion"]


def test_an_empty_issue_at_its_lock_time_is_not_locked_and_the_admins_are_told():
    site = Site()
    outcome = delivery_lock.lock_at_time(site.deliveries, site.delivery["id"], now=AT_LOCK)
    assert outcome.action == delivery_lock.EMPTY_ISSUE and outcome.flag and not site.row().get("lockedAt")


def test_after_the_send_the_issue_story_is_published_once(monkeypatch):
    site = Site()
    site.fill("tide-tables")
    published = []
    import papyrus_content.publishing as publishing

    monkeypatch.setattr(publishing, "publish_item", lambda client, item_id, **kw: published.append((item_id, kw["approved_by"])) or client.update_record("Item", {"id": item_id, "stage": "published"}))
    row = issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)
    sent = {**row, "state": "sent"}
    assert issue_story.publish_sent(site.deliveries, sent, by="worker", now=SEND) == f"{site.lineage}-v2"
    issue_story.publish_sent(site.deliveries, sent, by="worker", now=SEND)
    assert published == [(f"{site.lineage}-v2", "ada")]


def test_an_entry_rated_under_the_floor_after_approval_is_taken_out_and_the_issue_returns_to_draft():
    from papyrus_content.list_cadence import assembler
    from papyrus_content.list_cadence.announce import Candidate
    from papyrus_content.announcements.links import StoryRef
    from papyrus_content.list_cadence.store import ListState

    site = Site()
    site.fill("tide-tables", "slow-water")
    issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)
    ratings = {"tide-tables": 4, "slow-water": 2}
    services = assembler.Services(state=lambda: ListState(1, {"lists": {"weekly": site.entry}}), announcements=site.announcements, qualified=lambda since: [],
                                  stars=lambda lineages: {name: ratings[name] for name in lineages}, account_id="site-one")
    (done,) = assembler.assemble(services, policy_rung=lambda list_id: "prepare", now="2026-11-21T09:00:00Z")
    assert done.removed == ["slow-water"]
    row = site.row()
    assert row.get("approvedVersion") is None and "slow-water" not in site.deliveries.text(row) and "tide-tables" in site.deliveries.text(row)
    assert [record["kind"] for record in site.assembly.removed(site.lineage)] == ["below_floor"]


def test_two_stories_of_one_source_are_one_entry_the_first_eligible_wins_and_the_other_is_said_to_be_a_duplicate():
    site = Site()
    groups = {"tide-tables": "reference-1", "tide-tables-again": "reference-1", "slow-water": "reference-2"}
    picks = [Pick(story=name, url=f"https://machines.example/{name}", blurb=f"[{name}](https://machines.example/{name}) About.", stars=4) for name in groups]
    filled = site.assembly.fill(site.lineage, picks, by="assembler", now=BEFORE_LOCK, groups=groups)
    assert filled.added == ["tide-tables", "slow-water"] and filled.left_out == {"tide-tables-again": "a duplicate of tide-tables, which is in the issue"}
    later = site.assembly.fill(site.lineage, picks[:2], by="assembler", now=BEFORE_LOCK, groups=groups)   # a later run offers the twin again: still not added
    assert later.added == [] and "tide-tables-again" in later.left_out and "duplicate" in later.left_out["tide-tables-again"]


def test_a_retired_story_leaves_the_issue_even_pinned_and_even_when_approved():
    from papyrus_content.list_cadence import assembler
    from papyrus_content.list_cadence.store import ListState

    site = Site()
    site.fill("tide-tables", "slow-water")
    version = int(site.documents.row(site.lineage)["version"])
    site.assembly.pin(site.lineage, "slow-water", replaces=version, by="ada")
    issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)
    services = assembler.Services(state=lambda: ListState(1, {"lists": {"weekly": site.entry}}), announcements=site.announcements, qualified=lambda since: [],
                                  stars=lambda lineages: {name: 4 for name in lineages}, account_id="site-one", retired=lambda lineages: [name for name in lineages if name == "slow-water"])
    (done,) = assembler.assemble(services, policy_rung=lambda list_id: "prepare", now="2026-11-21T09:00:00Z")
    assert done.removed == ["slow-water"] and site.row().get("approvedVersion") is None
    assert [record["kind"] for record in site.assembly.removed(site.lineage)] == ["retired"]


def test_a_story_whose_twin_an_earlier_issue_sent_is_left_out_as_a_duplicate_across_issues(monkeypatch):
    from papyrus_content import story_reporting

    site = Site()
    site.fill("tide-tables")
    row = issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)
    sent = {**row, "state": "sent"}
    monkeypatch.setattr(sr, "current_story_version", lambda client, lineage: {"id": f"{lineage}-v1", "versionNumber": 1})
    assert issue_story.record_sent_stories(site.deliveries, sent, now=SEND) == ["tide-tables"]
    # The next period's issue: a Story on the same source as "tide-tables" qualifies. Its twin was announced by this issue, which is not the next one.
    monkeypatch.setattr(story_reporting, "stories_based_on_reference", lambda client, reference: [{"storyLineageId": "tide-tables", "role": "based_on"}, {"storyLineageId": "tides-again", "role": "based_on"}])
    twins = issue_story.sent_twins(site.backend, site.announcements, "weekly", "roundup:weekly:2026-W49", {"tides-again": "reference-1"})
    assert twins == {"tides-again": "tide-tables"}
    assert issue_story.sent_twins(site.backend, site.announcements, "weekly", KEY, {"tides-again": "reference-1"}) == {}   # the issue itself is not an earlier one
    assert issue_story.sent_twins(site.backend, site.announcements, "daily", "roundup:daily:2026-12-01", {"tides-again": "reference-1"}) == {}   # nor is another list's issue
    picks = [Pick(story="tides-again", url="https://machines.example/tides-again", blurb="[t](https://machines.example/tides-again) About.", stars=4)]
    filled = site.assembly.fill(site.lineage, picks, by="assembler", now=SEND, sent_twins=twins)
    assert filled.left_out == {"tides-again": "a duplicate of tide-tables, which an earlier issue sent"}


def test_a_story_issue_goes_all_the_way_through_the_announcements_path_and_is_published_after_the_send(monkeypatch):
    """The whole chain with nothing of the newsletter plugin in it: the issue Story is approved, locks at its time, is handed to the email channel (Caducus's contract, here its stand-in) as an
    attempt of the Delivery, and when the attempt closes as sent the Story is published and its Announcement announces what it carried."""
    from papyrus_content import story_reporting
    from papyrus_content.announcements.attempts import Attempts
    from papyrus_content.announcements.attempts_fakes import FakeChannel
    import papyrus_content.publishing as publishing

    site = Site()
    site.fill("tide-tables")
    issue_story.approve(site.deliveries, site.documents, site.delivery["id"], by="ada", now=BEFORE_LOCK)
    assert delivery_lock.lock_at_time(site.deliveries, site.delivery["id"], now=AT_LOCK).locked
    published = []
    monkeypatch.setattr(publishing, "publish_item", lambda client, item_id, **kw: published.append(item_id) or client.update_record("Item", {"id": item_id, "stage": "published"}))
    monkeypatch.setattr(sr, "current_story_version", lambda client, lineage: {"id": f"{lineage}-v2", "versionNumber": 2, "stage": "published" if published else "draft"})
    channel = FakeChannel(site.deliveries)
    attempts = Attempts(site.deliveries)
    row, entry = attempts.open(site.delivery["id"], by="deliver", now=AT_LOCK)
    attempts.hand_over(row, entry, channel, by="deliver", now=AT_LOCK)
    sent = attempts.read(site.delivery["id"], entry, channel, by="deliver", now=AT_LOCK)
    assert sent["state"] == "sent" and published == [f"{site.lineage}-v2"] and channel.posts == [entry["eventId"]]
    assert "[tide-tables]" in channel.texts[entry["eventId"]]   # what went out is the Story, rendered
    from papyrus_content.announcements.link_reads import stories_of_announcement

    assert [link["objectLineageId"] for link in stories_of_announcement(site.backend, site.row()["announcementId"])] == ["tide-tables"]
