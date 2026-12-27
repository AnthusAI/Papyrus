"""``knowledge runs start`` as a job: run the site's knowledge pipeline once, now, besides its weekly run (docs/knowledge-cloud-run.md).

The job only starts the pipeline. The runner then looks at it from time to time until it ends, and the pipeline itself writes what its model calls cost on the job's run record and
looks there for a cancel (``knowledge_cloud/job_run.py``). A run is started once whatever is delivered twice, so the job is safe to repeat.
"""
from __future__ import annotations

from typing import Any, Mapping

from ..spend_estimates import KNOWLEDGE_RUN
from . import KNOWLEDGE_PIPELINE, JobKind
from .meter import JobMeter, JobStopped
from .pipeline import HANDED_OVER, QUEUE_ARN, KnowledgePipeline, NoPipelineAtThisSite

NOT_AVAILABLE = "not_available"
LONGEST_STAGES_SECONDS = 10 * 3 * 2 * 60 * 60
LONGEST_STEPS_AFTER_THE_STAGES_SECONDS = 2 * 30 * 60


def start_the_pipeline(client: Any, given: Mapping[str, str], meter: JobMeter) -> dict[str, Any]:
    try:
        KnowledgePipeline.of_queue(meter.site.get(QUEUE_ARN)).start_execution(meter.run_id)
    except NoPipelineAtThisSite:
        raise JobStopped.failed(NOT_AVAILABLE, "This site has no knowledge run that can be started here, so nothing was started. A site gets one when its knowledge run is deployed.") from None
    return {HANDED_OVER: True}


KINDS = (
    JobKind(
        key="knowledge-run",
        version=1,
        summary="Run the site's knowledge run once, now.",
        command=f"{__name__}:{start_the_pipeline.__name__}",
        estimate=KNOWLEDGE_RUN,
        host=KNOWLEDGE_PIPELINE,
        longest_seconds=LONGEST_STAGES_SECONDS + LONGEST_STEPS_AFTER_THE_STAGES_SECONDS,
        safe_to_repeat=True,
    ),
)
