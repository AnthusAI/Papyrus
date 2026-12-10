"""The newsroom write hold: one Deny statement in every table and bucket policy of a backend, and the one plain message that says what it means.

The statements are the single source of truth for the hold, so there is no second flag that can drift. Their Sid is ``PapyrusNewsroomHold`` followed by the UTC
moment the hold started (``20261210T153000Z``); that moment is the "since" every message and banner shows. Everything here is pure: the AWS calls that read and
write the policies are in ``newsroom_hold_aws.py``, and the content-actions function uses the same helpers to answer the console banner.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

HOLD_SID_PREFIX = "PapyrusNewsroomHold"
HOLD_SID_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
POLICY_VERSION = "2012-10-17"

TABLE_DENIED_ACTIONS = (
    "dynamodb:PutItem",
    "dynamodb:UpdateItem",
    "dynamodb:DeleteItem",
    "dynamodb:BatchWriteItem",
    "dynamodb:PartiQLInsert",
    "dynamodb:PartiQLUpdate",
    "dynamodb:PartiQLDelete",
)
BUCKET_DENIED_ACTIONS = (
    "s3:PutObject",
    "s3:DeleteObject",
    "s3:DeleteObjectVersion",
    "s3:PutObjectTagging",
)

HOLD_MESSAGE_WITH_TIME = "This newsroom is on hold for a move since {since}. Reading works; saving is refused until the hold is lifted."
HOLD_MESSAGE_WITHOUT_TIME = "This newsroom is on hold for a move. Reading works; saving is refused until the hold is lifted."
MONITOR_HOLD_NOTE = "A monitor delivery during the hold is refused and tried again after the hold is lifted."

HOLD_MESSAGE_OPENING = "This newsroom is on hold for a move"
_HOLD_REFUSAL_PATTERN = re.compile(r"explicit deny in a resource-based policy", re.IGNORECASE)
_HOLD_REFUSAL_ACTION_PATTERN = re.compile(r"\b(?:dynamodb|s3):[A-Za-z]+", re.IGNORECASE)


def hold_statement_id(moment: datetime) -> str:
    return HOLD_SID_PREFIX + moment.astimezone(timezone.utc).strftime(HOLD_SID_TIME_FORMAT)


def hold_since_from_statement_id(statement_id: str) -> datetime | None:
    if not statement_id.startswith(HOLD_SID_PREFIX):
        return None
    try:
        return datetime.strptime(statement_id[len(HOLD_SID_PREFIX):], HOLD_SID_TIME_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def is_hold_statement(statement: Any) -> bool:
    return isinstance(statement, dict) and str(statement.get("Sid") or "").startswith(HOLD_SID_PREFIX)


def policy_statements(policy: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not policy:
        return []
    statements = policy.get("Statement") or []
    return list(statements) if isinstance(statements, list) else [statements]


def parse_policy_document(text: str) -> dict[str, Any]:
    return json.loads(text)


def table_hold_statement(statement_id: str, table_arn: str) -> dict[str, Any]:
    return {"Sid": statement_id, "Effect": "Deny", "Principal": "*", "Action": list(TABLE_DENIED_ACTIONS), "Resource": table_arn}


def bucket_hold_statement(statement_id: str, bucket_arn: str) -> dict[str, Any]:
    return {"Sid": statement_id, "Effect": "Deny", "Principal": "*", "Action": list(BUCKET_DENIED_ACTIONS), "Resource": f"{bucket_arn}/*"}


def with_hold_statement(policy: dict[str, Any] | None, statement: dict[str, Any]) -> dict[str, Any]:
    """The policy with ``statement`` added and every statement it already had kept as it was. A policy that already holds the newsroom is returned unchanged."""
    existing = policy_statements(policy)
    if is_held(policy):
        return policy or {}
    merged = dict(policy) if policy else {"Version": POLICY_VERSION}
    merged["Statement"] = [*existing, statement]
    return merged


def without_hold_statements(policy: dict[str, Any] | None) -> dict[str, Any] | None:
    """The policy without the hold statements, or None when nothing else is left (a table policy cannot be empty, so the caller deletes it)."""
    remaining = [entry for entry in policy_statements(policy) if not is_hold_statement(entry)]
    if not remaining:
        return None
    kept = dict(policy or {})
    kept["Statement"] = remaining
    return kept


def is_held(policy: dict[str, Any] | None) -> bool:
    return any(is_hold_statement(entry) for entry in policy_statements(policy))


def hold_since(policy: dict[str, Any] | None) -> datetime | None:
    """The earliest moment a hold statement in the policy names, or None when it holds none (or names no moment)."""
    moments = [moment for entry in policy_statements(policy) if is_hold_statement(entry) and (moment := hold_since_from_statement_id(str(entry["Sid"]))) is not None]
    return min(moments) if moments else None


def format_since(since: datetime) -> str:
    return since.astimezone().strftime("%Y-%m-%d %H:%M %Z").strip()


def hold_message(since: datetime | None = None) -> str:
    if since is None:
        return HOLD_MESSAGE_WITHOUT_TIME
    return HOLD_MESSAGE_WITH_TIME.format(since=format_since(since))


def is_hold_refusal(text: str) -> bool:
    """True for the text of a refused write that a hold causes: a DynamoDB or S3 action refused by an explicit deny in a resource-based policy, as AppSync and boto3 report it, or the plain message itself."""
    return HOLD_MESSAGE_OPENING in text or bool(_HOLD_REFUSAL_PATTERN.search(text) and _HOLD_REFUSAL_ACTION_PATTERN.search(text))


def hold_refusal_message(text: str, since: datetime | None = None) -> str | None:
    """The plain message for a refused write, or None. A refusal that was already turned into the message (by the GraphQL client) is returned as it is, with its time."""
    if HOLD_MESSAGE_OPENING in text:
        return text[text.index(HOLD_MESSAGE_OPENING):]
    return hold_message(since) if is_hold_refusal(text) else None
