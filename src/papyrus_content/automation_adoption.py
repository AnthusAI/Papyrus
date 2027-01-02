"""Adopting an automation onto a standing responsibility (PPY-c8175e).

An automation that was running before the agent policy existed is not enforced by it until a person adopts it: names the one
responsibility it fills. Adoption sets ``Automation.responsibility`` and nothing else. It never writes the policy document, so it never
raises a rung and never starts or stops a run by itself; the rung is a separate, explicit admin action (``AgentPolicyStore.set_rung``).
Until both are done the runner starts no run for the automation and records ``nothing`` with the reason ``not_adopted`` or ``rung_off``.
"""
from __future__ import annotations

from typing import Any

from .responsibilities import BY_KEY
from .automations import AutomationError, read_record, refuse_a_row_the_site_deploy_would_not_list, stored_payload, build_record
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


def _registered_agent(row: dict[str, Any]) -> str | None:
    """The id of the agent definition the deploy registered on the record, which ``procedures set-rung`` takes; None when the automation has none."""
    from .agent_policy.console_rungs import registered_definitions

    return next((item.id for item in registered_definitions([row])), None)


def adopt(client, caller: Caller, automation_id: str, responsibility: str, *, apply: bool, now: str | None = None,
          on_instruction_of: str = "", quote: str = "", agent: str = "", moving_from: str = "") -> dict[str, Any]:
    """Name the responsibility ``automation_id`` fills. An admin who is a person adopts, or an agent in that person's session on their named instruction.
    An automation already adopted as another responsibility moves only when ``moving_from`` names the one it has now, so a move is never by accident.
    Dry run (``apply`` False) writes nothing."""
    instruction = ""
    if caller.kind == "agent":
        caller, instruction = delegated_adopter(caller, person=on_instruction_of, quote=quote, agent=agent)
    if not caller.has_session_authority or not caller.is_admin or not caller.subject:
        raise AutomationError("only an admin adopts an automation onto a responsibility. Nothing was changed.")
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
    result = {"automationId": automation_id, "agent": _registered_agent(row), "responsibility": responsibility, "was": current, "changed": current != responsibility,
              "applied": False, **({"instruction": instruction} if instruction else {}), "note": "Adopting does not set a rung. Until an admin sets one in the agent policy, the runner records rung_off and starts nothing."}
    if current == responsibility or not apply:
        return result
    refuse_a_row_the_site_deploy_would_not_list(client)
    record = build_record({"id": automation_id, "responsibility": responsibility}, existing=existing, actor=caller.subject, now=now)
    client.update_record("Automation", stored_payload(record))
    return {**result, "applied": True}
