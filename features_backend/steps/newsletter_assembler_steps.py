"""The newsletter assembler agent (features_backend/announcements/newsletter-assembler-agent.feature, PPY-cb3cc9).

The definition scenarios use the engine's real core definitions; the fold scenarios drive the real Item change feed, wake gate, follow-up timers and queue over the fakes of
wake_gate_steps.py with the real ``assembler`` definition in the listener index; the fill scenarios run the real procedure function over the in-memory records of the
announcement specs, started the way the runner starts it (the agent policy decides first, and a paused agent starts nothing)."""
from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import wake_gate_steps as gate_steps  # noqa: E402
from papyrus_content import follow_up_timers as fu, wake_gate  # noqa: E402
from papyrus_content.agent_definitions import release  # noqa: E402
from papyrus_content.agent_gate.run_context import to_environment  # noqa: E402
from papyrus_content.agent_policy.resolve import PolicyState, decide_start  # noqa: E402
from papyrus_content.announcements import assembly, records  # noqa: E402
from papyrus_content.announcements.assembly import Assembly  # noqa: E402
from papyrus_content.announcements.links import StoryRef  # noqa: E402
from papyrus_content.change_feed_fakes import deploy  # noqa: E402
from papyrus_content.list_cadence import assembler  # noqa: E402
from papyrus_content.list_cadence.announce import Candidate  # noqa: E402
from papyrus_content.list_cadence.settings import validate_document  # noqa: E402
from papyrus_content.list_cadence.store import ListState  # noqa: E402
from schedule_fakes import utc  # noqa: E402

ORIGIN = "https://machines.example"
ACCOUNT = "site-one"
KEY = "roundup:weekly:2026-W48"


def _assembler():
    return next(definition for definition in release.load(None) if definition.id == "assembler")


# --- the definition -------------------------------------------------------------------------------------------------------------------------------


@then("the assembler listens for a published Story's page going live, its rating changing and a Story's retirement, and for nothing else")
def listens(context):
    wakes = context.loaded.get("assembler").data["wakes"]
    assert wakes == {"changes": [{"kind": "Item", "change": "stage_entered", "filter": {"stage": "published"}}, {"kind": "Item", "change": "rated", "filter": {"stage": "published"}},
                       {"kind": "Item", "change": "stage_entered", "filter": {"stage": "retired"}}]}, wakes


@then('the definition "{name}" folds all of its wakes on "{scope}"')
def folds(context, name, scope):
    assert context.loaded.get(name).data["foldedBy"] == scope


# --- the fold -------------------------------------------------------------------------------------------------------------------------------------


@given("the engine's assembler agent listens through the gate")
def assembler_listens(context):
    context.listening = [{"agent": "assembler"}]
    deploy(context, [_assembler()])


def _story(name, stage, at, **fields):
    return {"id": f"{name}-v1", "lineageId": name, "versionNumber": 1, "versionState": "current", "versionCreatedAt": "2026-11-16T08:00:00Z", "versionCreatedBy": "ada", "updatedAt": at,
            "metadata": "{}", "type": "story", "section": "world", "language": "en", "stage": stage, **fields}


def _modify(context, old, new):
    from papyrus_content import agent_wakes, item_change_feed
    from papyrus_content.change_feed_fakes import BUCKET, ENDPOINT, TENANT, FakeSqs, stream_record
    from papyrus_content.localize.dispatch import decode_image

    context.records.rows["Item"][new["id"]] = new
    context.sequence = getattr(context, "sequence", 0) + 1
    site = item_change_feed.Site(publication_id=context.site_id, appsync_endpoint=ENDPOINT, tenant_id=TENANT, site_bucket=BUCKET)
    sqs = FakeSqs({agent_wakes.queue_name(context.site_id): context.queue})
    context.answer = item_change_feed.handle([stream_record("MODIFY", old, new, context.sequence)], decode=decode_image, listeners=lambda: context.index.document(), send=agent_wakes.wake_sender(sqs),
                                             site=site, gate=gate_steps._gate(context))


@when('a person publishes {count:d} Stories, {seconds:d} seconds apart from "{start}"')
def publishes(context, count, seconds, start):
    for number in range(count):
        at = (utc(start) + timedelta(seconds=seconds * number)).strftime(fu.TIME_FORMAT)
        name = f"story-{number + 1}"
        _modify(context, _story(name, "draft", "2026-11-16T09:00:00Z"), _story(name, "published", at))


@when('a person rates the published Story "{name}" {stars:d} stars at "{at}"')
def rates(context, name, stars, at):
    published = context.records.rows["Item"][f"{name}-v1"]
    _modify(context, dict(published), {**published, "updatedAt": at, "starRating": stars, "starRatedBy": "ada", "starRatedAt": at})


@when('a person moves the Story "{name}" from idea to draft at "{at}"')
def moves(context, name, at):
    _modify(context, _story(name, "idea", "2026-11-16T09:00:00Z"), _story(name, "draft", at))


@then('the one wait of "{agent}" is for the agent and not for any Story, due at "{moment}"')
def one_wait(context, agent, moment):
    entry = context.fake_scheduler.entries.get(fu.entry_name(wake_gate.COALESCE_RECORD_PREFIX + agent, agent))
    assert entry is not None, sorted(context.fake_scheduler.entries)
    assert context.fake_scheduler.at_of(entry) == utc(moment), context.fake_scheduler.at_of(entry)


# --- a wake fills the coming issue ----------------------------------------------------------------------------------------------------------------


def _open(context, rung, working, *, list_id="weekly", cadence="weekly", send_at=None, key=KEY, now="2026-11-17T09:00:00Z"):
    from papyrus_content.announcements.decisions import Announcements
    from papyrus_content.announcements.deliveries import Deliveries
    from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend

    backend = RecordsBackend()
    context.backend = backend
    context.deliveries = Deliveries(backend, MemoryDeliveryFiles(backend))
    context.announcements = Announcements(backend, context.deliveries)
    entry = {"name": list_id.title(), "cadence": cadence, "sendAt": send_at or {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
             "workingDocument": working, "template": "roundup", "agent": "assembler", "rung": rung, **({"issueType": "roundup_issue"} if working == "story" else {})}
    context.asm_lists = validate_document({"schemaVersion": 1, "lists": {list_id: entry}})
    context.asm_policy = {"schemaVersion": 1, "agents": {"newsletter": {"rung": rung}, "announce": {"rung": rung}}}
    context.asm_qualified, context.asm_asked, context.asm_answers, context.asm_decisions = [], [], [], []
    context.asm_list_id, context.asm_key = list_id, key
    context.now = now


@given('a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "{rung}"')
def delivery_list(context, rung):
    _open(context, rung, "delivery")


@given('the site\'s agent policy pauses "{responsibility}" because "{why}"')
def pauses(context, responsibility, why):
    context.asm_policy["agents"][responsibility].update(paused=True, pausedReason=why)


def _qualified(row, at):
    candidate = Candidate(StoryRef(row["story"], f"{row['story']}-v1", 1), "machines", "article", [], int(row["stars"]))
    picture = f'![{row["title"]}]({row["picture"]} "1366x768")' if "picture" in row.headings and row["picture"] else ""
    return assembler.Qualified(candidate, row["title"], row["dek"], "", f"{ORIGIN}/{row['story']}", "The Story's own words.", at, picture)


@given("these Stories have qualified")
@when("these Stories have qualified")
def qualified(context):
    context.asm_qualified = [_qualified(row, row.get("at") or "2026-11-17T08:00:00Z") for row in context.table]


def _services(context):
    def ask(since):
        context.asm_asked.append(since)
        bound = records.utc(since) if since else None
        return [story for story in context.asm_qualified if bound is None or story.qualified_at > bound]

    return assembler.Services(state=lambda: ListState(1, context.asm_lists), announcements=context.announcements, qualified=ask,
                              stars=lambda lineages: {lineage: next(story.candidate.stars for story in context.asm_qualified if story.lineage == lineage) for lineage in lineages},
                              account_id=ACCOUNT)


@given("the assembler wakes")
@when("the assembler wakes")
def wakes(context):
    """The runner reads the agent policy first and starts nothing for a paused agent; a run it starts is the real procedure function."""
    state = PolicyState(1, context.asm_policy)
    decision = decide_start(state, "newsletter", {})
    context.asm_decisions.append(decision)
    if not decision.start:
        context.asm_answers.append(None)
        return
    environment = to_environment("run-1", "newsletter", state, None)
    context.asm_answers.append(assembler.assemble_issue("story-1", "story-1-v1", "stage_entered", "stage_entered.published", "published", environ=environment, services=_services(context), now=context.now))


def _issue_row(context, key=None):
    key = key or context.asm_key
    announcement = context.announcements.by_dedupe_key(key)
    assert announcement is not None, f"no Announcement {key}"
    (row,) = [row for row in context.deliveries.live_for_announcement(announcement["id"]) if row["channel"] == "email"]
    return row


def _last(context):
    return context.asm_answers[-1]


def _list(context, list_id=None):
    list_id = list_id or context.asm_list_id
    return next(item for item in _last(context)["lists"] if item["list"] == list_id)


@given('the editor "{who}" rewrites the assembled slot of "{story}" as "{words}"')
def rewrites(context, who, story, words):
    row = _issue_row(context)
    url = f"{ORIGIN}/{story}"
    saved = Assembly(context.deliveries).rewrite(row["id"], story, f"[{story}]({url}) {words}", replaces=int(row["version"]), by=who, url=url, source="The Story's own words.", now=context.now)
    assert saved.saved, saved


@given('the editor "{who}" drops "{story}" from the coming issue saying "{reason}"')
def drops(context, who, story, reason):
    row = _issue_row(context)
    assert Assembly(context.deliveries).drop(row["id"], story, replaces=int(row["version"]), by=who, reason=reason, now=context.now).saved


@given('the issue went out at "{moment}"')
def went_out(context, moment):
    row = _issue_row(context)
    context.deliveries._change(row, {"state": "sent", "attempts": json.dumps([{"number": 1, "at": moment, "outcome": "sent", "closedAt": moment}])}, by="worker", note="sent", now=moment)


@then('the coming issue is "{key}"')
def coming_issue(context, key):
    assert _list(context)["issue"] == key, _last(context)
    _issue_row(context, key)
    context.asm_key = key   # the issue the next steps are about


@then('the coming issue holds the slots "{names}" in that order')
def holds_slots(context, names):
    assert [slot["story"] for slot in Assembly(context.deliveries).slots(_issue_row(context)["id"])] == [name.strip() for name in names.split(",")]


@then('the coming issue is ready at version {version:d} for the list "{list_id}"')
def ready(context, version, list_id):
    row = _issue_row(context)
    assert (row["state"], int(row["version"]), list(row["audience"])) == ("ready", version, [list_id]), row


@then("the coming issue is at version {version:d}")
def at_version(context, version):
    assert int(_issue_row(context)["version"]) == version


@then("each slot is one block that links its Story's own page and is the machine's, unpinned")
def slot_blocks(context):
    row = _issue_row(context)
    slots = Assembly(context.deliveries).slots(row["id"])
    assert slots and all(slot["owner"] == "machine" and not slot["pinned"] and slot["url"] in context.deliveries.text(row).split("\n\n")[slot["block"] - 1] for slot in slots), slots


@then('the run says it added {count:d} Stories to the issue of "{list_id}"')
def says_added(context, count, list_id):
    assert len(_list(context, list_id)["added"]) == count, _list(context, list_id)


@then('there is {count:d} Announcement with the once-only key "{key}"')
def one_announcement(context, count, key):
    assert count == 1 and context.announcements.by_dedupe_key(key) is not None


@then('there is no Announcement with the once-only key "{key}"')
def no_announcement(context, key):
    assert context.announcements.by_dedupe_key(key) is None


@then("the second run says nothing was new")
def nothing_new(context):
    assert _list(context)["code"] == assembler.NOTHING_NEW_CODE and "added" not in _list(context), _list(context)


@then('the slot of "{story}" is the editor\'s, pinned, and still reads "{words}"')
def editors_slot(context, story, words):
    row = _issue_row(context)
    (slot,) = [slot for slot in Assembly(context.deliveries).slots(row["id"]) if slot["story"] == story]
    assert (slot["owner"], slot["pinned"]) == ("human", True) and words in context.deliveries.text(row), slot


@then('the run says it left out "{story}", saying "{why}"')
def left_out(context, story, why):
    assert _list(context)["left_out"][story] == why, _list(context)


@then('the run asked for the Stories that qualified after "{moment}"')
def asked_since(context, moment):
    assert context.asm_asked[-1] == records.utc(moment), context.asm_asked


@then('the run ends nothing for the reason "{code}"')
def ends_nothing(context, code):
    assert _last(context)["run_outcome"] == "nothing" and _last(context)["run_outcome_reason"] == code, _last(context)


@then('the run says it would add "{story}" to the issue of "{list_id}" and wrote nothing')
def would_add(context, story, list_id):
    item = _list(context, list_id)
    assert item["would_add"] == [story] and "delivery" not in item and _last(context)["run_outcome"] == "nothing", item


@then("the runner starts no run, because the agent is paused")
def paused(context):
    decision = context.asm_decisions[-1]
    assert not decision.start and decision.reason_code == "paused" and context.asm_answers[-1] is None and context.asm_asked == [], decision


@then('the coming issue needs "{approval}" approval')
def needs_approval(context, approval):
    assert _issue_row(context)["approval"] == approval, _issue_row(context)


@then('the run says it updated "{story}" in the issue of "{list_id}"')
def run_updated(context, story, list_id):
    (found,) = [item for item in context.asm_answers[-1]["lists"] if item["list"] == list_id]
    assert found["refreshed"] == [story] and "updated 1" in context.asm_answers[-1]["summary"], context.asm_answers[-1]


@then('the slot of "{story}" reads "{words}" and no longer reads "{old_words}"')
def slot_rewritten(context, story, words, old_words):
    row = _issue_row(context)
    slot = next(slot for slot in Assembly(context.deliveries).slots(row["id"]) if slot["story"] == story)
    block = context.deliveries.text(row).split("\n\n")[slot["block"] - 1]
    assert words in block and old_words not in block and slot["owner"] == "machine", block


@then('the slot of "{story}" ends with its cover "{address}"')
def slot_ends_with_cover(context, story, address):
    row = _issue_row(context)
    slot = next(slot for slot in Assembly(context.deliveries).slots(row["id"]) if slot["story"] == story)
    block = context.deliveries.text(row).split("\n\n")[slot["block"] - 1]
    assert block.split("\n")[-1].startswith(f"![") and f"({address} " in block.split("\n")[-1], block


@when('the editor "{who}" rewrites the slot of "{story}" keeping its cover, as "{words}"')
def rewrites_keeping_cover(context, who, story, words):
    row = _issue_row(context)
    slot = next(slot for slot in Assembly(context.deliveries).slots(row["id"]) if slot["story"] == story)
    block = context.deliveries.text(row).split("\n\n")[slot["block"] - 1]
    saved = Assembly(context.deliveries).rewrite(row["id"], story, f"[{story}]({slot['url']}) {words}\n{block.split(chr(10))[-1]}", replaces=int(row["version"]), by=who, url=slot["url"], now=context.now)
    assert saved.saved, saved
