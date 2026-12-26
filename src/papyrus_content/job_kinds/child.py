"""Runs one job's command in this process and writes its outcome as JSON.

Usage: python -m papyrus_content.job_kinds.child <job.json> <result.json>
The runner starts this in a separate process so the time limit can stop a job that overruns. The kind is looked up in the registry again here: the file names a kind and never
what to run.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping

from .. import job_kinds, model_usage
from .meter import JobMeter, JobStopped


def perform(job: Mapping[str, Any], client: Any, **meter_options: Any) -> dict[str, Any]:
    kind = job_kinds.discovered_kinds().get(job["kind"])
    if kind is None or kind.version != job["version"]:
        return {"success": False, "error": "This runner does not know the job's kind or version.", "usage": []}
    meter = JobMeter(client, job["runId"], kind.cost_cap_usd, job["site"], job["facts"], **meter_options)
    try:
        meter.check()
        output = job_kinds.command_of(kind)(client, job_kinds.checked_kind_input(kind, job["input"]), meter)
        ended = {"success": True, "output": json.loads(json.dumps(output, default=str)), "error": None}
    except JobStopped as stop:
        ended = {"success": False, "output": json.loads(json.dumps(stop.output, default=str)), "error": stop.message, "stopped": {"status": stop.status, "outcome": stop.outcome, "reason": stop.reason}}
    except Exception as error:   # noqa: BLE001 - whatever failed, the calls made before it are still reported
        ended = {"success": False, "error": f"{type(error).__name__}: {error}", "logTail": traceback.format_exc()[-4000:]}
    return {**ended, "usage": meter.calls()}


def main(argv: list[str]) -> int:
    from ..graphql_authoring import PapyrusGraphQLAuthoringClient

    model_usage.drain()
    job_path, result_path = (Path(argument) for argument in argv)
    outcome = perform(json.loads(job_path.read_text(encoding="utf-8")), PapyrusGraphQLAuthoringClient())
    result_path.write_text(json.dumps(outcome), encoding="utf-8")
    return 0 if outcome["success"] or outcome.get("stopped") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
