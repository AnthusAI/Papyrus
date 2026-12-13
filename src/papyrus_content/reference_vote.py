"""A Reference keeps its latest vote on itself.

Messages come only from people, so a vote (an accept, reject, archive or reopen) is no longer a
``reference_curation`` Message with a ``comment`` relation. The Reference already holds the status, who set it,
when and the note (``curationStatus``, ``curationStatusUpdatedBy``, ``curationStatusUpdatedAt``,
``curationStatusReason``). The rest of a vote's details sit beside them:

* ``curationActorKind``: ``human``, ``agent``, ``cyclotron``, ``rule`` or ``catalog``. Only ``human`` ever trains the Cyclotron.
* ``curationReasonCode``, ``curationSectionId``, ``curationShareable``, ``curationDecisionRelationId``;
* ``curationDelegation``: the JSON ``{delegationId, relayedBy, instruction}`` of a delegated vote.

A Reference keeps only its latest vote; the history of earlier votes lives in the Cyclotron's feedback. A Reference no
one has voted on has no ``curationActorKind``. Readers use ``latest_vote``; writers spread ``vote_fields`` into their update.

**Whose vote is it?** Every reader that asks "did a person cast this vote?" (auto-accept's votes and delay, router feedback to the Cyclotron,
section and relevance training, idea signals, the priming export) asks ``vote_standing`` / ``is_person_vote`` here, and nowhere else. The answer
comes from the recorded actor kind, never from the display label in ``curationStatusUpdatedBy`` ("Ryan via an E2E agent", "Papyrus content CLI"
and "ChatGPT" say nothing about who decided):

* ``person``: ``curationActorKind`` is ``human`` (a signed-in person's own vote, including a vote an agent relayed under a delegation that
  person approved: the writer records those as ``human`` with ``curationDelegation``), or it is ``agent`` and ``curationDelegation`` records a
  named person's instruction (a ``delegationId`` the person granted, or ``onInstructionOf`` with the ``instruction`` or ``quote``).
* ``machine``: an ``agent`` with no recorded instruction, ``cyclotron``, ``rule`` or ``catalog``; a Reference no one voted on; or an old row
  whose label is one of the system's own machine actors (``auto:cyclotron``, ``auto:rule``, ``auto:linked``, the monitoring worker).
* ``unclassified``: an accepted or rejected Reference with no recorded actor kind and no machine actor label, or a kind this module does not
  know. Its decider is genuinely unknown, so it is left out of every count and reported as ``unclassified`` so it is never hidden.
  ``papyrus references backfill-vote-details`` (``reference_vote_backfill.py``) fills the kind from the old curation Message when there is one.
"""
from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

from .ids import hash_short, safe_id

HUMAN = "human"
AGENT = "agent"
CYCLOTRON = "cyclotron"
RULE = "rule"
RULE_ACTOR = "auto:rule"
CATALOG = "catalog"
ACTOR_KINDS = (HUMAN, AGENT, CYCLOTRON, RULE, CATALOG)
AUTO_ACTOR = "auto:cyclotron"       # the label automatic acceptance writes
LINKED_ACTOR = "auto:linked"        # a Reference a person linked to a Story, concept or another Reference (linked_reference_acceptance.py)
WORKER_ACTOR = "papyrus-monitoring-worker"   # the intake's own curation actor
MACHINE_ACTOR_LABELS = (AUTO_ACTOR, RULE_ACTOR, LINKED_ACTOR, WORKER_ACTOR)   # labels our own code writes: they identify a machine exactly, they are not free text
PERSON, MACHINE, UNCLASSIFIED = "person", "machine", "unclassified"
VOTE_STATUSES = ("accepted", "rejected")

ACTION_FOR_STATUS = {"accepted": "accept", "rejected": "reject", "archived": "archive", "pending": "reopen"}


def vote_fields(actor_kind: str, *, reason_code: str | None = None, section_id: str | None = None,
                shareable: bool | None = None, delegation: Mapping[str, Any] | None = None,
                decision_relation_id: str | None = None) -> dict[str, Any]:
    """The Reference fields a vote sets. Every field is always present, so a new vote clears what the last one carried."""
    if actor_kind not in ACTOR_KINDS:
        raise ValueError(f"A vote's actor kind must be one of {', '.join(ACTOR_KINDS)}, not {actor_kind!r}.")
    return {
        "curationActorKind": actor_kind,
        "curationReasonCode": (reason_code or "").strip() or None,
        "curationSectionId": (section_id or "").strip() or None,
        "curationShareable": shareable,
        "curationDelegation": json.dumps(dict(delegation), sort_keys=True) if delegation else None,
        "curationDecisionRelationId": (decision_relation_id or "").strip() or None,
    }


def _delegation_of(value: Any) -> dict[str, Any] | None:
    if isinstance(value, str) and value.strip():
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    return dict(value) if isinstance(value, Mapping) and value else None


def latest_vote(reference: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The Reference's latest vote, or None when no one has voted on it.

    ``id`` names the vote for idempotent hand-offs (the Cyclotron's review id): it changes only when the vote does.
    """
    if not reference or not str(reference.get("curationActorKind") or "").strip():
        return None
    status = str(reference.get("curationStatus") or "pending")
    lineage_id = str(reference.get("lineageId") or reference.get("id") or "")
    updated_at = str(reference.get("curationStatusUpdatedAt") or "")
    updated_by = str(reference.get("curationStatusUpdatedBy") or "")
    return {
        "id": f"vote-{safe_id(lineage_id)}-{hash_short([reference.get('id'), updated_at, status, updated_by])}",
        "actorKind": str(reference["curationActorKind"]),
        "authorLabel": updated_by or None,
        "createdAt": updated_at or None,
        "action": ACTION_FOR_STATUS.get(status, "reopen"),
        "curationStatus": status,
        "note": reference.get("curationStatusReason"),
        "reasonCode": reference.get("curationReasonCode") or None,
        "sectionId": reference.get("curationSectionId") or None,
        "shareable": reference.get("curationShareable"),
        "delegation": _delegation_of(reference.get("curationDelegation")),
        "decisionRelationId": reference.get("curationDecisionRelationId") or None,
    }


def _delegation_names_person(delegation: Mapping[str, Any] | None) -> bool:
    """A recorded instruction from a named person: a delegation they granted, or ``onInstructionOf`` with the instruction or their quote."""
    if not delegation:
        return False
    if str(delegation.get("delegationId") or "").strip():
        return True
    instruction = delegation.get("instruction")
    said = (instruction if isinstance(instruction, str) else "") or str(delegation.get("quote") or "")
    return bool(str(delegation.get("onInstructionOf") or "").strip() and said.strip())


def vote_standing(reference: Mapping[str, Any] | None) -> str:
    """``person``, ``machine`` or ``unclassified``: whose vote the Reference's latest vote is, from the recorded actor kind (see the module doc)."""
    if not reference:
        return MACHINE
    kind = str(reference.get("curationActorKind") or "").strip()
    if kind == HUMAN:
        return PERSON
    if kind == AGENT:
        return PERSON if _delegation_names_person(_delegation_of(reference.get("curationDelegation"))) else MACHINE
    if kind in ACTOR_KINDS:
        return MACHINE
    if kind:
        return UNCLASSIFIED   # a kind this code does not know
    if str(reference.get("curationStatus") or "pending") not in VOTE_STATUSES:
        return MACHINE   # no vote recorded: nobody touched it
    if str(reference.get("curationStatusUpdatedBy") or "").strip() in MACHINE_ACTOR_LABELS:
        return MACHINE
    return UNCLASSIFIED


def is_person_vote(reference: Mapping[str, Any] | None) -> bool:
    return vote_standing(reference) == PERSON


def person_of_vote(reference: Mapping[str, Any]) -> str:
    """Who the person is, for a vote ``is_person_vote`` accepted: the person a delegated agent acted for, else the recorded label."""
    delegation = _delegation_of(reference.get("curationDelegation")) or {}
    named = str(delegation.get("onInstructionOf") or "").strip() if str(reference.get("curationActorKind") or "") == AGENT else ""
    return named or str(reference.get("curationStatusUpdatedBy") or "").strip()


def tally_votes(references: Iterable[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], int]:
    """The References whose vote is a person's, and how many had a vote whose decider is unclassified (left out, never hidden)."""
    people, unclassified = [], 0
    for reference in references:
        standing = vote_standing(reference)
        if standing == PERSON:
            people.append(reference)
        elif standing == UNCLASSIFIED:
            unclassified += 1
    return people, unclassified
