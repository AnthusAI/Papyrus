"""Dismissing an editorial finding with a reason, and the open findings that keep the copy-edit step from closing.

A saved version's stored check lists findings. The copy-edit step closes only when every finding that asks for a decision (a violation or a
review finding of warning or error severity) is gone from the version's text or has been dismissed with a reason. A dismissal is recorded on
the checked version's own metadata, so it belongs to that text: a later version has to be checked, and its findings dismissed, again.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from .item_front_matter import metadata_to_change

DISMISSALS_METADATA_KEY = "findingDismissals"
DECISION_STATUSES = ("violation", "review")
MAX_REASON_CHARACTERS = 1000
MAX_FLAGS_LISTED = 12


def metadata_of(version: Mapping[str, Any]) -> dict[str, Any]:
    raw = version.get("metadata")
    return json.loads(raw or "{}") if isinstance(raw, str) else dict(raw or {})


def dismissals_of(metadata: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    recorded = (metadata or {}).get(DISMISSALS_METADATA_KEY)
    return dict(recorded) if isinstance(recorded, dict) else {}


def needs_decision(finding: Mapping[str, Any]) -> bool:
    return finding.get("status") in DECISION_STATUSES and finding.get("severity") != "info"


def open_findings(run: Mapping[str, Any] | None, metadata: Mapping[str, Any]) -> list[dict[str, Any]]:
    dismissed = dismissals_of(metadata)
    return [finding for finding in (run or {}).get("findings") or [] if needs_decision(finding) and finding.get("id") not in dismissed]


def describe_open_findings(findings: list[dict[str, Any]], item_id: str) -> str:
    lines = []
    for finding in findings[:MAX_FLAGS_LISTED]:
        excerpt = " ".join(str(finding.get("excerpt") or "").split())
        quoted = f" \"{excerpt[:80]}{'…' if len(excerpt) > 80 else ''}\"" if excerpt else ""
        lines.append(f"{finding.get('id')} ({finding.get('policyId')}, {finding.get('severity')}){quoted}")
    more = f"; and {len(findings) - MAX_FLAGS_LISTED} more" if len(findings) > MAX_FLAGS_LISTED else ""
    return (
        f"{len(findings)} open flag{'s' if len(findings) != 1 else ''}: " + "; ".join(lines) + more
        + f". Fix the text and check the new version, or dismiss each with a reason: papyrus guidelines findings dismiss {item_id} --finding-id <id> --reason <why>."
    )


def dismiss_finding(client: Any, run: Mapping[str, Any] | None, version: Mapping[str, Any], *, finding_id: str, reason: str, by: str, kind: str, at: str) -> dict[str, Any]:
    reason = " ".join((reason or "").split())
    if not reason:
        raise ValueError("A dismissal needs a reason: say why the text is right as it stands.")
    if len(reason) > MAX_REASON_CHARACTERS:
        raise ValueError(f"The reason is longer than {MAX_REASON_CHARACTERS} characters.")
    if run is None:
        raise ValueError(f"Version {version['id']} has no stored check yet: run papyrus guidelines versions check {version['id']} first.")
    finding = next((candidate for candidate in run.get("findings") or [] if candidate.get("id") == finding_id), None)
    if finding is None:
        raise ValueError(f"No finding {finding_id} in the stored check of {version['id']}.")
    if not needs_decision(finding):
        raise ValueError(f"Finding {finding_id} asks for no decision, so there is nothing to dismiss.")
    from .record_helpers import to_aws_json

    stored = client.get_record("Item", version["id"]) or version
    metadata = metadata_to_change(stored)
    dismissals = dismissals_of(metadata)
    dismissals[finding_id] = {"reason": reason, "by": by, "actorKind": kind, "at": at, "policyId": finding.get("policyId")}
    metadata[DISMISSALS_METADATA_KEY] = dismissals
    client.update_record("Item", {"id": version["id"], "metadata": to_aws_json(metadata)})
    remaining = open_findings(run, metadata)
    return {"itemId": version["id"], "findingId": finding_id, "dismissed": True, "reason": reason, "openFlags": len(remaining), "open": [item.get("id") for item in remaining]}
