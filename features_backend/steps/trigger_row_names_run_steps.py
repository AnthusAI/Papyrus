"""A monitor trigger row names its run as soon as the run record exists (features_backend/agents/trigger-row-names-run.feature)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
from papyrus_content import model_attachments, procedure_runner as pr  # noqa: E402
from papyrus_content.agent_policy import PersonStart  # noqa: E402
from test_procedure_runner import REQUEST, NewsroomClient, TriggerTable  # noqa: E402

KEY = {"pk": "MONITOR#ttab", "sk": "TRIGGER#distinctive#distinctive.ttab.ruling-analysis#1-A"}


class Dies:
    def decide(self, request):
        raise RuntimeError("the worker died at the policy gate")


class ReadOnlyTable(TriggerTable):
    def update_item(self, *args, **kwargs):
        raise RuntimeError("AccessDenied")


def _run(context, table, policy):
    original = model_attachments.download_attachment_buffer
    model_attachments.download_attachment_buffer = lambda client, entry, **_: entry["body"]
    context.add_cleanup(setattr, model_attachments, "download_attachment_buffer", original)
    context.run_error = None
    context.result = None
    try:
        with tempfile.TemporaryDirectory() as workroot:
            context.result = pr.run_procedure_request(
                {**REQUEST, "trigger": dict(KEY)}, policy=policy, client=NewsroomClient(),
                execute=lambda workdir, source, inputs, *, timeout_seconds, environment: {"success": True, "output": {}, "seconds": 1},
                seconds_available=900, environment={}, workroot=Path(workroot),
                run_recorded=lambda run_id: pr.name_trigger_run(table, KEY, run_id), run_started=lambda run_id: pr.record_trigger_run(table, KEY, run_id))
    except RuntimeError as error:
        context.run_error = error


@given("the TTAB monitor has a trigger row that says started and names no run")
def row(context):
    context.trigger_table = TriggerTable()
    context.trigger_table.put_item({**KEY, "status": "started"})


@when("the runner takes the wake for that row and dies at the policy gate")
def dies(context):
    _run(context, context.trigger_table, Dies())


@when("the runner takes the wake for that row and the policy gate lets the run begin")
def begins(context):
    _run(context, context.trigger_table, PersonStart())


@when("the runner takes the wake for that row but the row cannot be updated")
def unwritable(context):
    _run(context, ReadOnlyTable(), PersonStart())


def _row(context):
    return context.trigger_table.items[(KEY["pk"], KEY["sk"])]


@then("the trigger row names the run record")
def names(context):
    assert _row(context)["runId"] == "run-1", _row(context)


@then("the trigger row still says started")
def still_started(context):
    assert _row(context)["status"] == "started", _row(context)


@then("the trigger row says running")
def running(context):
    assert _row(context)["status"] == "running", _row(context)


@then("the run finishes and is recorded")
def finishes(context):
    assert context.run_error is None and context.result["runStatus"] == "completed", (context.run_error, context.result)
