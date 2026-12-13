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
