"""Priming each site's hosted Cyclotron classifier with a rubric written from the site's own editorial texts.

Papyrus reads the site's mission, policies and section guidance, writes one rubric from them, and hands the lab only that rubric.
The policy text itself never leaves Papyrus. A rubric the lab has since improved from votes is never replaced: Cyclotron decides what a primed rubric does: it never
replaces a rubric a retrain wrote, and keeps the text only as a hint. One implementation serves every site; a site
contributes only its endpoint, corpus and classifier output. Nothing is sent unless a switch is on.
"""
from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Callable, Mapping, Sequence

from .cyclotron_machine_answers import CRITERIA_PENDING, CriteriaPending, OperationNotAvailable

SWITCH_ENVIRONMENT_VARIABLE = "PAPYRUS_PRIME_CYCLOTRON_RUBRIC"
SWITCH_ON_VALUES = ("1", "true", "on", "yes")
PRIME_RUBRIC_OPERATION = "primeRubric"
RUBRIC_ROW_PREFIX = "RUBRIC#"
MAXIMUM_RUBRIC_CHARACTERS = 200_000

SENT = "sent"
UNCHANGED = "unchanged"
NO_RUBRIC = "no_rubric"
LEARNED = "rubric_learned"
NOT_AVAILABLE = "not_available"
FAILED = "failed"
LAB_SETTLED_STATUSES = ("saved", "unchanged")
LAB_HINT_OUTCOME = "hint"


def rubric_row_sort_key(publication_id: str) -> str:
    return f"{RUBRIC_ROW_PREFIX}{publication_id}"


def priming_is_switched_on(environment: Mapping[str, str] | None = None) -> bool:
    value = (environment if environment is not None else os.environ).get(SWITCH_ENVIRONMENT_VARIABLE, "")
    return value.strip().lower() in SWITCH_ON_VALUES


def text_fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def doctrine_from_context(context_pack: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [{"kind": entry["kind"], "body": [paragraph.strip() for paragraph in re.split(r"\n\s*\n+", str(entry.get("text") or "")) if paragraph.strip()]}
            for entry in context_pack.get("entries") or []
            if entry.get("scope") == "publication" and entry.get("kind") in ("mission", "policy")]


def rubric_from_sources(*, doctrine: Sequence[Mapping[str, Any]], sections: Sequence[Mapping[str, Any]],
                        write: Callable[[str], str] | None = None) -> str:
    """The first rubric from the site's own texts, in classification terms only (purpose, rules, categories, reject when); ``write`` may turn
    that draft into a finished rubric. Empty when the site has no mission or policy. No newsroom word is added by Papyrus: only the site's own text varies."""
    labels = {"mission": "Purpose", "policy": "Rules"}
    parts = []
    for kind in ("mission", "policy"):
        lines = [line.strip() for entry in doctrine if entry.get("kind") == kind
                 for line in (entry.get("body") or []) if isinstance(line, str) and line.strip()]
        if lines:
            parts.append(labels[kind] + ":\n" + "\n".join(f"- {line}" for line in lines))
    if not parts:
        return ""
    category_blocks = [category_block(section) for section in sections if section.get("editorialMission") and section.get("editorialPolicy")]
    if category_blocks:
        parts.append("Categories:\n\n" + "\n\n".join(category_blocks))
    draft = "\n\n".join(parts)
    return (write(draft) if write is not None else draft).strip()


def category_block(section: Mapping[str, Any]) -> str:
    lines = [f"Category: {section['title']}", f"Purpose: {section['editorialMission']}", f"Rules: {section['editorialPolicy']}"]
    if section.get("assignmentGuidance"):
        lines.append(f"Guidance: {section['assignmentGuidance']}")
    if section.get("killCriteria"):
        lines.append(f"Reject when: {section['killCriteria']}")
    return "\n".join(lines)


def prime_rubric_request_body(contract_version: str, output: str, rubric: str) -> dict[str, Any]:
    identity = "\n".join((PRIME_RUBRIC_OPERATION, output, text_fingerprint(rubric)))
    return {"contractVersion": contract_version, "operation": PRIME_RUBRIC_OPERATION,
            "requestId": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
            "payload": {"output": output, "rubric": rubric}}


def prime_rubric_for_publication(*, publication: Mapping[str, Any], rubric: str, stored_row: Mapping[str, Any] | None,
                                 send: Callable[[dict[str, Any]], Mapping[str, Any]], contract_version: str,
                                 sent_at: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The outcome for one publication and the row to store (None to store nothing). Cyclotron decides whether the text fills,
    replaces, is kept as a hint or is already primed; Papyrus only sends the same request again until an answer settles it."""
    output = publication["output"]
    if not rubric:
        return {"state": NO_RUBRIC}, None
    new_fingerprint = text_fingerprint(rubric)
    stored_for_output = stored_row if (stored_row or {}).get("output") == output else None
    if stored_for_output and stored_for_output.get("primedFingerprint") == new_fingerprint:
        return {"state": UNCHANGED}, None
    if len(rubric) > MAXIMUM_RUBRIC_CHARACTERS:
        failure = f"rubric is {len(rubric)} characters; Cyclotron accepts at most {MAXIMUM_RUBRIC_CHARACTERS}, so it was not sent"
        return {"state": FAILED, "reason": failure}, {**(stored_row or {}), "output": output, "lastFailure": failure, "lastFailureAt": sent_at}
    try:
        answer = send(prime_rubric_request_body(contract_version, output, rubric))
    except OperationNotAvailable:
        return {"state": NOT_AVAILABLE}, None
    except CriteriaPending:
        return {"state": CRITERIA_PENDING}, None
    except Exception as error:
        failure = f"{type(error).__name__}: {error}"[:300]
        return {"state": FAILED, "reason": failure}, {**(stored_row or {}), "output": output, "lastFailure": failure, "lastFailureAt": sent_at}
    lab_status, lab_outcome = answer.get("status"), answer.get("outcome")
    if lab_status not in LAB_SETTLED_STATUSES:
        failure = f"Cyclotron answered with an unknown status {lab_status!r}"
        return {"state": FAILED, "reason": failure}, {**(stored_row or {}), "output": output, "lastFailure": failure, "lastFailureAt": sent_at}
    row = {"output": output, "primedFingerprint": new_fingerprint, "sentAt": sent_at, "revision": answer.get("revision"),
           "labStatus": lab_status, "labOutcome": lab_outcome, "liveDecisionsChanged": answer.get("liveDecisionsChanged")}
    if lab_outcome == LAB_HINT_OUTCOME:
        return {"state": LEARNED, "revision": answer.get("revision"), "labStatus": lab_status, "labOutcome": lab_outcome}, row
    state = UNCHANGED if lab_status == "unchanged" else SENT
    return {"state": state, "revision": answer.get("revision"), "labStatus": lab_status, "labOutcome": lab_outcome}, row
