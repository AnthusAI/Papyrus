import contextlib
import io
from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_router as tr  # noqa: E402
from papyrus_content.monitoring_cloud import DynamoStore, run_collection  # noqa: E402
from papyrus_content.monitoring_router import RouterStore  # noqa: E402

STORIES = (101, 102, 103)


def posts(context):
    return [c for c in context.cyclotron.combined_calls if c[0] == "POST"]


def posted_items(context):
    return sorted(c[2]["payload"]["item"]["id"] for c in posts(context))


def route_run(context, now=2000, task=None):
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, now=now, deliver=context.delivery, task=task)


@given("a router that may take up to three stories per run, with a combined Cyclotron endpoint")
def step_router(context):
    context.table_ = tr.FakeTable()
    context.table_.put_item(tr.COLLECTOR_CONFIG)
    context.table_.put_item(tr.router_config())
    context.store, context.cyclotron, context.delivery = RouterStore(context.table_), tr.FakeCyclotron(), tr.Delivery()
    context.cyclotron.combined_enabled = True


@given("the monitor has collected three stories")
def step_collected(context):
    run_collection(DynamoStore(context.table_), "hn", fetch=lambda url: tr.FEED, now=1000)


@given("Cyclotron does not have the combined endpoint")
def step_no_combined(context):
    context.cyclotron.combined_enabled = False


@given("the lab takes longer than the run's collect window to answer")
def step_slow(context):
    context.cyclotron.polls_needed = 10_000


@given("the lab answers each job after a few checks")
def step_few(context):
    context.cyclotron.polls_needed = 3
    # pacing at 4/s would eat the 10 s collect window of this fixture; the scenario is about the window, not the pacing
    context.table_.items[("MONITOR#hn", "CONFIG#router")]["cyclotron"]["maxRequestsPerSecond"] = 1000


@given("Cyclotron is busy with another run when the router posts")
def step_busy(context):
    context.cyclotron.combined_post_override = (409, {"code": "run_busy"})


@given("the route task has run once")
def step_ran_once(context):
    route_run(context)


@given("the route run holds the router lock")
def step_route_lock(context):
    assert context.store.acquire_router_lock("hn", "route-run", tr.LATE)


@given("the collector holds the router lock")
def step_collector_lock(context):
    assert context.store.acquire_router_lock("hn", "collector", tr.LATE)


@when("the route task runs")
def step_run(context):
    route_run(context, now=2010)


@when("the lab has answered and the route task runs again")
def step_run_again(context):
    context.cyclotron.polls_needed = 0
    route_run(context, now=2900)


@when("the lab has answered and the collector runs")
def step_collect(context):
    context.cyclotron.polls_needed = 0
    route_run(context, now=tr.LATE + 100, task="collect")


@when("the collector runs")
def step_collector(context):
    route_run(context, now=tr.LATE, task="collect")


@then("the lab received one decision request for each of the three stories")
@then("the lab still received only one decision request for each of the three stories")
def step_three_posts(context):
    assert posted_items(context) == ["hn-101", "hn-102", "hn-103"]


@then("the run ends with the status awaiting and counts three stories awaiting")
def step_awaiting_three(context):
    assert context.result["status"] == "awaiting" and context.result["stoppedBy"] == "awaiting"
    assert context.result["counts"]["awaiting"] == 3


@then("all three stories are still waiting for the router with their jobs recorded")
def step_waiting(context):
    assert set(tr.routing_of(context.table_).values()) == {"collected"}
    for n in STORIES:
        assert context.table_.items[("MONITOR#hn", f"ROUTE#{n}#000001")]["combinedJob"]["jobId"]


@then("nothing was delivered")
def step_nothing(context):
    assert context.delivery.calls == []


@then("all three stories are routed and delivered to every publication")
def step_all_routed(context):
    assert set(tr.routing_of(context.table_).values()) == {"routed"}
    assert len(context.delivery.calls) == 9


@then("the run ends complete with nothing awaiting")
def step_complete(context):
    assert context.result["status"] == "complete" and context.result["counts"]["awaiting"] == 0


@then("the collector did not examine feedback")
def step_no_feedback(context):
    assert context.result["feedback"] == {"status": "skipped"}


@then("the first story is routed")
def step_first_routed(context):
    assert tr.routing_of(context.table_)["DISC#101#000001"] == "routed"


@then("the other two stories were never sent to the lab")
def step_others_unsent(context):
    assert len(context.cyclotron.combined_jobs) == 1
    assert tr.routing_of(context.table_)["DISC#102#000001"] == "collected"
    assert "combinedJob" not in context.table_.items.get(("MONITOR#hn", "ROUTE#102#000001"), {})


@then("the collector reports that the router is locked")
@then("the router reports that it is locked")
def step_locked(context):
    assert context.result["status"] == "locked"


@then("the lab received no requests")
def step_no_requests(context):
    assert context.cyclotron.combined_calls == [] and context.cyclotron.calls == []


@then("the lab received one request for each publication of every story")
@then("the lab still received only one request for each publication of every story")
def step_per_publication(context):
    assert sorted(c[1].split("/")[3] for c in context.cyclotron.posts()) == sorted(tr.PUBS * len(STORIES))


@then("the run ends stopped because Cyclotron is busy")
def step_stopped(context):
    assert context.result["status"] == "stopped" and context.result["stoppedBy"] == "run_busy"


# --- decision-ready doorbell ---------------------------------------------------------------------

def decision_event(**detail):
    return tr.decision_event(**detail)


def job_of(context, story):
    return context.table_.items[("MONITOR#hn", f"ROUTE#{story}#000001")]["combinedJob"]["jobId"]


def ring(context, event):
    from papyrus_content import monitoring_router as mr

    if not any(key[0] == "MONITORS" for key in context.table_.items):   # a scenario that names its own roster keeps it
        tr.enrol(context.table_)
    context.rings = getattr(context, "rings", [])
    context.rings.append(mr.handle_decision_ready(
        context.store, event, lambda monitor_id, job_id: tr.run_with(
            context.table_, context.store, context.cyclotron, now=2200, deliver=context.delivery, task="doorbell", job_id=job_id)))
    context.outcome = context.rings[-1]


@given("the lab has answered every job")
def step_answered(context):
    context.cyclotron.polls_needed = 0
    context.first_job = job_of(context, 101)   # read now: the route drops its job once it is decided
    context.cyclotron.combined_calls.clear()   # what the lab is asked from here on is the bell's doing


@given("a collect pass is running and holds the router lock")
def step_pass_running(context):
    assert context.store.acquire_router_lock("hn", "collect-pass", 2000)


@given("another writer holds the first story's route")
def step_route_held(context):
    assert context.store.acquire_router_lock("hn", "another-writer", 2000, sk="LOCK#route#ROUTE#101#000001")


@given("the jobs were posted before pointers existed")
def step_no_pointers(context):
    for key in [k for k in context.table_.items if k[1].startswith("JOB#")]:
        del context.table_.items[key]


@when("a decision-ready event arrives for the first story's job")
@when("the same decision-ready event arrives again")
def step_ring(context):
    ring(context, decision_event(jobId=context.first_job))


@when("a decision-ready event arrives for a job no route holds")
def step_ring_unknown(context):
    ring(context, decision_event(jobId="web-job-of-a-held-monitor"))


@when("a decision-ready event arrives for an old run")
def step_ring_old(context):
    ring(context, decision_event(runId="run-0", jobId=context.first_job))


@when("a malformed decision-ready event arrives")
def step_ring_bad(context):
    ring(context, {"source": "cyclotron.lab", "detail-type": "Decision Ready", "detail": {"runId": 5}})


@when("a scheduled collect event arrives")
def step_scheduled(context):
    from papyrus_content import monitoring_router as mr

    context.is_decision = mr.is_decision_event({"monitorId": "hn", "task": "collect"})


@when("the job pointer backfill runs twice")
def step_backfill(context):
    context.backfills = []
    for _ in range(2):
        before = {k: dict(v) for k, v in context.table_.items.items()}
        context.backfills.append((tr.run_with(context.table_, context.store, context.cyclotron, task="backfill-job-pointers"), before))


@then("the doorbell delivered the story")
def step_delivered_story(context):
    assert context.outcome["status"] == "delivered" and context.outcome["collected"] == {"hn": "checked"}


@then("only the first story is routed and delivered to every publication")
def step_first_only(context):
    assert tr.routing_of(context.table_) == {"DISC#101#000001": "routed", "DISC#102#000001": "collected", "DISC#103#000001": "collected"}
    assert sorted({call[1] for call in context.delivery.calls}) == ["101"] and len(context.delivery.calls) == 3


@then("the lab was asked only about that job")
def step_asked_one(context):
    asked = [c[1].rsplit("/", 1)[1] for c in context.cyclotron.combined_calls if c[0] == "GET"]
    assert asked == [context.first_job]


@then("the collect pass still holds the router lock")
def step_pass_lock(context):
    assert context.table_.items[("MONITOR#hn", "LOCK#router")]["owner"] == "collect-pass"
    assert not [k for k in context.table_.items if k[1].startswith("LOCK#route#")]   # the route claim was released


@then("the doorbell ignored the event")
def step_ignored(context):
    assert context.outcome["status"] == "ignored"


@then("the doorbell found the route busy")
def step_route_busy(context):
    assert context.outcome["collected"] == {"hn": "busy"}


@then("the doorbell dropped the event as malformed")
def step_malformed(context):
    assert context.outcome["status"] == "malformed"


@then("each delivered story was delivered to each publication only once")
def step_once(context):
    assert len(context.delivery.calls) == 3


@then("the first run wrote a pointer for each of the three jobs")
def step_first_backfill(context):
    assert context.backfills[0][0]["written"] == 3
    assert len([k for k in context.table_.items if k[1].startswith("JOB#")]) == 3


@then("the second run wrote nothing and changed nothing")
def step_second_backfill(context):
    result, before = context.backfills[1]
    assert result["written"] == 0 and result["alreadyThere"] == 3 and context.table_.items == before


@then("a decision-ready event for the first story's job delivers it")
def step_delivers_after_backfill(context):
    ring(context, decision_event(jobId=context.first_job))
    step_delivered_story(context)
    assert tr.routing_of(context.table_)["DISC#101#000001"] == "routed"


@then("it is not treated as a decision-ready event")
def step_not_decision(context):
    assert context.is_decision is False


@given("Cyclotron accepts one job and is then busy with another run")
def step_busy_after_one(context):
    context.cyclotron.combined_busy_after = 1


@then("one story is routed and delivered")
def step_one_routed(context):
    assert sorted(tr.routing_of(context.table_).values()).count("routed") == 1


@then("the other two stories were refused by the busy lab, hold no job and are not errors")
def step_refused_no_job(context):
    refused = [k for k, v in context.table_.items.items() if k[1].startswith("ROUTE#") and "combinedJob" not in v]
    assert len(refused) == 2 and context.result["counts"]["error"] == 0


@given("the router config still carries ceilings and a per-run item limit of one")
def step_retired_fields(context):
    config = tr.router_config(ceilings={"decisionsTotal": 1, "decisionsPerDay": 1, "items": 1}, maxItemsPerRun=1)
    context.table_.put_item(config)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        tr.validate_router_config(config)
    context.log_lines = [line for line in out.getvalue().splitlines() if line]


@then("no run stops for a limit of the router's own")
def step_no_limit_stop(context):
    assert context.result["stoppedBy"] in (None, "awaiting") and context.result["counts"]["error"] == 0
    assert tr.routing_of(context.table_) and len(posts(context)) == 3


@then("the retired fields were ignored with one log line")
def step_log_line(context):
    assert len(context.log_lines) == 1 and "ceilings" in context.log_lines[0] and "maxItemsPerRun" in context.log_lines[0]


@given("another monitor has a router config bound to the same run but is not on the roster")
def step_not_on_roster(context):
    hn = context.table_.items[("MONITOR#hn", "CONFIG#router")]
    context.table_.put_item({**hn, "pk": "MONITOR#off-the-roster"})
    tr.enrol(context.table_, "hn")


@then("the monitor that is not on the roster was not rung")
def step_not_rung(context):
    assert context.outcome["collected"] == {"hn": "checked"} and "off-the-roster" not in context.outcome["collected"], context.outcome
