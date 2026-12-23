"""A Reference keeps its latest vote on itself.

Messages come only from people, so a vote (an accept, reject, archive or reopen) is no longer a
``reference_curation`` Message with a ``comment`` relation. The Reference already holds the status, who set it,
when and the note (``curationStatus``, ``curationStatusUpdatedBy``, ``curationStatusUpdatedAt``,
``curationStatusReason``). The rest of a vote's details sit beside them:

* ``curationActorKind``: ``human``, ``agent``, ``cyclotron``, ``rule`` or ``catalog``. ``human`` and ``agent`` votes train the Cyclotron; ``cyclotron``, ``rule`` and ``catalog`` never do.
* ``curationReasonCode``, ``curationSectionId``, ``curationShareable``, ``curationDecisionRelationId``;
* ``curationNeighbours``: the JSON of the neighbourhood when a person accepted or rejected (``reference_neighbours.vote_neighbour_numbers`` plus the Cyclotron's
  confidence at that moment), written by the site function as it records the vote, or ``available: false`` with the reason. a vote that is not a person's accept or reject clears it;
* ``curationDelegation``: the JSON ``{delegationId, relayedBy, instruction}`` of a delegated vote, or ``{onInstructionOf, instruction, relayedBy}`` of a vote whose agent
  recorded who asked for it (``references approve|reject|set-rating --on-instruction-of --quote``).

A Reference keeps only its latest vote; the history of earlier votes lives in the Cyclotron's feedback. A Reference no
one has voted on has no ``curationActorKind``. Readers use ``latest_vote``; writers spread ``vote_fields`` into their update.

**Whose vote is it?** Every reader that asks "did a person cast this vote?" (auto-accept's votes and delay, router feedback to the Cyclotron,
section and relevance training, idea signals, the priming export) asks ``vote_standing`` / ``is_person_vote`` here, and nowhere else. The answer
comes from the recorded actor kind, never from the display label in ``curationStatusUpdatedBy`` ("Ryan via an E2E agent", "Papyrus content CLI"
and "ChatGPT" say nothing about who decided):

* ``person``: ``curationActorKind`` is ``human`` (a signed-in person's own vote, including a vote an agent relayed under a delegation that
  person approved: the writer records those as ``human`` with ``curationDelegation``), or it is ``agent``. An agent's accept or reject counts as a label
  whether or not a named person's instruction is recorded (Ryan, 2026-12-23: Papyrus is agent-first; rejecting an agent's label for being an agent's is
  contrary to it). The record keeps the actor kind truthful (``agent``), so a reader can sample people's labels first: ``is_agent_vote`` says which.
* ``machine``: ``cyclotron``, ``rule`` or ``catalog``; a Reference no one voted on; or an old row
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
                decision_relation_id: str | None = None, neighbours: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The Reference fields a vote sets. Every field is always present, so a new vote clears what the last one carried (a machine's vote records no neighbourhood)."""
    if actor_kind not in ACTOR_KINDS:
        raise ValueError(f"A vote's actor kind must be one of {', '.join(ACTOR_KINDS)}, not {actor_kind!r}.")
    return {
        "curationActorKind": actor_kind,
        "curationReasonCode": (reason_code or "").strip() or None,
        "curationSectionId": (section_id or "").strip() or None,
        "curationShareable": shareable,
        "curationDelegation": json.dumps(dict(delegation), sort_keys=True) if delegation else None,
        "curationDecisionRelationId": (decision_relation_id or "").strip() or None,
        "curationNeighbours": json.dumps(dict(neighbours), sort_keys=True) if neighbours else None,
    }


def _delegation_of(value: Any) -> dict[str, Any] | None:
    """The stored JSON object. Papyrus 6.45.0 saved an agent's delegation as JSON text inside JSON text, so both forms are read."""
    while isinstance(value, str) and value.strip():
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    return dict(value) if isinstance(value, Mapping) and value else None


def _neighbours_of(value: Any) -> dict[str, Any] | None:
    return _delegation_of(value)   # the same stored shape: a JSON object in a string, or nothing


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
        "neighbours": _neighbours_of(reference.get("curationNeighbours")),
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
        if str(reference.get("curationStatusUpdatedBy") or "").strip() in MACHINE_ACTOR_LABELS:
            return MACHINE   # our own code's labels (the monitoring worker, auto-accept, linked acceptance) are the system's output, whatever kind was recorded with them
        return PERSON   # an agent acts for the people it works for (Ryan 2026-12-23): its accept or reject is a label, with or without a recorded instruction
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
    """Whether the latest vote is a label that counts: a person's, or an agent's. The name is older than the rule; ``is_agent_vote`` tells the two apart."""
    return vote_standing(reference) == PERSON


def is_agent_vote(reference: Mapping[str, Any] | None) -> bool:
    """Whether a counted vote was cast by an agent (with or without a named person's instruction): the kind a reader samples after people's own."""
    return is_person_vote(reference) and str((reference or {}).get("curationActorKind") or "").strip() == AGENT


AUTOMATIC_KINDS = (CYCLOTRON, RULE)
AUTOMATIC_LABELS = {AUTO_ACTOR: CYCLOTRON, RULE_ACTOR: RULE}   # an old row with no recorded kind whose label is one of the router's own


def acceptance_of(reference: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Who accepted an accepted Reference, in the words every output shares (``references show`` and ``list``, over the command line and MCP). None unless it stands accepted.

    ``decider`` is ``automatic`` (the Cyclotron's confidence or a monitor's fixed rule, named by ``automaticBy``: ``cyclotron`` or ``rule``), ``person`` (a person's own
    vote, or an agent's on a named person's recorded instruction: ``viaAgent`` is true then), ``agent`` (an agent's own), ``catalog`` (a trusted import) or ``unrecorded``
    (no actor kind was recorded and the label is not one of the system's own). It comes from the recorded actor kind, never from guessing at a display label; the label
    is read only where the old row has no kind and the label is exactly one the router writes (``AUTOMATIC_LABELS``)."""
    if not reference or str(reference.get("curationStatus") or "") != "accepted":
        return None
    kind = str(reference.get("curationActorKind") or "").strip()
    label = str(reference.get("curationStatusUpdatedBy") or "").strip() or None
    answer: dict[str, Any] = {"decider": "unrecorded", "actorKind": kind or None, "by": label, "at": reference.get("curationStatusUpdatedAt") or None}
    standing = vote_standing(reference)
    if kind in AUTOMATIC_KINDS or (not kind and label in AUTOMATIC_LABELS):
        answer.update(decider="automatic", automaticBy=kind or AUTOMATIC_LABELS[label or ""])
    elif kind == AGENT and not _delegation_names_person(_delegation_of(reference.get("curationDelegation"))):
        answer.update(decider=AGENT)   # an agent's own vote: a label that counts, and the record says an agent cast it
    elif standing == PERSON:
        answer.update(decider="person", viaAgent=kind == AGENT, onInstructionOf=person_of_vote(reference) if kind == AGENT else None)
    elif kind == CATALOG:
        answer.update(decider=kind)
    return answer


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
