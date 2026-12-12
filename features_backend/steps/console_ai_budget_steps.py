"""The newsroom's AI budget control (features_backend/agents/console-ai-budget.feature): the agent-policy function's ``agents_budget`` and ``agents_set_budget``.

The function, its checks and the policy store are the real ones (``function.handle`` over a store whose objects only the function's role may write, as in
agent_policy_change_steps.py); the site's run records and wake queue are fakes that remember what was asked of them."""
from __future__ import annotations

import json

from behave import given, then, when

from papyrus_content.agent_definitions import cli as agents_cli
from papyrus_content.agent_policy.function import PokeInServices, handle
from papyrus_content.spend_stop import WAITING, WAITING_FOR

from agent_policy_change_steps import CONSOLE_CLIENT, TENANT, client_of, function_store, live_policy  # noqa: E402

PEOPLE_GROUPS = {"ada": ["admin"], "ed": ["editor"]}


class WaitingRuns:
    """The site's run status index as ``spend_stop.waiting_runs`` reads it, and nothing else."""

    tenant_id = TENANT

    def __init__(self):
        self.rows = []

    def list_by_index(self, index, value, **_):
        assert (index, value) == ("procedureRunsWaiting", WAITING), (index, value)
        return [dict(row) for row in self.rows]


class WakeQueue:
    def __init__(self):
        self.sent, self.unreachable = [], False

    def __call__(self, request, deduplication=None):
        if self.unreachable:
            raise ConnectionError("the queue is not reachable")
        self.sent.append((request, deduplication))


def prepare(context):
    if getattr(context, "budget_runs", None) is None:
        context.budget_runs, context.budget_queue, context.budget_services_missing = WaitingRuns(), WakeQueue(), False


@given("a site whose agent policy has no budget set")
def no_budget(context):
    from agent_policy_change_steps import SIGNED_IN_ADMIN, SharedObjects

    context.shared = SharedObjects()
    context.function_environment = {"PERSON_ONLY_CLIENT_IDS": CONSOLE_CLIENT}
    function_store(context).change(TENANT, SIGNED_IN_ADMIN, "Start", lambda document: document["agents"].__setitem__("rate", {"rung": "observe"}))
    context.shared.writers.clear()


@given('the site has these runs waiting for the budget cycle, oldest first: {runs}')
def waiting_runs(context, runs):
    prepare(context)
    import re

    for key, requested_at in re.findall(r'"([^"]+)" at "([^"]+)"', runs):
        wake = {"wakeKey": key, "publicationId": "mom", "trigger": {"kind": "event"}}
        context.budget_runs.rows.append({"id": f"run-{len(context.budget_runs.rows)}", "tenantId": TENANT, "runStatus": WAITING, "waitingFor": WAITING_FOR,
                                         "requestedAt": requested_at, "wakeKey": key, "wake": json.dumps(wake)})


@given("the policy function has no site API or wake queue")
def no_services(context):
    prepare(context)
    context.budget_services_missing = True


@given("the site's wake queue cannot be reached")
def queue_down(context):
    prepare(context)
    context.budget_queue.unreachable = True


def ask(context, request: dict, *, client: str = CONSOLE_CLIENT, who: str = "ada") -> dict:
    prepare(context)
    event = {"identity": {"groups": PEOPLE_GROUPS[who], "claims": {"email": f"{who}@example.test", "aud": client}, "username": who},
             "arguments": {"input": json.dumps(request)}}
    services = PokeInServices(None, None, context.budget_queue) if context.budget_services_missing else PokeInServices(None, None, context.budget_queue, site_client=context.budget_runs)
    context.budget_answer = handle(event, function_store(context), context.function_environment, TENANT, services)
    return context.budget_answer


def set_request(amount, period, reason, apply, **extra) -> dict:
    return {"op": "agents_set_budget", "amount": amount, "period": period, "reason": reason, "apply": apply, **extra}


@when("ada, an admin signed in on the console's app client, opens the AI budget")
def open_budget(context):
    ask(context, {"op": "agents_budget"})
    assert context.budget_answer["ok"] is True, context.budget_answer
    context.budget = context.budget_answer["result"]


@when("an agent holding an admin token from another app client opens the AI budget")
def other_opens_budget(context):
    ask(context, {"op": "agents_budget"}, client=client_of("other"))


@when('ada, an admin signed in on the console\'s app client, previews a budget of {amount:g} dollars a {period} because "{reason}"')
def preview(context, amount, period, reason):
    ask(context, set_request(amount, period, reason, False))


@when('ada, an admin signed in on the console\'s app client, saves a budget of {amount:g} dollars a {period} because "{reason}"')
def save(context, amount, period, reason):
    ask(context, set_request(amount, period, reason, True))


@when('an agent holding an admin token from another app client saves a budget of {amount:g} dollars a {period} because "{reason}"')
def other_saves(context, amount, period, reason):
    ask(context, set_request(amount, period, reason, True), client=client_of("other"))


@when('ed, an editor signed in on the console\'s app client, saves a budget of {amount:g} dollars a {period} because "{reason}"')
def editor_saves(context, amount, period, reason):
    ask(context, set_request(amount, period, reason, True), who="ed")


@when('an agent on the console\'s app client declares itself and saves a budget of {amount:g} dollars a {period} because "{reason}"')
def declared_agent_saves(context, amount, period, reason):
    ask(context, set_request(amount, period, reason, True, actorKind="agent"))


@when("ada, an admin signed in on the console's app client, saves a budget of {amount:g} dollars a {period} with no reason")
def saves_without_reason(context, amount, period):
    ask(context, set_request(amount, period, "", True))


@when('ada, an admin signed in on the console\'s app client, sends the budget amount {amount} and the period "{period}" because "{reason}"')
def sends_raw(context, amount, period, reason):
    ask(context, set_request(json.loads(amount), period, reason, True))


@then("the AI budget shows {amount:g} dollars a {period} at agent policy version {version:d}")
def shows_budget(context, amount, period, version):
    assert (context.budget["policyVersion"], context.budget["budget"], context.budget["isDefault"]) == (version, {"amountUsd": amount, "period": period}, False), context.budget


@then("the AI budget lists the waiting wakes {first} and {second}")
def lists_waiting(context, first, second):
    assert context.budget["waiting"] == [first.strip('"'), second.strip('"')], context.budget


@then("the AI budget says no budget is set and the default is {amount:g} dollars a {period}")
def shows_default(context, amount, period):
    assert (context.budget["budget"], context.budget["isDefault"], context.budget["default"]) == (None, True, {"amountUsd": amount, "period": period}), context.budget


@then("the preview shows {before:g} dollars a {before_period} becoming {after:g} dollars a {after_period} as agent policy version {version:d}, with the waiting wakes {first} and {second}")
def preview_shows(context, before, before_period, after, after_period, version, first, second):
    answer = context.budget_answer
    assert answer["ok"] is True, answer
    result = answer["result"]
    assert (result["action"], result["applied"], result["changed"]) == ("dry-run", False, True), result
    assert result["budget"] == {"before": {"amountUsd": before, "period": before_period}, "after": {"amountUsd": after, "period": after_period}}, result
    assert (result["policyVersion"]["after"], result["waiting"]) == (version, [first.strip('"'), second.strip('"')]), result


@then("the AI budget change was saved as agent policy version {version:d}")
def saved(context, version):
    answer = context.budget_answer
    assert answer["ok"] is True, answer
    assert (answer["result"]["applied"], answer["result"]["policyVersion"]["after"]) == (True, version), answer


@then("the AI budget is {amount:g} dollars a {period} at agent policy version {version:d}")
def budget_is(context, amount, period, version):
    state = live_policy(context)
    assert (state.version, state.document["site"]["budget"]) == (version, {"amountUsd": amount, "period": period}), state


@then("the AI budget change saved no new version and the policy is still version {version:d}")
def saved_nothing(context, version):
    answer = context.budget_answer
    assert answer["ok"] is True and answer["result"]["applied"] is False and answer["result"]["changed"] is False, answer
    assert live_policy(context).version == version


@then("the wake queue was given the released wakes {first} and {second} in that order")
def released(context, first, second):
    sent = context.budget_queue.sent
    assert [request["wakeKey"] for request, _ in sent] == [first.strip('"'), second.strip('"')], sent
    assert all(request["trigger"]["releasedFrom"] == WAITING_FOR for request, _ in sent), sent
    assert len({deduplication for _, deduplication in sent}) == len(sent), "each released wake is its own message"
    assert context.budget_answer["result"]["release"]["released"] == [first.strip('"'), second.strip('"')]


@then("the wake queue was given no wake")
def none_sent(context):
    prepare(context)
    assert context.budget_queue.sent == [], context.budget_queue.sent


@then('the AI budget was refused as "{code}", saying "{words}"')
def refused(context, code, words):
    answer = context.budget_answer
    assert answer["ok"] is False and answer["error"] == code and words in answer["message"], answer


@then("the policy was written only by the policy function")
def written_by_function(context):
    assert context.shared.writers and all(writer == "agent-policy function" for _, _, writer in context.shared.writers), context.shared.writers


@then('the help for "papyrus procedures set-budget" says the site\'s budget is set in the newsroom console')
def help_points_to_console(context):
    assert "newsroom console" in agents_cli.SET_BUDGET_USAGE and "human_required" in agents_cli.SET_BUDGET_USAGE
