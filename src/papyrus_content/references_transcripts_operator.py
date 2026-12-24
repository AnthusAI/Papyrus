"""The operator lane of `papyrus references capture-transcripts --operator`: the site's AWS credentials instead of a signed-in session.

Kept apart from `references_transcripts` so that module stays free of any AWS client; it imports this one only when `--operator` is named. The text is
stored directly with the same function the capture action calls, so a deploy of the action is not needed first.
"""
from __future__ import annotations

from typing import Any

from .graphql_authoring import create_authoring_client
from .reference_curation_store import apply_editor_correction, find_reference

OPERATOR_COMMAND = "papyrus references capture-transcripts --operator"


def operator_client() -> Any:
    return create_authoring_client()[0]


def store_directly(client: Any, row: dict[str, Any], payload: dict[str, Any]) -> None:
    reference = find_reference(client, row["id"])
    if "captureReason" in payload:
        apply_editor_correction(client, reference, editor=OPERATOR_COMMAND, capture_reason=payload["captureReason"])
        return
    apply_editor_correction(client, reference, editor="", text=payload["text"], note=payload.get("note") or "",
                            machine_origin=payload["origin"], run_by=OPERATOR_COMMAND)
