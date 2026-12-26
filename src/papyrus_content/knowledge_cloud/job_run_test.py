"""The stages of a knowledge run a person started: they stop when a cancel was asked for and write what the model calls cost. The weekly run does neither."""
from __future__ import annotations

import copy
import json

import pytest
from moto import mock_aws

from ..job_kinds import discovered_kinds
from .config import STAGES
from .fakes import make_run
from .job_run import usage_of_stages
from .stages import run_stage

JOB_RUN_ID = "job-knowledge-run-000001"
CANCEL_ASKED_FOR = {"runStatus": "running", "outcomeReason": "cancel_requested", "resultSummary": "Canceled by person: ada@example.test: Not needed"}


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "t", "AWS_SECRET_ACCESS_KEY": "t", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(name, value)
    with mock_aws():
        yield


class RunRecords:
    def __init__(self, **row):
        self.row = {"id": JOB_RUN_ID, "runStatus": "running", **row}
        self.reads, self.writes, self.failure = 0, [], None

    def get_record_with_fields(self, model, run_id, _fields):
        self.reads += 1
        if self.failure:
            raise self.failure
        return copy.deepcopy(self.row) if (model, run_id) == ("ProcedureRun", self.row["id"]) else None

    def update_record_if(self, model, payload, condition):
        if self.failure:
            raise self.failure
        assert model == "ProcedureRun" and condition == {"runStatus": {"eq": self.row["runStatus"]}}
        self.writes.append(payload)
        self.row.update(payload)
        return True


class Calls:
    def __init__(self, *usage):
        self.usage = list(usage)


JEV_CALL = {"model": "gpt-6-luna", "costUsd": 0.04}
UNPRICED_CALL = {"model": "nobody-knows", "promptTokens": 10, "completionTokens": 1}


def job_run(work, records, *, execution=JOB_RUN_ID, calls_of=None):
    run, _shell = make_run(work, execution=execution)
    run.services.client = records
    worked = []

    def stage_function(stage):
        def work_of_stage(given):
            worked.append(stage)
            given.llm_sources[:] = [Calls(*(calls_of or {}).get(stage, ()))]
            return {}

        return work_of_stage

    return run, worked, {stage: stage_function(stage) for stage in STAGES}


def run_every_stage(run, functions):
    return [run_stage(stage, run, functions) for stage in STAGES]


@pytest.mark.parametrize("execution", ["scheduled-2026-10-26", "manual-1", "test-1", "a-job-1", "0f8c2a4e-1111-2222-3333-444455556666"])
def test_a_run_no_job_started_never_touches_a_run_record(tmp_path, execution):
    records = RunRecords(**CANCEL_ASKED_FOR)
    run, worked, functions = job_run(tmp_path, records, execution=execution, calls_of={"ai-review": [JEV_CALL] * 100})
    assert run_every_stage(run, functions) == [0] * len(STAGES) and worked == list(STAGES)
    assert (records.reads, records.writes) == (0, []) and not (tmp_path / "job-run-outputs.json").exists()


def test_each_stage_of_a_jobs_run_writes_the_running_total_and_never_the_status(tmp_path):
    records = RunRecords()
    run, worked, functions = job_run(tmp_path, records, calls_of={"typed-extraction": [JEV_CALL], "ai-review": [JEV_CALL, JEV_CALL, UNPRICED_CALL]})
    run_every_stage(run, functions)
    assert worked == list(STAGES) and len(records.writes) == len(STAGES)
    assert all(set(payload) == {"id", "usage", "costUsd"} for payload in records.writes)
    assert [payload["costUsd"] for payload in records.writes] == [None, None, 0.04, 0.04] + [0.12] * 6
    usage = json.loads(records.writes[-1]["usage"])
    assert (usage["calls"], usage["unpricedCalls"], usage["estimatedUsd"], usage["complete"]) == (4, 1, 0.1, False)
    assert json.loads(records.writes[0]["usage"])["calls"] == 0


def test_stages_after_a_cancel_do_nothing_and_say_why(tmp_path):
    records = RunRecords()
    run, worked, functions = job_run(tmp_path, records, calls_of={"typed-extraction": [JEV_CALL]})
    for stage in STAGES[:4]:
        run_stage(stage, run, functions)
    records.row.update(CANCEL_ASKED_FOR)
    assert [run_stage(stage, run, functions) for stage in STAGES[4:]] == [0] * 6
    assert worked == list(STAGES[:4]) and {row["stage"] for row in run.ledger.rows()} == set(STAGES[:4])
    assert json.loads(records.row["usage"])["stoppedFor"] == "canceled" and records.row["costUsd"] == 0.04
    assert records.row["runStatus"] == "running" and records.row["outcomeReason"] == "cancel_requested"


def test_a_closed_run_does_no_more_work_and_is_not_written(tmp_path):
    records = RunRecords(runStatus="failed", outcome="unknown", outcomeReason="expired")
    run, worked, functions = job_run(tmp_path, records)
    assert run_every_stage(run, functions) == [0] * len(STAGES) and worked == [] and records.writes == []


def test_the_cost_cap_stops_the_run_only_while_a_model_may_still_be_called(tmp_path):
    cap = float(discovered_kinds()["knowledge-run"].cost_cap_usd)
    records = RunRecords()
    run, worked, functions = job_run(tmp_path / "early", records, calls_of={"typed-extraction": [{"model": "gpt-6-luna", "costUsd": cap}]})
    run_every_stage(run, functions)
    assert worked == list(STAGES[:3]) and json.loads(records.row["usage"])["stoppedFor"] == "cost_cap" and records.row["costUsd"] == cap


def test_a_run_that_reaches_its_cap_in_its_last_paid_stage_still_finishes(tmp_path):
    records = RunRecords()
    run, worked, functions = job_run(tmp_path, records, calls_of={"ai-review": [{"model": "gpt-6-luna", "costUsd": 9}]})
    run_every_stage(run, functions)
    assert worked == list(STAGES) and "stoppedFor" not in json.loads(records.row["usage"])


def test_a_failed_stage_still_writes_what_it_cost(tmp_path):
    records = RunRecords()
    run, _worked, functions = job_run(tmp_path, records)

    def fails(given):
        given.llm_sources[:] = [Calls(JEV_CALL)]
        raise RuntimeError("no")

    assert run_stage("typed-extraction", run, {**functions, "typed-extraction": fails}) == 1
    assert records.row["costUsd"] == 0.04
    assert run_stage("typed-extraction", run, {**functions, "typed-extraction": fails}) == 1
    assert records.row["costUsd"] == 0.08


@pytest.mark.parametrize("failure", [RuntimeError("no"), None])
def test_a_record_that_cannot_be_read_or_is_not_there_never_fails_or_skips_a_stage(tmp_path, failure):
    records = RunRecords()
    records.failure = failure
    records.row["id"] = JOB_RUN_ID if failure else "job-knowledge-run-000002"
    run, worked, functions = job_run(tmp_path, records)
    assert run_every_stage(run, functions) == [0] * len(STAGES) and worked == list(STAGES) and records.writes == []


def test_a_paid_stage_with_no_recorded_cost_is_not_free():
    usage, cost_usd = usage_of_stages({"corpus-sync": None, "ai-review": None})
    assert (usage["calls"], usage["unpricedCalls"], usage["estimatedUsd"], cost_usd) == (1, 1, 0.1, None)
