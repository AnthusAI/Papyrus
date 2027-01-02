"""One working document per list (features_backend/announcements/list-working-document.feature, PPY-2c29e5). The steps run the real assembler, assembly, issue Story store, lock and publish
hook over the in-memory records; only the publish itself (the projection) is replaced by a recorder."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import story_reporting as sr  # noqa: E402
from papyrus_content.announcements import delivery_lock, issue_story, records  # noqa: E402
from papyrus_content.announcements.assembly import Assembly, AssemblyRefused  # noqa: E402
from papyrus_content.announcements.decisions import Announcements  # noqa: E402
from papyrus_content.announcements.deliveries import Deliveries  # noqa: E402
from papyrus_content.announcements.delivery_versions import NotEditable, Versions  # noqa: E402
from papyrus_content.announcements.fakes import StoryRecordsBackend, story_documents  # noqa: E402
from papyrus_content.announcements.links import StoryRef  # noqa: E402
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles  # noqa: E402
from papyrus_content.list_cadence import assembler  # noqa: E402
from papyrus_content.list_cadence.assembler import story_groups  # noqa: E402
from papyrus_content.list_cadence.announce import Candidate  # noqa: E402
from papyrus_content.list_cadence.settings import validate_document  # noqa: E402
from papyrus_content.list_cadence.store import ListState  # noqa: E402
from papyrus_content.list_cadence.story_issue import make_issue  # noqa: E402

ORIGIN = "https://machines.example"
KEY = "roundup:weekly:2026-W48"
NOW = "2026-11-17T09:00:00Z"
LOCK = "2026-11-23T09:00:00Z"


def _doc_id(context):
    """The id the assembly works on: the issue Story's lineage for a Story list, the Delivery's id for a Delivery list."""
    if context.wd_kind == "story":
        return issue_story.issue_lineage(KEY)
    return _delivery(context)["id"]


def _delivery(context):
    announcement = context.announcements.by_dedupe_key(KEY)
    assert announcement is not None, f"no Announcement {KEY}"
    (row,) = [row for row in context.deliveries.live_for_announcement(announcement["id"]) if row["channel"] == "email"]
    return row


def _assembly(context):
    return Assembly(versions=context.deliveries.documents) if context.wd_kind == "story" else Assembly(context.deliveries)


def _version(context):
    return int(_assembly(context).versions.row(_doc_id(context))["version"])


@given('a weekly list whose working document is the "{kind}"')
def list_of(context, kind):
    backend = StoryRecordsBackend()
    context.wd_kind, context.backend = kind, backend
    context.deliveries = Deliveries(backend, MemoryDeliveryFiles(backend), documents=story_documents(backend))
    context.announcements = Announcements(backend, context.deliveries)
    entry = {"name": "Weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
             "workingDocument": kind, "template": "roundup", "agent": "assembler", "rung": "prepare", **({"issueType": "roundup_issue"} if kind == "story" else {})}
    context.wd_lists = validate_document({"schemaVersion": 1, "lists": {"weekly": entry}})
    context.wd_qualified, context.wd_refusal, context.wd_published = [], None, []


def _qualified(row):
    story = row["story"]
    candidate = Candidate(StoryRef(story, f"{story}-v1", 1), "machines", "article", [], int(row["stars"]))
    return assembler.Qualified(candidate, story.replace("-", " ").title(), f"About {story}.", "", f"{ORIGIN}/{story}", "The Story's own words.", "2026-11-16T10:00:00Z")


@given("these Stories qualify for the list")
@when("these Stories qualify for the list")
def qualified(context):
    context.wd_qualified = [_qualified(row) for row in context.table]


def _run(context, now=NOW):
    ratings = getattr(context, "wd_ratings", {})
    services = assembler.Services(state=lambda: ListState(1, context.wd_lists), announcements=context.announcements, qualified=lambda since: [story for story in context.wd_qualified if story.lineage not in getattr(context, "wd_retired", ())],
                                  stars=lambda lineages: {name: ratings.get(name, 4) for name in lineages}, account_id="site-one",
                                  retired=lambda lineages: [name for name in lineages if name in getattr(context, "wd_retired", ())],
                                  groups=lambda lineages: {name: "source-1" for name in lineages if name in getattr(context, "wd_same_source", ())} or story_groups(context.backend, lineages),
                                  sent_twins=lambda list_id, key, groups: issue_story.sent_twins(context.backend, context.announcements, list_id, key, groups))
    return assembler.assemble(services, policy_rung=lambda list_id: "prepare", now=now)


@given("the assembler runs")
@when("the assembler runs")
def wakes(context):
    context.wd_done = _run(context)


@given("the issue Story for the period exists with no entries")
def empty_issue(context):
    entry = context.wd_lists["lists"]["weekly"]
    make_issue(context.announcements, entry, KEY, "prepare", LOCK, list_id="weekly", account_id="site-one", by="assembler", now=NOW, trigger="schedule")


@given('the editor "{who}" rewrites the issue slot of "{story}" as "{words}"')
@when('the editor "{who}" rewrites the issue slot of "{story}" as "{words}"')
def rewrites(context, who, story, words):
    url = f"{ORIGIN}/{story}"
    _assembly(context).rewrite(_doc_id(context), story, f"[{words}]({url})", replaces=_version(context), by=who, url=url, now=NOW)


@when('the editor "{who}" removes "{story}" saying "{reason}"')
def removes(context, who, story, reason):
    try:
        _assembly(context).drop(_doc_id(context), story, replaces=_version(context), by=who, reason=reason, now=NOW)
    except AssemblyRefused as refused:
        context.wd_refusal = str(refused)


@when('the editor "{who}" saves the Story with the introduction "{words}"')
def saves_story(context, who, words):
    documents = context.deliveries.documents
    head = documents.row(issue_story.issue_lineage(KEY))
    sr.save_story_version(context.backend, head["id"], front_matter_yaml=f'title: "{head["_title"]}"\n', body_markus=f"{words}\n\n{head['_body']}", actor=who, change_reason="edited",
                          now="2026-11-21T09:00:00Z", expected_current_id=head["_head"],
                          atomic_persist=lambda lineage, current, following: documents.persist(lineage, current, following, head["_updated_at"]))


@given('the admin "{who}" approves the issue')
@when('the admin "{who}" approves the issue')
def approves(context, who):
    try:
        issue_story.approve(context.deliveries, context.deliveries.documents, _delivery(context)["id"], by=who, now=NOW)
    except records.RecordError as refused:
        context.wd_refusal = str(refused)


@when("the lock time comes")
def lock_time(context):
    context.wd_lock = delivery_lock.lock_at_time(context.deliveries, _delivery(context)["id"], now=LOCK)


@when("the issue has been sent")
def sent(context):
    import papyrus_content.publishing as publishing

    def record(client, item_id, **kwargs):
        context.wd_published.append((item_id, kwargs["approved_by"]))
        client.update_record("Item", {"id": item_id, "stage": "published"})

    original = publishing.publish_item
    publishing.publish_item = record
    try:
        row = {**_delivery(context), "state": "sent"}
        issue_story.publish_sent(context.deliveries, row, by="worker", now=LOCK)
        issue_story.publish_sent(context.deliveries, row, by="worker", now=LOCK)
    finally:
        publishing.publish_item = original


# --- what the specs read ------------------------------------------------------------------------------------------------------------------------


@then("there is exactly one issue Story for the period, a draft on the board")
def one_story(context):
    rows = [row for row in context.backend.items.values() if row["lineageId"] == issue_story.issue_lineage(KEY)]
    current = [row for row in rows if row["versionState"] in ("current", "draft")]
    assert len(current) == 1 and current[0]["type"] == "roundup_issue" and current[0]["stage"] != "published", rows


@then("there is no issue Story")
def no_story(context):
    assert not [row for row in context.backend.items.values() if row.get("type") == "roundup_issue"]
    assert issue_story.working_story_of(_delivery(context)) is None


def _held(context):
    return [slot["story"] for slot in _assembly(context).slots(_doc_id(context))]


@then('the working document holds "{story}"')
def holds(context, story):
    assert story in _held(context), _held(context)


@then('the working document does not hold "{story}"')
def does_not_hold(context, story):
    assert story not in _held(context), _held(context)


@then('the working document slot of "{story}" still reads "{words}" and is pinned')
def pinned_words(context, story, words):
    (slot,) = [slot for slot in _assembly(context).slots(_doc_id(context)) if slot["story"] == story]
    versions = _assembly(context).versions
    text = versions.text(versions.row(_doc_id(context)))
    assert (slot["owner"], slot["pinned"]) == ("human", True) and words in text, (slot, text)


@then('the working document records that "{who}" removed "{story}" because "{reason}"')
def removal_record(context, who, story, reason):
    record = next(record for record in _assembly(context).removed(_doc_id(context)) if record["story"] == story)
    assert (record["by"], record["reason"], record["kind"]) == (who, reason, "excluded"), record


@then("the removal from the working document is refused for want of a reason")
def refused_reason(context):
    assert context.wd_refusal and "reason" in context.wd_refusal, context.wd_refusal


@then("the email Delivery reads what the issue Story reads")
def renders(context):
    story = context.deliveries.documents.row(issue_story.issue_lineage(KEY))
    assert context.deliveries.text(_delivery(context)) == issue_story.render(story["_title"], story["_body"])


@then("nobody can edit the Delivery's words as a Delivery")
def not_editable(context):
    row = _delivery(context)
    try:
        Versions(context.deliveries).save(row["id"], replaces=int(row["version"]), text="Other.", by="ada")
    except NotEditable as refused:
        assert "edit the Story" in str(refused)
    else:
        raise AssertionError("a Delivery that follows a Story was edited")


@then("the approval is refused because the issue Story has no entries")
def refused_empty(context):
    assert context.wd_refusal and "no entries" in context.wd_refusal, context.wd_refusal


@then("the issue is a draft again, not approved")
def draft_again(context):
    row = _delivery(context)
    assert row.get("approvedVersion") is None and not issue_story.paused(context.deliveries, row), row


@then('the email Delivery says "{words}"')
def delivery_says(context, words):
    assert words in context.deliveries.text(_delivery(context))


@then("the issue is locked at the approved version")
def locked(context):
    row = _delivery(context)
    assert context.wd_lock.locked and row["lockedVersion"] == row["approvedVersion"], context.wd_lock


@then("nothing is locked and an admin is flagged that the issue is empty")
def empty_flag(context):
    assert context.wd_lock.action == delivery_lock.EMPTY_ISSUE and context.wd_lock.flag and not _delivery(context).get("lockedAt"), context.wd_lock


@then('the issue Story is published once, on the approval of "{who}"')
def published(context, who):
    assert context.wd_published == [(f"{issue_story.issue_lineage(KEY)}-v2", who)], context.wd_published


@when('"{story}" is rated {stars:d} stars')
def rated(context, story, stars):
    context.wd_ratings = {**getattr(context, "wd_ratings", {}), story: stars}


@then('the working document records that the floor removed "{story}"')
def floor_removed(context, story):
    record = next(record for record in _assembly(context).removed(_doc_id(context)) if record["story"] == story)
    assert record["kind"] == "below_floor", record


@given('"{first}" and "{second}" are based on the same source')
def same_source(context, first, second):
    context.wd_same_source = (first, second)


@then('the list run left out "{story}", saying "{why}"')
def run_left_out(context, story, why):
    assert context.wd_done[0].left_out[story] == why, context.wd_done[0].left_out


@when('"{story}" is retired')
def retired(context, story):
    context.wd_retired = (*getattr(context, "wd_retired", ()), story)


@then('the working document records that "{story}" was retired')
def retired_record(context, story):
    record = next(record for record in _assembly(context).removed(_doc_id(context)) if record["story"] == story)
    assert record["kind"] == "retired", record


@given('the Story "{story}" is based on the Reference "{reference}"')
def based_on(context, story, reference):
    """A Story and its source as the records hold them: the Story's own row, and the ``based_on`` link the indexes read."""
    from papyrus_content.reference_links import relation_state_keys

    if f"{story}-v1" not in context.backend.items:
        context.backend.add_story(story)
    predicate = sr.STORY_REFERENCE_PREDICATE
    context.backend.create_record("SemanticRelation", {
        "id": f"link-{story}-{reference}", "predicate": predicate, "relationState": "current", "subjectKind": "item", "subjectId": story, "subjectLineageId": story,
        "objectKind": "reference", "objectId": reference, "objectLineageId": reference, **relation_state_keys("item", story, "reference", reference, predicate, "current"),
        "metadata": json.dumps({"role": sr.BASED_ON})})


@given("the issue has been sent and the Stories it carried are announced")
@when("the issue has been sent and the Stories it carried are announced")
def sent_and_announced(context):
    row = context.deliveries._change(_delivery(context), {"state": "sent", "attempts": json.dumps([{"number": 1, "at": LOCK, "outcome": "sent", "closedAt": LOCK}])}, by="worker", note="sent", now=LOCK)
    assert issue_story.record_sent_stories(context.deliveries, row, now=LOCK)


@when("the next period's assembler runs")
def next_period(context):
    context.wd_done = _run(context, now="2026-11-24T09:00:00Z")
    context.wd_next_key = "roundup:weekly:2026-W49"


@when("the issue is handed to the email channel and the channel says it was sent")
def handed_over(context):
    import papyrus_content.publishing as publishing
    from papyrus_content.announcements.attempts import Attempts
    from papyrus_content.announcements.attempts_fakes import FakeChannel

    published = context.wd_published

    def record(client, item_id, **kwargs):
        published.append(item_id)
        client.update_record("Item", {"id": item_id, "stage": "published"})

    original, original_current = publishing.publish_item, sr.current_story_version
    publishing.publish_item = record
    sr.current_story_version = lambda client, lineage: {"id": f"{lineage}-v2", "versionNumber": 2, "stage": "published" if published else "draft"}
    try:
        context.wd_channel = FakeChannel(context.deliveries)
        attempts = Attempts(context.deliveries)
        row = _delivery(context)
        opened, entry = attempts.open(row["id"], by="deliver", now=LOCK)
        attempts.hand_over(opened, entry, context.wd_channel, by="deliver", now=LOCK)
        context.wd_event = entry["eventId"]
        context.wd_sent = attempts.read(row["id"], entry, context.wd_channel, by="deliver", now=LOCK)
    finally:
        publishing.publish_item, sr.current_story_version = original, original_current


@then("the email channel received the Story's rendered words")
def channel_got_words(context):
    story = context.deliveries.documents.row(issue_story.issue_lineage(KEY))
    assert context.wd_sent["state"] == "sent" and context.wd_channel.texts[context.wd_event] == issue_story.render(story["_title"], story["_body"]), context.wd_sent


@then("the issue Story is published")
def story_published(context):
    assert context.wd_published == [f"{issue_story.issue_lineage(KEY)}-v2"], context.wd_published


@then('the issue\'s Announcement announces "{story}"')
def announces(context, story):
    from papyrus_content.announcements.link_reads import stories_of_announcement

    assert story in [link["objectLineageId"] for link in stories_of_announcement(context.backend, _delivery(context)["announcementId"])]
