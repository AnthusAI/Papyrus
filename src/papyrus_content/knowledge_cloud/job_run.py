"""The run record of a knowledge run a person started (``papyrus knowledge runs start``, ``job_kinds/knowledge_run.py``), as its stages use it.

Such a run's execution is named after its job's run record, which starts with ``job-``. No other execution is, so a scheduled run never reads or writes a run record and its cost is
not counted against the site's budget. Before each stage of a job's run the record is asked whether to go on: not after a cancel, not once the run is closed, and not into a stage
that may call a model once the job's cost cap is reached. After each stage the running total of the model calls is written to it, and never its status, which is the runner's.

A record that cannot be read or written never fails a stage.
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Mapping

from .. import job_kinds
from ..job_kinds import JobKind, records
from ..job_kinds.meter import COST_CAP
from ..job_kinds.pipeline import STOPPED_FOR
from ..spend_estimates import MODEL_CALL, estimated_usd
from .config import STAGES
from .defaults import default_outputs

if TYPE_CHECKING:
    from .stages import Run

JOB_EXECUTION_PREFIX = "job-"
STAGES_THAT_CALL_A_MODEL = ("typed-extraction", "ai-review")
RUN_CLOSED = "run_closed"
USAGE_FIELDS = "usage costUsd"


def may_still_call_a_model(stage: str) -> bool:
    return STAGES.index(stage) <= max(STAGES.index(name) for name in STAGES_THAT_CALL_A_MODEL)


def usage_of_stages(cost_by_stage: Mapping[str, Mapping[str, Any] | None]) -> tuple[dict[str, Any], float | None]:
    """The model calls of the stages so far, as a run record holds them, and what those with a known price cost. A call with no price counts at its set estimate, and so does a stage
    that may call a model and recorded no cost."""
    calls = unpriced_calls = prompt_tokens = completion_tokens = 0
    cost_usd, models, unpriced_models = Decimal("0"), {}, set()
    for stage, cost in cost_by_stage.items():
        if not cost:
            missing = 1 if stage in STAGES_THAT_CALL_A_MODEL else 0
            calls, unpriced_calls = calls + missing, unpriced_calls + missing
            unpriced_models |= {"unknown"} if missing else set()
            continue
        for model, used in ((cost.get("llm") or {}).get("byModel") or {}).items():
            calls += int(used.get("calls") or 0)
            prompt_tokens += int(used.get("inputTokens") or 0)
            completion_tokens += int(used.get("outputTokens") or 0)
            models[model] = models.get(model, 0) + int(used.get("calls") or 0)
            if used.get("usd") is None:
                unpriced_calls += int(used.get("calls") or 0)
                unpriced_models.add(model)
            else:
                cost_usd += Decimal(str(used["usd"]))
    usage = {"complete": bool(calls) and not unpriced_calls, "unpricedModels": sorted(unpriced_models), "unpricedCalls": unpriced_calls, "calls": calls, "promptTokens": prompt_tokens,
             "completionTokens": completion_tokens, "models": models, **({"estimatedUsd": float(estimated_usd(MODEL_CALL) * unpriced_calls)} if unpriced_calls else {})}
    return usage, float(cost_usd) if calls > unpriced_calls else None


def counted_usd(usage: Mapping[str, Any], cost_usd: float | None) -> Decimal:
    return Decimal(str(cost_usd or 0)) + Decimal(str(usage.get("estimatedUsd") or 0))


class JobRunRecord:
    def __init__(self, run: Run, kind: JobKind | None):
        self.run, self.run_id, self.kind = run, run.config.execution_name, kind
        self._client: Any = None

    @classmethod
    def of(cls, run: Run) -> JobRunRecord | None:
        """The record of this execution's job, or None for an execution no job started."""
        if not run.config.execution_name.startswith(JOB_EXECUTION_PREFIX):
            return None
        named = records.kind_and_number(run.config.execution_name, job_kinds.discovered_kinds())
        return cls(run, named[0] if named else None)

    @property
    def client(self) -> Any:
        if self._client is None:
            options = {"auth": "iam"}
            if self.run.config.appsync_api_id:
                outputs = self.run.work / "job-run-outputs.json"
                outputs.parent.mkdir(parents=True, exist_ok=True)
                outputs.write_text(default_outputs(self.run.services.appsync_endpoint(self.run.config.appsync_api_id)))
                options["amplify-outputs"] = str(outputs)
            self._client = self.run.services.record_client(options)
        return self._client

    def _read(self) -> dict[str, Any]:
        row = self.client.get_record_with_fields(records.RUN_MODEL, self.run_id, f"{records.FIELDS_BEYOND_THE_BASE_LIST} usage") or {}
        usage = row.get("usage")
        return {**row, "usage": json.loads(usage) if isinstance(usage, str) else usage or {}}

    def _why_to_stop(self, stage: str, row: Mapping[str, Any]) -> str | None:
        if records.cancel_was_requested(row):
            return records.CANCELED
        if records.is_finished(row):
            return RUN_CLOSED
        if row["usage"].get(STOPPED_FOR):
            return row["usage"][STOPPED_FOR]
        counted = counted_usd(row["usage"], row.get("costUsd"))
        return COST_CAP if self.kind and counted >= self.kind.cost_cap_usd and may_still_call_a_model(stage) else None

    def stops_before(self, stage: str) -> bool:
        try:
            why = self._why_to_stop(stage, self._read())
        except Exception as error:   # noqa: BLE001 - a record that cannot be read stops nothing
            self._say(f"the job's run record could not be read before {stage}: {type(error).__name__}: {error}")
            return False
        if why is None:
            return False
        print(f"stage {stage} does nothing: the job {self.run_id} was stopped ({why})", flush=True)
        self._write({}, stopped_for=why)
        return True

    def write_running_total(self, stage: str, cost: Mapping[str, Any] | None) -> None:
        self._write({stage: cost})

    def _write(self, latest: Mapping[str, Mapping[str, Any] | None], *, stopped_for: str | None = None) -> None:
        try:
            recorded = {row["stage"]: (row.get("details") or {}).get("cost") for row in self.run.ledger.rows()}
            usage, cost_usd = usage_of_stages({**recorded, **latest})
            row = self._read()
            if not row.get("runStatus") or records.is_finished(row):
                return
            payload = {"id": self.run_id, "usage": json.dumps({**usage, **({STOPPED_FOR: stopped_for} if stopped_for else {})}), "costUsd": cost_usd}
            self.client.update_record_if(records.RUN_MODEL, payload, {"runStatus": {"eq": row["runStatus"]}})
        except Exception as error:   # noqa: BLE001 - the stage did its work; the runner counts what was set aside when no cost is written
            self._say(f"the job's running total was not written: {type(error).__name__}: {error}")

    @staticmethod
    def _say(words: str) -> None:
        print(words, file=sys.stderr, flush=True)
