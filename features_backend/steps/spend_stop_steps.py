"""At the budget, paid agent work waits and says so (features_backend/agents/spend-stop.feature, PPY-9376f8)."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
TESTS = REPO_ROOT / "procedures" / "newsroom" / "tests"
sys.path.insert(0, str(TESTS))
import test_procedure_runner as tpr  # noqa: E402
from papyrus_content import agent_wakes, graphql_authoring, model_attachments, procedure_runner as pr, run_outcomes, spend_ledger, spend_stop  # noqa: E402
from papyrus_content.agent_definitions import cli as agents_cli  # noqa: E402
from papyrus_content.agent_policy import AgentPolicyStore, PolicyGate, free_work  # noqa: E402
from papyrus_content.images.handlers import Caller  # noqa: E402
from papyrus_content.site_store import SiteStore  # noqa: E402
from papyrus_content.site_store_test import FakeS3, FakeTable  # noqa: E402
from papyrus_content.spend_brake import SpendBrake  # noqa: E402
from papyrus_content.spend_brake_test import HaltableTable  # noqa: E402

TENANT, BUCKET, AGENT = "alpha", "site-bucket", "rate"
PEOPLE = {"admin": Caller(kind="person", subject="ada", is_admin=True), "agent": Caller(kind="agent", subject="rating-agent")}


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class BudgetSiteBackend(tpr.NewsroomClient):
    """One site's API as the runner and the budget command use it: run records (the id comes from the wake key, and each is stamped in the order it was
    requested), the automation with its registered definition, review requests, and the run status index."""

    tenant_id = TENANT

    def __init__(self):
        super().__init__()
        self.records, self.reviews, self.requested, self.spend_stop_requests = {}, {}, 0, []
        self.automation = {"id": AGENT, "responsibility": AGENT, "procedureKey": "papyrus.rate", "definition": json.dumps({"id": AGENT, "paid": True})}

    def graphql(self, query, variables):
        if "startNewsroomProcedureRun" in query:
            run_id = "run-for-" + variables["wakeKey"]
            if run_id in self.records:
                return {"startNewsroomProcedureRun": json.dumps({"ok": True, "duplicate": True, "runId": run_id})}
            self.requested += 1
            self.records[run_id] = {"id": run_id, "tenantId": TENANT, "runStatus": "started", "wakeKey": variables["wakeKey"],
                                    "requestedAt": f"2026-11-18T15:00:{self.requested:02d}Z"}
            return {"startNewsroomProcedureRun": json.dumps({"ok": True, "duplicate": False, "runId": run_id, "procedureVersionId": "version-1"})}
        if "updateProcedureRun" in query:
            if "UpdateWaitingProcedureRun" in query:
                self.spend_stop_requests.append({"query": query, "variables": variables})
            self.records[variables["input"]["id"]].update(variables["input"])
            return {"updateProcedureRun": {"id": variables["input"]["id"]}}
        return super().graphql(query, variables)

    def get_record(self, model, record_id):
        if model == "Automation":
            return self.automation if record_id == AGENT else None
        if model == "ReviewRequest":
            return self.reviews.get(record_id)
        assert model == "ProcedureRun", model
        return self.records.get(record_id)

    def get_record_with_fields(self, model, record_id, extra_fields):
        return self.get_record(model, record_id)

    def list_tenant_rows(self, model, fields):
        assert model == "Automation"
        return [self.automation]

    def create_record(self, model, record):
        assert model == "ReviewRequest"
        self.reviews[record["id"]] = dict(record)
        return record

    def list_by_index(self, index_name, key_value, **options):
        if index_name != spend_stop.WAITING_INDEX:
            return super().list_by_index(index_name, key_value, **options)   # the procedure's own attachments
        assert key_value == spend_stop.WAITING, key_value
        rows = [dict(row) for row in self.records.values() if row.get("runStatus") == key_value]
        return list(reversed(rows))   # the order of the rows is the reader's to set


class CycleTimers:
    """The site's follow-up timers as far as the spend stop uses them: one entry per record, the latest message wins."""

    def __init__(self):
        self.entries = {}

    def wake_again_at(self, record_kind, record_id, request, *, due_at):
        self.entries[(record_kind, record_id)] = {"dueAt": due_at, "body": agent_wakes.message_body(dict(request))}
        return request["wakeKey"]


def wake_request(key):
    return {**tpr.REQUEST, "procedureKey": "papyrus.rate", "wakeKey": key, "tenantId": TENANT, "siteBucket": BUCKET, "publicationId": "alpha",
            "input": {}, "trigger": {"kind": "schedule", "automationId": AGENT, "summary": f"Scheduled run of {AGENT}", "serialBy": "agent"}}


def from_queue(body):
    """What the runner reads from one queue message: the message must be a well-formed wake (agent_wakes.request_from_event)."""
    return agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": body}]})


def deliver(context, request):
    def execute(*args, **kwargs):
        context.executed.append(request["wakeKey"])
        return getattr(context, "run_outcome", None) or {"success": True, "output": {"title": "rated"}, "seconds": 1}

    brake = SpendBrake(context.ledger, default_budget=Decimal(str(getattr(context, "default_budget", 100))), clock=lambda: utc(context.clock))
    stop = spend_stop.SpendStop(timers=lambda _request: context.timers, send=context.send, now=lambda: context.clock)
    gate = PolicyGate(context.client, policy=context.policy, tenant_id=TENANT)
    import contextlib
    import io

    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        context.result = pr.run_procedure_request(request, client=context.client, policy=gate, execute=execute, seconds_available=900, environment={},
                                                  spend_brake=brake, spend_stop=stop)
    context.metric_lines = [*getattr(context, "metric_lines", []), *(json.loads(line) for line in printed.getvalue().splitlines() if line.startswith("{") and '"_aws"' in line)]


@given('a site whose "{agent}" agent is at the rung "{rung}" with a budget of {amount:d} dollars a week')
def site(context, agent, rung, amount):
    context.client, context.ledger, context.timers = BudgetSiteBackend(), HaltableTable(), CycleTimers()
    context.policy = AgentPolicyStore(SiteStore(FakeS3(), BUCKET, FakeTable(), now=lambda: "2026-11-16T00:00:00Z"))
    context.policy.set_rung(TENANT, PEOPLE["admin"], agent, rung, reason="Seed")
    context.policy.set_value(TENANT, PEOPLE["admin"], "budget", {"amountUsd": amount, "period": "week"}, reason="Seed")
    context.executed, context.queue, context.envelope, context.exit_code = [], [], None, None
    context.send = lambda request, deduplication=None: context.queue.append({"body": agent_wakes.message_body(request), "deduplication": deduplication})
    original = model_attachments.download_attachment_buffer
    model_attachments.download_attachment_buffer = lambda client, entry, **_: entry["body"]
    context.add_cleanup(setattr, model_attachments, "download_attachment_buffer", original)


@given("the ledger holds {amount:d} dollars of spend for the week of {start}")
def spent(context, amount, start):
    spend_ledger.record_run(context.ledger, tenant_id=TENANT, responsibility=AGENT, run_id="earlier-run", period="week", cost_usd=amount, calls=1,
                            unpriced_calls=0, moment=utc(f"{start}T12:00:00Z"))


@given('the runner\'s clock reads "{moment}"')
@when('the runner\'s clock reads "{moment}"')
def clock(context, moment):
    context.clock = moment


@given('the "{agent}" agent\'s registered definition says it is free')
def free(context, agent):
    context.client.automation["definition"] = json.dumps({"id": agent, "paid": False})


@given('an admin approved the "{agent}" agent\'s work as free')
def approved_as_free(context, agent):
    context.client.automation[free_work.APPROVAL_FIELD] = free_work.approval_of(context.client.automation)


@then('the list of agents that count as paid until an admin approves them names "{agent}"')
def listed_as_paid(context, agent):
    assert [row["automationId"] for row in free_work.counted_as_paid(context.client)] == [agent]


@given("the site's budget is raised so that {left} dollars of it are left")
def budget_left(context, left):
    held = spend_ledger.spent(context.ledger, tenant_id=TENANT, scope="ai", period="week", moment=utc(context.clock))
    context.policy.set_value(TENANT, PEOPLE["admin"], "budget", {"amountUsd": float(held.usd + Decimal(left)), "period": "week"}, reason="Seed")


@when('the paid wakes "{first}" and "{second}" arrive at the same moment')
def arrive_together(context, first, second):
    """The second wake is dealt with between the first one's read of the total and its write."""
    def the_other_runner():
        context.ledger.before_write = lambda: None
        arrives(context, second)

    context.ledger.before_write = the_other_runner
    arrives(context, first)


PRICED_CALL = {"model": "decision-model", "provider": "test", "costUsd": 0.03}
RUN_ENDINGS = {
    "succeeds and used 0.03 dollars": {"success": True, "output": {"title": "rated"}, "seconds": 1, "usage": [PRICED_CALL]},
    "succeeds and used no model": {"success": True, "output": {"title": "rated"}, "seconds": 1, "usage": []},
    "succeeds and does not say what it used": {"success": True, "output": {"title": "rated"}, "seconds": 1},
    "fails after it used 0.03 dollars": {"success": False, "error": "the procedure failed", "seconds": 1, "usage": [PRICED_CALL]},
    "fails before it used anything": {"success": False, "error": "the procedure failed", "seconds": 1, "usage": []},
    "runs out of time after it used 0.03 dollars": {"success": False, "error": "timed out after 840 s", "seconds": 840, "usage": [PRICED_CALL]},
}


@when('the paid wake "{key}" arrives and its run "{ending}"')
def arrives_and_ends(context, key, ending):
    """The run and what the runner does with the ledger after it (procedure_runner.run_wake)."""
    context.run_outcome = RUN_ENDINGS[ending]
    arrives(context, key)
    request, moment = {"tenantId": TENANT}, utc(context.clock)
    pr.record_spend(context.ledger, context.client, context.result, moment=moment)
    pr.settle_reservation(context.ledger, request, context.result, receive_count=1, moment=moment, client=context.client)


@when('the queue delivers the wake "{key}" once more while its run is under way')
def delivered_once_more(context, key):
    arrives(context, key)
    assert context.result.get("duplicate") is True, context.result
    pr.settle_reservation(context.ledger, {"tenantId": TENANT}, context.result, receive_count=1, moment=utc(context.clock), client=context.client)


@then("the ledger's week of {start} holds {spent_usd} dollars spent and {reserved_usd} dollars set aside")
def week_holds(context, start, spent_usd, reserved_usd):
    held = spend_ledger.spent(context.ledger, tenant_id=TENANT, scope="ai", period="week", moment=utc(f"{start}T12:00:00Z"))
    assert (held.usd, held.reserved_usd) == (Decimal(spent_usd), Decimal(reserved_usd)), held


@when('the budget report for the site is asked for at "{moment}"')
def budget_report(context, moment):
    from papyrus_content.agent_policy import usage_impact

    before = json.dumps([context.client.records, context.client.automation, context.client.reviews], default=str, sort_keys=True)
    context.budget_report = usage_impact.usage_impact(context.client, lambda client: context.policy.read(TENANT), now=utc(moment))
    assert json.dumps([context.client.records, context.client.automation, context.client.reviews], default=str, sort_keys=True) == before, "the report only reads"


@given('the "{agent}" agent ran {count:d} times in the 14 days before "{moment}" and each run cost {cost} dollars')
def ran_before(context, agent, count, moment, cost):
    from datetime import timedelta

    at = (utc(moment) - timedelta(days=3)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    runs = [{"id": f"past-{number}", "automationId": agent, "runStatus": "completed", "requestedAt": at, "costUsd": float(cost)} for number in range(count)]
    context.client.tenant_id = TENANT
    context.client.list_by_index = lambda index, status, sort_condition=None, **_: [run for run in runs if run["runStatus"] == status]


@then('it names "{agent}" as changing from free to paid, with {week} runs a week and {usd} dollars a week at the estimate')
def names_change(context, agent, week, usd):
    [row] = context.budget_report["changed"]
    assert (row["automationId"], row["runsPerWeek"], row["weekAtEstimateUsd"]) == (agent, float(week), float(usd)), row


@then('its result is "{verdict}"')
def report_verdict(context, verdict):
    assert context.budget_report["verdict"] == verdict, context.budget_report


@then("{amount} dollars are set aside in the ledger for the week of {start}")
def set_aside(context, amount, start):
    held = spend_ledger.spent(context.ledger, tenant_id=TENANT, scope="ai", period="week", moment=utc(f"{start}T12:00:00Z"))
    assert held.reserved_usd == Decimal(amount), held


@then('its summary says "{one}" and "{other}"')
def summary_says(context, one, other):
    (run,) = context.client.records.values()
    assert one in run["resultSummary"] and other in run["resultSummary"], run["resultSummary"]


@when('the paid wake "{key}" arrives')
@when('the wake "{key}" arrives')
def arrives(context, key):
    deliver(context, from_queue(agent_wakes.message_body(wake_request(key))))


@given("the ledger holds {amount:d} dollars of spend for the month of {start}")
def spent_month(context, amount, start):
    spend_ledger.record_run(context.ledger, tenant_id=TENANT, responsibility=AGENT, run_id="earlier-month-run", period="month", cost_usd=amount, calls=1,
                            unpriced_calls=0, moment=utc(f"{start}T12:00:00Z"))


@given("the budget the site gets when the policy names none is {amount:d} dollars")
def default_budget(context, amount):
    context.default_budget = amount


@when('the scheduled send wake for the Delivery "{delivery}" due "{due}" arrives')
def scheduled_send_arrives(context, delivery, due):
    from papyrus_content import follow_up_timers

    key = follow_up_timers.follow_up_key("deliver", delivery, due)
    request = {**wake_request(key), "procedureKey": "deliver_due", "input": {"deliveryId": delivery, "dueAt": due},
               "trigger": {"kind": follow_up_timers.KIND, "summary": f"{delivery} was waiting until {due}", "waitingFor": "post spacing", "dueAt": due}}
    context.scheduled_send_key = key
    deliver(context, from_queue(agent_wakes.message_body(request)))


@then('the scheduled send ran for "{delivery}"')
def scheduled_send_ran(context, delivery):
    assert context.executed == [context.scheduled_send_key], (context.executed, context.result)


@given('the paid wake "{key}" arrived and waited')
def arrived_and_waited(context, key):
    arrives(context, key)
    assert context.result.get("waiting") is True, context.result


@when('the runner\'s clock reads "{moment}" and the cycle\'s timer fires')
def timer_fires(context, moment):
    context.clock = moment
    (entry,) = context.timers.entries.values()
    deliver(context, from_queue(entry["body"]))


@when("the cycle's timer message is delivered again")
def timer_again(context):
    (entry,) = context.timers.entries.values()
    deliver(context, from_queue(entry["body"]))


@when("the wake queue delivers every released wake")
def deliver_released(context):
    while context.queue:
        deliver(context, from_queue(context.queue.pop(0)["body"]))


def budget_command(context, who, amount, reason, apply):
    argv = ["--amount", str(amount), "--period", "week", "--reason", reason] + (["--apply"] if apply else [])
    out = io.StringIO()
    context.exit_code = agents_cli.set_budget_command(argv, out, client_factory=lambda: context.client, policy_factory=lambda client: context.policy,
                                                      caller_factory=lambda client, caller: PEOPLE[who], sender_factory=lambda: context.send)
    context.envelope = json.loads(out.getvalue())


@when('an admin raises the site\'s budget to {amount:d} dollars a week because "{reason}" and applies it')
def admin_raises(context, amount, reason):
    budget_command(context, "admin", amount, reason, True)
    assert context.exit_code == 0, context.envelope


@when('an agent raises the site\'s budget to {amount:d} dollars a week because "{reason}" and applies it')
def agent_raises(context, amount, reason):
    budget_command(context, "agent", amount, reason, True)


@when('an admin raises the site\'s budget to {amount:d} dollars a week because "{reason}" as a dry run')
def admin_dry_run(context, amount, reason):
    budget_command(context, "admin", amount, reason, False)
    assert context.exit_code == 0, context.envelope


def run_of(context, key):
    return context.client.records["run-for-" + key]


def keys(text):
    return [part.strip() for part in text.split(",")]


@then("the rate procedure ran {count:d} time")
@then("the rate procedure ran {count:d} times")
def ran(context, count):
    assert len(context.executed) == count, context.executed


@then('the rate procedure ran for "{wakes}" in that order')
def ran_in_order(context, wakes):
    assert context.executed == keys(wakes), context.executed


@then('the run record of "{key}" is waiting for "{waiting_for}" until "{due}"')
def is_waiting(context, key, waiting_for, due):
    run = run_of(context, key)
    assert (run["runStatus"], run["waitingFor"], run["dueAt"], run.get("outcome")) == ("waiting", waiting_for, due, None), run


@then('that run record keeps the wake "{key}" so it can run again')
def keeps_wake(context, key):
    wake = json.loads(run_of(context, key)["wake"])
    assert wake["wakeKey"] == key and wake["procedureKey"] == "papyrus.rate" and wake["trigger"]["automationId"] == AGENT, wake
    assert spend_stop.RELEASED_FROM not in wake["trigger"], "the kept wake is the wake as it first came"


@then('its line in the run list reads "{text}"')
def line(context, text):
    (run,) = context.client.records.values()
    assert run_outcomes.outcome_shown(run) == text, run_outcomes.outcome_shown(run)


@then('the cycle\'s one timer is due at "{due}"')
def timer_due(context, due):
    (entry,) = context.timers.entries.values()
    assert entry["dueAt"] == due, entry


@then('the cycle\'s one timer carries the wake "{key}" and is due at "{due}"')
def timer_carries(context, key, due):
    (entry,) = context.timers.entries.values()
    assert entry["dueAt"] == due and json.loads(entry["body"])["wake"]["key"] == key, entry


@then('the run record of "{key}" is completed with the outcome "{outcome}"')
def completed(context, key, outcome):
    run = run_of(context, key)
    assert (run["runStatus"], run["outcome"]) == ("completed", outcome), run


@then('every one of those run records is completed with the outcome "{outcome}"')
def all_completed(context, outcome):
    for key in context.executed:
        completed(context, key, outcome)
        run = run_of(context, key)
        assert not run.get("waitingFor") and not run.get("dueAt") and not run.get("wake"), run


@then("the admins were sent no budget flag")
def no_flag(context):
    assert not context.client.reviews, context.client.reviews


@then('the admins have exactly one budget flag, "{request_id}", saying the waiting work runs at "{due}"')
def one_flag(context, request_id, due):
    assert list(context.client.reviews) == [request_id], context.client.reviews
    flag = context.client.reviews[request_id]
    assert flag["mode"] == "flag" and flag["state"] == "open" and due in flag["ask"] and "AI budget" in flag["ask"], flag
    assert "budget for this week is reached" in flag["reason"] and "Free checks" in flag["reason"], flag


@then('{count:d} run record is waiting for "{waiting_for}"')
@then('{count:d} run records are waiting for "{waiting_for}"')
def count_waiting(context, count, waiting_for):
    assert [run["waitingFor"] for run in context.client.records.values() if run["runStatus"] == "waiting"] == [waiting_for] * count, context.client.records


@then('the wake queue was given the released wakes "{wakes}" in that order')
def released_in_order(context, wakes):
    bodies = [json.loads(message["body"]) for message in context.queue]
    assert [body["wake"]["key"] for body in bodies] == keys(wakes), bodies
    assert all(body["request"]["trigger"][spend_stop.RELEASED_FROM] == spend_stop.WAITING_FOR for body in bodies), bodies
    assert len({message["deduplication"] for message in context.queue}) == len(bodies), "each released wake is its own message on the queue"


@then("the wake queue was given no released wake")
def none_released(context):
    assert context.queue == [], context.queue


@then("no run record is waiting")
def none_waiting(context):
    assert not [run for run in context.client.records.values() if run["runStatus"] == "waiting"], context.client.records


@then("the site keeps {count:d} run record in all")
@then("the site keeps {count:d} run records in all")
def run_records(context, count):
    assert len(context.client.records) == count, context.client.records


@then("the agent policy holds a budget of {amount:d} dollars a week")
def policy_budget(context, amount):
    assert context.policy.read(TENANT).document["site"]["budget"] == {"amountUsd": amount, "period": "week"}


@then('the budget command is refused as "{code}"')
def refused(context, code):
    assert context.exit_code != 0 and context.envelope["ok"] is False and context.envelope["error"]["code"] == code, context.envelope


@then('the dry run names the waiting wake "{key}"')
def dry_run_names(context, key):
    result = context.envelope["result"]
    assert result["action"] == "dry-run" and not result["applied"] and result["waiting"] == [key], result
    assert result["budget"] == {"before": {"amountUsd": 5, "period": "week"}, "after": {"amountUsd": 20, "period": "week"}}, result


@then("the spend stop's writes and its read of the waiting runs are accepted by the GraphQL schema Amplify generates from the data schema")
def schema_accepts(context):
    definition = graphql_authoring.INDEX_DEFINITIONS[spend_stop.WAITING_INDEX]
    read = {"query": graphql_authoring._index_query(definition["field"], definition["partitionKey"], definition["fields"]),
            "variables": {"runStatus": spend_stop.WAITING, "limit": 100, "nextToken": None}}
    requests = [*context.client.spend_stop_requests, read]
    assert {request["variables"].get("input", {}).get("runStatus") for request in requests[:-1]} == {"waiting", "started"}, requests
    with tempfile.TemporaryDirectory() as folder:
        operations = Path(folder) / "operations.json"
        operations.write_text(json.dumps(requests))
        run = subprocess.run(["npx", "tsx", "scripts/graphql-operations-contract.mts", str(operations)], cwd=REPO_ROOT, capture_output=True, text=True)
    verdicts = [json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")]
    assert len(verdicts) == len(requests), run.stderr[-2000:] or run.stdout[-2000:]
    rejected = [verdict for verdict in verdicts if verdict["problems"]]
    assert not rejected, "the schema refuses: " + json.dumps(rejected, indent=2)


@then('the runner printed {count:d} budget-reached metric line for the site "{site}" and the cycle starting "{cycle}"')
@then('the runner printed {count:d} budget-reached metric lines for the site "{site}" and the cycle starting "{cycle}"')
def budget_metric(context, count, site, cycle):
    lines = [line for line in context.metric_lines if "BudgetReached" in line]
    assert len(lines) == count, context.metric_lines
    for line in lines:
        directive = line["_aws"]["CloudWatchMetrics"][0]
        assert directive["Namespace"] == "Papyrus/Agents" and directive["Dimensions"] == [["Site"]] and directive["Metrics"] == [{"Name": "BudgetReached", "Unit": "Count"}], directive
        assert line["Site"] == site and line["BudgetReached"] == 1 and line["budget"]["cycleStart"].startswith(cycle), line
