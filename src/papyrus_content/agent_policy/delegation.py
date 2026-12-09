"""An agent changing the agent policy on a named person's instruction (the way ``stories set-rating --agent`` rates for the signed-in person).

The signed-in session is that person's (an admin, read from the token), or the agent holds the site's operator credentials (``--auth iam``), the agent is named and recorded, and the person's own words are kept in the reason. The agent
must name the person the session belongs to and quote them, and may not raise a rung above ``DELEGATED_RUNG_CEILING``: anything higher is the person's own change.
Nothing can verify that the person said the words; they are a record, not proof, and the ceiling and the admin-session rule limit what a wrong claim can do.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from ..agent_rungs import RUNGS
from .document import PolicyError

#: The highest rung an agent may set on a person's instruction. Anything above it stays a person's own change.
DELEGATED_RUNG_CEILING = "prepare"


def on_instruction_of(caller: Any, *, person: str, quote: str, agent: str) -> tuple[Any, str]:
    """``(the caller to act as, the words to record)`` for an agent in an admin's own session acting on that person's named instruction, with no rung involved.
    Raises ``PolicyError`` when the person, their words or the agent's name is missing, or the session is not that admin's."""
    person, quote, agent = (person or "").strip(), (quote or "").strip(), (agent or "").strip()
    if not (person and quote and agent):
        raise PolicyError("blocked", "An agent acts here only on a named person's instruction: give the person, their words and your name.")
    if not caller.is_admin or not caller.subject:
        raise PolicyError("not_authorized", "The signed-in session is not an admin's, so nothing can be changed on anyone's instruction.")
    if caller.subject.strip().lower() != person.lower():
        raise PolicyError("not_authorized", f"This session belongs to {caller.subject}, not {person}: an agent may act only on the instruction of the person whose session it runs in.")
    return replace(caller, kind="person", subject=f"{caller.subject} via cli ({agent})"), f"(entered by {agent} on the instruction of {person}: \"{quote}\")"


def on_instruction_with_operator_credentials(caller: Any, *, person: str, quote: str, agent: str) -> tuple[Any, str]:
    """The same as ``on_instruction_of`` for an agent holding the site's operator credentials (``--auth iam``): the AWS credentials that already write the
    policy directly, as the deploy does. There is no person's session to match, so the person is the one named, and the record says it came through the
    operator's credentials. Raises ``PolicyError`` when the person, their words or the agent's name is missing."""
    person, quote, agent = (person or "").strip(), (quote or "").strip(), (agent or "").strip()
    if not (person and quote and agent):
        raise PolicyError("blocked", "An agent acts here only on a named person's instruction: give the person, their words and your name.")
    return replace(caller, kind="person", subject=f"{person} via operator credentials ({agent})", is_admin=True), f"(entered by {agent} on the instruction of {person}: \"{quote}\")"


def delegated_caller(caller: Any, *, person: str, quote: str, agent: str, rung: str, operator: bool = False) -> tuple[Any, str]:
    """``(the caller to change the policy as, the words to add to the reason)``. ``operator``: the agent holds the site's operator credentials rather than a
    person's session. Raises ``PolicyError`` when it may not."""
    instructed = on_instruction_with_operator_credentials if operator else on_instruction_of
    acting, words = instructed(caller, person=person, quote=quote, agent=agent)
    if rung not in RUNGS:
        raise PolicyError("invalid_input", f"rung is one of: {', '.join(RUNGS)}.")
    if RUNGS.index(rung) > RUNGS.index(DELEGATED_RUNG_CEILING):
        raise PolicyError("blocked", f"An agent may set a rung up to {DELEGATED_RUNG_CEILING} on a person's instruction; {rung} is the person's own change.")
    return acting, words
