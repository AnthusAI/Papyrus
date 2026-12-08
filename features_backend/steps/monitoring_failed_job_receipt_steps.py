from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_router as tr  # noqa: E402

ROUTE = ("MONITOR#hn", "ROUTE#101#000001")


def hold_job(context):
    """Leave the story holding a real combined job, as posted by an earlier run."""
    tr.leave_job_pending(context.table_, context.store, context.cyclotron)
    context.old_job = context.table_.items[ROUTE]["combinedJob"]["jobId"]
    context.cyclotron.pending_polls, context.cyclotron.combined_calls = 0, []


def gets(context):
    return [c for c in context.cyclotron.combined_calls if c[0] == "GET"]


@given("the story holds a combined job and the lab answers its poll with a failed receipt coded {code}")
def step_failed_receipt(context, code):
    hold_job(context)
    context.cyclotron.combined_poll_override = (409, {"status": "failed", "code": code})


@given("the collector has run")
def step_collector_ran(context):
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, now=tr.LATE, task="collect")
    context.cyclotron.combined_calls.clear()


@when("the collector runs again")
def step_collector_again(context):
    context.cyclotron.combined_calls.clear()
    context.result = tr.run_with(context.table_, context.store, context.cyclotron, now=tr.LATE + 100, task="collect")


@when("the lab recovers and the router sweeps")
def step_lab_recovers(context):
    context.cyclotron.combined_poll_override = None
    context.result = tr.go(context.table_, context.store, context.cyclotron, now=tr.LATE + 200, deliver=context.delivery)


@then("the story no longer holds the job and its attempt is counted")
def step_job_dropped(context):
    route = context.table_.items[ROUTE]
    assert "combinedJob" not in route and route["attempt"] == 1


@then("the story is not backed off")
def step_not_backed_off(context):
    route = context.table_.items[ROUTE]
    assert "refusals" not in route and "nextAttemptAt" not in route and context.result["counts"]["backedOff"] == 0


@then("the lab is not asked about the dead job again")
def step_dead_job_quiet(context):
    assert context.cyclotron.combined_calls == []


@then("the run stops because the lab is busy")
def step_busy_stop(context):
    assert context.result["status"] == "stopped" and context.result["stoppedBy"] == "run_busy"
