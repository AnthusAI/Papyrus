"""The agent-policy function's decision: who may change the agent policy, and the change.

The caller must be an admin whose token was issued to a person-only app client (``actor_identity.credential_is_person``), or a person on the site's own CLI client who
says so (``actor_identity.credential_is_signed_in_cli`` and ``actorKind: person``; the version then records "<who> via cli"). Two kinds of change ask for no person (Ryan, 2026-12-13:
agent permissions wait for Dogwood, and a person-only step here only stopped an agent acting for him): setting a rung (``set_rung``, an admin) and changing the lists (``ANNOUNCEMENT_LIST_OPERATIONS``, an
editor or an admin). They are made by whoever holds the role, a person or an agent in a person's session. Answers ``{"ok": true, "version", "document"}``
or ``{"ok": false, "error": code, "message": words}``.

It is also the newsroom console's door to the rung board (``agents_rungs``, ``agents_set_rung``: ``console_rungs``) and to the announcement review (``announcements_review_show`` and ``announcements_review_set``, PPY-e2829f): the review is the ``announce``
rung of this same document, so the console reads and sets it here, behind the same two checks, with the same code the command line runs
(``announcements.review_handlers.show_review`` and ``set_review_by_person``), and to the site's AI budget (``agents_budget``, ``agents_set_budget``: ``console_budget``). Those answer ``{"ok": true, "result": {...}}``; their tenant is the caller's own.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from papyrus_content.actor_identity import credential_is_person, credential_is_signed_in_cli
from papyrus_content.images.handlers import Caller
from papyrus_content.tenancy import TenantError, validate_tenant_id

from . import console_budget, console_rungs
from .console_budget import CONSOLE_BUDGET_OPERATIONS
from .console_rungs import CONSOLE_RUNG_OPERATIONS
from .document import PolicyError
from .remote import apply_request
from .store import AgentPolicyStore


#: The poke-in operations of the operation table (``agent_poke_in.py``) that change or read the policy: the console and the signed-in command line send them here.
POKE_IN_OPERATIONS = ("agents_pause", "agents_resume", "agents_pauses")

#: The announcement review requests the console sends (``announcements.review_handlers``). The review scope is a channel, an Announcement kind or a list.
ANNOUNCEMENT_REVIEW_OPERATIONS = ("announcements_review_show", "announcements_review_set")
ANNOUNCEMENT_REVIEW_SCOPES = ("channel", "kind", "list")

#: The changes to the site's lists (``list_cadence``: a list's cadence, time, rule, rung) the signed-in command line sends here (PPY-d99539): the person's own credentials hold no write on
#: the ``lists`` document, so the function checks the credential and writes with its own role.
ANNOUNCEMENT_LIST_OPERATIONS = ("announcements_lists_update", "announcements_lists_delete")
#: The operations that ask for a role and nothing about who holds it: no person-only credential, no declaration of who typed it.
ANY_ACTOR_OPERATIONS = (*ANNOUNCEMENT_LIST_OPERATIONS, "set_rung")


def refusal(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": code, "message": message}


class PokeInServices:
    """What a resume needs beyond the policy: the listener index (which agents listen for changes), the run index (the wakes a pause stopped) and the site's
    wake queue. The function's handler builds them from its own role; a test passes fakes."""

    def __init__(self, listeners, ledger, send, definitions=None, site_client=None):
        self.listeners, self.ledger, self.send = listeners, ledger, send
        self.site_client = site_client   # the site's API with the function's own role, for the runs waiting for the budget cycle (console_budget); None: the budget is not offered
        self.definitions = definitions   # the site's registered agent definitions, for the rung board (console_rungs); None: the engine's core ones


def handle(event: dict[str, Any], store: AgentPolicyStore, environ: Mapping[str, str], site_tenant_id: str,
           services: PokeInServices | None = None) -> dict[str, Any]:
    identity = event.get("identity") or {}
    groups = identity.get("groups") if isinstance(identity.get("groups"), list) else []
    claims = identity.get("claims") or {}
    try:
        raw = (event.get("arguments") or {}).get("input")
        request = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError as error:
        return refusal("invalid_input", str(error))
    operation = request.get("op") if isinstance(request, dict) else None
    lists = operation in ANNOUNCEMENT_LIST_OPERATIONS
    if "admin" not in groups and not (lists and "editor" in groups):
        return refusal("not_authorized", "Only an editor or an admin changes the lists." if lists else "Only an admin changes the agent policy.")
    # A person on the console's client is a person. A person on the site's own CLI client is one too, but only when the command line positively says a person typed it
    # (actor_identity.actor_kind: an interactive terminal and no agent runtime); any other client, an MCP agent's among them, never is.
    via_cli = not credential_is_person(claims, environ) and isinstance(request, dict) and request.get("actorKind") == "person" and credential_is_signed_in_cli(identity, environ)
    anyone = operation in ANY_ACTOR_OPERATIONS
    if not anyone and not via_cli and not credential_is_person(claims, environ):
        return refusal("human_required", "Only a person signed in to the console changes the agent policy. This credential is not one. Nothing was saved.")
    try:
        if not isinstance(request, dict):
            return refusal("invalid_input", "The request input must be a JSON object.")
        who = str(claims.get("email") or identity.get("username") or "console")[:100]
        person = via_cli or credential_is_person(claims, environ)
        caller = Caller(kind="person" if person else "agent", subject=f"{who[:92]} via cli" if via_cli else who, is_admin="admin" in groups)
        if request.get("op") in ANNOUNCEMENT_REVIEW_OPERATIONS:
            return announcement_review(store, site_tenant_id, caller, request)
        if request.get("op") in ANNOUNCEMENT_LIST_OPERATIONS:
            return list_settings_change(store, site_tenant_id, caller, request)
        if request.get("op") in POKE_IN_OPERATIONS:
            return poke_in(store, site_tenant_id, caller, request, services)
        if request.get("op") in CONSOLE_RUNG_OPERATIONS:
            return console_rungs.handle_request(store, site_tenant_id, caller, request, services.definitions if services is not None else None)
        if request.get("op") in CONSOLE_BUDGET_OPERATIONS:
            return console_budget.handle_request(store, site_tenant_id, caller, request, services)
        tenant_id = validate_tenant_id(str(request.get("tenantId") or ""))
        if tenant_id != site_tenant_id:
            return refusal("not_authorized", "That tenant is not this site's.")
        state = apply_request(store, tenant_id, caller, request)
    except PolicyError as error:
        return refusal(error.code, error.message)
    except (ValueError, TenantError) as error:
        return refusal("invalid_input", str(error))
    return {"ok": True, "version": state.version, "document": state.document}


def poke_in(store: AgentPolicyStore, site_tenant_id: str, caller: Caller, request: Mapping[str, Any], services: PokeInServices | None) -> dict[str, Any]:
    """Pause, resume or show the pauses of the caller's own site, with the code the operator's command line runs (``agent_poke_in``). ``caller`` is a person
    who is an admin: the two checks above have passed. Raises ``PolicyError`` or ``ValueError``."""
    from papyrus_content import agent_poke_in

    if request.get("actorKind") == "agent":   # a declaration can only make a call stricter
        return refusal("blocked", "An agent never pauses or resumes agents. A person signed in to the console does. Nothing was saved.")
    tenant_id = validate_tenant_id(site_tenant_id)
    given = request.get("tenantId")
    if given not in (None, "") and given != tenant_id:
        return refusal("not_authorized", "That tenant is not this site's.")
    agent = request.get("agent")
    if agent is not None and (not isinstance(agent, str) or not agent.strip()):
        return refusal("invalid_input", "agent is the agent's name in the agent policy; leave it out for the whole site.")
    if request["op"] == "agents_pauses":
        return {"ok": True, "result": agent_poke_in.pauses(store.read(tenant_id))}
    reason = request.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return refusal("invalid_input", "A pause or a resume needs a reason.")
    if request["op"] == "agents_pause":
        result = agent_poke_in.pause(store, tenant_id, caller, agent=agent, reason=reason)
    else:
        if services is None:
            return refusal("service_unavailable", "This site's agent-policy function cannot read the run index or reach the wake queue, so a resume would lose the "
                                                  "wakes the pause stopped. Nothing was saved.")
        try:
            result = agent_poke_in.resume(store, tenant_id, caller, agent=agent, reason=reason, listeners=services.listeners, ledger=services.ledger, send=services.send)
        except agent_poke_in.PokeInError as error:
            return refusal(error.code, error.message)
    state = store.read(tenant_id)
    return {"ok": True, "result": result, "version": state.version, "document": state.document}


def announcement_review(store: AgentPolicyStore, site_tenant_id: str, caller: Caller, request: Mapping[str, Any]) -> dict[str, Any]:
    """Show or set the announcement review for the caller's own site. ``caller`` is a person: the two checks above have passed. Raises ``PolicyError`` or ``ValueError``."""
    from papyrus_content.announcements.review_handlers import set_review_by_person, show_review

    if request.get("actorKind") == "agent":   # a declaration can only make a call stricter: an agent never changes or reads the review here
        return refusal("blocked", "An agent does not set the announcement review. A person signed in to the console does. Nothing was saved.")
    tenant_id = validate_tenant_id(site_tenant_id)
    given = request.get("tenantId")
    if given not in (None, "") and given != tenant_id:
        return refusal("not_authorized", "That tenant is not this site's.")
    scope: dict[str, str] = {}
    for name in ANNOUNCEMENT_REVIEW_SCOPES:
        value = request.get(name)
        if value in (None, ""):
            continue
        if not isinstance(value, str):
            return refusal("invalid_input", f"{name} is a name.")
        scope[name] = value
    if request["op"] == "announcements_review_show":
        return {"ok": True, "result": show_review(store, tenant_id, scope)}
    approval, reason = request.get("approval"), request.get("reason")
    if approval not in ("hard", "soft", "none", "inherit"):
        return refusal("invalid_input", "approval is one of: hard, soft, none, inherit.")
    if not isinstance(reason, str) or not reason.strip():
        return refusal("invalid_input", "A review change needs a reason.")
    return {"ok": True, "result": set_review_by_person(store, tenant_id, caller, approval, scope, reason.strip())}


def list_settings_change(store: AgentPolicyStore, site_tenant_id: str, caller: Caller, request: Mapping[str, Any]) -> dict[str, Any]:
    """Set a list or remove one on the caller's own site, with the code the local store runs (``list_cadence.store.apply_request``). ``caller`` is an editor or an admin, a person or not: the role check above has passed."""
    from papyrus_content.list_cadence.settings import ListSettingsError
    from papyrus_content.list_cadence.store import ListSettingsStore, apply_request as apply_list_request

    tenant_id = validate_tenant_id(site_tenant_id)
    given = request.get("tenantId")
    if given not in (None, "") and given != tenant_id:
        return refusal("not_authorized", "That tenant is not this site's.")
    try:
        state = apply_list_request(ListSettingsStore(store.site_store), tenant_id, caller, request)
    except ListSettingsError as error:
        return refusal(error.code, error.message)
    return {"ok": True, "version": state.version, "document": state.document}


def handle_deploy_migration(event: Mapping[str, Any], store: AgentPolicyStore, site_tenant_id: str) -> dict[str, Any]:
    """A migration the site's own deploy asks for by a direct invocation (never an AppSync call: AppSync fills ``arguments`` and ``identity`` and nothing at the top level of the event, and
    only the deploy's role may invoke the function). It is a schema migration of a stored document (``list_cadence.store.remove_retired_fields``), idempotent, and asks nothing about a person."""
    from papyrus_content.list_cadence.store import DEPLOY_MIGRATION, remove_retired_fields

    if event.get("deployMigration") != DEPLOY_MIGRATION:
        return refusal("invalid_input", f"The deploy migration is {DEPLOY_MIGRATION}.")
    tenant_id = validate_tenant_id(site_tenant_id)
    given = event.get("tenantId")
    if given not in (None, "") and given != tenant_id:
        return refusal("not_authorized", "That tenant is not this site's.")
    return {"ok": True, **remove_retired_fields(store.site_store, tenant_id)}
