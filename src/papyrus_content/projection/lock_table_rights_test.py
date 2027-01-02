"""Every DynamoDB call the projection code makes on the shared lock table must be a right its Lambda role has.

A call the role cannot make fails at run time with AccessDenied, after every test with a stand-in table has passed (the freshness check of Dec 26 stopped on a scan).
The role's rights are read from amplify/publication/projection-lease.ts."""
from __future__ import annotations

import re
from pathlib import Path

PROJECTION_PACKAGE = Path(__file__).resolve().parent
LEASE_RIGHTS_SOURCE = Path(__file__).resolve().parents[3] / "amplify" / "publication" / "projection-lease.ts"
TABLE_CALL_PATTERN = re.compile(r"self\.table\.([a-z_]+)\(")
ACTION_BY_CALL = {
    "get_item": "dynamodb:GetItem", "put_item": "dynamodb:PutItem", "update_item": "dynamodb:UpdateItem", "delete_item": "dynamodb:DeleteItem",
    "scan": "dynamodb:Scan", "query": "dynamodb:Query", "batch_get_item": "dynamodb:BatchGetItem", "batch_write_item": "dynamodb:BatchWriteItem",
}


def actions_the_role_may_take() -> set[str]:
    source = LEASE_RIGHTS_SOURCE.read_text(encoding="utf-8")
    statement = re.search(r"PROJECTION_LOCK_TABLE_ACTIONS\s*=\s*\[([^\]]*)\]", source)
    return set(re.findall(r"\"(dynamodb:[A-Za-z]+)\"", statement.group(1)))


def table_calls_made_by_the_projection_code() -> dict[str, set[str]]:
    calls: dict[str, set[str]] = {}
    for path in sorted(PROJECTION_PACKAGE.glob("*.py")):
        if path.name.endswith("_test.py"):
            continue
        for name in TABLE_CALL_PATTERN.findall(path.read_text(encoding="utf-8")):
            calls.setdefault(name, set()).add(path.name)
    return calls


def test_every_call_on_the_lock_table_is_a_right_of_the_role():
    granted = actions_the_role_may_take()
    missing = {name: sorted(files) for name, files in table_calls_made_by_the_projection_code().items() if ACTION_BY_CALL.get(name, name) not in granted}
    assert not missing, f"calls on the lock table that the content-actions role may not make (granted: {sorted(granted)}): {missing}"


def test_the_scan_that_looks_for_lost_deferred_tasks_is_granted():
    assert "dynamodb:Scan" in actions_the_role_may_take()
