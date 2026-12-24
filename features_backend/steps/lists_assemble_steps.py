"""Assembling a list's coming issue on demand (features_backend/announcements/lists-assemble.feature, PPY-dc5d9e): the real handler, assembler and assembly over the in-memory records."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
for entry in (ROOT / "src", ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import review_handlers  # noqa: E402
from papyrus_content.announcements.assembly import Assembly  # noqa: E402
from papyrus_content.announcements.deliveries import Deliveries  # noqa: E402
from papyrus_content.announcements.fakes import StoryRecordsBackend, story_documents  # noqa: E402
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles  # noqa: E402
from papyrus_content.images.handlers import Caller, ImageOperationError  # noqa: E402
from papyrus_content.list_cadence.settings import validate_document  # noqa: E402
from papyrus_content.list_cadence.store import ListState  # noqa: E402

ORIGIN = {"SITE_ORIGIN": "https://machines.example", "SITE_URLS_JSON": '{"style": "clean"}'}
WEEKLY = {"name": "The weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
          "workingDocument": "delivery", "template": "roundup", "agent": "assembler"}
EVERY = {"name": "Stories", "cadence": "each", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3}, "workingDocument": "delivery", "template": "roundup", "agent": "announce"}


class _Lists:
    def __init__(self, context):
        self.context = context

    def read(self, tenant):
        return ListState(1, validate_document({"schemaVersion": 1, "lists": self.context.la_lists}))


@given('a site with the weekly list "{list_id}" sent on Mondays at 04:00 in "{zone}" and these Stories rated by a person')
def site_given(context, list_id, zone):
    backend = StoryRecordsBackend()
    for row in context.table:
        backend.add_story(row["story"], stars=int(row["stars"]), title=row["title"], deck=row["dek"], body=f"{row['title']} body.", published_at=row["published"], rated_at=row["published"])
        backend.rate(row["story"], int(row["stars"]), by="ellie", at=row["published"])
        backend.items[f"{row['story']}-v1"]["updatedAt"] = row["published"]
    context.la_backend, context.la_files = backend, MemoryDeliveryFiles(backend)
    context.la_lists = {list_id: dict(WEEKLY, timeZone=zone)}
    context.la_answers, context.la_error = [], None


@given('the assembling clock reads "{moment}"')
def clock_given(context, moment):
    context.la_now = moment


@given('the list "{list_id}" has its own rung "{rung}"')
def own_rung(context, list_id, rung):
    context.la_lists[list_id]["rung"] = rung


@given('the site also has the every-item list "{list_id}"')
def every_item(context, list_id):
    context.la_lists[list_id] = dict(EVERY)


def _assemble(context, list_id):
    try:
        outcome = review_handlers.lists_assemble(context.la_backend, {"list": list_id}, Caller(kind="person", subject="ellie"), None, context.la_files, None, ORIGIN, lambda client: ("mom", _Lists(context)),
                                                 lambda client: {}, now=context.la_now)
        context.la_answers.append(outcome.result)
        context.la_error = None
    except ImageOperationError as refused:
        context.la_error = refused


@given('a person assembles the list "{list_id}"')
@when('a person assembles the list "{list_id}"')
def assemble(context, list_id):
    _assemble(context, list_id)


def _last(context):
    assert context.la_error is None, context.la_error
    return context.la_answers[-1]


@then('the answer names the issue "{key}" and a Delivery')
def names_issue(context, key):
    answer = _last(context)
    assert answer["issue"] == key and answer["delivery"], answer


@then('the answer lists the entries "{first}" then "{second}", each machine-written and not pinned')
def lists_entries(context, first, second):
    entries = _last(context)["entries"]
    assert [entry["title"] for entry in entries] == [first, second] and all(entry["owner"] == "machine" and entry["pinned"] is False for entry in entries), entries


@then("the answer says nothing was sent")
def says_unsent(context):
    assert _last(context)["sent"] is False


def _delivery(context):
    answer = _last(context)
    return Deliveries(context.la_backend, context.la_files).get(answer["delivery"])


@then("the Delivery is a draft email that needs hard approval from a person")
def delivery_is_draft(context):
    row = _delivery(context)
    assert row["channel"] == "email" and row["approval"] == "hard" and row["state"] in ("drafted", "ready") and not row.get("approvedVersion") and not row.get("attempts"), row


@then('the issue does not hold the Story "{story}"')
def not_holding(context, story):
    held = [slot["story"] for slot in Assembly(Deliveries(context.la_backend, context.la_files)).slots(_last(context)["delivery"])]
    assert story not in held and held, held


@then("the answer says nothing was new")
def nothing_new(context):
    assert _last(context)["code"] == "nothing_new", _last(context)


@then('the answer leaves out "{story}", saying "{reason}"')
def leaves_out(context, story, reason):
    assert _last(context)["leftOut"].get(story) == reason, _last(context)["leftOut"]


@given('the editor "{who}" rewrites the entry "{story}" as "{words}"')
def rewrites(context, who, story, words):
    deliveries = Deliveries(context.la_backend, context.la_files)
    delivery = _last(context)["delivery"]
    row = deliveries.get(delivery)
    slot = next(slot for slot in Assembly(deliveries).slots(delivery) if slot["story"] == story)
    saved = Assembly(deliveries).rewrite(delivery, story, f"[Tide tables]({slot['url']}) {words}", replaces=int(row["version"]), by=who, url=slot["url"], source="The Story's own words.", now=context.la_now)
    assert saved.saved, saved


@then('the entry "{story}" still reads "{words}"')
def still_reads(context, story, words):
    deliveries = Deliveries(context.la_backend, context.la_files)
    delivery = _last(context)["delivery"]
    row = deliveries.get(delivery)
    text = Assembly(deliveries).versions.text(row)
    assert words in text, text


@then('the answer writes no issue and says it would add "{first}" and "{second}"')
def would_add(context, first, second):
    answer = _last(context)
    assert answer["code"] == "rung_below_draft" and answer["wouldAdd"] == [first, second] and "delivery" not in answer, answer


@then("the command is refused, saying the list is an every-item list")
def refused_every_item(context):
    assert context.la_error is not None and context.la_error.code == "invalid_input" and "every-item" in str(context.la_error)


@then("the command is refused, saying {list_id} is not a list of this site")
def refused_unknown(context, list_id):
    assert context.la_error is not None and context.la_error.code == "invalid_input" and f"{list_id} is not a list of this site" in str(context.la_error)


@given('the site also has {stories:d} Stories rated {stars:d} stars, {translations:d} translations of them and {under:d} Stories rated {low:d} stars, all published on "{moment}"')
def busy_week(context, stories, stars, translations, under, low, moment):
    backend = context.la_backend
    for number in range(stories + under):
        name, rating = (f"busy-{number}", stars) if number < stories else (f"low-{number}", low)
        backend.add_story(name, stars=rating, title=f"Busy {number}", deck="A dek.", body=f"Busy {number} body.", published_at=moment, rated_at=moment)
        backend.rate(name, rating, by="ellie", at=moment)
        backend.items[f"{name}-v1"]["updatedAt"] = moment
    for number in range(translations):
        row = {**backend.items[f"busy-{number}-v1"], "id": f"busy-{number}--es-v1", "lineageId": f"busy-{number}--es", "language": "es", "languageGroupId": f"busy-{number}"}
        backend.items[row["id"]] = row
        backend.published[f"published-busy-{number}--es"] = {**row, "id": f"published-busy-{number}--es", "sourceItemId": row["id"]}
    context.la_translations = [f"busy-{number}--es" for number in range(translations)]


@when('a person assembles the list "{list_id}" and the requests are counted')
def assemble_counted(context, list_id):
    backend = context.la_backend
    backend.gets.clear(), backend.reads.clear(), backend.batches.clear()
    _assemble(context, list_id)


@then("the answer adds {count:d} Stories to the issue")
def adds_count(context, count):
    assert len(_last(context)["added"]) == count, _last(context)


def _batches(context, kind, name):
    return [size for what, which, size in context.la_backend.batches if (what, which) == (kind, name)]


@then("the published copies of {count:d} Stories were asked for in {requests:d} requests, none one at a time")
def published_in_batches(context, count, requests):
    sizes = _batches(context, "get", "PublishedItem")
    assert sum(sizes) == count and len(sizes) == requests, sizes
    assert not [get for get in context.la_backend.gets if get[0] == "PublishedItem"], context.la_backend.gets


@then("the versions of {count:d} Stories were asked for in {requests:d} requests, none one at a time")
def versions_in_batches(context, count, requests):
    sizes = _batches(context, "index", "itemsByLineageAndVersion")
    assert sum(sizes) == count and len(sizes) == requests, sizes
    assert not [read for read in context.la_backend.reads if read[0] == "itemsByLineageAndVersion"], context.la_backend.reads


@then("no translation and no Story under the three-star floor was read")
def nothing_unneeded_read(context):
    backend = context.la_backend
    touched = {key for _, key in backend.reads} | {record for _, record in backend.gets}
    assert not [name for name in context.la_translations if any(name in str(key) for key in touched)], touched
    assert not [key for key in touched if "low-" in str(key)], touched


@given('the list "{list_id}" gives its issues landing pages of the type "{story_type}" in the section "{section}" and its email holds at most {limit:d} bytes')
def landing_pages(context, list_id, story_type, section, limit):
    context.la_lists[list_id].update({"issueType": story_type, "archiveSection": section, "maxEmailBytes": limit})


def _delivery_text(context):
    deliveries = Deliveries(context.la_backend, context.la_files)
    return deliveries.text(deliveries.get(_last(context)["delivery"]))


@then("the issue's last block points to the issue's landing page and says how many Stories did not fit")
def closing_block_present(context):
    last = _delivery_text(context).strip().split("\n\n")[-1]
    assert "more" in last and "didn't fit in this email" in last and last.rstrip().endswith(")"), last
    context.la_closing = last


@then("the issue has no closing block")
def no_closing_block(context):
    assert "didn't fit in this email" not in _delivery_text(context)


@then("the landing page is a draft Story that lists the Stories left out for size")
def page_is_draft(context):
    from papyrus_content import story_reporting as sr
    from papyrus_content.announcements import issue_story

    page = sr.current_story_version(context.la_backend, issue_story.issue_lineage(_last(context)["issue"]))
    assert page["stage"] != "published" and page["section"] == "issues" and page["type"] == "issue", page
    left = [title for story, why in _last(context)["leftOut"].items() if why == "the issue's email is full" for title in [story]]
    assert left and "Also this issue, with no room in the email" in page["bodyMarkus"], page
