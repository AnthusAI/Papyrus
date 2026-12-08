from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_router as tr  # noqa: E402
import test_monitoring_collector_settles as ts  # noqa: E402
from papyrus_content import monitoring_router as mr  # noqa: E402

FIRST_DUE = 2000 + mr.DECISION_OVERDUE_SECONDS   # the jobs of the background were posted at 2000


def collect_at(context, now):
    return tr.run_with(context.table_, context.store, context.cyclotron, now=now, deliver=context.delivery, task="collect")


def start_log(context):
    context.writes = ts.writes_to(context.table_)
    context.reads = []
    original = context.store.get_any
    context.store.get_any = lambda monitor, sk: context.reads.append(sk) or original(monitor, sk)
    context.gets_before = ts.lab_asks(context.cyclotron)
    context.get_index = len(tr.lab_gets(context.cyclotron))


def asked_since(context):
    return ts.lab_asks(context.cyclotron) - context.gets_before


def wait_of(context, job="cjob-0"):
    row = ts.pointer_of(context.table_, job)
    return int(row["nextPollAt"]) - context.last_collect


@when("the scheduled collect runs just before the jobs become overdue")
def step_before_overdue(context):
    start_log(context)
    context.last_collect = FIRST_DUE - 1
    context.result = collect_at(context, context.last_collect)


@then("the lab received no call")
def step_no_call(context):
    assert asked_since(context) == 0


@then("no story, discovery or pointer was read")
def step_no_reads(context):
    assert not [sk for sk in context.reads if sk.startswith(("ROUTE#", "DISC#", "JOB#"))]


@then("no run receipt was written for it")
def step_no_receipt(context):
    assert not [sk for sk in context.writes if sk.startswith("ROUTERUN#")]


@when("the scheduled collect runs once the jobs are overdue")
def step_overdue(context):
    start_log(context)
    context.last_collect = FIRST_DUE
    context.result = collect_at(context, context.last_collect)


@then("each job was asked about once")
def step_asked_once(context):
    assert asked_since(context) == 3 and context.result["counts"]["examined"] == 3


@then("each job's wait before the next question is the first wait")
def step_first_wait(context):
    assert [wait_of(context, job) for job in ("cjob-0", "cjob-1", "cjob-2")] == [mr.POLL_BACKOFF_FIRST] * 3


@when("the scheduled collect runs again before that wait is over")
def step_inside_wait(context):
    start_log(context)
    context.last_collect = FIRST_DUE + 10
    collect_at(context, context.last_collect)


@then("the lab received no further call")
def step_no_further(context):
    assert asked_since(context) == 0


@when("the scheduled collect runs when that wait is over")
def step_wait_over(context):
    context.last_collect = FIRST_DUE + mr.POLL_BACKOFF_FIRST
    collect_at(context, context.last_collect)


@then("each job's wait before the next question is twice the first wait")
def step_twice(context):
    assert [wait_of(context, job) for job in ("cjob-0", "cjob-1", "cjob-2")] == [2 * mr.POLL_BACKOFF_FIRST] * 3


@when("the scheduled collect runs every two minutes for a day")
def step_a_day(context):
    start_log(context)
    for minute in range(2, 24 * 60 + 1, 2):
        collect_at(context, 2000 + minute * 60)


@then("each job was asked about nine times in that day")
def step_nine(context):
    assert asked_since(context) == 27


@then("no story was written")
def step_no_story_written(context):
    assert not [sk for sk in context.writes if sk.startswith("ROUTE#")]


@then("no story was written and only the pointers moved")
def step_only_pointers(context):
    assert not [sk for sk in context.writes if sk.startswith("ROUTE#")]
    assert sorted(sk for sk in context.writes if sk.startswith("JOB#")) == ["JOB#cjob-0", "JOB#cjob-1", "JOB#cjob-2"]


@given("the jobs were asked about once and are now waiting")
def step_asked_waiting(context):
    context.last_collect = FIRST_DUE
    collect_at(context, context.last_collect)
    start_log(context)


@when("the bell rings for the first job")
def step_bell(context):
    context.outcome = tr.bell(context.table_, context.store, context.cyclotron, "cjob-0", now=FIRST_DUE + 5)


@then("the lab was asked about only that job")
def step_only_first(context):
    asked = [c[1].rsplit("/", 1)[1] for c in tr.lab_gets(context.cyclotron)[context.get_index:]]
    assert asked == ["cjob-0"]
