"""The signed-in editor inbox. Never stores a captured post or makes an X request."""
from __future__ import annotations

import re

from ..opportunities import PilotError, Reference, ids_and_text, rank_captured_conversations
from .opportunity_decisions import ReviewDecision
from .x_account import AnnouncementError


def accepted_reference(lookup, tenant: str, reference_id: object) -> dict:
    if not isinstance(reference_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:#-]{1,256}", reference_id):
        raise AnnouncementError("opportunity_reference_unavailable", "Choose an exact accepted Reference version from this site.")
    row = lookup(reference_id)
    # This lane is only configured for dedicated sites. Legacy rows in those
    # physically separate tables need not carry a tenant tag; foreign tags never pass.
    if (not row or row.get("tenantId") not in (None, "", tenant)
            or row.get("versionState") != "current" or row.get("curationStatus") != "accepted"):
        raise AnnouncementError("opportunity_reference_unavailable", "Choose an exact accepted Reference version from this site.")
    return row


def parse_brief(raw, query, lookup, tenant):
    if not isinstance(raw, dict) or set(raw) != {"referenceId", "keywords", "evidence", "contribution"}:
        raise AnnouncementError("opportunity_invalid_brief", "Provide a Reference, search phrases, supporting passage and draft contribution.")
    terms = raw["keywords"]
    if (not isinstance(terms, list) or not 1 <= len(terms) <= 8
            or any(not isinstance(t, str) or not 2 <= len(t.strip()) <= 80 for t in terms)
            or any(not isinstance(raw[key], str) or not 1 <= len(raw[key].strip()) <= bound
                   for key, bound in (("evidence", 500), ("contribution", 1000)))):
        raise AnnouncementError("opportunity_invalid_brief", "Use up to eight phrases, a short passage and a short contribution.")
    row = accepted_reference(lookup, tenant, raw["referenceId"])
    try:
        ref = Reference.parse({"title": row.get("title"), "url": row.get("sourceUri"), "query": query,
                               "keywords": terms, "evidence": raw["evidence"], "contribution": raw["contribution"]})
    except PilotError:
        raise AnnouncementError("opportunity_invalid_brief", "The Reference needs a title and public HTTPS source URL.") from None
    return raw["referenceId"], ref


def rank(result, brief, decisions):
    reference_id, ref = brief
    page = result["capture"][ref.query]
    rows = page["data"]
    threads = {post[1] for row in rows if (post := ids_and_text(row)) and row.get("conversation_id")}
    decided = {thread for thread in threads if decisions.get(thread) is not None}
    suggestions = rank_captured_conversations([((ref,), rows, page["meta"]["more_available"])],
                                              candidate_limit=1, decided_conversations=decided)
    if not suggestions:
        return None
    return {**suggestions[0], "reference_id": reference_id}


def binding(candidate):
    return {key: candidate[key] for key in ("reference_id", "conversation_id", "target_post_id")} if candidate else None


def decide(payload, subject, runs, decisions, lookup):
    try:
        verdict = ReviewDecision(**payload)
    except (TypeError, ValueError):
        raise AnnouncementError("opportunity_invalid_decision", "Use an exact suggestion and a valid save or dismissal.") from None
    # A retry may confirm a recorded decision only for its own actor and exact
    # payload; still require a bound, unexpired run before any write path.
    if runs.candidate_binding(verdict.run_id, subject) != binding(payload):
        raise AnnouncementError("opportunity_unverified_target", "This suggestion does not match a current search run of yours.")
    accepted_reference(lookup, runs.tenant_id, verdict.reference_id)
    recorded = decisions.record(verdict, subject)
    return {"ok": True, "outcome": recorded.outcome, "decision": recorded.decision}
