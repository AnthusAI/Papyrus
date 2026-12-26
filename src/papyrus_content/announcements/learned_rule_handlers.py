"""The learned rule operations on the signed-in lane (PPY-a7174b): show the site's learned rules, propose one, and accept, reject or retire one.

Showing is open to an agent at any rung. Proposing is any agent's or person's. Accepting, rejecting and retiring are an admin's: a person, or an agent in that admin's session; on the
signed-in lane each change is a request to the site's agent-policy function, which checks the credential and writes with its own role. A rule has no effect on a draft until it is accepted.
"""
from __future__ import annotations

from typing import Any, Callable

from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome

from papyrus_content.guidelines.document import GuidelineError

from .learned_rules import ACCEPTED, LEARNED_RULE_DECISIONS, NARROW, PROPOSED, REJECTED, RETIRED, LearnedRuleError, LearnedRulesStore, Rules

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
    return {"version": rules.version, "rules": list(chosen.values()), "accepted": sum(1 for entry in rules.rules.values() if entry["state"] == ACCEPTED and entry.get("change") != "retire")}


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


def connected_account_id(client: Any) -> str:
    """The id of the X account the site has connected, from the connection's status (``Functions.status``), as ``budget show`` reads it: the settings document names no account."""
    from .handlers import Functions

    return str(Functions(client).status().get("accountId") or "")


def learned_rules_learn(client: Any, arguments: dict, caller: Caller, store: LearnedRulesStore, *, llm: Any = None, deliveries: Any = None, account_id: str | None = None) -> Outcome:
    """Run the learner now for one channel: read the examples people recorded and the posts they approved unchanged, and propose the rules they teach. It only proposes."""
    from . import learned_examples, rule_learner
    from .deliveries import Deliveries
    from .post import LINK

    channel, kind = arguments.get("channel", "x"), arguments.get("kind", "story_published")
    if channel != "x":
        raise ImageOperationError("invalid_input", f"The learner reads the account of {channel!r}: only x has Deliveries to learn from today.")
    deliveries = deliveries or Deliveries(client)
    if account_id is None:
        account_id = connected_account_id(client)
    if not account_id:
        raise ImageOperationError("constraint_conflict", "The site has no X account connected, so there are no approved posts to test a rule against.")
    if llm is None:
        from .handlers import _lazy_model

        llm = _lazy_model()[0]
    words_of = lambda text: LINK.sub("", text).strip()   # noqa: E731
    edits = learned_examples.load(deliveries, channel=channel, kind=kind, words_of=words_of).examples
    approved = rule_learner.approved_unchanged(deliveries, channel=channel, account_id=account_id, words_of=words_of, since=min((edit.at for edit in edits if edit.at), default=None))
    try:
        learned = rule_learner.learn(store, _tenant(client), channel=channel, kind=kind, edits=edits, approved=approved, llm=llm, by=caller.subject)
        reviewed = rule_learner.review(store, _tenant(client), rules=store.read(_tenant(client)).rules, deliveries=deliveries, channel=channel, account_id=account_id, llm=llm, by=caller.subject, words_of=words_of)
    except LearnedRuleError as error:
        raise refused(error) from error
    return Outcome({"proposed": learned.proposed, "skipped": learned.skipped, "narrowing": reviewed.proposed, "notNarrowed": reviewed.skipped, "editsRead": len(edits), "approvedPostsTested": len(approved),
                    "version": store.read(_tenant(client)).version}, _publication(client))


def learned_list(client: Any, arguments: dict, caller: Caller, store: LearnedRulesStore, *, deliveries: Any = None, account_id: str | None = None) -> Outcome:
    """Everything the drafter has learned for a channel and kind, each with who, when and how it is doing (``learned_overview``)."""
    from . import learned_overview
    from .deliveries import Deliveries
    from .delivery_examples import Examples

    channel, kind = arguments.get("channel", "x"), arguments.get("kind", "story_published")
    if channel != "x":
        raise ImageOperationError("invalid_input", f"Health reads the account of {channel!r}: only x has Deliveries to read today.")
    deliveries = deliveries or Deliveries(client)
    if account_id is None:
        account_id = connected_account_id(client)
    if not account_id:
        raise ImageOperationError("constraint_conflict", "The site has no X account connected, so there are no drafts to read the health of.")
    answer = learned_overview.overview(deliveries, store.read(_tenant(client)).rules, channel=channel, kind=kind, account_id=account_id, reason_of=Examples(deliveries).reason_of)
    return Outcome(answer, _publication(client))


def example_stop(client: Any, arguments: dict, caller: Caller, store: Any = None, *, deliveries: Any = None) -> Outcome:
    """Turn an example off: the next draft does not read it. The Delivery's history records who and why."""
    from .deliveries import Deliveries
    from .delivery_examples import OFF, Examples
    from .records import RecordError

    if not caller.subject:
        raise ImageOperationError("not_authorized", "Nobody is signed in, so turning an example off cannot record who did it.")
    try:
        row = Examples(deliveries or Deliveries(client)).stop(arguments["delivery"], OFF, by=caller.subject, why=arguments["reason"])
    except RecordError as error:
        raise ImageOperationError("constraint_conflict", str(error)) from error
    return Outcome({"id": row["id"], "exampleState": row.get("exampleState"), "exampleScope": row.get("exampleScope")}, _publication(client))


def _decision(state: str) -> Callable[..., Outcome]:
    """Accepting writes the rule into the writing guidelines first and retiring takes it out first, then the rule's state moves with the guideline version that was saved: a failed
    save leaves the rule as it was, and a failed state change leaves a file that the same accept or retire again finds already written."""
    def decide(client: Any, arguments: dict, caller: Caller, store: LearnedRulesStore, *, guidelines: Any = None) -> Outcome:
        from papyrus_content.images.profile_handlers import identify_with_operator

        from . import learned_rule_guidelines

        caller = identify_with_operator(client, caller)
        if not caller.is_admin:
            raise ImageOperationError("not_authorized", "Only an admin decides on a learned rule (accepts, rejects or retires it), or an agent in an admin's session. Nothing was saved.")
        tenant, identifier = _tenant(client), arguments["rule"]
        version, finishing = None, False
        try:
            if state in (ACCEPTED, RETIRED):
                known = store.read(tenant).rules
                rule = known.get(identifier)
                if rule is None:
                    raise LearnedRuleError("not_found", f"There is no learned rule {identifier}.")
                needed = PROPOSED if state == ACCEPTED else ACCEPTED
                finishing = state == ACCEPTED and rule["state"] == ACCEPTED and rule.get("targets") and known.get(rule["targets"], {}).get("state") == ACCEPTED   # a narrowing accepted whose old rule is not retired yet
                if rule["state"] != needed and not finishing:
                    raise LearnedRuleError("constraint_conflict", f"{identifier} is {rule['state']}; only a {needed} rule is {state}.")
                target = known.get(rule["targets"]) if rule.get("targets") else None
                if rule.get("targets") and (target is None or target["state"] != ACCEPTED):
                    raise LearnedRuleError("constraint_conflict", f"{identifier} changes {rule['targets']}, which is no longer an accepted rule.")
                if guidelines is None:
                    from papyrus_content.guidelines.store import GuidelineStore

                    guidelines = GuidelineStore(client)
                words = f"{'Accepted' if state == ACCEPTED else 'Retired'} the learned rule {identifier}: {arguments['reason']}"
                if state == RETIRED:
                    saved = learned_rule_guidelines.remove(guidelines, rule, actor=caller.subject, reason=words)
                elif target is None:
                    saved = learned_rule_guidelines.put(guidelines, rule, actor=caller.subject, reason=words)
                elif rule["change"] == NARROW:
                    saved = learned_rule_guidelines.replace(guidelines, target, rule, actor=caller.subject, reason=words)
                else:
                    saved = learned_rule_guidelines.remove(guidelines, target, actor=caller.subject, reason=words)
                version = int(saved["reference"]["versionNumber"])
            if state == REJECTED:
                from papyrus_content.guidelines.store import GuidelineStore

                known_rule = store.read(tenant).rules.get(identifier)
                if known_rule is not None and known_rule["state"] == PROPOSED:
                    try:
                        learned_rule_guidelines.remove(guidelines or GuidelineStore(client), known_rule, actor=caller.subject, reason=f"Rejected the learned rule {identifier}: no file of it stays in the guidelines")
                    except learned_rule_guidelines.NoWritingGuidelines:
                        pass   # no guidelines, so no file of it to leave behind
            rules = store.read(tenant) if finishing else store.decide(tenant, caller.subject, identifier, state, reason=arguments["reason"], guideline_version=version)
            if state == ACCEPTED and rule.get("targets"):
                rules = store.decide(tenant, caller.subject, rule["targets"], RETIRED, reason=f"{'Narrowed' if rule['change'] == NARROW else 'Retired'} by {identifier}: {arguments['reason']}", guideline_version=version)
        except LearnedRuleError as error:
            if version is not None:
                error = LearnedRuleError(error.code, f"{error.message} The writing guidelines were already saved (version {version}); give the same command again to finish.")
            raise refused(error) from error
        except GuidelineError as error:
            raise ImageOperationError(CODES.get(error.code, "constraint_conflict"), error.message) from error
        return Outcome(shown(rules, rule=identifier), _publication(client))
    return decide


LEARNED_RULE_HANDLERS: dict[str, Callable[..., Outcome]] = {"announcements_learned_rules_show": learned_rules_show, "announcements_learned_rules_propose": learned_rules_propose, "announcements_learned_rules_learn": learned_rules_learn, "announcements_learned_list": learned_list, "announcements_example_stop": example_stop,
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
