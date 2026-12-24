"""The learned rule operations on the signed-in lane (PPY-a7174b): show the site's learned rules, propose one, and accept, reject or retire one.

Showing is open to an agent at any rung. Proposing is any agent's or person's. Accepting, rejecting and retiring are an admin's: a person, or an agent in that admin's session; on the
signed-in lane each change is a request to the site's agent-policy function, which checks the credential and writes with its own role. A rule has no effect on a draft until it is accepted.
"""
from __future__ import annotations

from typing import Any, Callable

from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome

from .learned_rules import LEARNED_RULE_DECISIONS, ACCEPTED, LearnedRuleError, LearnedRulesStore, Rules

CODES = {"not_found": "not_found", "constraint_conflict": "constraint_conflict", "stale_version": "stale_version", "invalid_input": "invalid_input"}


def _tenant(client: Any) -> str:
    tenant = getattr(client, "tenant_id", None)
    if not tenant:
        raise ImageOperationError("service_unavailable", "The site's tenant is not known: sign in to the site so the learned rules of one site are read.")
    return str(tenant)


def _publication(client: Any) -> str:
    from papyrus_content.editorial_context import hosted_publication

    try:
        return hosted_publication(client)["key"]
    except ValueError as error:
        raise ImageOperationError("service_unavailable", str(error)) from error


def refused(error: LearnedRuleError) -> ImageOperationError:
    return ImageOperationError(CODES.get(error.code, "invalid_input"), error.message, details={"code": error.code})


def shown(rules: Rules, state: str | None = None, rule: str | None = None) -> dict[str, Any]:
    chosen = {name: entry for name, entry in rules.rules.items() if (state is None or entry["state"] == state) and (rule is None or name == rule)}
    if rule is not None and not chosen:
        raise ImageOperationError("not_found", f"There is no learned rule {rule}" + (f" in state {state}." if state else "."))
    return {"version": rules.version, "rules": list(chosen.values()), "accepted": sum(1 for entry in rules.rules.values() if entry["state"] == ACCEPTED)}


def delivery_ids(text: Any) -> list[str]:
    """Delivery ids given as one text, separated by commas (a list, as a program sends it, is kept)."""
    if isinstance(text, (list, tuple)):
        return [str(item).strip() for item in text if str(item).strip()]
    return [part.strip() for part in str(text or "").split(",") if part.strip()]


def learned_rules_show(client: Any, arguments: dict, caller: Caller, store: LearnedRulesStore) -> Outcome:
    return Outcome(shown(store.read(_tenant(client)), arguments.get("state"), arguments.get("rule")), _publication(client))


def learned_rules_propose(client: Any, arguments: dict, caller: Caller, store: LearnedRulesStore) -> Outcome:
    try:
        rules = store.propose(_tenant(client), caller.subject, channel=arguments["channel"], kind=arguments["kind"], guidance=arguments["guidance"],
                              severity=arguments.get("severity", "guidance"), reason=arguments["reason"], evidence=delivery_ids(arguments["evidence"]), against=delivery_ids(arguments.get("against")))
    except LearnedRuleError as error:
        raise refused(error) from error
    return Outcome(shown(rules), _publication(client))


def _decision(state: str) -> Callable[..., Outcome]:
    def decide(client: Any, arguments: dict, caller: Caller, store: LearnedRulesStore) -> Outcome:
        try:
            rules = store.decide(_tenant(client), caller.subject, arguments["rule"], state, reason=arguments["reason"])
        except LearnedRuleError as error:
            raise refused(error) from error
        return Outcome(shown(rules, rule=arguments["rule"]), _publication(client))
    return decide


LEARNED_RULE_HANDLERS: dict[str, Callable[..., Outcome]] = {"announcements_learned_rules_show": learned_rules_show, "announcements_learned_rules_propose": learned_rules_propose,
                                                            **{name: _decision(state) for name, state in LEARNED_RULE_DECISIONS.items()}}


def signed_in_handlers(client_factory: Callable[[], Any] | None = None, store_factory: Callable[[Any], LearnedRulesStore] | None = None) -> dict[str, Handler]:
    """Each call opens the signed-in person's own client and the site's learned rules store: the signed-in lane's, whose changes are requests to the site's function."""
    def factory():
        if client_factory is not None:
            return client_factory()
        from papyrus_content.graphql_authoring import create_authoring_client

        return create_authoring_client()[0]

    def store(client):
        if store_factory is not None:
            return store_factory(client)
        from papyrus_content.agent_definitions.cli import learned_rules_store_for_site

        return learned_rules_store_for_site(client)

    def wrap(function):
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = factory()
            return function(client, arguments, caller, store(client))
        return handler

    return {name: wrap(function) for name, function in LEARNED_RULE_HANDLERS.items()}
