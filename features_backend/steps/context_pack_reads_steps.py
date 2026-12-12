"""Steps for features_backend/ideas/context-pack-reads.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.hints import Facts, select  # noqa: E402
from papyrus_content.ideas import pack_file  # noqa: E402
from papyrus_content.ideas.context_packs import Pack  # noqa: E402
from papyrus_content.ideas.signal_inputs import StoryRecord  # noqa: E402
from papyrus_content.command_runner import NotFound, Principal, ToolForbidden  # noqa: E402
from papyrus_content.mcp_discovery import StaffDiscovery  # noqa: E402
from papyrus_content.monitoring_stories import publish_packs_file  # noqa: E402

PRINCIPAL = Principal(kind="user", subject="editor-1", is_agent=True)
NOW = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)


class Storage:
    """One site's storage bucket in memory, recording every call."""

    def __init__(self, bucket):
        self.bucket, self.objects, self.calls = bucket, {}, []

    @property
    def s3(self):
        return self

    def get_object(self, Bucket, Key):
        self.calls.append(("get", Key))
        if Key not in self.objects:
            raise Exception("NoSuchKey")
        body = self.objects[Key]["Body"]
        return {"Body": type("Body", (), {"read": lambda _: body})()}

    def head_object(self, Bucket, Key):
        self.calls.append(("head", Key))
        if Key not in self.objects:
            raise Exception("404 NotFound")
        return {"Metadata": self.objects[Key]["Metadata"]}

    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        self.calls.append(("put", Key))
        self.objects[Key] = {"Body": Body, "Metadata": Metadata}


class Tools(StaffDiscovery):
    """The hosted tools function's discovery handlers, with the storage it reads."""

    def __init__(self, storage, groups=frozenset({"editor"})):
        self.search_store, self.groups = storage, groups


def make_pack(number, *, kind="acceptance", pending=False):
    references = [{"handle": "R1", "title": f"Accepted {number}", "url": f"https://example.org/{number}", "published": "2026-12-01", "status": "accepted", "summary": "A summary."}]
    if pending:
        references.append({"handle": "P1", "title": "Waiting", "url": "https://example.org/p", "published": "2026-12-02", "status": "pending", "note": "not yet accepted", "summary": ""})
    signal = {"type": kind, "anchor": f"anchor-{number}", "windowDays": 7, "count": 5, "expected": 1.2, "correctedPValue": 0.003, "surprise": 8.1, "dateBasis": "source"}
    return Pack(pack_id=f"pack-{number:012d}", signal=signal, concepts=({"name": "Agents"},), references=tuple(references), edges=(), messages=(), recent_published_stories=(),
                existing_ideas=(), mission="", policy="", allowed_sections=(), scan=signal, accepted_lineage_ids=(f"lineage-{number}",))


def world(context):
    if getattr(context, "packs", None) is None:
        context.packs = type("State", (), {"sites": {}, "answer": None, "plan": None, "log": None})()
    return context.packs


def site(context, name, packs, ideas=()):
    storage = Storage(f"bucket-{name}")
    entries = pack_file.pack_entries(packs, (), list(ideas))
    storage.objects[pack_file.KEY] = {"Body": json.dumps(pack_file.document(entries, site=name, plan_id=f"plan-{name}-2026-12-12", produced_at=NOW)).encode(), "Metadata": {}}
    world(context).sites[name] = storage
    return storage


@given("a publication whose signals find two packs")
def step_two(context):
    site(context, "first", [make_pack(1), make_pack(2, kind="cluster")])


@given("a publication whose signals find two packs and an idea covers the first")
def step_two_covered(context):
    idea = StoryRecord(story_id="story-1", title="Idea", summary="", section=None, state="idea", date="2026-12-10", targets="", evidence=json.dumps({"anchor": "anchor-1"}))
    site(context, "first", [make_pack(1), make_pack(2, kind="cluster")], [idea])


@given("another publication whose signals find one pack")
def step_other(context):
    site(context, "other", [make_pack(9)])


@given("a pack that holds one pending Reference")
def step_pending(context):
    site(context, "first", [make_pack(1, pending=True)])


@given("a publication whose signals find nothing")
def step_nothing(context):
    site(context, "first", [])


@when('an editor\'s agent calls "ideas packs list" through the hosted papyrus tool')
@when("the packs are listed")
def step_list(context):
    state = world(context)
    storage = state.sites["first"]
    storage.calls.clear()
    state.answer = Tools(storage).ideas_packs_list(PRINCIPAL)


@when("the pack is shown")
def step_show(context):
    state = world(context)
    state.answer = Tools(state.sites["first"]).ideas_packs_show(PRINCIPAL, id="pack-000000000001")


@when("an editor of the first publication asks for the other's pack")
def step_ask_other(context):
    state = world(context)
    state.refused = None
    try:
        Tools(state.sites["first"]).ideas_packs_show(PRINCIPAL, id="pack-000000000009")
    except NotFound as error:
        state.refused = error


@then("it gets both packs with signal, anchor and accepted References")
def step_both(context):
    packs = world(context).answer["packs"]
    assert [(pack["signal"], pack["anchor"], pack["acceptedReferences"]) for pack in packs] == [("acceptance", "anchor-1", 1), ("cluster", "anchor-2", 1)], packs


@then("the answer says which plan produced them and when")
def step_plan(context):
    answer = world(context).answer
    assert answer["planId"] == "plan-first-2026-12-12" and answer["producedAt"] == "2026-12-12T08:00:00Z", answer


@then('each pack names the "ideas packs show" command that reads it and the answer hints at the first')
def step_hint(context):
    answer = world(context).answer
    assert all(pack["show"] == f"papyrus ideas packs show {pack['packId']}" for pack in answer["packs"]), answer
    hints = select(Facts(words="ideas packs list", result=answer, surface="mcp", runnable=lambda verb: True))
    assert any(hint.get("command") == "papyrus ideas packs show pack-000000000001" for hint in hints), hints


@then("no model is called and nothing is written")
def step_read_only(context):
    storage = world(context).sites["first"]
    assert {call[0] for call in storage.calls} == {"get"}, storage.calls   # one read of one object: no put, no head, and there is no model anywhere in the path


@then('that Reference is marked "not yet accepted"')
def step_marked(context):
    pack = world(context).answer["pack"]
    pending = [row for row in pack["references"] if row["status"] == "pending"]
    assert len(pending) == 1 and pending[0]["note"] == "not yet accepted", pack


@then("the answer says there are none and hints at curation")
def step_none(context):
    answer = world(context).answer
    assert answer["count"] == 0 and answer["packs"] == [] and "found" in answer["note"], answer
    hints = select(Facts(words="ideas packs list", result=answer, surface="mcp", runnable=lambda verb: True))
    assert any("references list --status pending" in str(hint.get("command")) for hint in hints), hints


@then("nothing of it is returned")
def step_nothing_returned(context):
    assert world(context).refused is not None


@then("a caller who is not an editor reads nothing at all")
def step_not_editor(context):
    try:
        Tools(world(context).sites["first"], groups=frozenset({"reader"})).ideas_packs_list(PRINCIPAL)
    except ToolForbidden:
        return
    raise AssertionError("a reader read the packs")


@then("the first pack says an idea covers its anchor and the second says none does")
def step_covers(context):
    first, second = world(context).answer["packs"]
    assert first["idea"]["covered"] is True and first["idea"]["storyId"] == "story-1" and second["idea"] == {"covered": False}, (first, second)


@given("a plan that found two packs")
def step_plan_found(context):
    world(context).plan = type("Run", (), {"packs": (make_pack(1), make_pack(2)), "held_back": (), "inputs": type("Inputs", (), {"ideas": ()})()})()
    world(context).sites["first"] = Storage("bucket-first")


def policy():
    return {"storageBucketName": "bucket-first"}


@when("the plan writes its packs file twice")
def step_twice(context):
    state = world(context)
    state.log = [publish_packs_file(state.plan, policy(), "site", plan, NOW, complete=True, s3=state.sites["first"]) for plan in ("plan-1", "plan-2")]


@then("the first write stores the file and the second writes nothing")
def step_twice_then(context):
    state = world(context)
    assert state.log == ["written", "unchanged"], state.log
    assert [call for call in state.sites["first"].calls if call[0] == "put"] == [("put", pack_file.KEY)]
    assert json.loads(state.sites["first"].objects[pack_file.KEY]["Body"])["planId"] == "plan-1"   # an unchanged day keeps the plan that produced these packs


@when("the plan writes its packs file with its signals cut short")
def step_cut(context):
    state = world(context)
    state.log = publish_packs_file(state.plan, policy(), "site", "plan-1", NOW, complete=False, s3=state.sites["first"])


@then("nothing is stored and the log line says why")
def step_cut_then(context):
    state = world(context)
    assert state.sites["first"].calls == [] and state.log.startswith("skipped: the time ran out"), (state.log, state.sites["first"].calls)


@given('the answer to "ideas packs list" holds {count:d} packs')
def step_answer_holds(context, count):
    context.answer = {"count": count, "packs": [{"packId": f"pack-{number:012d}"} for number in range(1, count + 1)]}


@when('the hints for "ideas packs list" are chosen')
def step_choose(context):
    context.found = select(Facts("ideas packs list", result=context.answer, surface="mcp", runnable=lambda verb: True))
