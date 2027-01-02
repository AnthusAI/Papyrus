from __future__ import annotations

import json
from unittest import mock

from behave import given, then, when

from papyrus_content import agentcore_host, procedure_runner

RUNTIME_ARN = "arn:aws:bedrock-agentcore:us-east-1:111122223333:runtime/papyrus_agent_runtime-example"
CLOCK = 1_800_000_000.0


class LambdaContext:
    def __init__(self, seconds_left):
        self.seconds_left = seconds_left

    def get_remaining_time_in_millis(self):
        return int(self.seconds_left * 1000)


def wake_event(site):
    wake_key = f"procedure:example|manual|request-for-{site}"
    body = {"wake": {"key": wake_key, "agent": "procedure:example", "subject": "request", "why": "a person asked"},
            "request": {"publicationId": site, "procedureKey": "example"}}
    return wake_key, {"Records": [{"eventSource": "aws:sqs", "body": json.dumps(body), "attributes": {"ApproximateReceiveCount": "1"}}]}


def deliver(context, event, seconds_left=900):
    context.runtime_calls, context.runs_in_runtime, context.runs_in_lambda = [], [], []

    def run_in_the_lambda(received_event, lambda_context):
        context.runs_in_lambda.append(received_event)
        return {"runStatus": "completed", "runId": "run-in-lambda"}

    def run_in_the_runtime(received_event, runtime_context):
        context.runs_in_runtime.append((received_event, runtime_context.get_remaining_time_in_millis() / 1000))
        if getattr(context, "run_raises", False):
            raise RuntimeError("no run record could be made")
        return {"runStatus": "completed", "runId": "run-in-runtime"}

    def invoke(runtime_arn, session_id, payload, *, read_timeout_seconds):
        context.runtime_calls.append((runtime_arn, session_id))
        if getattr(context, "runtime_unreachable", False):
            raise ConnectionError("the service did not answer")
        answer = agentcore_host.run_in_runtime(json.loads(payload), run_wake=run_in_the_runtime, environment=context.environment, now=lambda: CLOCK)
        return json.dumps(answer).encode("utf-8")

    forward_to_the_runtime = agentcore_host.forward

    def forward(received_event, lambda_context, *, runtime_arn):
        return forward_to_the_runtime(received_event, lambda_context, runtime_arn=runtime_arn, invoke=invoke, now=lambda: CLOCK)

    context.answer, context.raised = None, None
    parameter = getattr(context, "switch_parameter", None)
    switch = agentcore_host.Switch(read=lambda: parameter() if callable(parameter) else parameter, now=lambda: CLOCK)
    with mock.patch.dict("os.environ", context.environment, clear=True), mock.patch.object(procedure_runner, "run_wake", run_in_the_lambda), \
            mock.patch.object(agentcore_host, "forward", forward), mock.patch.object(agentcore_host, "SWITCH", switch):
        try:
            context.answer = procedure_runner.handler(event, LambdaContext(seconds_left))
        except Exception as raised:
            context.raised = raised


@given('the runner is configured with an AgentCore runtime for the site "{site}"')
def step_configured(context, site):
    context.environment = {agentcore_host.SITES_VARIABLE: site, agentcore_host.RUNTIME_ARN_VARIABLE: RUNTIME_ARN}


@given('the runner names the site "{site}" but has no AgentCore runtime')
def step_no_runtime(context, site):
    context.environment = {agentcore_host.SITES_VARIABLE: site, agentcore_host.RUNTIME_ARN_VARIABLE: ""}


@given("the run in the runtime will raise")
def step_run_raises(context):
    context.run_raises = True


@given("the runtime cannot be reached")
def step_unreachable(context):
    context.runtime_unreachable = True


@when('a wake for the site "{site}" arrives with {seconds:d} seconds left')
def step_wake_with_time(context, site, seconds):
    context.wake_key, context.event = wake_event(site)
    deliver(context, context.event, seconds_left=seconds)


@when('a wake for the site "{site}" arrives')
def step_wake(context, site):
    context.wake_key, context.event = wake_event(site)
    deliver(context, context.event)


@when("a message that is not a wake arrives")
def step_not_a_wake(context):
    context.event = {"Records": [{"eventSource": "aws:sqs", "body": "not json"}]}
    deliver(context, context.event)


@then("the wake runs in the Lambda and the runtime is not called")
def step_ran_in_lambda(context):
    assert context.runs_in_lambda == [context.event], context.runs_in_lambda
    assert context.runtime_calls == [], context.runtime_calls


@then("the runtime is called once, in the session named by the digest of the wake key")
def step_called_once(context):
    session_id = agentcore_host.session_id_for(context.wake_key)
    assert len(session_id) >= 33, session_id
    assert context.runtime_calls == [(RUNTIME_ARN, session_id)], context.runtime_calls
    assert context.runs_in_lambda == [], context.runs_in_lambda


@then("the runtime ran the wake with the queue's own event")
def step_same_event(context):
    assert [event for event, _ in context.runs_in_runtime] == [context.event], context.runs_in_runtime


@then("the Lambda answers the queue with the run's result")
def step_answer(context):
    assert context.raised is None, context.raised
    assert context.answer == {"runStatus": "completed", "runId": "run-in-runtime"}, context.answer


@then("the run in the runtime is told it has {seconds:d} seconds")
def step_time_in_runtime(context, seconds):
    assert [round(left) for _, left in context.runs_in_runtime] == [seconds], context.runs_in_runtime


@then("the Lambda raises, so the message stays on the queue")
def step_raised(context):
    assert isinstance(context.raised, agentcore_host.RunRaisedOnAgentCore), (context.raised, context.answer)


@given('the release has written the switch for the site "{site}"')
def step_switch_written(context, site):
    context.environment = {agentcore_host.LAMBDA_FUNCTION_VARIABLE: "papyrus-procedure-runner"}
    context.switch_parameter = json.dumps({"runtimeArn": RUNTIME_ARN, "sites": site})


@given("the release has written no switch")
def step_no_switch(context):
    context.environment = {agentcore_host.LAMBDA_FUNCTION_VARIABLE: "papyrus-procedure-runner"}
    context.switch_parameter = None


@given("the switch cannot be read")
def step_switch_unreadable(context):
    def refuse():
        raise PermissionError("not authorized to read the parameter")

    context.environment = {agentcore_host.LAMBDA_FUNCTION_VARIABLE: "papyrus-procedure-runner"}
    context.switch_parameter = refuse
