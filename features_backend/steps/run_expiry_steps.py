"""A run with no outcome after its time is closed, and a freed slot starts the next deferred item (features_backend/agents/run-expiry.feature)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from behave import given, then, when

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "procedures" / "newsroom" / "tests"))
import test_automation_gate as tag  # noqa: E402
import test_procedure_runner as tpr  # noqa: E402
from papyrus_content import automation_gate as ag, model_attachments, procedure_runner as pr  # noqa: E402
from papyrus_content.agent_policy import PersonStart  # noqa: E402

LIMIT = {"timeoutSeconds": 840, "maxConcurrent": 1}
START = tag.NOW + 60


class Conditional(Exception):
    """What boto3 raises for a failed condition (its name carries ConditionalCheckFailed)."""


Conditional.__name__ = "ConditionalCheckFailedException"


class ClaimingTable(tpr.TriggerTable):
    """The trigger table with the conditional claim the runner makes (SET ... REMOVE ..., on a condition)."""

    def update_item(self, Key, UpdateExpression, ExpressionAttributeNames, ExpressionAttributeValues, ConditionExpression=None, **_):
        item = self.items[(Key["pk"], Key["sk"])]
        if ConditionExpression == "#s = :deferred" and item.get("status") != ExpressionAttributeValues[":deferred"]:
            raise Conditional("The conditional request failed")
        sets, _, removes = UpdateExpression.removeprefix("SET ").partition(" REMOVE ")
        for assignment in sets.split(", "):
            name, value = assignment.split(" = ")
            item[ExpressionAttributeNames.get(name, name)] = ExpressionAttributeValues[value]
        for name in filter(None, removes.split(", ")):
            item.pop(ExpressionAttributeNames.get(name, name), None)


class AutomationSite:
    """The site's API as the runner sees it for the gate: the one Automation record, by its id."""

    def __init__(self, row):
        self.row = row

    def get_record(self, model, record_id):
        assert model == "Automation"
        return self.row if record_id == self.row["id"] else None


class RunRecords(tpr.NewsroomClient):
    """A site backend that keeps run records, keyed by the wake key, as the runner's once-only create does."""

    def __init__(self):
        super().__init__()
        self.records = {}

    def graphql(self, query, variables):
        if "startNewsroomProcedureRun" in query:
            run_id = "run-for-" + variables["wakeKey"]
            if run_id in self.records:
                return {"startNewsroomProcedureRun": json.dumps({"ok": True, "duplicate": True, "runId": run_id, "runStatus": self.records[run_id]["runStatus"]})}
            self.records[run_id] = {"id": run_id, "runStatus": "started", "wakeKey": variables["wakeKey"]}
            return {"startNewsroomProcedureRun": json.dumps({"ok": True, "duplicate": False, "runId": run_id, "procedureVersionId": "version-1"})}
        result = super().graphql(query, variables)
        if "updateProcedureRun" in query:
            self.records[variables["input"]["id"]].update(variables["input"])
        return result

    def get_record(self, model, record_id):
        assert model == "ProcedureRun"
        return self.records.get(record_id)


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace("+00:00", "Z")


def rows(context, status=None):
    found = context.table_.by_prefix("TRIGGER#")
    return [row for row in found if status is None or row["status"] == status]


def started_row(context):
    return next(row for row in rows(context) if row["sk"] == context.started_sk)


@given("the TTAB monitor delivers three new decisions to Distinctive Mark, whose automation has room for 1 at a time")
def three_decisions(context):
    plain = tag.three_decisions()
    context.table_ = ClaimingTable()
    context.table_.items.update(plain.items)
    context.automation = tag.automation(limits=LIMIT)
    context.site = tag.SiteClient([context.automation])


@given("the router has started one ruling analysis and deferred the other two")
def first_sweep(context):
    result, started = tag.sweep(context.table_, context.site, now=START)
    assert len(started) == 1 and result["counts"]["procedureDeferred"] == 2, result["counts"]
    context.started_sk = started[0]["trigger"]["sk"]
    context.sent = []


@given("the started run died and its outcome was never recorded")
def died(context):
    assert started_row(context)["status"] == "started"


def sweep_at(context, moment):
    context.sent = []
    tag.sweep(context.table_, context.site, now=moment, started=context.sent)


def settle_requests(context):
    return [request for request in context.sent if request.get("settle")]


@when("the router sweeps after the run's timeout, the grace and the queue's settling delivery")
def sweep_after_expiry(context):
    sweep_at(context, START + 840 + ag.GRACE_SECONDS + ag.SETTLING_DELIVERY_SECONDS + 1)


@when("the router sweeps after the run's timeout and the grace but before the queue's settling delivery")
def sweep_inside(context):
    sweep_at(context, START + 840 + ag.GRACE_SECONDS + 10)


@given("the router has asked the runner to close it")
def asked(context):
    sweep_after_expiry(context)
    assert len(settle_requests(context)) == 1


@when("the router sweeps again a minute later")
def sweep_again(context):
    sweep_at(context, START + 840 + ag.GRACE_SECONDS + ag.SETTLING_DELIVERY_SECONDS + 61)


@then("the router asks the runner to close that run, with the run's own wake key, as expired")
def asked_to_close(context):
    requests = settle_requests(context)
    first = started_row(context)["request"]
    assert len(requests) == 1 and requests[0]["settle"] == ag.SETTLE_EXPIRED, context.sent
    assert requests[0]["wakeKey"] == first["wakeKey"] and requests[0]["trigger"]["sk"] == context.started_sk


@then("its trigger row records when the router asked")
def recorded_asking(context):
    assert started_row(context).get("settleRequestedAt")


@then("the router asks the runner to close nothing")
def nothing_closed(context):
    assert settle_requests(context) == [], context.sent


# --- runs started another way (PPY-e9f21f) -------------------------------------------------------------------------------------------------------

OTHER_STARTS = {"run started by hand": ("MANUAL#distinctive.ttab#", "manual"), "Stage Bot claim": ("STAGE#distinctive.ruling.fact-check#story-1#copywriting#3", "event")}


def other_row(context, kind, began):
    from papyrus_content import wake_keys

    prefix, trigger_kind = OTHER_STARTS[kind]
    sort_key = prefix + (iso(began) if trigger_kind == "manual" else "")
    owner = wake_keys.owner("distinctive.ttab", "distinctive.ttab.ruling-analysis")
    key = wake_keys.manual_key(owner, "0f3a") if trigger_kind == "manual" else wake_keys.change_key(owner, "story-1", 3, "story.stage_entered")
    request = {"wakeKey": key, "publicationId": "distinctive", "procedureKey": "distinctive.ttab.ruling-analysis", "timeoutSeconds": 840,
               "trigger": {"kind": trigger_kind, "automationId": "distinctive.ttab", "monitorId": "ttab", "pk": "MONITOR#ttab", "sk": sort_key}}
    row = {"pk": "MONITOR#ttab", "sk": sort_key, "status": "started", "startedAt": iso(began), "createdAt": iso(began),
           "automationId": "distinctive.ttab", "request": request}
    context.table_.put_item(row)
    context.other_sk, context.other_key = sort_key, key


@given("a {kind} began long ago and its row still says started")
def other_long_ago(context, kind):
    other_row(context, kind, START - 3 * 3600)


@given("a {kind} began just now and its row still says started")
def other_just_now(context, kind):
    other_row(context, kind, START + 60)


@when("the router sweeps once more")
def sweep_once_more(context):
    sweep_at(context, START + 120)


@then("the router asks the runner to close that {kind}'s run, with the key it was started with, as expired")
def asked_to_close_other(context, kind):
    requests = [request for request in settle_requests(context) if request["trigger"]["sk"] == context.other_sk]
    assert len(requests) == 1 and requests[0]["settle"] == ag.SETTLE_EXPIRED, context.sent
    assert requests[0]["wakeKey"] == context.other_key


@then("that row records when the router asked")
def other_recorded_asking(context):
    assert context.table_.items[("MONITOR#ttab", context.other_sk)].get("settleRequestedAt")


# --- the runner ---------------------------------------------------------------------------------------------------------------------------

def settle_request(context):
    return ag.settle_request(started_row(context))


@given("the run's record is still started with no outcome")
def record_started(context):
    # run_settle_steps and wake_keys_steps read the record and the runs from context.client, context.wake_key and context.executed.
    context.backend, context.executed = RunRecords(), []
    context.client, context.wake_key = context.backend, started_row(context)["request"]["wakeKey"]
    run_id = "run-for-" + context.wake_key
    context.backend.records[run_id] = {"id": run_id, "runStatus": "started", "wakeKey": started_row(context)["request"]["wakeKey"],
                                       "startedAt": iso(START), "attempt": 1}
    original = model_attachments.download_attachment_buffer
    model_attachments.download_attachment_buffer = lambda client, entry, **_: entry["body"]
    context.add_cleanup(setattr, model_attachments, "download_attachment_buffer", original)


@given('the run\'s record is completed with the outcome "{outcome}"')
def record_completed(context, outcome):
    record_started(context)
    record = next(iter(context.backend.records.values()))
    record.update(runStatus="completed", outcome=outcome, outcomeReason=None, finishedAt=iso(START + 30))


@when("the runner receives the request to close it")
def close(context):
    def execute(*args, **kwargs):
        context.executed.append(args)
        return {"success": True, "output": {"title": "x"}, "seconds": 1}

    context.reply = pr.run_procedure_request(settle_request(context), policy=PersonStart(), client=context.backend, execute=execute,
                                             seconds_available=900, environment={})


def the_record(context):
    return context.backend.records["run-for-" + started_row(context)["request"]["wakeKey"]]


@then('the run record is still completed with the outcome "{outcome}"')
def still_completed(context, outcome):
    stored = the_record(context)
    assert (stored["runStatus"], stored["outcome"]) == ("completed", outcome), stored


@then('the reply names the outcome "{outcome}" for the trigger row')
def reply_outcome(context, outcome):
    assert context.reply["outcome"] == outcome and context.reply["settled"] is True, context.reply


@then("the reply frees the run's slot")
def frees(context):
    assert pr.frees_a_slot(context.reply), context.reply


@then("the reply frees no slot")
def frees_nothing(context):
    assert not pr.frees_a_slot(context.reply), context.reply


# --- the next deferred item ---------------------------------------------------------------------------------------------------------------

@given("the started run's trigger row now says failed")
def row_failed(context):
    context.table_.items[(started_row(context)["pk"], context.started_sk)]["status"] = "failed"


@given("the router's sweep has just claimed the oldest deferred ruling")
def claimed(context):
    oldest = ag.oldest_deferred(rows(context))[0]
    context.table_.items[(oldest["pk"], oldest["sk"])]["status"] = "starting"


@when("the runner starts the next deferred item for that trigger")
def start_next(context):
    context.sent, context.oldest = [], ag.oldest_deferred(rows(context))
    trigger = started_row(context)["request"]["trigger"]
    context.next = pr.start_next_deferred(context.table_, AutomationSite(context.automation), trigger, send=context.sent.append, now=START + 120)


@then("one wake is sent, for the oldest deferred ruling, with its own wake key and the automation's timeout")
def one_wake(context):
    oldest = context.oldest[0]
    assert len(context.sent) == 1, context.sent
    request = context.sent[0]
    assert request["wakeKey"] == ag.wake_key_of(oldest) and request["trigger"]["sk"] == oldest["sk"]
    assert request["timeoutSeconds"] == 840 and request["trigger"]["automationId"] == context.automation["id"] and "settle" not in request
    json.dumps(request)   # it travels as JSON: no Decimal is left in it


@then("that ruling's trigger row says started")
def oldest_started(context):
    row = next(row for row in rows(context) if row["sk"] == context.oldest[0]["sk"])
    assert row["status"] == "started" and row.get("retriedAt") and "reason" not in row, row


@then("the other ruling's trigger row still says deferred")
def other_deferred(context):
    assert [row["sk"] for row in rows(context, "deferred")] == [context.oldest[1]["sk"]]


@then("no wake is sent")
def no_wake(context):
    assert context.sent == [] and context.next is None


@then("a run refused for no site policy frees no slot")
def refused(context):
    assert not pr.frees_a_slot({"runStatus": "notRunnable", "outcome": "failed", "outcomeReason": "not_runnable", "runId": "r"})


@then("a run the policy skipped as not adopted frees no slot")
def skipped(context):
    assert not pr.frees_a_slot({"skipped": True, "runStatus": "completed", "outcome": "nothing", "outcomeReason": "not_adopted"})


@then("a run that loaded its procedure and failed frees its slot")
def loaded(context):
    assert pr.frees_a_slot({"versionId": "procedure-version-1", "runStatus": "failed", "outcome": "failed"})
