"""Work item B05 on the staff door: what this publication's cloud knowledge runs took and cost, for an editor or an admin.

The function may only query the site's own run ledger. The knowledge run's stack publishes the table's name in one parameter, which this reads on each call; a name that is
not this publication's own ledger is refused before anything is read from it. The publication asked for is the backend's own and never the caller's: a
caller that names another is refused. An answer holds what the listing shows, which is times, states and cost figures, and none of a stage's error text or other details.
"""
from __future__ import annotations

import os
import re
from typing import Any, Mapping

from ..knowledge_cloud.ledger import query_rows
from ..knowledge_cloud.runs import group_runs
from .door import EDITOR, READ, STAFF_DOOR, DeclaredGrant, DoorCall, DoorOperation, DoorRefusal, TextField

OPERATION = "knowledge.runs"
LEDGER_PARAMETER_ENVIRONMENT_VARIABLE = "PAPYRUS_KNOWLEDGE_RUN_LEDGER_PARAMETER"
LEDGER_PUBLICATION_ENVIRONMENT_VARIABLE = "PAPYRUS_KNOWLEDGE_RUN_PUBLICATION"
ROW_FIELDS = ("runKey", "status", "startedAt", "finishedAt")
COST_FIELDS = ("computeSeconds", "computeUsd", "totalUsd", "partial")
MODEL_COST_FIELDS = ("calls", "inputTokens", "outputTokens", "usd")
NOT_AVAILABLE_ON_THIS_SITE = "Knowledge run costs are not available on this site: it has no cloud knowledge run that publishes its ledger."
LEDGER_NOT_READ = "The knowledge run ledger could not be read. Nothing was changed. Try again later."


def published_ledger_table_name(parameter_name: str) -> str:
    import boto3

    return boto3.client("ssm").get_parameter(Name=parameter_name)["Parameter"]["Value"]


def is_ledger_of(publication: str, table_name: str) -> bool:
    return re.fullmatch(rf"papyrus-scheduled-job-knowledge-run-{re.escape(publication)}-JobLedgerTable[0-9A-F]{{8}}-[A-Z0-9]+", table_name) is not None


def ledger_table_name(parameter_name: str, publication: str) -> str:
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        table_name = published_ledger_table_name(parameter_name)
    except ClientError as error:
        if error.response["Error"]["Code"] == "ParameterNotFound":
            raise DoorRefusal("not_available", NOT_AVAILABLE_ON_THIS_SITE) from None
        raise DoorRefusal("not_reachable", LEDGER_NOT_READ) from None
    except BotoCoreError:
        raise DoorRefusal("not_reachable", LEDGER_NOT_READ) from None
    if not is_ledger_of(publication, table_name):
        raise DoorRefusal("not_authorized", "The published ledger name is not this publication's own knowledge run ledger, so nothing was read. An operator deploys the knowledge run's stack again.")
    return table_name


def run_ledger_table(name: str) -> Any:
    import boto3

    return boto3.resource("dynamodb").Table(name)


def _only(fields: tuple[str, ...], source: Mapping[str, Any]) -> dict[str, Any]:
    return {name: source[name] for name in fields if name in source}


def row_as_listed(row: Mapping[str, Any]) -> dict[str, Any]:
    listed = _only(ROW_FIELDS, row)
    cost = (row.get("details") or {}).get("cost")
    if cost:
        listed["details"] = {"cost": {**_only(COST_FIELDS, cost), "llm": _only(MODEL_COST_FIELDS, cost.get("llm") or {})}}
    return listed


def _number_of_runs(text: str) -> int:
    if not (text.isascii() and text.isdigit()) or int(text) < 1:
        raise DoorRefusal("invalid_input", "last is a whole number of runs, at least 1.")
    return int(text)


def list_knowledge_runs(call: DoorCall) -> dict[str, Any]:
    from botocore.exceptions import BotoCoreError, ClientError

    parameter_name, publication = (os.environ.get(name, "") for name in (LEDGER_PARAMETER_ENVIRONMENT_VARIABLE, LEDGER_PUBLICATION_ENVIRONMENT_VARIABLE))
    if not (parameter_name and publication):
        raise DoorRefusal("not_available", NOT_AVAILABLE_ON_THIS_SITE)
    if call.input["site"] != publication:
        raise DoorRefusal("not_authorized", f"This site's door reads only its own publication's knowledge runs. Its publication is {publication}.")
    last = _number_of_runs(call.input["last"])
    table_name = ledger_table_name(parameter_name, publication)
    try:
        rows = query_rows(run_ledger_table(table_name), publication)
    except (BotoCoreError, ClientError):
        raise DoorRefusal("not_reachable", LEDGER_NOT_READ) from None
    listed_runs = {(run["week"], run["execution"]) for run in group_runs(rows)[:last]}
    return {"rows": [row_as_listed(row) for row in rows if tuple(str(row.get("runKey") or "").split("#")[:2]) in listed_runs]}


OPERATIONS = (
    DoorOperation(
        name=OPERATION,
        door=STAFF_DOOR,
        summary="List this publication's latest cloud knowledge runs with what each stage took and cost.",
        handler=list_knowledge_runs,
        input_rule={"site": TextField(required=True), "last": TextField(required=True, max_length=6)},
        least_role=EDITOR,
        effect=READ,
        grants=(DeclaredGrant("dynamodb:Query", "knowledge-run-ledger"), DeclaredGrant("ssm:GetParameter", "knowledge-run-ledger-name")),
    ),
)
