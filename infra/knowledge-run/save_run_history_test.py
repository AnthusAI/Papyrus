from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("save_run_history", Path(__file__).with_name("save_run_history.py"))
save_run_history = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(save_run_history)

STATE_MACHINE_NAME = "JobStateMachineE2E0FF72-AbCdEf123456"
STATE_MACHINE_ARN = f"arn:aws:states:us-east-1:123456789012:stateMachine:{STATE_MACHINE_NAME}"
SAVED_AT = datetime(2026, 12, 26, 14, 0, tzinfo=timezone.utc)
FINISHED = {
    "name": "scheduled-1",
    "executionArn": "arn:aws:states:us-east-1:123456789012:execution:ignored:scheduled-1",
    "status": "SUCCEEDED",
    "startDate": datetime(2026, 12, 25, 0, 0, tzinfo=timezone(timedelta(hours=-5))),
    "stopDate": datetime(2026, 12, 25, 5, 45, tzinfo=timezone.utc),
}
RUNNING = {"name": "manual-1", "status": "RUNNING", "startDate": datetime(2026, 12, 26, 13, 0, tzinfo=timezone.utc)}


class FakeCloudFormation:
    def __init__(self, outputs):
        self.outputs = outputs

    def describe_stacks(self, StackName):
        assert StackName == "papyrus-scheduled-job-knowledge-run-shipped"
        return {"Stacks": [{"Outputs": self.outputs}]}


class FakeStepFunctions:
    def __init__(self, *pages):
        self.pages = pages

    def list_executions(self, stateMachineArn, nextToken="0"):
        assert stateMachineArn == STATE_MACHINE_ARN
        following = int(nextToken) + 1
        return {"executions": self.pages[int(nextToken)], **({"nextToken": str(following)} if following < len(self.pages) else {})}


DEPLOYED = FakeCloudFormation([{"OutputKey": "ClusterName", "OutputValue": "c"}, {"OutputKey": "StateMachineArn", "OutputValue": STATE_MACHINE_ARN}])


def save(stepfunctions, directory, cloudformation=DEPLOYED):
    return save_run_history.save_run_history(cloudformation, stepfunctions, "shipped", directory, SAVED_AT)


def saved_history(directory):
    return json.loads((directory / f"shipped-{STATE_MACHINE_NAME}-20261226T140000Z.json").read_text(encoding="utf-8"))


def test_every_page_is_saved_with_only_the_four_fields_in_utc(tmp_path):
    assert save(FakeStepFunctions([FINISHED], [{**FINISHED, "name": "scheduled-0", "status": "FAILED"}]), tmp_path / "new") == 0
    history = saved_history(tmp_path / "new")
    assert history["stateMachineName"] == STATE_MACHINE_NAME
    assert history["executions"] == [
        {"name": "scheduled-1", "startDate": "2026-12-25T05:00:00+00:00", "stopDate": "2026-12-25T05:45:00+00:00", "status": "SUCCEEDED"},
        {"name": "scheduled-0", "startDate": "2026-12-25T05:00:00+00:00", "stopDate": "2026-12-25T05:45:00+00:00", "status": "FAILED"},
    ]


def test_a_running_execution_is_saved_and_refuses_the_deploy(tmp_path, capsys):
    assert save(FakeStepFunctions([RUNNING, FINISHED]), tmp_path) == save_run_history.RUNNING_EXIT_CODE
    assert saved_history(tmp_path)["executions"][0] == {"name": "manual-1", "startDate": "2026-12-26T13:00:00+00:00", "stopDate": None, "status": "RUNNING"}
    assert "Do not deploy: manual-1 still running" in capsys.readouterr().err


def test_a_saved_file_is_never_overwritten(tmp_path):
    save(FakeStepFunctions([FINISHED]), tmp_path)
    with pytest.raises(FileExistsError):
        save(FakeStepFunctions([]), tmp_path)
    assert len(saved_history(tmp_path)["executions"]) == 1


def test_a_stack_without_the_output_saves_nothing(tmp_path):
    with pytest.raises(SystemExit, match="nothing was saved"):
        save(FakeStepFunctions([FINISHED]), tmp_path, FakeCloudFormation([]))
    assert list(tmp_path.iterdir()) == []
