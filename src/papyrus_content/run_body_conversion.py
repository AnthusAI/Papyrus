"""`papyrus procedures convert-run-bodies`: moves the input, normalized input, output and error that runs recorded before PPY-8b131e out of their rows
and into each run's stored body (run_bodies.py), once. After it there is one shape: no reader looks at the row for a body.

A run is converted in this order, so a stop in the middle leaves a run that a second pass finishes: the stored body is written first (what the row held
wins over what a stored body held, because the row is the older, whole record), then the row's four fields are cleared. A run whose row holds none of the
four and whose body already exists is left alone: running the command twice changes nothing. A run with neither (it never had a body) is given an empty
stored body, so that every run has one and a run whose body is missing is a fault that is said, not a shape that is allowed.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from . import request_meter, run_bodies
from .graphql_authoring import LIST_DEFINITIONS, PROCEDURE_RUN_FIELDS, _list_query
from .tenancy import rows_for_tenant

SWEEP_NAME = "procedures convert-run-bodies"
LEGACY_FIELDS = f"{PROCEDURE_RUN_FIELDS} input normalizedInput output error"
CLEAR_MUTATION = """
  mutation ClearRunBodyFields($input: UpdateProcedureRunInput!) {
    updateProcedureRun(input: $input) { id }
  }
"""


def _decoded(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def legacy_rows(client) -> list[dict[str, Any]]:
    """Every run of the site, with the four fields it used to hold. A whole read, named as a sweep, because converting has to visit each run once."""
    definition = LIST_DEFINITIONS["ProcedureRun"]
    query, rows, token = _list_query(definition["field"], LEGACY_FIELDS), [], None
    with request_meter.sweep(SWEEP_NAME):
        while True:
            connection = client.graphql(query, {"limit": 100, "nextToken": token}).get(definition["field"]) or {}
            rows.extend(entry for entry in connection.get("items") or [] if entry)
            token = connection.get("nextToken")
            if not token:
                return rows_for_tenant("ProcedureRun", getattr(client, "tenant_id", None), rows)


def has_stored_body(client, run_id: str) -> bool:
    try:
        run_bodies.read_run_body(client, run_id)
        return True
    except run_bodies.RunBodyMissing:
        return False


def convert_run(client, run: dict[str, Any], *, apply: bool, now: str) -> str:
    """`converted` (the row held a body), `filled` (the row held none and the run had no stored body: it is given an empty one) or `already` (nothing to do)."""
    held = {name: _decoded(run[name]) for name in run_bodies.BODY_FIELDS if run.get(name) is not None}
    if not held:
        if has_stored_body(client, run["id"]):
            return "already"
        if apply:
            run_bodies.write_run_body(client, run["id"], {}, now=now)
        return "filled"
    if apply:
        run_bodies.update_run_body(client, run["id"], held, now=now)
        client.graphql(CLEAR_MUTATION, {"input": {"id": run["id"], **{name: None for name in held}}})
    return "converted"


def convert_all(client, *, apply: bool, now: str | None = None) -> dict[str, Any]:
    stamp = now or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    counts = {"converted": 0, "filled": 0, "already": 0}
    for run in legacy_rows(client):
        counts[convert_run(client, run, apply=apply, now=stamp)] += 1
    return {"status": "converted" if apply else "dry-run", **counts, "runs": sum(counts.values())}


def procedures_convert_run_bodies(flags: list[str]) -> None:
    """`papyrus procedures convert-run-bodies [--dry-run] [--json]`"""
    from .graphql_authoring import create_authoring_client
    from .options import parse_options, resolve_mutation_apply

    options = parse_options(flags)
    result = convert_all(create_authoring_client()[0], apply=resolve_mutation_apply(options, "procedures convert-run-bodies"))
    if options.get("json"):
        print(json.dumps({"ok": True, "command": "procedures convert-run-bodies", **result}, indent=2, sort_keys=True))
        return
    print(f"procedures\tconvert-run-bodies\t{result['status']}\t{result['runs']} runs\t{result['converted']} converted\t{result['filled']} given an empty body\t{result['already']} already done")
