"""Adopting an automation onto a standing responsibility (PPY-c8175e).

An automation that was running before the agent policy existed is not enforced by it until a person adopts it: names the one
responsibility it fills. Adoption sets ``Automation.responsibility`` and nothing else. It never writes the policy document, so it never
raises a rung and never starts or stops a run by itself; the rung is a separate, explicit admin action (``AgentPolicyStore.set_rung``).
Until both are done the runner starts no run for the automation and records ``nothing`` with the reason ``not_adopted`` or ``rung_off``.
"""
from __future__ import annotations

from typing import Any

from .actor_identity import actor_kind
from .responsibilities import BY_KEY
from .automations import AutomationError, read_record, stored_payload, build_record
from .images.handlers import Caller


def delegated_adopter(caller: Caller, *, person: str, quote: str, agent: str) -> tuple[Caller, str]:
    """An agent adopting on the instruction of the admin whose session it runs in (``agent_policy/delegation.py``): recorded as that person's, entered by the agent.
    Adoption sets no rung, so it is checked as the rung ``off``; the rung stays a separate change with its own ceiling."""
    from .agent_policy import PolicyError
    from .agent_policy.delegation import delegated_caller

    try:
        return delegated_caller(caller, person=person, quote=quote, agent=agent, rung="off")
    except PolicyError as error:
        raise AutomationError(f"{error.message} Nothing was changed.") from error


def adopt(client, caller: Caller, automation_id: str, responsibility: str, *, apply: bool, now: str | None = None,
          on_instruction_of: str = "", quote: str = "", agent: str = "", moving_from: str = "") -> dict[str, Any]:
    """Name the responsibility ``automation_id`` fills. An admin who is a person adopts, or an agent in that person's session on their named instruction.
    An automation already adopted as another responsibility moves only when ``moving_from`` names the one it has now, so a move is never by accident.
    Dry run (``apply`` False) writes nothing."""
    instruction = ""
    if caller.kind == "agent" and (on_instruction_of or quote or agent):
        caller, instruction = delegated_adopter(caller, person=on_instruction_of, quote=quote, agent=agent)
    if caller.kind != "person" or not caller.is_admin or not caller.subject:
        raise AutomationError("only an admin who is a person adopts an automation onto a responsibility. Nothing was changed.")
    if responsibility not in BY_KEY:
        raise AutomationError(f"{responsibility!r} is not a responsibility. Choose one of: {', '.join(sorted(BY_KEY))}.")
    row = client.get_record("Automation", automation_id)
    if not row:
        raise AutomationError(f"automation {automation_id} does not exist.")
    existing = read_record(row)
    # The row's own value is the adoption the runner reads. read_record fills in a registered definition's responsibility for display, so
    # comparing against it would report a registered but never-adopted automation as "already adopted" and write nothing (PPY-0b0f90).
    current = row.get("responsibility") or None
    if moving_from and moving_from != current:
        raise AutomationError(f"automation {automation_id} is adopted as {current or 'nothing'}, not {moving_from}. Nothing was changed.")
    if current and current != responsibility and moving_from != current:
        raise AutomationError(f"automation {automation_id} is already adopted as {current}; it is not changed to {responsibility}. "
                              f"To move it, add --from {current}.")
    result = {"automationId": automation_id, "responsibility": responsibility, "was": current, "changed": current != responsibility,
              "applied": False, **({"instruction": instruction} if instruction else {}), "note": "Adopting does not set a rung. Until an admin sets one in the agent policy, the runner records rung_off and starts nothing."}
    if current == responsibility or not apply:
        return result
    record = build_record({"id": automation_id, "responsibility": responsibility}, existing=existing, actor=caller.subject, now=now)
    client.update_record("Automation", stored_payload(record))
    return {**result, "applied": True}


RAISED_BY = "adoption-gate"
REQUEST_PREFIX = "rr-adopt-"
FROM_LINK = "adopt-from"   # the link of the request that names the responsibility the automation is moving away from
RUNG_LINK = "adopt-rung"   # the link of the request that carries the rung the agent asked for; a person's approval in the console applies it with the adoption


def request_id(automation_id: str, responsibility: str) -> str:
    """The one review request about adopting this automation as this responsibility: ``rr-adopt-<automation id>-<responsibility>``."""
    from .review_requests import REQUEST_ID

    found = f"{REQUEST_PREFIX}{automation_id}-{responsibility}".lower()
    if not REQUEST_ID.match(found):
        raise AutomationError(f"automation id {automation_id!r} cannot name a review request: use lowercase letters, digits, dots, dashes and underscores.")
    return found


def requested_rung(request: dict[str, Any]) -> str | None:
    """The rung an agent's adoption request asked for, or None."""
    link = next((entry for entry in request.get("links") or [] if entry.get("type") == RUNG_LINK), None)
    return str(link["id"]) if link else None


def requested_from(request: dict[str, Any]) -> str:
    """The responsibility an agent's request moves the automation away from, or an empty string."""
    link = next((entry for entry in request.get("links") or [] if entry.get("type") == FROM_LINK), None)
    return str(link["id"]) if link else ""


def _validated(client, automation_id: str, responsibility: str, rung: str | None, moving_from: str = "") -> dict[str, Any]:
    from .agent_rungs import RUNGS

    if responsibility not in BY_KEY:
        raise AutomationError(f"{responsibility!r} is not a responsibility. Choose one of: {', '.join(sorted(BY_KEY))}.")
    if rung is not None and rung not in RUNGS:
        raise AutomationError(f"{rung!r} is not a rung. Choose one of: {', '.join(RUNGS)}.")
    row = client.get_record("Automation", automation_id)
    if not row:
        raise AutomationError(f"automation {automation_id} does not exist.")
    current = row.get("responsibility") or None
    if moving_from and moving_from != current:
        raise AutomationError(f"automation {automation_id} is adopted as {current or 'nothing'}, not {moving_from}. Nothing was changed.")
    if current and current != responsibility and moving_from != current:
        raise AutomationError(f"automation {automation_id} is already adopted as {current}; it is not changed to {responsibility}. To move it, add --move-from {current}.")
    return row


def request_adoption(client, automation_id: str, responsibility: str, *, rung: str | None = None, actor: str, moving_from: str = "") -> dict[str, Any]:
    """An agent's adoption: file (or find) the one ``hard_gate`` review request a person answers in the Notification Center, as the publish gate does
    (``publish_gate._person_approval``). Raises ``PublishError`` ``approval-required`` naming the request; nothing is adopted. Returns, with no change, when the
    automation is already adopted as this responsibility, or when a person has approved the request (the console carries the adoption out)."""
    from . import review_requests as rr
    from .publish_gate import _person_approval

    row = _validated(client, automation_id, responsibility, rung, moving_from)
    if (row.get("responsibility") or None) == responsibility:
        return {"automationId": automation_id, "responsibility": responsibility, "changed": False, "applied": False, "requested": False,
                "note": "Already adopted as this responsibility; there is nothing to approve."}
    prefix = request_id(automation_id, responsibility)
    ceiling = f" at the rung {rung}" if rung else ""

    def raise_request(found_id: str) -> dict[str, Any]:
        links = [{"type": "automation", "id": automation_id, "label": automation_id}]
        if rung:
            links.append({"type": RUNG_LINK, "id": rung, "label": f"rung {rung}"})
        if moving_from:
            links.append({"type": FROM_LINK, "id": moving_from, "label": f"moves from {moving_from}"})
        return rr.raise_review(
            client, request_id=found_id, subject={"type": "automation", "id": automation_id}, mode="hard_gate", raised_by=RAISED_BY, links=links,
            reason=f"Approve adopting {automation_id} as {responsibility}",
            ask=(f"{actor} (an agent) asked to adopt the automation {automation_id} as the standing responsibility {responsibility}{ceiling}{f", moving it from {moving_from}" if moving_from else ""}. Nothing has changed. "
                 "Approve to adopt it now" + (f" and set the rung to {rung}" if rung else "; the rung stays off until an admin sets one") + "; reject to leave it unadopted."))

    approve = "an admin approves it in the Notification Center, which adopts it; asking again changes nothing until then."
    _person_approval(
        client, prefix, raise_request=raise_request, details={"automationId": automation_id, "responsibility": responsibility, "action": "adopt"},
        pending_words=f"Adopting an automation waits for a person. Review request {{request}} is already waiting: {approve}",
        raised_words=f"Adopting an automation waits for a person. Review request {{request}} was filed: {approve}",
        rejected_words=f"A person did not approve adopting {automation_id} as {responsibility} (review request {{request}}).")
    return {"automationId": automation_id, "responsibility": responsibility, "changed": True, "applied": False, "requested": False, "approved": True,
            "note": "A person approved this; the console adopts it when an admin approves there. Check `papyrus procedures show` for the responsibility."}


def require_approved_adoption(client, request_id_value: str, automation_id: str, responsibility: str) -> dict[str, Any]:
    """The console carrying out an approval: the request must be the adoption gate's, about this automation and responsibility, and approved by a person.
    Raises ``AutomationError`` otherwise, so an approval never adopts anything else."""
    from . import review_requests as rr
    from .publish_gate import APPROVER_PERSON, approver_kind_of

    row = client.get_record("ReviewRequest", request_id_value)
    request = rr.read_review(row) if row else None
    prefix = request_id(automation_id, responsibility)
    if request is None or request.get("raisedBy") != RAISED_BY or not (request_id_value == prefix or request_id_value.startswith(f"{prefix}-")):
        raise AutomationError(f"Review request {request_id_value} is not about adopting {automation_id} as {responsibility}, so nothing was adopted.")
    if request["outcome"] != "approved" or approver_kind_of(request) != APPROVER_PERSON:
        raise AutomationError(f"Review request {request_id_value} is not approved by a person, so nothing was adopted.")
    return request


def run_command(options: dict[str, Any], *, as_json: bool, apply: bool) -> None:
    import json
    import os

    from .graphql_authoring import create_authoring_client
    from .images.profile_handlers import identify

    automation_id, responsibility = options.get("id"), options.get("responsibility")
    if not isinstance(automation_id, str) or not isinstance(responsibility, str):
        raise AutomationError("papyrus procedures adopt needs --id <automation id> --responsibility <responsibility>.")
    client = create_authoring_client()[0]
    kind = actor_kind()
    caller = identify(client, Caller(kind=kind))
    result = adopt(client, caller, automation_id, responsibility, apply=apply, on_instruction_of=str(options.get("on-instruction-of") or ""),
                   quote=str(options.get("quote") or ""), agent=str(options.get("agent") or ""), moving_from=str(options.get("from") or ""))
    if as_json:
        print(json.dumps({"ok": True, "command": "automations adopt", "dryRun": not apply, **result}, indent=2))
        return
    state = "already adopted, nothing to do" if not result["changed"] else ("adopted" if result["applied"] else "dry run, nothing written")
    print("\t".join(["automations", automation_id, f"responsibility {responsibility}", *([f"was {result['was']}"] if result["was"] and result["changed"] else []), state]))
    print(result["note"])
