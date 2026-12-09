from copy import deepcopy
from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_router as tr  # noqa: E402
import test_monitoring_collector_settles as ts  # noqa: E402


def _posted_then_held(context):
    context.table_ = tr.collected_table(tr.FEED)
    context.store, context.cyclotron = tr.posted_three(context.table_)
    tr.hold_after_posting(context.table_)
    context.delivery = tr.Delivery()


@given("a monitor that posted three Cyclotron jobs and then was held")
def step_posted_then_held(context):
    _posted_then_held(context)


@when("the held monitor's collect task runs after the lab has answered")
def step_collect(context):
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, now=tr.LATE + 200, deliver=context.delivery, task="collect")


@then("every story the monitor posted is delivered as a Reference to every publication")
def step_all_delivered(context):
    assert set(tr.routing_of(context.table_).values()) == {"routed"}
    assert sorted({call[1] for call in context.delivery.calls}) == ["101", "102", "103"] and len(context.delivery.calls) == 9


@then("the held monitor posted no new decision")
def step_no_new_decision(context):
    assert tr.combined_posts(context.cyclotron) == [] and context.cyclotron.calls == []


@given("a held monitor with a cyclotron block and three collected stories")
def step_held_collected(context):
    context.table_ = tr.collected_table(tr.FEED)
    context.store, context.cyclotron = tr.combined_setup(context.table_, decisions="hold")


@when("the held monitor routes, collects and routes again with the hold override")
def step_run_all(context):
    for kwargs in ({}, {"task": "collect"}, {"hold_override": True}):
        tr.run_with(context.table_, context.store, context.cyclotron, **kwargs)


@then("the held monitor made no call to the Cyclotron")
def step_no_calls(context):
    assert context.cyclotron.calls == [] and context.cyclotron.combined_calls == []


@then("no story was posted or routed")
def step_none_routed(context):
    assert set(tr.routing_of(context.table_).values()) == {"collected"}
    assert not [k for k in context.table_.items if k[1].startswith("JOB#")]


@when("a decision-ready event arrives for the second job")
def step_bell_second(context):
    context.outcome = tr.bell(context.table_, context.store, context.cyclotron, "cjob-1", deliver=context.delivery)


@then("the doorbell delivered only the second story of the held monitor")
def step_bell_delivered(context):
    assert context.outcome["collected"]["hn"] == "checked" and tr.jobs_asked(context.cyclotron) == ["cjob-1"]
    assert tr.routing_of(context.table_) == {"DISC#101#000001": "collected", "DISC#102#000001": "routed", "DISC#103#000001": "collected"}


@given("held monitors named web-shipped, papers-arxiv-security and web-distinctive have router configs")
def step_held_configs(context):
    context.table_ = tr.collected_table(tr.ONE_FEED)
    for monitor in ("web-shipped", "papers-arxiv-security", "web-distinctive"):
        context.table_.put_item(tr.router_config(decisions="hold") | {"pk": f"MONITOR#{monitor}"})


@when("a decision-ready event arrives for the run they are bound to")
def step_ring(context):
    context.outcome, context.rung = tr.ring(context.table_, tr.decision_event())


@then("the doorbell rang all three held monitors")
def step_rang_all(context):
    assert sorted(context.rung) == ["papers-arxiv-security", "web-distinctive", "web-shipped"]


@given("the jobs have no pointers")
def step_no_pointers(context):
    for key in [k for k in context.table_.items if k[1].startswith("JOB#")]:
        del context.table_.items[key]
    assert tr.bell(context.table_, context.store, context.cyclotron, "cjob-0")["collected"]["hn"] == "unknown_job"


@when("the job pointer backfill runs for the held monitor")
def step_backfill(context):
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, task="backfill-job-pointers")


@then("a pointer was written for each of the three jobs")
def step_pointers(context):
    assert context.result["written"] == 3


@then("a decision-ready event for the first job delivers it")
def step_first_delivers(context):
    assert tr.bell(context.table_, context.store, context.cyclotron, "cjob-0")["collected"]["hn"] == "checked"
    assert tr.routing_of(context.table_)["DISC#101#000001"] == "routed"


@given("web-distinctive is held and has no cyclotron block")
def step_distinctive(context):
    context.table_ = tr.collected_table(tr.ONE_FEED)
    raw = tr.router_config(decisions="hold") | {"pk": "MONITOR#web-distinctive"}
    del raw["cyclotron"]
    context.table_.put_item(raw)
    context.built, context.delivery = [], tr.Delivery()


@when("its collect task and its doorbell run")
def step_distinctive_runs(context):
    context.statuses = {task: tr.run_router(tr.RouterStore(context.table_), "web-distinctive", now=2000, task=task, job_id="x",
                                            appsync=lambda e: object(), deliver=context.delivery, context_receipt=lambda c, p: {},
                                            cyclotron_factory=lambda c: context.built.append(c))["status"]
                        for task in ("collect", "doorbell")}


@then("no Cyclotron client was built")
def step_no_client(context):
    assert context.built == []


@then("nothing was posted or delivered")
def step_nothing(context):
    assert context.statuses == {"collect": "complete", "doorbell": "ignored"} and context.delivery.calls == []
    assert not [k for k in context.table_.items if k[1].startswith("JOB#")]


@when("a router config that holds decisions with a cyclotron block is validated")
def step_validate_with(context):
    context.parsed = tr.validate_router_config(tr.router_config(decisions="hold"))


@when("a router config that holds decisions with no cyclotron block is validated")
def step_validate_without(context):
    raw = tr.router_config(decisions="hold")
    del raw["cyclotron"]
    context.parsed = tr.validate_router_config(raw)


@when("a router config that holds decisions with a cyclotron endpoint outside execute-api is validated")
def step_validate_bad(context):
    bad = {**tr.router_config()["cyclotron"], "endpoint": "https://example.org"}
    try:
        tr.validate_router_config(tr.router_config(decisions="hold", cyclotron=bad))
        context.refused = False
    except ValueError:
        context.refused = True


@then("the config keeps the validated cyclotron block")
def step_keeps_block(context):
    assert context.parsed["cyclotron"] == tr.validate_router_config(tr.router_config())["cyclotron"]


@then("the config has no cyclotron block")
def step_no_block(context):
    assert context.parsed["cyclotron"] is None


@then("decisions are held and feedback is off")
def step_held_feedback_off(context):
    assert context.parsed["holdDecisions"] is True and context.parsed["feedback"] is False and context.parsed["decisions"] == "hold"


@then("validation refuses the config")
def step_refused(context):
    assert context.refused is True


@given("a held monitor with combined jobs on two stories and per-publication jobs on the third")
def step_held_mixed(context):
    context.table_ = tr.collected_table(tr.FEED)
    context.store, context.cyclotron = ts.held_with_two_kinds_of_job(context.table_)


@given("the lab has ended every one of those jobs")
def step_ended(context):
    context.cyclotron.combined_poll_override = ts.RECONCILE
    context.cyclotron.poll_override = {pub: ts.REFUSED for pub in tr.PUBS}


@when("the held monitor's collect task runs once the jobs are overdue")
def step_collect_overdue(context):
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, now=tr.LATE, task="collect")


@given("the held monitor's collect task has run once the jobs were overdue")
def step_collected_once(context):
    step_collect_overdue(context)
    ts.clear_calls(context.cyclotron)


@when("the held monitor's collect task runs again a day later")
def step_collect_later(context):
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, now=tr.LATE + 86400, task="collect")


@then("each of the three stories ended refused with the lab's code")
def step_refused(context):
    codes = {n: ts.route_of(context.table_, n)["final"] for n in (101, 102, 103)}
    assert {c["routing"] for c in codes.values()} == {"refused"}
    assert "reconciliation_required" in codes[101]["reason"] and "source_refused" in codes[102]["reason"] and "reconciliation_required" in codes[103]["reason"]
    assert set(tr.routing_of(context.table_).values()) == {"refused"}


@then("the ended jobs stay on the stories with that code")
def step_ended_stay(context):
    assert ts.route_of(context.table_, 101)["combinedJob"]["ended"]["code"] == "reconciliation_required"
    assert {job["ended"]["code"] for job in ts.route_of(context.table_, 102)["jobs"].values()} == {"source_refused"}


@then("the run summary counts three refused stories")
def step_summary(context):
    assert context.result["counts"]["refused"] == 3 and context.result["counts"]["examined"] == 3


@given("a monitor that posted three Cyclotron jobs and the lab has ended them as failed")
def step_live_ended(context):
    context.table_ = tr.collected_table(tr.FEED)
    context.store, context.cyclotron = tr.posted_three(context.table_)
    context.cyclotron.combined_poll_override = (409, {"status": "failed", "code": "provider_failed"})


@when("the collect task runs once the jobs are overdue")
def step_live_collect(context):
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, now=tr.LATE, task="collect")
    ts.clear_calls(context.cyclotron)


@then("every story has dropped its job and counted the attempt")
def step_dropped(context):
    assert all("combinedJob" not in ts.route_of(context.table_, n) and ts.route_of(context.table_, n)["attempt"] == 1 for n in (101, 102, 103))
    assert context.result["counts"]["refused"] == 0 and set(tr.routing_of(context.table_).values()) == {"collected"}


@then("the collect task runs again and the lab is not asked")
def step_not_asked(context):
    tr.run_with(context.table_, context.store, context.cyclotron, now=tr.LATE + 120, task="collect")
    assert ts.lab_asks(context.cyclotron) == 0
