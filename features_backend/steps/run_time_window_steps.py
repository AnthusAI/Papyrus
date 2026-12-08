"""features_backend/agents/procedure-run-time-window.feature: the deadline every child is told and the calls a stopped child still has counted."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import model_usage, procedure_runner as pr  # noqa: E402
from papyrus_content.agent_gate.run_context import deadline_from_environment  # noqa: E402

CALL = {"agent": "agent", "model": "gpt-6-luna", "provider": "openai", "promptTokens": 1000, "completionTokens": 100, "cachedTokens": 0}


@when("the runner starts a procedure whose limit is {limit:d} seconds")
def step_start(context, limit):
    seen = {}

    def execute(workdir, source_path, inputs, *, timeout_seconds, environment):
        seen["environment"] = environment
        return {"success": True, "output": {}, "seconds": 1}

    import test_procedure_runner as support   # the runner's own test doubles: a site with one registered procedure

    from papyrus_content import model_attachments

    context.before = time.time()
    with mock.patch.object(model_attachments, "download_attachment_buffer", lambda client, entry, **_: entry["body"]):
        pr.run_procedure_request({**support.REQUEST, "timeoutSeconds": limit}, policy=support.PersonStart(), client=support.NewsroomClient(), execute=execute,
                                 seconds_available=900, environment={}, workroot=Path(tempfile.mkdtemp()))
    context.limit, context.seen, context.after = limit, seen, time.time()


@then("the child's environment holds the moment {limit:d} seconds after the start")
def step_environment(context, limit):
    deadline = deadline_from_environment(context.seen["environment"])
    assert context.before + limit <= deadline <= context.after + limit, (deadline, context.before)


@then("a process the runner did not start has no deadline")
def step_none(context):
    assert deadline_from_environment({}) is None


def _child(context, calls, *, stopped: bool, tail: str = ""):
    def run(command, *, env, **_):
        log = Path(env[model_usage.LOG_KEY])
        with log.open("a", encoding="utf-8") as handle:
            for _ in range(calls):
                with mock.patch.dict("os.environ", {model_usage.LOG_KEY: str(log)}):
                    model_usage.record(CALL)
            handle.write(tail)
        if stopped:
            raise subprocess.TimeoutExpired(command, 839, stderr="")
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="killed")

    context.child = run


@given("a child that made two model calls and was still translating when the runner stopped it")
def step_two_stopped(context):
    _child(context, 2, stopped=True)


@given("a child that made one model call and exited without a result")
def step_one_died(context):
    _child(context, 1, stopped=False)


@given("a child whose log ends in half a line")
def step_half(context):
    _child(context, 1, stopped=True, tail='{"agent": "agent", "prom')


@when("the runner reads what the child left")
def step_read(context):
    workdir = Path(tempfile.mkdtemp())
    with mock.patch("subprocess.run", context.child):
        context.outcome = pr.execute_in_child(workdir, workdir / "p.tac", {}, timeout_seconds=839, environment={})
    context.usage, context.cost = pr.usage_record(context.outcome)


@then("the outcome says the child timed out after the limit and carries both calls")
def step_timeout(context):
    assert context.outcome["success"] is False and "timed out after 839 s" in context.outcome["error"] and len(context.outcome["usage"]) == 2, context.outcome


@then("the run's usage counts {count:d} calls and has a cost")
def step_usage(context, count):
    assert context.usage["calls"] == count and context.cost and context.cost > 0, (context.usage, context.cost)


@then("the outcome carries that call and the run's cost is known")
def step_one(context):
    assert len(context.outcome["usage"]) == 1 and context.cost is not None and "without a result" in context.outcome["error"], context.outcome


@then("only the complete calls are counted")
def step_complete(context):
    assert len(context.outcome["usage"]) == 1 and context.usage["calls"] == 1, context.outcome
