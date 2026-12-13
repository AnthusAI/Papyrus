"""The poke-in operations on the command line's lanes (``agents_pause``, ``agents_resume``, ``agents_pauses``, ``agents_wake``, ``agents_redirect``; ``agent_poke_in.py``; ``agents_undo`` and
``agents_run_writes``, ``agent_run_undo.py``; and ``agents_wake_overdue``, ``overdue.wake_now``).

Signed in (the user lane), a change goes through the same door the newsroom uses: a pause or a resume to the site's agent-policy function (``agentPolicyChange``),
which refuses a credential that is not a person's and catches up the stopped wakes with its own role; wake now, redirect, undo and wake now on an Overdue record, to the
Automation page's function (``agentWake``, which takes the operation's name), which admits editors and admins. The operator's AWS lane runs the same code here, over the site store, the run index and the wake queue it can reach itself.
Showing the pauses reads the policy document directly on both lanes: an admin may read it. Showing a run's writes reads the run's record directly on both lanes: an editor may read runs.

It is its own module, imported by the call from the operation table's handlers, because the image service and the monitoring router never carry it.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from .agent_policy.document import PolicyError
from .images.handlers import Caller, Handler, ImageOperationError, Outcome

AGENT_POLICY_CHANGE = "mutation AgentPolicyChange($input: AWSJSON) { agentPolicyChange(input: $input) }"
AGENT_WAKE = "mutation AgentWake($input: AWSJSON!) { agentWake(input: $input) }"
POLICY_OPERATIONS = ("agents_pause", "agents_resume")


def _answer(raw: Any, door: str) -> dict:
    answer = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(answer, dict):
        raise ImageOperationError("service_unavailable", f"The site's {door} gave no answer. It may not be on this site yet. Nothing was changed.")
    if not answer.get("ok"):
        code = str(answer.get("error") or "service_unavailable")
        if code == "forbidden":
            code = "not_authorized"
        known = code if code in ("invalid_input", "not_authorized", "human_required", "blocked", "not_found", "stale_version", "constraint_conflict") else "service_unavailable"
        raise ImageOperationError(known, str(answer.get("message") or answer.get("reason") or f"The site's {door} refused the request."))
    return answer["result"]


def _site_store(client):
    from .agent_definitions.cli import _site_store_for

    return _site_store_for(client)


def _operator_caller(client, caller: Caller) -> Caller:
    from .images.profile_handlers import identify_with_operator as identify

    return identify(client, caller)


def _tenant(client) -> str:
    tenant_id = getattr(client, "tenant_id", None)
    if not tenant_id:
        raise ImageOperationError("invalid_input", "The site's tenant is not known: pass --site, or sign in to the site, so the agents of one site are changed.", details={"path": "--site"})
    return tenant_id


def _policy_change(client, name: str, arguments: dict, caller: Caller) -> dict:
    from . import agent_poke_in
    from .agent_listeners import ListenerIndex
    from .agent_policy import AgentPolicyStore
    from .agent_wakes import wake_sender
    from .user_auth_mode import user_auth_requested

    tenant_id = _tenant(client)
    request = {"op": name, "agent": arguments.get("agent"), "reason": arguments["reason"], "tenantId": tenant_id, "actorKind": caller.kind}
    if user_auth_requested():
        return _answer(client.graphql(AGENT_POLICY_CHANGE, {"input": json.dumps(request)})["agentPolicyChange"], "agent-policy function")
    store = AgentPolicyStore(_site_store(client))
    person = _operator_caller(client, caller)
    try:
        if name == "agents_pause":
            return agent_poke_in.pause(store, tenant_id, person, agent=arguments.get("agent"), reason=arguments["reason"])
        return agent_poke_in.resume(store, tenant_id, person, agent=arguments.get("agent"), reason=arguments["reason"],
                                    listeners=ListenerIndex(store.site_store, tenant_id).document, ledger=agent_poke_in.RunLedger(client, tenant_id), send=wake_sender())
    except (PolicyError, agent_poke_in.PokeInError) as error:
        raise ImageOperationError(error.code, error.message) from error


def show_pauses(client, arguments: dict, caller: Caller) -> dict:
    from . import agent_poke_in
    from .agent_policy import AgentPolicyStore

    return agent_poke_in.pauses(AgentPolicyStore(_site_store(client)).read(_tenant(client)))


def show_runbook(client, arguments: dict, caller: Caller) -> dict:
    """One agent's runbook, or the list of the site's agents: the registered definitions (the site's live agents) laid over the site's agent policy, read as the person (an admin may read the policy)."""
    from . import agent_runbook
    from .agent_policy import AgentPolicyStore
    from .agent_policy.console_rungs import registered_definitions
    from .graphql_authoring import AUTOMATION_FIELDS

    tenant_id = _tenant(client)
    definitions = registered_definitions(client.list_tenant_rows("Automation", AUTOMATION_FIELDS))
    policy = AgentPolicyStore(_site_store(client)).read(tenant_id).document
    books = {item.id: agent_runbook.runbook(item.data, policy) for item in definitions}
    agents = [{"id": agent, **{key: book[key] for key in ("responsibility", "rung", "paused", "running")}} for agent, book in books.items()]
    wanted = arguments.get("id")
    if wanted is None:
        return {"agents": agents}
    found = next((item for item in definitions if item.id == wanted), None)
    if found is None:
        known = ", ".join(sorted(item.id for item in definitions)) or "none: apply the definitions (papyrus procedures apply-definitions)"
        raise ImageOperationError("not_found", f"{wanted} is not an agent registered on this site. The agents are: {known}.")
    return {"agents": agents, "runbook": books[found.id]}


def show_evidence(client, arguments: dict, caller: Caller) -> dict:
    """What a person sees before raising an agent's rung (``agent_evidence.py``): the registered definitions name the responsibility, the policy names its rung and when it began,
    the decisions are read by index. Read as the person (an admin may read the policy). Writes nothing."""
    from .agent_policy import AgentPolicyStore
    from .agent_policy.console_rungs import registered_definitions
    from .graphql_authoring import AUTOMATION_FIELDS

    definitions = registered_definitions(client.list_tenant_rows("Automation", AUTOMATION_FIELDS))
    return evidence_of(client, AgentPolicyStore(_site_store(client)), _tenant(client), definitions, arguments)


def evidence_of(client, policy, tenant_id: str, definitions, arguments: dict) -> dict:
    """The evidence for the agent ``arguments["id"]`` among ``definitions``, as the operation answers it."""
    from . import agent_evidence
    from .auto_accept import DEFAULT_PRECISION

    wanted = arguments["id"]
    found = next((item for item in definitions if item.id == wanted), None)
    if found is None:
        known = ", ".join(sorted(item.id for item in definitions)) or "none: apply the definitions (papyrus procedures apply-definitions)"
        raise ImageOperationError("not_found", f"{wanted} is not an agent registered on this site. The agents are: {known}.")
    return agent_evidence.evidence(client, policy, tenant_id, found.data["responsibility"], target=arguments.get("target", DEFAULT_PRECISION),
                                   all_rungs=bool(arguments.get("allRungs"))).as_dict()


def wake_now(client, arguments: dict, caller: Caller) -> dict:
    from . import agent_poke_in
    from .agent_wakes import wake_sender
    from .user_auth_mode import user_auth_requested

    if user_auth_requested():
        request = {"op": "agents_wake", **{name: arguments[name] for name in ("agent", "subject", "reason")}}
        return _answer(client.graphql(AGENT_WAKE, {"input": json.dumps(request)})["agentWake"], "Automation page function")
    tenant_id = _tenant(client)
    person = _operator_caller(client, caller)
    try:
        return agent_poke_in.wake(agent_poke_in.RunLedger(client, tenant_id), wake_sender(), person, agent=arguments["agent"], subject=arguments["subject"],
                                  reason=arguments["reason"])
    except (PolicyError, agent_poke_in.PokeInError) as error:
        raise ImageOperationError(error.code, error.message) from error


def redirect_now(client, arguments: dict, caller: Caller) -> dict:
    from . import agent_poke_in
    from .agent_wakes import wake_sender
    from .user_auth_mode import user_auth_requested

    if user_auth_requested():
        request = {"op": "agents_redirect", **{name: arguments[name] for name in ("agent", "subject", "say")}}
        return _answer(client.graphql(AGENT_WAKE, {"input": json.dumps(request)})["agentWake"], "Automation page function")
    tenant_id = _tenant(client)
    person = _operator_caller(client, caller)
    try:
        return agent_poke_in.redirect(agent_poke_in.RunLedger(client, tenant_id), wake_sender(), person, agent=arguments["agent"], subject=arguments["subject"],
                                      say=arguments["say"])
    except (PolicyError, agent_poke_in.PokeInError) as error:
        raise ImageOperationError(error.code, error.message) from error


def show_run_writes(client, arguments: dict, caller: Caller) -> dict:
    """What a run wrote: the run's record, read as the person (an editor reads runs) on the signed-in lane and by the operator's role on the other."""
    from . import agent_poke_in, agent_run_undo

    try:
        return agent_run_undo.run_writes(client, getattr(client, "tenant_id", None), run_id=arguments["run"])
    except agent_poke_in.PokeInError as error:
        raise ImageOperationError(error.code, error.message) from error


def undo_run(client, arguments: dict, caller: Caller) -> dict:
    from . import agent_poke_in, agent_run_undo
    from .user_auth_mode import user_auth_requested

    if user_auth_requested():
        request = {"op": "agents_undo", **{name: arguments[name] for name in ("run", "reason")}}
        return _answer(client.graphql(AGENT_WAKE, {"input": json.dumps(request)})["agentWake"], "Automation page function")
    person = _operator_caller(client, caller)
    try:
        return agent_run_undo.undo(client, getattr(client, "tenant_id", None), person, run_id=arguments["run"], reason=arguments["reason"])
    except (PolicyError, agent_poke_in.PokeInError) as error:
        raise ImageOperationError(error.code, error.message) from error


def site_timer_wake_requests(client) -> dict:
    """On the operator's lane: the requests the site's follow-up timers send, named from the operator's environment as the site's functions name them."""
    import os

    from . import overdue

    return overdue.site_timer_wake_requests(os.environ, appsync_endpoint=str(getattr(client, "endpoint", "") or ""))


def wake_overdue_now(client, arguments: dict, caller: Caller) -> dict:
    from . import overdue
    from .agent_poke_in import person_label
    from .agent_wakes import wake_sender
    from .user_auth_mode import user_auth_requested

    if user_auth_requested():
        request = {"op": "agents_wake_overdue", **{name: arguments[name] for name in ("record", "id", "reason")}}
        return _answer(client.graphql(AGENT_WAKE, {"input": json.dumps(request)})["agentWake"], "Automation page function")
    person = _operator_caller(client, caller)
    try:
        return overdue.wake_now(client, kind=arguments["record"], record_id=arguments["id"], reason=arguments["reason"], by=person_label(person),
                                person=person.kind == "person", wake_requests=site_timer_wake_requests(client), send=wake_sender())
    except overdue.OverdueWakeError as error:
        raise ImageOperationError(error.code, error.message) from error


POKE_IN_HANDLERS: dict[str, Callable[..., dict]] = {
    "agents_pause": lambda client, arguments, caller: _policy_change(client, "agents_pause", arguments, caller),
    "agents_resume": lambda client, arguments, caller: _policy_change(client, "agents_resume", arguments, caller),
    "agents_pauses": show_pauses,
    "agents_wake": wake_now,
    "agents_redirect": redirect_now,
    "agents_wake_overdue": wake_overdue_now,
    "agents_run_writes": show_run_writes,
    "agents_runbook": show_runbook,
    "agents_evidence": show_evidence,
    "agents_undo": undo_run,
}


def signed_in_handlers(client_factory: Callable[[], Any] | None = None) -> dict[str, Handler]:
    """Each call opens the authoring client of whoever runs it: the person's own session, or the operator's role."""
    def factory():
        if client_factory is not None:
            return client_factory()
        from .graphql_authoring import create_authoring_client

        return create_authoring_client()[0]

    def wrap(function):
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = factory()
            return Outcome(function(client, arguments, caller), str(getattr(client, "tenant_id", "") or ""))
        return handler

    return {name: wrap(function) for name, function in POKE_IN_HANDLERS.items()}
