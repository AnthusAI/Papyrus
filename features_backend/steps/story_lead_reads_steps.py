"""Steps for features_backend/ideas/story-lead-reads.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.hints import Facts, select  # noqa: E402
from papyrus_content.ideas import lead_file  # noqa: E402
from papyrus_content.ideas.context_packs import Pack  # noqa: E402
from papyrus_content.ideas.signal_inputs import StoryRecord  # noqa: E402
from papyrus_content.command_runner import NotFound, Principal, ToolForbidden  # noqa: E402
from papyrus_content.mcp_discovery import StaffDiscovery  # noqa: E402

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
    if getattr(context, "leads", None) is None:
        context.leads = type("State", (), {"sites": {}, "answer": None, "plan": None, "log": None})()
    return context.leads


def site(context, name, leads, ideas=()):
    storage = Storage(f"bucket-{name}")
    entries = lead_file.lead_entries(leads, (), list(ideas))
    storage.objects[lead_file.KEY] = {"Body": json.dumps(lead_file.document(entries, site=name, plan_id=f"plan-{name}-2026-12-12", produced_at=NOW)).encode(), "Metadata": {}}
    world(context).sites[name] = storage
    return storage


@given("a publication whose signals find two leads")
def step_two(context):
    site(context, "first", [make_pack(1), make_pack(2, kind="cluster")])


@given("a publication whose signals find two leads and an idea covers the first")
def step_two_covered(context):
    idea = StoryRecord(story_id="story-1", title="Idea", summary="", section=None, state="idea", date="2026-12-10", targets="", evidence=json.dumps({"anchor": "anchor-1"}))
    site(context, "first", [make_pack(1), make_pack(2, kind="cluster")], [idea])


@given("another publication whose signals find one lead")
def step_other(context):
    site(context, "other", [make_pack(9)])


@given("a lead that holds one pending Reference")
def step_pending(context):
    site(context, "first", [make_pack(1, pending=True)])


@given("a publication whose signals find nothing")
def step_nothing(context):
    site(context, "first", [])


@when('an editor\'s agent calls "ideas leads list" through the hosted papyrus tool')
@when("the leads are listed")
def step_list(context):
    state = world(context)
    storage = state.sites["first"]
    storage.calls.clear()
    state.answer = Tools(storage).ideas_leads_list(PRINCIPAL)


@when("the lead is shown")
def step_show(context):
    state = world(context)
    state.answer = Tools(state.sites["first"]).ideas_leads_show(PRINCIPAL, id="lead-000000000001")


@when("an editor of the first publication asks for the other's lead")
def step_ask_other(context):
    state = world(context)
    state.refused = None
    try:
        Tools(state.sites["first"]).ideas_leads_show(PRINCIPAL, id="lead-000000000009")
    except NotFound as error:
        state.refused = error


@then("it gets both leads with signal, anchor and accepted References")
def step_both(context):
    leads = world(context).answer["leads"]
    assert [(pack["signal"], pack["anchor"], pack["acceptedReferences"]) for pack in leads] == [("acceptance", "anchor-1", 1), ("cluster", "anchor-2", 1)], leads


@then("the answer says which plan produced them and when")
def step_plan(context):
    answer = world(context).answer
    assert answer["planId"] == "plan-first-2026-12-12" and answer["producedAt"] == "2026-12-12T08:00:00Z", answer


@then('each lead names the "ideas leads show" command that reads it and the answer hints at the first')
def step_hint(context):
    answer = world(context).answer
    assert all(pack["show"] == f"papyrus ideas leads show {pack['leadId']}" for pack in answer["leads"]), answer
    hints = select(Facts(words="ideas leads list", result=answer, surface="mcp", runnable=lambda verb: True))
    assert any(hint.get("command") == "papyrus ideas leads show lead-000000000001" for hint in hints), hints


@then("no model is called and nothing is written")
def step_read_only(context):
    storage = world(context).sites["first"]
    assert {call[0] for call in storage.calls} == {"get"}, storage.calls   # one read of one object: no put, no head, and there is no model anywhere in the path


@then('that Reference is marked "not yet accepted"')
def step_marked(context):
    lead = world(context).answer["lead"]
    pending = [row for row in lead["references"] if row["status"] == "pending"]
    assert len(pending) == 1 and pending[0]["note"] == "not yet accepted", lead


@then("the answer says there are none and hints at curation")
def step_none(context):
    answer = world(context).answer
    assert answer["count"] == 0 and answer["leads"] == [] and "found" in answer["note"], answer
    hints = select(Facts(words="ideas leads list", result=answer, surface="mcp", runnable=lambda verb: True))
    assert any("references list --status pending" in str(hint.get("command")) for hint in hints), hints


@then("nothing of it is returned")
def step_nothing_returned(context):
    assert world(context).refused is not None


@then("a caller who is not an editor reads nothing at all")
def step_not_editor(context):
    try:
        Tools(world(context).sites["first"], groups=frozenset({"reader"})).ideas_leads_list(PRINCIPAL)
    except ToolForbidden:
        return
    raise AssertionError("a reader read the leads")


@then("the first lead says an idea covers its anchor and the second says none does")
def step_covers(context):
    first, second = world(context).answer["leads"]
    assert first["idea"]["covered"] is True and first["idea"]["storyId"] == "story-1" and second["idea"] == {"covered": False}, (first, second)


# --- the router's story leads task (monitoring_stories.write_story_leads), over the fakes of procedures/newsroom/tests/test_story_leads_task.py -------------


@given("a publication with one story lead and 300 pending References")
def step_task_world(context):
    import os
    from unittest import mock

    os.environ["PAPYRUS_GRAPHQL_AUTH"] = "iam"
    import test_story_leads_task as task
    from test_idea_items import FakeGate

    table, store = task.router(settings={task.PUBLICATION: dict(task.SETTINGS)})
    context.add_cleanup(mock.patch.stopall)
    mock.patch("papyrus_content.ideas.gate.HumanusGate.for_client", classmethod(lambda cls, client, **options: FakeGate())).start()
    context.task = type("Task", (), {"module": task, "table": table, "store": store, "client": task.whole_world(pending=300), "bucket": task.Bucket(), "time_left": 1e9, "days": 0,
                                     "results": [], "started": [], "spend": None})()
    mock.patch("boto3.client", lambda name, **_: context.task.bucket).start()


def run_leads(context):
    held = context.task
    now = held.module.NOW + timedelta(days=held.days)
    held.days += 1
    held.results.append(held.module.mr.run_router(
        held.store, "hn", now=now.timestamp(), task="story-leads", publication_id=held.module.PUBLICATION, appsync=lambda endpoint: held.client,
        deliver=held.module.tr.Delivery(), time_left=lambda: held.time_left))


@given("its storage answers 403 about a file that is not there")
def step_403(context):
    try:
        context.task.bucket.head_object("bucket", lead_file.KEY)
    except Exception as error:   # noqa: BLE001
        assert "403" in str(error)
        return
    raise AssertionError("the fake bucket answered")


@given("the time runs out before it is all read")
def step_no_time(context):
    context.task.time_left = 60


@given("its storage bucket does not exist")
def step_no_bucket(context):
    context.task.bucket.exists = False


@given("its vector index does not exist")
def step_no_index(context):
    from unittest import mock

    class Gone:
        def get_vector(self, key):
            raise RuntimeError("NotFoundException: The specified index could not be found")

    mock.patch("papyrus_content.monitoring_vectors.vector_provider_for", lambda policy: Gone()).start()
    held = context.task
    config = held.table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]
    config["publications"][0]["monitorStories"]["vectorIndexArn"] = "arn:aws:s3vectors:us-east-1:123456789012:bucket/gone/index/gone"
    held.table.put_item(config)


@when("the story leads task runs")
def step_task_runs(context):
    run_leads(context)


@when("the story leads task runs on two days")
def step_task_twice(context):
    run_leads(context)
    run_leads(context)


@when("the router has its time again and the task runs the next day")
def step_time_again(context):
    context.task.time_left = 1e9
    run_leads(context)


@then("the first run stores the file and the second writes nothing")
def step_twice_then(context):
    held = context.task
    lines = [result["storyLeads"][held.module.PUBLICATION] for result in held.results]
    assert [line["leadsFile"] for line in lines] == ["written", "unchanged"] and held.bucket.puts == 1, lines


@then("the file names the pending References of the lead as context")
def step_file_pending(context):
    [lead] = context.task.bucket.document()["leads"]
    assert {"accepted", "pending"} == {row["status"] for row in lead["references"]}, lead


@then("no model is called and no idea is filed")
def step_no_idea(context):
    held = context.task
    assert held.client.filed == [] and held.client.reviews == {}   # the task is handed no model transport and no story queue


@then("the leads file is stored")
def step_file_stored(context):
    assert context.task.bucket.document()["leads"], context.task.results


@then("no leads file is stored")
def step_nothing_stored(context):
    assert context.task.bucket.objects == {}


@then('the router run on the Monitoring page says failed, and its error says "{words}"')
def step_receipt(context, words):
    from papyrus_content.monitoring_view import _router_run

    [receipt] = context.task.module.receipts(context.task.table)
    assert (_router_run(receipt)["status"], _router_run(receipt)["errorCount"]) == ("failed", 1), receipt
    assert words in receipt["errors"][0]["message"], receipt["errors"]


@then("one flag says the story leads were not written")
def step_flag(context):
    [flag] = context.task.client.reviews.values()
    assert (flag["mode"], flag["state"]) == ("flag", "open") and "were not written" in flag["reason"], flag


@then("no story leads flag is open")
def step_flag_closed(context):
    assert context.task.client.reviews and all(row["state"] != "open" for row in context.task.client.reviews.values())


def daily_run(context):
    held = context.task
    now = held.module.NOW + timedelta(days=held.days)
    held.days += 1
    held.results.append(held.module.daily(held.store, held.module.pack_world(2, lively=(1,)), held.started, spend=held.spend, now=now))


@given("nothing holds the plan back")
def step_plan_free(context):
    context.task.expected = "planned"


@given("the plan of an earlier run is still open")
def step_plan_open(context):
    daily_run(context)
    context.task.started.clear()
    context.task.expected = "waiting"


@given("the site is at its budget")
def step_plan_budget(context):
    from decimal import Decimal

    context.task.spend = context.task.module.monitor_stories_spend(budget=Decimal("0"))
    context.task.expected = None


@when("the router's daily run starts for the publication")
def step_daily(context):
    daily_run(context)


@then("the story leads task is started once, in an invocation of its own")
def step_started_once(context):
    held = context.task
    assert held.started == [held.module.PUBLICATION] and (held.expected is None or held.results[-1]["status"] == held.expected), (held.started, held.results[-1])


@given('the answer to "ideas leads list" holds {count:d} leads')
def step_answer_holds(context, count):
    context.answer = {"count": count, "leads": [{"leadId": f"lead-{number:012d}"} for number in range(1, count + 1)]}


@when('the hints for "ideas leads list" are chosen')
def step_choose(context):
    context.found = select(Facts("ideas leads list", result=context.answer, surface="mcp", runnable=lambda verb: True))
