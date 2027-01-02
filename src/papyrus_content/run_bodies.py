"""A run's bodies live in S3, not in the catalog (PPY-8b131e, slice A4 of docs/design/always-on-agents-architecture.md).

`ProcedureRun` is a catalog row: keys and short summaries. What a run was given and what it made (its input, its normalized input, its output and its error) can
be whole documents, and text does not belong in DynamoDB. One run has one attachment, a `ModelAttachment` of owner kind `procedureRun` and role `run_body`: a JSON
file holding those four, each present or null. This module is the one place that writes and reads it.

Reading a run whose attachment is missing raises `RunBodyMissing` and says which run: it never returns an empty body in its place.
"""
from __future__ import annotations

import json
from typing import Any

from .model_attachments import build_model_payload_attachment, download_attachment_buffer, upload_attachment_body

OWNER_KIND = "procedureRun"
ROLE = "run_body"
SORT_KEY = "body"
FILENAME = "run-body.json"
BODY_FIELDS = ("input", "normalizedInput", "output", "error")
ATTACHMENTS_BY_OWNER_INDEX = "modelAttachmentsByOwnerRoleAndSortKey"


class RunBodyMissing(LookupError):
    """A run whose body attachment does not exist (or is not ready)."""


def body_of(fields: dict[str, Any]) -> dict[str, Any]:
    """The four bodies from whatever the caller holds: a field that is absent is stored as null."""
    unknown = sorted(set(fields) - set(BODY_FIELDS))
    if unknown:
        raise ValueError(f"a run body holds {', '.join(BODY_FIELDS)}; not {', '.join(unknown)}")
    return {name: fields.get(name) for name in BODY_FIELDS}


def write_run_body(client, run_id: str, fields: dict[str, Any], *, now: str) -> dict[str, Any]:
    """Store the run's bodies as its one attachment, replacing the earlier body of the same run (the attachment's id is made from the run's id)."""
    content = json.dumps(body_of(fields), sort_keys=True, separators=(",", ":"), default=str)
    built = build_model_payload_attachment({
        "ownerKind": OWNER_KIND, "ownerId": run_id, "ownerLineageId": run_id, "role": ROLE, "sortKey": SORT_KEY, "filename": FILENAME,
        "mediaType": "application/json", "content": content, "status": "active", "now": now})
    return upload_attachment_body(client, built["attachment"], built["body"])


def update_run_body(client, run_id: str, fields: dict[str, Any], *, now: str) -> dict[str, Any]:
    """Stores the bodies given and keeps the ones not given: a run is started with its input and finished with its output or error. A run with no body yet starts from an empty one."""
    unknown = sorted(set(fields) - set(BODY_FIELDS))
    if unknown:
        raise ValueError(f"a run body holds {', '.join(BODY_FIELDS)}; not {', '.join(unknown)}")
    try:
        current = read_run_body(client, run_id)
    except RunBodyMissing:
        current = body_of({})
    return write_run_body(client, run_id, {**current, **fields}, now=now)


def with_body(client, run: dict[str, Any]) -> dict[str, Any]:
    """The run's row with its four bodies read from its stored body (the row holds none). A run with no stored body raises `RunBodyMissing`."""
    return {**run, **read_run_body(client, run["id"])}


def with_body_or_note(client, run: dict[str, Any], attachments: list[dict[str, Any]] | None = None, slots: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """For a list of runs, where one run with no stored body must not hide the rest: that run carries `bodyMissing`, the plain words, and empty bodies.
    ``attachments`` are the run's attachments when the caller listed them for many runs at once."""
    try:
        return {**run, **body_from_attachments(client, run["id"], attachments, slots)} if attachments is not None else with_body(client, run)
    except RunBodyMissing as error:
        return {**run, **body_of({}), "bodyMissing": str(error)}


def read_run_body(client, run_id: str) -> dict[str, Any]:
    return body_from_attachments(client, run_id, client.list_by_index(ATTACHMENTS_BY_OWNER_INDEX, run_id, limit=100))


def body_attachment(attachments: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The run's active stored-body attachment among those listed for it."""
    return next((attachment for attachment in attachments
                 if attachment.get("ownerKind") == OWNER_KIND and attachment.get("role") == ROLE and attachment.get("status") == "active"), None)


def body_from_attachments(client, run_id: str, attachments: list[dict[str, Any]], slots: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """The run's stored body, from the attachments already listed for it (``read_run_body`` lists them one run at a time; a history lists many runs' together)."""
    found = body_attachment(attachments)
    if found is None:
        raise RunBodyMissing(f"run {run_id} has no stored body: its {ROLE} attachment does not exist")
    slot = (slots or {}).get(found["id"])
    buffer = download_attachment_buffer(client, found, **({"slot": slot} if slot else {}))
    if buffer is None:
        raise RunBodyMissing(f"run {run_id} has no stored body: its {ROLE} attachment holds no file")
    return body_of(json.loads(buffer.decode("utf-8")))
