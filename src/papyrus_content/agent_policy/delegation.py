"""An agent acting in a signed-in person's session does what that person may do (Ryan, 2026-12-14: "the whole point of this whole thing is for agents to be able to do this for me").

The session is the person's (an admin, read from the token), or the agent holds the site's operator credentials (``--auth iam``). Role checks stay as they are for people: an admin session
is needed where an admin is needed. Who typed is recorded and decides nothing: the agent's name, and the person and their words when the agent gives them, are kept in the reason or
on the saved version. Nothing is required of the agent beyond the session, and there is no rung ceiling: a plan for delegated accountability is future work.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from .document import PolicyError


def _record(person: str, quote: str, agent: str, subject: str) -> str:
    who = (agent or "").strip() or "an agent"
    if not (person or "").strip():
        return f"(entered by {who} for {subject})"
    return f"(entered by {who} on the instruction of {person.strip()}" + (f': "{quote.strip()}")' if (quote or "").strip() else ")")


def on_instruction_of(caller: Any, *, person: str = "", quote: str = "", agent: str = "") -> tuple[Any, str]:
    """``(the caller to act as, the words to record)`` for an agent in an admin's own session. Raises ``PolicyError`` only when the session is not an admin's."""
    if not caller.is_admin or not caller.subject:
        raise PolicyError("not_authorized", "The signed-in session is not an admin's, so nothing can be changed here.")
    who = (agent or "").strip() or "an agent"
    return replace(caller, kind="person", subject=f"{caller.subject} via {caller.through or 'cli'} ({who})"), _record(person, quote, agent, caller.subject)


def on_instruction_with_operator_credentials(caller: Any, *, person: str = "", quote: str = "", agent: str = "") -> tuple[Any, str]:
    """The same for an agent holding the site's operator credentials (``--auth iam``): the AWS credentials that already write the policy directly, as the deploy does."""
    who = (agent or "").strip() or "an agent"
    named = (person or "").strip() or "operator credentials"
    return replace(caller, kind="person", subject=f"{named} via operator credentials ({who})", is_admin=True), _record(person, quote, agent, named)


def delegated_caller(caller: Any, *, person: str = "", quote: str = "", agent: str = "", rung: str = "", operator: bool = False) -> tuple[Any, str]:
    """``(the caller to change the policy as, the words to add to the reason)``. ``operator``: the agent holds the site's operator credentials rather than a person's session.
    ``rung`` is accepted for the callers that pass it and limits nothing."""
    instructed = on_instruction_with_operator_credentials if operator else on_instruction_of
    return instructed(caller, person=person, quote=quote, agent=agent)
