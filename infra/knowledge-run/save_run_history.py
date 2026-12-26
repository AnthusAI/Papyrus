"""Save the execution list of a site's deployed knowledge run before a deploy replaces its state machine (docs/knowledge-cloud-run.md, "Replacing the state machine").

Reads only: CloudFormation DescribeStacks and Step Functions ListExecutions. The exit code is 0 when nothing is running and 3 when a run is, so it can stand
in front of `cdk deploy`.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STACK_NAME_PREFIX = "papyrus-scheduled-job-knowledge-run-"
STATE_MACHINE_ARN_OUTPUT = "StateMachineArn"
RUNNING_EXIT_CODE = 3


def deployed_state_machine_arn(cloudformation: Any, site: str) -> str:
    stack_name = f"{STACK_NAME_PREFIX}{site}"
    outputs = cloudformation.describe_stacks(StackName=stack_name)["Stacks"][0].get("Outputs", [])
    for output in outputs:
        if output["OutputKey"] == STATE_MACHINE_ARN_OUTPUT:
            return output["OutputValue"]
    raise SystemExit(f"The stack {stack_name} has no {STATE_MACHINE_ARN_OUTPUT} output; nothing was saved.")


def list_all_executions(stepfunctions: Any, state_machine_arn: str) -> list[dict[str, str | None]]:
    executions: list[dict[str, str | None]] = []
    request: dict[str, str] = {"stateMachineArn": state_machine_arn}
    while True:
        page = stepfunctions.list_executions(**request)
        for execution in page["executions"]:
            stop_date = execution.get("stopDate")
            executions.append({
                "name": execution["name"],
                "startDate": execution["startDate"].astimezone(timezone.utc).isoformat(),
                "stopDate": stop_date.astimezone(timezone.utc).isoformat() if stop_date else None,
                "status": execution["status"],
            })
        if not page.get("nextToken"):
            return executions
        request["nextToken"] = page["nextToken"]


def save_run_history(cloudformation: Any, stepfunctions: Any, site: str, output_directory: Path, saved_at: datetime) -> int:
    state_machine_arn = deployed_state_machine_arn(cloudformation, site)
    state_machine_name = state_machine_arn.rsplit(":", 1)[-1]
    executions = list_all_executions(stepfunctions, state_machine_arn)
    output_directory.mkdir(parents=True, exist_ok=True)
    history_path = output_directory / f"{site}-{state_machine_name}-{saved_at:%Y%m%dT%H%M%SZ}.json"
    history = {"site": site, "stateMachineName": state_machine_name, "savedAt": saved_at.isoformat(), "executions": executions}
    with history_path.open("x", encoding="utf-8") as history_file:
        history_file.write(json.dumps(history, indent=2) + "\n")
    print(f"Saved {len(executions)} executions of {state_machine_name} to {history_path}")
    running = [str(execution["name"]) for execution in executions if execution["status"] == "RUNNING"]
    if running:
        print(f"Do not deploy: {', '.join(running)} still running. Replacing the state machine would end the run.", file=sys.stderr)
        return RUNNING_EXIT_CODE
    print("No execution is running.")
    return 0


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Save the execution list of a site's knowledge run, and check that no run is in flight. Reads only.")
    parser.add_argument("--site", required=True, help="the siteId, such as shipped")
    parser.add_argument("--output-directory", required=True, type=Path, help="where the JSON file goes; keep it outside the repository")
    parser.add_argument("--region", default="us-east-1")
    options = parser.parse_args(arguments)

    import boto3

    session = boto3.session.Session(region_name=options.region)
    return save_run_history(session.client("cloudformation"), session.client("stepfunctions"), options.site, options.output_directory, datetime.now(timezone.utc))


if __name__ == "__main__":
    raise SystemExit(main())
