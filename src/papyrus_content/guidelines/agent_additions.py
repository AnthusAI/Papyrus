"""What a site adds to what one agent is told (PPY-dd0653, slice D4): the site's own instructions for a responsibility, kept as a versioned document.

A publication-only site rule, saved like the others (``papyrus guidelines save-revision --kind agent-additions``). It has one field, ``additions``: for each agent (its definition's id)
a list of instructions. The loader (``agent_context.py``) lays them **after** the engine's fixed base for that agent, which is the definition's must-never rules and its own
instructions; nothing a site writes here removes, replaces or reorders a base rule, and a document that names one (a ``base``, ``removes``, ``replaces`` or ``mustNever``
field) is refused with the code ``base_rule_removed`` before it is stored. The role text of the four context-pack agents is a different document (``agent-instructions``,
PPY-c05a3c) and is unchanged.
"""
from __future__ import annotations

import re
from typing import Any

from .document import Field, KindSpec, Problem, register_kind, texts
from .site_rules import publication_only_validator, read_rule

KIND = "agent-additions"
BASE_FIELDS = ("base", "baseRules", "removes", "remove", "replaces", "replace", "mustNever", "instructions", "role")
_AGENT = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")


def _additions(value: Any) -> str | None:
    if not isinstance(value, dict) or not value:
        return "must be an object that gives, for at least one agent, a list of instructions"
    for agent, items in value.items():
        if not (isinstance(agent, str) and _AGENT.match(agent)):
            return f"{agent!r} is not an agent's id (lower-case words joined by hyphens)"
        if not items:
            return f"the instructions of {agent} must not be empty; leave the agent out instead"
        if (message := texts(items)):
            return f"the instructions of {agent} {message}"
    return None


_FIELDS = {"additions": Field(_additions, "prose")}
_VALIDATE_FIELDS = publication_only_validator(KIND, _FIELDS)


def _validate(document: Any, scope: str) -> list[Problem]:
    refused = [Problem(key, "is not something a site can change: a site adds instructions after an agent's base rules and cannot remove or replace one", "base_rule_removed")
               for key in (document if isinstance(document, dict) else ()) if key in BASE_FIELDS]
    return refused or _VALIDATE_FIELDS(document, scope)


register_kind(KindSpec(KIND, KIND, 1, validate=_validate, layers=False))


def site_additions(store: Any, agent: str, guidelines: Any = None) -> dict[str, Any]:
    """``{instructions, reference}``: what the site added for this agent (possibly nothing) and the version it came from (None when the site saved no document)."""
    found = read_rule(store, KIND, {"additions": {}}, guidelines)
    return {"instructions": list(found["document"]["additions"].get(agent, [])), "reference": found["reference"]}
