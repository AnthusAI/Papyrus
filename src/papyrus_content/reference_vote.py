"""A Reference keeps its latest vote on itself.

Messages come only from people, so a vote (an accept, reject, archive or reopen) is no longer a
``reference_curation`` Message with a ``comment`` relation. The Reference already holds the status, who set it,
when and the note (``curationStatus``, ``curationStatusUpdatedBy``, ``curationStatusUpdatedAt``,
``curationStatusReason``). The rest of a vote's details sit beside them:

* ``curationActorKind``: ``human``, ``agent``, ``cyclotron``, ``rule`` or ``catalog``. Only ``human`` ever trains the Cyclotron.
* ``curationReasonCode``, ``curationSectionId``, ``curationShareable``, ``curationDecisionRelationId``;
* ``curationNeighbours``: the JSON of the neighbourhood when a person accepted or rejected (``reference_neighbours.vote_neighbour_numbers`` plus the Cyclotron's
  confidence at that moment), written by the site function as it records the vote, or ``available: false`` with the reason. a vote that is not a person's accept or reject clears it;
* ``curationDelegation``: the JSON ``{delegationId, relayedBy, instruction}`` of a delegated vote, or ``{onInstructionOf, instruction, relayedBy}`` of a vote whose agent
  recorded who asked for it (``references approve|reject|set-rating --on-instruction-of --quote``), or ``{signedInAs, signedInLabel, relayedBy}`` of a vote an
  agent cast in a person's own signed-in session (the hosted tools under that person's sign-in).

A Reference keeps only its latest vote; the history of earlier votes lives in the Cyclotron's feedback. A Reference no
one has voted on has no ``curationActorKind``. Readers use ``latest_vote``; writers spread ``vote_fields`` into their update.

**Whose vote is it?** Every reader that asks "did a person cast this vote?" (auto-accept's votes and delay, router feedback to the Cyclotron,
section and relevance training, idea signals, the priming export) asks ``vote_standing`` / ``is_person_vote`` here, and nowhere else. The answer
comes from the recorded actor kind, never from the display label in ``curationStatusUpdatedBy`` ("Ryan via an E2E agent", "Papyrus content CLI"
and "ChatGPT" say nothing about who decided):

* ``person``: ``curationActorKind`` is ``human`` (a signed-in person's own vote, including a vote an agent relayed under a delegation that
  person approved: the writer records those as ``human`` with ``curationDelegation``), or it is ``agent`` and ``curationDelegation`` records a
  named person's instruction (a ``delegationId`` the person granted, or ``onInstructionOf`` with the ``instruction`` or ``quote``), or the agent
  cast it in a person's own signed-in session. An agent working under a person's sign-in decides for that person (Ryan, 2026-12-23: those votes are
  valid votes). The site records that session as ``signedInAs``; a vote recorded before it did is recognised by the label the site itself writes for
  such a vote, ``<person> via signed-in`` or ``<person> via signed-in (<agent>)`` (``SIGNED_IN_AGENT_LABEL``), and never by any other name.
* ``machine``: an ``agent`` with no recorded instruction and no person's session, ``cyclotron``, ``rule`` or ``catalog``; a Reference no one voted on; or an old row
  whose label is one of the system's own machine actors (``auto:cyclotron``, ``auto:rule``, ``auto:linked``, the monitoring worker).
* ``unclassified``: an accepted or rejected Reference with no recorded actor kind and no machine actor label, or a kind this module does not
  know. Its decider is genuinely unknown, so it is left out of every count and reported as ``unclassified`` so it is never hidden.
  ``papyrus references backfill-vote-details`` (``reference_vote_backfill.py``) fills the kind from the old curation Message when there is one.
"""
from __future__ import annotations

import json
import re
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
SIGNED_IN_AGENT_LABEL = re.compile(r"^(?P<person>\S.*?) via signed-in(?: \((?P<agent>[^()]*)\))?$")   # the site's own note for a vote cast in a person's signed-in session (category-action withViaNote)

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
    if isinstance(value, str) and value.strip():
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
    """A recorded instruction from a named person: a delegation they granted, ``onInstructionOf`` with the instruction or their quote, or the person whose signed-in session it was cast in."""
    if not delegation:
        return False
    if str(delegation.get("delegationId") or "").strip() or str(delegation.get("signedInAs") or "").strip():
        return True
    instruction = delegation.get("instruction")
    said = (instruction if isinstance(instruction, str) else "") or str(delegation.get("quote") or "")
    return bool(str(delegation.get("onInstructionOf") or "").strip() and said.strip())


def _person_whose_session_the_label_names(reference: Mapping[str, Any]) -> str:
    match = SIGNED_IN_AGENT_LABEL.match(str(reference.get("curationStatusUpdatedBy") or "").strip())
    return match.group("person").strip() if match else ""


def _agent_voted_for_a_person(reference: Mapping[str, Any]) -> bool:
    return _delegation_names_person(_delegation_of(reference.get("curationDelegation"))) or bool(_person_whose_session_the_label_names(reference))


def vote_standing(reference: Mapping[str, Any] | None) -> str:
    """``person``, ``machine`` or ``unclassified``: whose vote the Reference's latest vote is, from the recorded actor kind (see the module doc)."""
    if not reference:
        return MACHINE
    kind = str(reference.get("curationActorKind") or "").strip()
    if kind == HUMAN:
        return PERSON
    if kind == AGENT:
        return PERSON if _agent_voted_for_a_person(reference) else MACHINE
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
    elif standing == PERSON:
        answer.update(decider="person", viaAgent=kind == AGENT, onInstructionOf=person_of_vote(reference) if kind == AGENT else None)
    elif kind in (AGENT, CATALOG):
        answer.update(decider=kind)
    return answer


def person_of_vote(reference: Mapping[str, Any]) -> str:
    """Who the person is, for a vote ``is_person_vote`` accepted: the person a delegated agent acted for or whose session it worked in, else the recorded label."""
    delegation = _delegation_of(reference.get("curationDelegation")) or {}
    if str(reference.get("curationActorKind") or "") != AGENT:
        return str(reference.get("curationStatusUpdatedBy") or "").strip()
    named = (str(delegation.get("onInstructionOf") or "").strip() or str(delegation.get("signedInLabel") or "").strip()
             or str(delegation.get("signedInAs") or "").strip() or _person_whose_session_the_label_names(reference))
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
