import json
from pathlib import Path

from papyrus_content.job_kinds import pipeline

REQUESTED_STOP_CAUSES_THE_ALARM_IGNORES = json.loads(
    (Path(__file__).resolve().parents[3] / "infra" / "scheduled-jobs" / "test" / "requested-stop-causes.json").read_text(encoding="utf-8")
)


def test_the_abort_alarm_ignores_exactly_the_causes_the_procedure_runner_stops_with():
    assert REQUESTED_STOP_CAUSES_THE_ALARM_IGNORES == [pipeline.JOB_CANCELLED, pipeline.JOB_EXPIRED]
