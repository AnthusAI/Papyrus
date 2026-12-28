import importlib
import importlib.util
import json
from pathlib import Path

import pytest

from papyrus_content import agent_wakes
from papyrus_content.knowledge_cloud.runs import knowledge_run_stack_name

PINNED_STATE_MACHINE_NAMES = json.loads(
    (Path(__file__).resolve().parents[3] / "infra" / "scheduled-jobs" / "test" / "state-machine-names.json").read_text(encoding="utf-8")
)
RUNNER_PIPELINE_MODULE = "papyrus_content.job_kinds.pipeline"
ONE_CASE_PER_PINNED_NAME = pytest.mark.parametrize("pinned", PINNED_STATE_MACHINE_NAMES, ids=lambda pinned: pinned["brandId"])


def wake_queue_arn(brand_id: str) -> str:
    return f"arn:aws:sqs:us-east-1:123456789012:{agent_wakes.queue_name(brand_id)}"


def runner_pipeline_exists() -> bool:
    return importlib.util.find_spec("papyrus_content.job_kinds") is not None and importlib.util.find_spec(RUNNER_PIPELINE_MODULE) is not None


@ONE_CASE_PER_PINNED_NAME
def test_the_state_machine_is_named_after_the_site_of_the_wake_queue(pinned):
    site_of_the_queue = agent_wakes.WAKE_QUEUE_ARN.fullmatch(wake_queue_arn(pinned["brandId"])).group(1)
    assert pinned["stateMachineName"] == f"papyrus-{site_of_the_queue}-knowledge-run"


@pytest.mark.skipif(not runner_pipeline_exists(), reason="the procedure runner has no knowledge pipeline module yet")
@ONE_CASE_PER_PINNED_NAME
def test_the_procedure_runner_builds_the_same_name(pinned):
    pipeline = importlib.import_module(RUNNER_PIPELINE_MODULE).KnowledgePipeline.of_queue(wake_queue_arn(pinned["brandId"]))
    assert pipeline.name == pinned["stateMachineName"]


@ONE_CASE_PER_PINNED_NAME
def test_the_runs_command_looks_up_the_stack_the_infrastructure_names_after_the_site_id(pinned):
    assert knowledge_run_stack_name(pinned["siteId"]) == pinned["stackName"]


def test_data_parade_keeps_its_brand_id_apart_from_its_site_id_in_the_stack_name():
    pinned = next(entry for entry in PINNED_STATE_MACHINE_NAMES if entry["brandId"] == "data-parade")
    assert pinned["siteId"] == "dataparade"
    assert pinned["stackName"] == "papyrus-scheduled-job-knowledge-run-dataparade"
    assert pinned["stateMachineName"] == "papyrus-data-parade-knowledge-run"
