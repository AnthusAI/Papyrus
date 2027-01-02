"""Self-reported authorship of an edit. Authentication and permissions remain the caller's."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar

DECLARATION_ENV = "PAPYRUS_PROVENANCE"
_current: ContextVar[dict | None] = ContextVar("story_edit_provenance", default=None)
PERSON_COMMAND = """export PAPYRUS_PROVENANCE='{"actorKind":"person"}'"""
AI_FIELDS = ("executionMode", "agentVendor", "agentProduct", "modelName", "modelVersionStatus", "modelVersion")
#: The agent declaration with every required key, for the usage line of a provenance refusal: the line says how to fix the refusal, not the command's syntax.
AGENT_FORM = '{"actorKind":"agent","executionMode":"interactive","agentVendor":"VENDOR","agentProduct":"PRODUCT","modelName":"MODEL","modelVersionStatus":"unavailable"}'


def provenance_usage(surface: str) -> str:
    """How to declare provenance, as a refusal's ``usage``: the agent form with every required key, the person form, and the guide. ``surface`` is cli or mcp."""
    tail = ('; with "modelVersionStatus":"reported" add "modelVersion"; a person declares {"actorKind":"person"}. Examples: papyrus guide provenance')
    if surface == "cli":
        return f"export {DECLARATION_ENV}='{AGENT_FORM}'{tail}"
    return f"provenance: {AGENT_FORM} in the call's arguments, or the same JSON in the X-Papyrus-Provenance header{tail}"


def declaration(raw, *, agent_only: bool = False) -> dict:
    if not isinstance(raw, dict) or raw.get("actorKind") not in ("agent", "person"):
        raise ValueError("Declare provenance with actorKind person or agent before running a Papyrus command. See papyrus guide provenance.")
    if set(raw) - {"actorKind", *AI_FIELDS}:
        raise ValueError("Only actorKind, executionMode, agentVendor, agentProduct, modelName, modelVersion and modelVersionStatus may be declared.")
    if raw["actorKind"] == "person":
        if agent_only or len(raw) != 1:
            raise ValueError("An agent must declare actorKind agent, including when acting for a person.")
        return {"actorKind": "person"}
    if raw.get("executionMode") not in ("interactive", "autonomous"):
        raise ValueError("Declare executionMode interactive or autonomous.")
    if raw.get("modelVersionStatus") not in ("reported", "unavailable"):
        raise ValueError("Declare modelVersionStatus reported or unavailable.")
    required = ["agentVendor", "agentProduct", "modelName"]
    if raw["modelVersionStatus"] == "reported":
        required.append("modelVersion")
    elif raw.get("modelVersion") is not None:
        raise ValueError("Omit modelVersion when it is unavailable.")
    for key in required:
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise ValueError(f"Declare a nonempty {key}.")
    return {key: value.strip() for key, value in raw.items() if value is not None}


def agent_name_of(provenance) -> str | None:
    """The name an agent note carries when the agent gives none: the declared vendor, product and model (``Anthropic Claude Code claude-opus-5-5``), or None when
    the declaration is not an agent's or lacks one of the three."""
    if not isinstance(provenance, dict) or provenance.get("actorKind") != "agent":
        return None
    parts = [str(provenance.get(key) or "").strip() for key in ("agentVendor", "agentProduct", "modelName")]
    return " ".join(parts) if all(parts) else None


def cli_declaration() -> dict:
    from .actor_identity import AGENT, actor_kind

    try:
        value = json.loads(os.environ.get(DECLARATION_ENV) or "null")
        return declaration(value, agent_only=actor_kind() == AGENT)
    except ValueError as error:
        raise ValueError(f"Set {DECLARATION_ENV} for the CLI session. {error} A person runs this one line: {PERSON_COMMAND} "
                         "An agent declares itself instead, with actorKind agent and its model: run `papyrus guide provenance` for the form.") from error


def verified_declaration(value, *, lane: str, subject: str | None, client=None) -> dict:
    if lane in ("newsroom-session", "unseparated-session") and value is None:   # the console declares nothing; on a shared client its session looks like the CLI's, which always declares
        value = {"actorKind": "person"}
    result = declaration(value, agent_only=lane == "mcp-session")
    if subject:
        result["actorSub"] = subject
        if result.get("executionMode") == "interactive":
            result["onBehalfOfSub"] = subject
        if client is not None and (result["actorKind"] == "person" or result.get("executionMode") == "interactive"):
            from .signed_in_person import public_profile_handle
            handle = public_profile_handle(client, subject)
            if handle:
                result["publicDisplayName"] = handle
    return result


@contextmanager
def editing_as(provenance: dict | None):
    token = _current.set(provenance)
    try:
        yield
    finally:
        _current.reset(token)


def current_provenance() -> dict | None:
    return _current.get()


def version_authorship() -> dict:
    from uuid import uuid4
    actor = current_provenance()
    return {"operationId": str(uuid4()), **({"provenance": actor} if actor is not None else {})}


def media_change(row: dict) -> dict:
    """The editor attaching or carrying an asset may differ from the editor of its previous version."""
    fields = {key: value for key, value in row.items() if key not in {"provenance", "operationId"}}
    if current_provenance() is not None:
        fields.update(version_authorship())
    return fields
