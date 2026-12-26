"""The knowledge run as a job: which pipeline a wake may start and with what, and how the run and its money end."""
from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

import pytest

from papyrus_content import procedure_runner
from papyrus_content.agent_wakes import WakeSiteRejected
from papyrus_content.door_ops.door_fakes import SITE
from papyrus_content.job_kinds import discovered_kinds, records
from papyrus_content.job_kinds.fakes import ADMIN_PERSON, EDITOR_PERSON, KNOWLEDGE_RUN_ARN, QUEUE_ARN, READER, JobSite, ServiceRefusal
from papyrus_content.job_kinds.pipeline import KnowledgePipeline, NotTheExecutionOfAJob
from papyrus_content.job_kinds.runner import JobNotRunnable

KIND = discovered_kinds()["knowledge-run"]
RUN_ID = "job-knowledge-run-000001"
RUN_EXECUTION_ARN = f"arn:aws:states:us-east-1:123456789012:execution:papyrus-{SITE}-knowledge-run:{RUN_ID}"
OTHER_SITES_QUEUE_ARN = "arn:aws:sqs:us-east-1:123456789012:papyrus-another-site-agent-wakes.fifo"
SCHEDULED_EXECUTION = "3f1c9a52-7f0e-4c1b-9d57-2a6f0c8e4b11"
GOLDEN_CALL = {"stateMachineArn": KNOWLEDGE_RUN_ARN, "name": RUN_ID, "input": json.dumps({"publication": SITE})}


def knowledge_site(**options):
    site = JobSite(kinds={KIND.key: KIND}, **options)
    site.work = None
    return site


def asked_for(**options):
    site = knowledge_site(**options)
    return site, site.run_of(site.start(KIND.key, {}, ADMIN_PERSON))


def started(**options):
    site, run = asked_for(**options)
    site.deliver()
    return site, run


def recorded(run, *, calls, cost_usd, **usage):
    run.update(usage=json.dumps({"calls": calls, "unpricedCalls": 0, **usage}), costUsd=cost_usd)


def test_the_kind_is_an_admins_paid_and_capped():
    assert (KIND.least_role, KIND.paid, KIND.estimate_usd, KIND.cost_cap_usd, KIND.safe_to_repeat, dict(KIND.input_rule)) == ("admin", True, Decimal("0.50"), Decimal("0.50"), True, {})


def test_the_start_is_exactly_one_call_that_names_the_queues_own_site():
    site, run = started()
    assert site.step_functions.start_calls == [GOLDEN_CALL]
    assert run["runStatus"] == "running" and not run.get("outcome") and site.reserved_usd() == Decimal("0.50") == site.committed_usd()


def test_the_timer_sends_the_same_wake_again_in_half_an_hour_and_says_nothing_of_where_the_site_is():
    site, run = started()
    entry, sent = site.scheduler.entries[0], site.wake()
    message = json.loads(entry["Target"]["Input"])
    assert len(site.scheduler.entries) == 1 and entry["Name"].startswith("follow-up-") and entry["GroupName"] == f"papyrus-{SITE}-agent-schedules"
    assert entry["Target"]["Arn"] == QUEUE_ARN and message["wake"] == sent["wake"]
    assert message["request"] == {name: sent["request"][name] for name in ("publicationId", "procedureKey", "trigger", "job")}
    due = records.time_of(f"{entry['ScheduleExpression'][3:-1]}+00:00")
    assert timedelta(minutes=29) < due - records.time_of(run["startedAt"]) < timedelta(minutes=31)


@pytest.mark.parametrize("name, value", [
    ("site", "another-site"), ("publication", "another-site"), ("stage", "projection"), ("failStage", "projection"), ("stateMachineArn", "arn:aws:states:us-east-1:123456789012:stateMachine:other"),
    ("name", "test-1"), ("queueArn", "arn:aws:sqs:us-east-1:123456789012:papyrus-another-site-agent-wakes.fifo"),
])
def test_a_wake_whose_input_names_a_site_a_stage_or_a_pipeline_starts_nothing(name, value):
    site, run = asked_for()
    site.deliver(change=lambda body: body["request"]["job"]["input"].update({name: value}))
    assert (run["runStatus"], run["outcomeReason"]) == ("failed", "job_refused")
    assert site.step_functions.start_calls == [] and site.worked == [] and site.committed_usd() == 0


@pytest.mark.parametrize("name", ["site", "publication", "failStage", "stateMachineArn", "queueArn"])
def test_a_job_block_that_holds_more_than_its_own_fields_is_not_run(name):
    site, run = asked_for()
    with pytest.raises(JobNotRunnable):
        site.deliver(change=lambda body: body["request"]["job"].update({name: "another-site"}))
    assert site.step_functions.start_calls == [] and run["runStatus"] == "queued"


def test_a_name_added_to_the_request_beside_the_job_changes_nothing_about_the_call():
    site, _run = asked_for()
    site.deliver(change=lambda body: body["request"].update(queueArn="arn:aws:sqs:us-east-1:123456789012:papyrus-another-site-agent-wakes.fifo", failStage="projection", stateMachineArn="other"))
    assert site.step_functions.start_calls == [GOLDEN_CALL]


@pytest.mark.parametrize("wake", ["the start", "a timer"])
def test_a_wake_that_names_another_site_than_its_queue_starts_nothing_and_asks_nothing(wake):
    site, run = asked_for() if wake == "the start" else started()
    calls, status = len(site.step_functions.start_calls), run["runStatus"]
    with pytest.raises(WakeSiteRejected):
        (site.deliver if wake == "the start" else site.fire_timer)(change=lambda body: body["request"].update(publicationId="another-site"))
    assert len(site.step_functions.start_calls) == calls and run["runStatus"] == status


def test_the_pipeline_is_named_from_the_queues_arn_and_from_nothing_else():
    pipeline = KnowledgePipeline.of_queue("arn:aws-us-gov:sqs:us-gov-west-1:210987654321:papyrus-shipped-agent-wakes.fifo")
    assert pipeline.state_machine_arn == "arn:aws-us-gov:states:us-gov-west-1:210987654321:stateMachine:papyrus-shipped-knowledge-run"
    assert pipeline.execution_arn(RUN_ID) == f"arn:aws-us-gov:states:us-gov-west-1:210987654321:execution:papyrus-shipped-knowledge-run:{RUN_ID}"
    for other in (None, "", "shipped", "arn:aws:sqs:us-east-1:123456789012:papyrus-shipped-agent-wakes-dead-letters.fifo", f"{QUEUE_ARN}:x"):
        with pytest.raises(WakeSiteRejected):
            KnowledgePipeline.of_queue(other)


def test_no_room_in_the_budget_starts_nothing():
    site, run = started(budget_usd="0.49")
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("completed", "nothing", "budget_reached")
    assert site.step_functions.start_calls == [] and site.scheduler.entries == [] and site.committed_usd() == 0


@pytest.mark.parametrize("code", ["StateMachineDoesNotExist", "StateMachineDeleting"])
def test_a_site_with_no_such_pipeline_is_told_so_and_pays_nothing(code):
    site, run = asked_for()
    site.step_functions.failure = ServiceRefusal(code)
    site.deliver()
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("failed", "failed", "not_available") and "no knowledge run that can be started here" in run["errorSummary"]
    assert site.committed_usd() == 0 and site.scheduler.entries == []


def test_a_start_that_is_refused_for_another_reason_fails_and_gives_the_money_back():
    site, run = asked_for()
    site.step_functions.failure = ServiceRefusal("AccessDeniedException")
    site.deliver()
    assert (run["runStatus"], run["outcome"]) == ("failed", "failed") and site.committed_usd() == 0


def test_a_run_whose_starter_died_after_the_start_is_followed_and_not_closed():
    site, run = asked_for()
    site.dies = True
    site.deliver()
    assert run["runStatus"] == "running" and len(site.scheduler.entries) == 1 and site.reserved_usd() == Decimal("0.50")


def test_a_second_delivery_of_an_interrupted_start_makes_one_execution_and_sets_money_aside_once():
    site, run = started()
    run["runStatus"] = "started"
    site.deliver(receive_count=2)
    assert len(site.step_functions.start_calls) == 1 and run["runStatus"] == "running" and site.committed_usd() == Decimal("0.50") == site.reserved_usd()
    site.step_functions.executions.clear()
    run["runStatus"] = "started"
    site.deliver(receive_count=2)
    assert site.step_functions.start_calls == [GOLDEN_CALL] * 2 and len(site.step_functions.executions) == 1 and site.committed_usd() == Decimal("0.50") == site.reserved_usd()


def test_a_timer_that_finds_the_pipeline_working_sets_the_next_one_and_changes_nothing():
    site, run = started()
    before = dict(run)
    for looks in (2, 3, 4):
        assert site.fire_timer()["runStatus"] == "running"
        assert len({entry["Name"] for entry in site.scheduler.entries}) == looks
    assert run == before and len(site.step_functions.start_calls) == 1 and site.reserved_usd() == Decimal("0.50")


def test_a_pipeline_that_ended_closes_the_run_and_its_recorded_cost_replaces_what_was_set_aside():
    site, run = started()
    recorded(run, calls=12, cost_usd=0.21)
    site.step_functions.end_all("SUCCEEDED")
    site.fire_timer()
    assert (run["runStatus"], run["outcome"], run["costUsd"]) == ("completed", "acted", 0.21) and run["finishedAt"]
    assert site.committed_usd() == Decimal("0.21") and site.reserved_usd() == 0 and len(site.scheduler.entries) == 1
    site.fire_timer()
    assert site.committed_usd() == Decimal("0.21")


def test_calls_with_no_price_count_at_their_estimate_and_a_run_with_no_calls_costs_nothing():
    for usage, cost_usd, counted in (({"calls": 3, "estimatedUsd": 0.2}, 0.1, "0.3"), ({"calls": 0}, None, "0")):
        site, run = started()
        recorded(run, cost_usd=cost_usd, **usage)
        site.step_functions.end_all("SUCCEEDED")
        site.fire_timer()
        assert site.committed_usd() == Decimal(counted) and site.reserved_usd() == 0


@pytest.mark.parametrize("ended, status, outcome, reason", [("SUCCEEDED", "completed", "acted", None), ("FAILED", "failed", "failed", "pipeline_failed"), ("TIMED_OUT", "failed", "failed", "pipeline_failed"),
                                                            ("ABORTED", "failed", "failed", "pipeline_failed")])
def test_a_pipeline_that_recorded_no_cost_is_charged_what_was_set_aside(ended, status, outcome, reason):
    site, run = started()
    site.step_functions.end_all(ended)
    site.fire_timer()
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == (status, outcome, reason)
    assert site.committed_usd() == Decimal("0.50") and site.reserved_usd() == 0


def move_the_start_back(run, seconds):
    run["startedAt"] = (records.time_of(run["startedAt"]) - timedelta(seconds=seconds)).isoformat()


def test_a_pipeline_that_never_ends_is_closed_as_unknown_after_its_longest_time_and_charged():
    site, run = started()
    move_the_start_back(run, KIND.longest_seconds - 3600)
    site.fire_timer()
    assert run["runStatus"] == "running"
    move_the_start_back(run, 3600)
    recorded(run, calls=2, cost_usd=0.02)
    site.fire_timer()
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("failed", "unknown", "expired") and run["attentionKey"]
    assert site.committed_usd() == Decimal("0.50") and site.reserved_usd() == 0


def test_a_run_the_door_closed_as_overdue_is_still_charged_when_its_timer_comes():
    site, run = started()
    run.update(runStatus="failed", outcome="unknown", outcomeReason="expired")
    assert site.fire_timer()["duplicate"] is True
    assert site.committed_usd() == Decimal("0.50") and site.reserved_usd() == 0 and len(site.scheduler.entries) == 1


def test_a_pipeline_that_cannot_be_asked_or_a_newsroom_on_hold_is_looked_at_again_later():
    site, run = started()
    site.step_functions.failure = ServiceRefusal("ThrottlingException")
    assert site.fire_timer()["runStatus"] == "running" and len(site.scheduler.entries) == 2
    site.step_functions.failure = None
    site.step_functions.end_all("SUCCEEDED")
    site.world.newsroom_hold = {"held": True, "since": None}
    writes = len(site.world.run_writes)
    assert site.fire_timer()["runStatus"] == "running" and len(site.scheduler.entries) == 3 and len(site.world.run_writes) == writes
    site.world.newsroom_hold = {"held": False, "since": None}
    site.fire_timer()
    assert run["runStatus"] == "completed"


def test_an_execution_that_cannot_be_found_is_unknown_and_charged():
    site, run = started()
    site.step_functions.executions.clear()
    site.fire_timer()
    assert (run["runStatus"], run["outcome"]) == ("failed", "unknown") and site.committed_usd() == Decimal("0.50") and site.reserved_usd() == 0


def test_a_timer_that_cannot_be_set_leaves_the_message_for_a_second_delivery():
    site, run = asked_for()
    site.scheduler.failure = RuntimeError("no")
    with pytest.raises(RuntimeError):
        site.deliver()
    site.scheduler.failure = None
    site.deliver(receive_count=2)
    assert run["runStatus"] == "running" and len(site.step_functions.start_calls) == len(site.scheduler.entries) == 1


def test_a_cancel_before_the_start_starts_nothing():
    site, run = asked_for()
    site.cancel(RUN_ID, ADMIN_PERSON)
    assert site.deliver()["duplicate"] is True
    assert (run["outcome"], run["outcomeReason"]) == ("nothing", "canceled") and site.step_functions.start_calls == [] and site.committed_usd() == 0


@pytest.mark.parametrize("stopped_for, status, outcome, reason", [("canceled", "completed", "nothing", "canceled"), ("cost_cap", "failed", "failed", "cost_cap"), (None, "completed", "acted", None)])
def test_what_the_pipeline_stopped_for_is_the_runs_outcome(stopped_for, status, outcome, reason):
    site, run = started()
    assert site.cancel(RUN_ID, ADMIN_PERSON)["result"]["cancelRequested"] is True
    recorded(run, calls=1, cost_usd=0.03, **({"stoppedFor": stopped_for} if stopped_for else {}))
    site.step_functions.end_all("SUCCEEDED")
    site.fire_timer()
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == (status, outcome, reason) and site.committed_usd() == Decimal("0.03")
    assert stopped_for != "canceled" or "ada@example.test" in run["resultSummary"]


def test_two_starts_at_once_make_one_execution():
    site = knowledge_site()
    others = []
    site.world.before_run_write = lambda: others.append(site.start(KIND.key, {}, ADMIN_PERSON))
    answers = [site.start(KIND.key, {}, ADMIN_PERSON), *others]
    assert sorted(answer["ok"] for answer in answers) == [False, True] and len(site.messages) == 1
    site.deliver()
    site.deliver()
    assert len(site.step_functions.executions) == len(site.step_functions.start_calls) == 1
    assert site.start(KIND.key, {}, ADMIN_PERSON)["error"] == "already_running"


def test_only_an_admin_starts_it_and_an_agent_quotes_the_instruction():
    site = knowledge_site()
    for identity in (EDITOR_PERSON, READER):
        assert site.start(KIND.key, {}, identity)["error"] == "not_authorized"
    for arguments in ({}, {"onInstructionOf": "Ada"}, {"quote": "please"}):
        assert site.start(KIND.key, {}, ADMIN_PERSON, actorKind="agent", **arguments)["error"] == "invalid_input"
    assert site.world.runs == {} and site.messages == []
    assert site.start(KIND.key, {}, ADMIN_PERSON, actorKind="agent", onInstructionOf="Ada", quote="please run it")["ok"] is True


def test_an_editors_name_put_in_the_wake_is_refused_by_the_runner_too():
    site, run = asked_for()
    site.deliver(change=lambda body: body["request"]["job"]["startedBy"].update(role="editor"))
    assert run["outcomeReason"] == "job_refused" and site.step_functions.start_calls == []


def test_a_message_with_no_queue_named_is_not_run():
    site, _run = asked_for()
    for arn in ("", "arn:aws:sqs:us-east-1:123456789012:another-queue"):
        with pytest.raises((WakeSiteRejected, procedure_runner.ProcedureNotRunnable)):
            site.deliver(queue_arn=arn)
    assert site.step_functions.start_calls == []


def stop_call(cause):
    return {"executionArn": RUN_EXECUTION_ARN, "cause": cause}


def expired(**options):
    site, run = started(**options)
    move_the_start_back(run, KIND.longest_seconds)
    return site, run


def canceled(**options):
    site, run = started(**options)
    site.cancel(RUN_ID, ADMIN_PERSON)
    return site, run


STATES_THAT_STOP = {"job expired": expired, "job cancelled": canceled}


def test_an_expired_run_has_its_own_execution_stopped_and_is_charged_what_was_set_aside():
    site, run = expired()
    recorded(run, calls=2, cost_usd=0.02)
    site.fire_timer()
    assert site.step_functions.stop_calls == [stop_call("job expired")] and site.step_functions.executions[RUN_EXECUTION_ARN]["status"] == "ABORTED"
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("failed", "unknown", "expired")
    assert site.committed_usd() == Decimal("0.50") and site.reserved_usd() == 0 and len(site.scheduler.entries) == 1


def test_a_run_the_door_closed_as_expired_has_its_execution_stopped_when_its_timer_comes():
    site, run = started()
    run.update(runStatus="failed", outcome="unknown", outcomeReason="expired")
    site.fire_timer()
    assert site.step_functions.stop_calls == [stop_call("job expired")] and site.committed_usd() == Decimal("0.50")


@pytest.mark.parametrize("usage, cost_usd, counted", [
    (None, None, "0.50"), ({"calls": 0}, None, "0.50"), ({"calls": 0, "stoppedFor": "canceled"}, None, "0"), ({"calls": 3}, 0.21, "0.21"), ({"calls": 3, "estimatedUsd": 0.2}, 0.1, "0.3"),
])
def test_a_canceled_run_is_stopped_closed_and_counted_at_its_recorded_cost_or_charged_when_none_is_recorded(usage, cost_usd, counted):
    site, run = canceled()
    if usage is not None:
        recorded(run, cost_usd=cost_usd, **usage)
    site.fire_timer()
    assert site.step_functions.stop_calls == [stop_call("job cancelled")] and site.step_functions.executions[RUN_EXECUTION_ARN]["status"] == "ABORTED"
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("completed", "nothing", "canceled") and run["finishedAt"] and "ada@example.test" in run["resultSummary"]
    assert site.committed_usd() == Decimal(counted) and site.reserved_usd() == 0 and len(site.scheduler.entries) == 1
    site.fire_timer()
    assert len(site.step_functions.stop_calls) == 1 and site.committed_usd() == Decimal(counted) and run["outcomeReason"] == "canceled"
    assert site.start(KIND.key, {}, ADMIN_PERSON)["ok"] is True


@pytest.mark.parametrize("cause", STATES_THAT_STOP)
def test_a_stop_that_was_made_before_the_run_could_be_closed_still_ends_the_run_as_it_should(cause):
    site, run = STATES_THAT_STOP[cause]()
    site.step_functions.end_all("ABORTED")
    site.fire_timer()
    assert run["outcomeReason"] == {"job expired": "expired", "job cancelled": "canceled"}[cause] and site.committed_usd() == Decimal("0.50")


def test_a_pipeline_that_finished_before_the_cancel_was_seen_is_not_stopped_and_not_called_canceled():
    site, run = canceled()
    recorded(run, calls=1, cost_usd=0.03)
    site.step_functions.end_all("SUCCEEDED")
    site.fire_timer()
    assert site.step_functions.stop_calls == [] and (run["runStatus"], run["outcome"]) == ("completed", "acted")


@pytest.mark.parametrize("cause", STATES_THAT_STOP)
def test_an_execution_that_is_gone_by_the_time_it_is_stopped_is_as_good_as_stopped(cause):
    site, run = STATES_THAT_STOP[cause]()
    site.step_functions.stop_failure = ServiceRefusal("ExecutionDoesNotExist")
    site.fire_timer()
    assert run["finishedAt"] and len(site.step_functions.stop_calls) == 1 == len(site.scheduler.entries)


def test_a_canceled_run_that_could_not_be_stopped_stays_open_and_is_tried_again():
    site, run = canceled()
    site.step_functions.stop_failure = ServiceRefusal("ThrottlingException")
    assert site.fire_timer()["runStatus"] == "running" and run["runStatus"] == "running" and site.reserved_usd() == Decimal("0.50")
    site.step_functions.stop_failure = None
    site.fire_timer()
    assert site.step_functions.stop_calls == [stop_call("job cancelled")] * 2 and run["outcomeReason"] == "canceled"


def test_an_expired_run_that_could_not_be_stopped_is_closed_and_charged_at_once_and_the_stop_is_tried_for_a_day():
    site, run = expired()
    site.step_functions.stop_failure = ServiceRefusal("ThrottlingException")
    site.fire_timer()
    assert run["outcomeReason"] == "expired" and site.committed_usd() == Decimal("0.50") and site.reserved_usd() == 0 and len(site.scheduler.entries) == 2
    site.fire_timer()
    assert len(site.step_functions.stop_calls) == 2 and len(site.scheduler.entries) == 3 and site.committed_usd() == Decimal("0.50")
    move_the_start_back(run, 24 * 3600)
    site.fire_timer()
    assert len(site.step_functions.stop_calls) == 3 and len(site.scheduler.entries) == 3


@pytest.mark.parametrize("cause", STATES_THAT_STOP)
def test_a_hold_does_not_keep_an_expired_or_canceled_run_spending_and_its_record_waits_for_the_end_of_the_hold(cause):
    site, run = STATES_THAT_STOP[cause]()
    site.world.newsroom_hold = {"held": True, "since": None}
    writes = len(site.world.run_writes)
    site.fire_timer()
    assert site.step_functions.stop_calls == [stop_call(cause)] and len(site.world.run_writes) == writes and run["runStatus"] == "running"
    site.world.newsroom_hold = {"held": False, "since": None}
    site.fire_timer()
    assert run["outcomeReason"] == {"job expired": "expired", "job cancelled": "canceled"}[cause]


def test_a_run_that_is_neither_expired_nor_canceled_is_never_stopped():
    site, run = started()
    for status in ("RUNNING", "SUCCEEDED"):
        site.step_functions.end_all(status)
        site.fire_timer()
    assert run["outcome"] == "acted" and site.step_functions.stop_calls == []


def rename_the_run(site, run, name):
    site.world.runs[name] = {**run, "id": name}


FORGED_WAKES = {
    "another site": lambda body: body["request"].update(publicationId="another-site"),
    "a scheduled execution": lambda body: body["request"]["job"].update(runId=SCHEDULED_EXECUTION),
    "an operator's execution": lambda body: body["request"]["job"].update(runId="manual-20261226T000000"),
    "another state machine's execution": lambda body: body["request"]["job"].update(runId=f"arn:aws:states:us-east-1:123456789012:execution:other:{RUN_ID}"),
    "a state machine in the job": lambda body: body["request"]["job"].update(stateMachineArn="arn:aws:states:us-east-1:123456789012:stateMachine:other"),
    "an execution in the job": lambda body: body["request"]["job"].update(executionArn="arn:aws:states:us-east-1:123456789012:execution:other:job-other-000001"),
    "a queue in the job": lambda body: body["request"]["job"].update(queueArn=OTHER_SITES_QUEUE_ARN),
    "a site in the input": lambda body: body["request"]["job"]["input"].update(site="another-site"),
    "an execution in the input": lambda body: body["request"]["job"]["input"].update(executionArn="arn:aws:states:us-east-1:123456789012:execution:other:job-other-000001"),
}


@pytest.mark.parametrize("forged", FORGED_WAKES)
@pytest.mark.parametrize("cause", STATES_THAT_STOP)
def test_threat_a_forged_wake_never_stops_anything(cause, forged):
    site, run = STATES_THAT_STOP[cause]()
    before = dict(run)
    with pytest.raises((WakeSiteRejected, JobNotRunnable)):
        site.fire_timer(change=FORGED_WAKES[forged])
    assert site.step_functions.stop_calls == [] and run == before


@pytest.mark.parametrize("cause", STATES_THAT_STOP)
def test_threat_a_wake_put_on_another_sites_queue_stops_nothing(cause):
    site, _run = STATES_THAT_STOP[cause]()
    with pytest.raises(WakeSiteRejected):
        site.give_the_runner(json.loads(site.scheduler.entries[-1]["Target"]["Input"]), 1, OTHER_SITES_QUEUE_ARN)
    assert site.step_functions.stop_calls == []


@pytest.mark.parametrize("name", [SCHEDULED_EXECUTION, "manual-20261226T000000", f"other:{RUN_ID}", "job-", "job-*"])
@pytest.mark.parametrize("cause", STATES_THAT_STOP)
def test_threat_an_execution_not_named_as_a_job_is_not_stopped_even_when_a_run_record_has_its_name(cause, name):
    site, run = STATES_THAT_STOP[cause]()
    rename_the_run(site, run, name)
    site.step_functions.executions[RUN_EXECUTION_ARN.replace(RUN_ID, name)] = {"status": "RUNNING", "input": "{}"}
    with pytest.raises(NotTheExecutionOfAJob):
        site.fire_timer(change=lambda body: body["request"]["job"].update(runId=name))
    assert site.step_functions.stop_calls == []


@pytest.mark.parametrize("cause", STATES_THAT_STOP)
def test_threat_names_beside_the_job_are_ignored_and_only_the_queues_own_job_execution_is_stopped(cause):
    site, _run = STATES_THAT_STOP[cause]()
    site.fire_timer(change=lambda body: body["request"].update(
        queueArn=OTHER_SITES_QUEUE_ARN, stateMachineArn="arn:aws:states:us-east-1:123456789012:stateMachine:other", executionArn=f"other:{SCHEDULED_EXECUTION}", cause="something else"))
    assert site.step_functions.stop_calls == [stop_call(cause)]


@pytest.mark.parametrize("name", [SCHEDULED_EXECUTION, "manual-1", "test-1", "", None, "job-", "xjob-knowledge-run-000001", f"{RUN_ID}:x", f"{RUN_ID}\n", f"../{RUN_ID}"])
def test_threat_the_pipeline_makes_no_stop_call_for_a_name_that_is_not_a_jobs_run_id(name, monkeypatch):
    monkeypatch.setattr(KnowledgePipeline, "_client", staticmethod(lambda: pytest.fail("Step Functions was called")))
    with pytest.raises(NotTheExecutionOfAJob):
        KnowledgePipeline.of_queue(QUEUE_ARN).stop_execution(name, "job expired")
