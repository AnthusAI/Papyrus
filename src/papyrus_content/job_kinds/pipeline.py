"""A site's knowledge pipeline as the runner may use it: start one run of it, and ask whether that run has ended (docs/procedure-runner.md, "Jobs").

Which pipeline is decided by the queue that delivered the wake and by nothing else. Its ARN gives the site, the account and the region, a sender cannot set it, and the pipeline's
name is made from the site. The run is sent no input, so the machine runs for its own publication, the same one its weekly run uses, and is named after the job's run record, so starting it twice starts it once.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from .. import agent_wakes

STATE_MACHINE_PREFIX, STATE_MACHINE_SUFFIX = "papyrus-", "-knowledge-run"
RUNNING, SUCCEEDED = "RUNNING", "SUCCEEDED"
ENDED_BADLY = ("FAILED", "TIMED_OUT", "ABORTED")
ALREADY_STARTED = "ExecutionAlreadyExists"
NO_SUCH_PIPELINE = ("StateMachineDoesNotExist", "StateMachineDeleting")
NO_SUCH_EXECUTION = "ExecutionDoesNotExist"
HANDED_OVER, QUEUE_ARN, STOPPED_FOR = "handedOver", "queueArn", "stoppedFor"
TIME_BETWEEN_LOOKS = timedelta(minutes=30)
TIME_A_LOOK_MAY_BE_LATE = timedelta(minutes=15)


class NoPipelineAtThisSite(Exception):
    """The site has no knowledge pipeline of the name every site's has."""


def error_code(error: Exception) -> str:
    return str(((getattr(error, "response", None) or {}).get("Error") or {}).get("Code") or type(error).__name__)


@dataclass(frozen=True)
class KnowledgePipeline:
    site: str
    partition: str
    region: str
    account: str

    @classmethod
    def of_queue(cls, queue_arn: Any) -> KnowledgePipeline:
        found = agent_wakes.WAKE_QUEUE_ARN.fullmatch(str(queue_arn or ""))
        if found is None:
            raise agent_wakes.WakeSiteRejected("the pipeline's site is the site of a wake queue, and no wake queue is named; nothing was started")
        _arn, partition, _service, region, account, _name = found.group(0).split(":")
        return cls(found.group(1), partition, region, account)

    @property
    def name(self) -> str:
        return f"{STATE_MACHINE_PREFIX}{self.site}{STATE_MACHINE_SUFFIX}"

    @property
    def state_machine_arn(self) -> str:
        return f"arn:{self.partition}:states:{self.region}:{self.account}:stateMachine:{self.name}"

    def execution_arn(self, run_id: str) -> str:
        return f"arn:{self.partition}:states:{self.region}:{self.account}:execution:{self.name}:{run_id}"

    @staticmethod
    def _client() -> Any:
        import boto3

        return boto3.client("stepfunctions")

    def start_execution(self, run_id: str) -> None:
        try:
            self._client().start_execution(stateMachineArn=self.state_machine_arn, name=run_id, input="{}")
        except Exception as error:
            code = error_code(error)
            if code in NO_SUCH_PIPELINE:
                raise NoPipelineAtThisSite(self.site) from error
            if code != ALREADY_STARTED:
                raise

    def check_execution(self, run_id: str) -> str | None:
        """The status of the run's execution, or None when there is no such execution."""
        try:
            return str(self._client().describe_execution(executionArn=self.execution_arn(run_id))["status"])
        except Exception as error:
            if error_code(error) == NO_SUCH_EXECUTION:
                return None
            raise
