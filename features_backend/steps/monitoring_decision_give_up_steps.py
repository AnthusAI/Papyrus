"""Steps of monitoring-decision-give-up.feature. The Background (three stories whose lab jobs are still running, posted at 2000) is
monitoring_lab_backoff_steps.py's; the overdue-only and no-write scenarios reuse monitoring_collector_safety_net_steps.py's sentences."""
from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_router as tr  # noqa: E402
from papyrus_content import monitoring_router as mr  # noqa: E402

GIVE_UP = 2000 + mr.DECISION_GIVE_UP_SECONDS
JOBS = {101: "cjob-0", 102: "cjob-1", 103: "cjob-2"}


def run(context, now, task):
    return tr.run_with(context.table_, context.store, context.cyclotron, now=now, deliver=context.delivery, task=task)


def route(context, n):
    return context.table_.items[("MONITOR#hn", f"ROUTE#{n}#000001")]


def routing(context, n):
    return context.table_.items[("MONITOR#hn", f"DISC#{n}#000001")]["routing"]


def pointer(context, job):
    return context.table_.items[("MONITOR#hn", f"JOB#{job}")]


def lab_calls(context):
    return len(context.cyclotron.combined_calls) + len(context.cyclotron.calls)


@given("the lab has finished the first story's job")
def step_first_finished(context):
    context.cyclotron.polls_needed = 0
    context.get_index = len(tr.lab_gets(context.cyclotron))


@then("the first story is routed and the other two are still waiting")
def step_first_routed(context):
    assert routing(context, 101) == "routed"
    assert routing(context, 102) == routing(context, 103) == "collected"


@given("the jobs were last asked about just before their give-up deadline")
def step_near_deadline(context):
    run(context, GIVE_UP - 1, "collect")
    assert {routing(context, n) for n in JOBS} == {"collected"}
    context.next_due = int(pointer(context, "cjob-0")["nextPollAt"])
    assert context.next_due > GIVE_UP


@when("the scheduled collect runs once their next check is due")
@given("the scheduled collect runs once their next check is due")
def step_next_due(context):
    context.calls_before = lab_calls(context)
    context.result = run(context, context.next_due, "collect")


@then("every story is undecided with the reason, and its job is still recorded")
def step_undecided(context):
    assert lab_calls(context) == context.calls_before          # given up without another question
    assert context.result["counts"]["undecided"] == 3
    for n, job in JOBS.items():
        final = route(context, n)["final"]
        assert routing(context, n) == "undecided" and final["routing"] == "undecided"
        assert job in final["reason"] and "3 days" in final["reason"]
        assert route(context, n)["combinedJob"]["jobId"] == job


@then("no job is in the due index any more")
def step_out_of_index(context):
    assert not [row for row in context.table_.items.values() if row.get("gsi1pk") == "ROUTING#hn#job-polls"]
    assert all(pointer(context, job)["routeSk"] for job in JOBS.values())   # the pointers stay, for a late bell


@then("neither the collect nor the route pass asks the lab about them again in the following weeks")
def step_never_again(context):
    before = lab_calls(context)
    for later in (context.next_due + 120, context.next_due + 86400, context.next_due + 21 * 86400):
        assert run(context, later, "collect")["counts"]["examined"] == 0
        run(context, later, "route")
    assert lab_calls(context) == before


@when("the lab finishes the first story's job two days later and rings the bell")
def step_late_bell(context):
    context.cyclotron.polls_needed = 0
    context.outcome = tr.bell(context.table_, context.store, context.cyclotron, "cjob-0", now=GIVE_UP + 2 * 86400)


@then("the first story is routed and no longer undecided")
def step_late_routed(context):
    assert context.outcome["collected"]["hn"] == "checked"
    assert routing(context, 101) == "routed" and "final" not in route(context, 101)


@then("the other two stories are still undecided")
def step_others_undecided(context):
    assert routing(context, 102) == routing(context, 103) == "undecided"


# --- the safety-net schedule ------------------------------------------------------------------------------

def monitor_config(table, monitor, decisions="cyclotron", block=True):
    config = tr.router_config(decisions=decisions) | {"pk": f"MONITOR#{monitor}"}
    if not block:
        del config["cyclotron"]
    table.put_item(config)


def job_for(table, monitor, due):
    table.put_item(mr.job_pointer(monitor, f"job-{monitor}", {"sourceId": "1", "revision": 1}, 0, next_poll_at=due))


@given("live Cyclotron monitors, one held and one not, each with an overdue job")
def step_due_monitors(context):
    context.fleet = tr.FakeTable()
    monitor_config(context.fleet, "web-shipped", decisions="hold")
    monitor_config(context.fleet, "papers-arxiv-security")
    job_for(context.fleet, "web-shipped", 1000)
    job_for(context.fleet, "papers-arxiv-security", 1000)


@given("a live Cyclotron monitor whose only job is not yet due")
def step_not_due(context):
    monitor_config(context.fleet, "web-anth-us")
    job_for(context.fleet, "web-anth-us", 4_000_000_000)


@given("a held monitor with no cyclotron block")
def step_blockless(context):
    monitor_config(context.fleet, "web-distinctive", decisions="hold", block=False)
    job_for(context.fleet, "web-distinctive", 1000)


@when("the safety-net schedule fires")
def step_fire(context):
    template = tr.ROOT / "infra" / "monitoring" / "papyrus-monitoring.yaml"
    import json
    import yaml

    class Loader(yaml.SafeLoader):
        pass
    Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    resources = yaml.load(template.read_text(), Loader=Loader)["Resources"]
    event = json.loads(resources["HeldRouterCollectSchedule"]["Properties"]["Target"]["Input"])
    tr.enrol(context.fleet)   # the roster in the table: every monitor with a config is registered, as `monitors create` does
    store, started = mr.RouterStore(context.fleet), []
    original_store, original_invoke = mr.RouterStore, mr.invoke_self
    boto3 = sys.modules.get("boto3")
    sys.modules["boto3"] = type("B", (), {"resource": staticmethod(lambda n: type("R", (), {"Table": staticmethod(lambda t: None)})()),
                                          "client": staticmethod(lambda n: None)})
    mr.RouterStore, mr.invoke_self = (lambda table: store), (lambda ctx, payload: started.append(payload))
    original_wake, mr.agent_wakes.wake_sender = mr.agent_wakes.wake_sender, (lambda: None)
    import os
    os.environ.setdefault("TABLE_NAME", "t")
    try:
        context.fanned = mr.handler(event, None)
    finally:
        mr.RouterStore, mr.invoke_self, mr.agent_wakes.wake_sender = original_store, original_invoke, original_wake
        if boto3 is None:
            del sys.modules["boto3"]
        else:
            sys.modules["boto3"] = boto3
    context.started = [payload["monitorId"] for payload in started]
    assert all(payload["task"] == "collect" for payload in started)


@then("one collect is started for each monitor with an overdue job, held or not")
def step_started(context):
    assert sorted(context.started) == ["papers-arxiv-security", "web-shipped"]


@then("no collect is started for the monitor with nothing due or the one with no cyclotron block")
def step_not_started(context):
    assert "web-anth-us" not in context.started and "web-distinctive" not in context.started
