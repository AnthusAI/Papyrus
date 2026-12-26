"""Steps for features_backend/agents/parity-b01-set-budget.feature: procedures set-budget through run_command with a fake site whose policy changes go to the real agent-policy function. No network, login or AWS."""
import json
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content import cli_user_auth
from papyrus_content.agent_definitions import cli as agent_cli
from papyrus_content.agent_policy import AgentPolicyStore
from papyrus_content.agent_policy.function import handle
from papyrus_content.agent_policy.function_test import ENVIRONMENT, Bucket, Catalogue, event
from papyrus_content.agent_policy.remote import RemoteAgentPolicyStore
from papyrus_content.command_runner import Principal, StaffReads, ToolError, ToolForbidden, run_command
from papyrus_content.images import profile_handlers
from papyrus_content.site_store import SiteStore

WORDS = "procedures set-budget"
ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_PERSON = Principal("staff", "ed@example.test")
PERSON_IN_NO_GROUP = Principal("staff", "nobody@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
BUDGET = {"amount": 25, "period": "week", "reason": "Launch week", "apply": True}


class BudgetSite:
    endpoint = "https://api.example.test/graphql"
    tenant_id = "alpha"
    person_session = True

    def __init__(self):
        self.policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))
        self.requests, self.sent_wakes, self.is_admin = [], [], True

    def graphql(self, query, variables):
        request = json.loads(variables["input"])
        self.requests.append(request)
        return {"agentPolicyChange": json.dumps(handle(event(request), self.policy, ENVIRONMENT, "alpha"))}

    def list_by_index(self, index, value, **_):
        return [{"id": "run-1", "tenantId": "alpha", "runStatus": "waiting", "waitingFor": "budget cycle", "requestedAt": "2026-11-23T08:00:00Z", "wakeKey": "early",
                 "wake": json.dumps({"wakeKey": "early", "publicationId": "mom"})}]

    def budget(self):
        return self.policy.read("alpha").document["site"].get("budget")


def _run(context, principal, *, admin, through, **arguments):
    staff = StaffReads(context.b01_budget_site)
    staff.site_admin = admin
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    context.b01_budget_refusal = None
    try:
        context.b01_budget_answer = run_command(principal, WORDS, arguments, staff=staff)
    except (ToolError, ToolForbidden) as error:
        context.b01_budget_refusal = str(error)


@given("a B01 budget site with one wake waiting for the budget")
def step_b01_budget_site(context):
    site = context.b01_budget_site = BudgetSite()
    patches = [mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")) for name in ("client", "resource", "Session")]
    patches += [mock.patch.dict("os.environ", {"PAPYRUS_GRAPHQL_AUTH": "user"}),
                mock.patch.object(profile_handlers, "groups_from_token", return_value=("admin",)),
                mock.patch.object(cli_user_auth, "selected_headers", return_value={"Authorization": "token"}),
                mock.patch.object(cli_user_auth, "signed_in_label", return_value="ada@example.test"),
                mock.patch.object(agent_cli, "_policy_store_for_site", lambda client: RemoteAgentPolicyStore(client.policy.site_store, agent_cli._policy_function_sender(client))),
                mock.patch.object(agent_cli, "_wake_sender", lambda: lambda wake, deduplication=None: site.sent_wakes.append(wake["wakeKey"]))]
    for patch in patches:
        patch.start()
        context.add_cleanup(patch.stop)


@when("a B01 budget admin previews a weekly budget of 25 dollars from the hosted tools")
def step_b01_budget_preview(context):
    _run(context, ADMIN_PERSON, admin=True, through=None, **{**BUDGET, "apply": False})


@when("a B01 budget admin applies a weekly budget of 25 dollars from the hosted tools")
def step_b01_budget_apply(context):
    _run(context, ADMIN_PERSON, admin=True, through=None, **BUDGET)


@when("a B01 budget agent of an admin applies a weekly budget without quoting anyone")
def step_b01_budget_agent(context):
    _run(context, ADMIN_AGENT, admin=True, through=None, **BUDGET)


@when("a B01 budget editor applies a weekly budget of 25 dollars from the hosted tools")
def step_b01_budget_editor(context):
    _run(context, EDITOR_PERSON, admin=False, through=None, **BUDGET)


@when("a B01 budget person in no group applies a weekly budget of 25 dollars from the command line")
def step_b01_budget_no_group(context):
    _run(context, PERSON_IN_NO_GROUP, admin=False, through="cli", **BUDGET)


@then("the B01 budget answer is a dry run that names the waiting wake")
def step_b01_budget_dry_run(context):
    result = json.loads(context.b01_budget_answer["text"])["result"]
    assert context.b01_budget_answer["exitCode"] == 0 and result["action"] == "dry-run" and result["waiting"] == ["early"], context.b01_budget_answer


@then("the B01 budget site has no budget and sent no wake")
def step_b01_budget_untouched(context):
    site = context.b01_budget_site
    assert site.budget() is None and site.sent_wakes == [] and site.requests == []


@then("the B01 budget site holds a budget of 25 dollars a week set by a person through the policy function")
def step_b01_budget_saved(context):
    site = context.b01_budget_site
    assert site.budget() == {"amountUsd": 25, "period": "week"}
    assert [(request["op"], request["actorKind"]) for request in site.requests] == [("set_value", "person")]


@then("the B01 budget waiting wake was sent")
def step_b01_budget_wake_sent(context):
    assert context.b01_budget_site.sent_wakes == ["early"]


@then('the B01 budget call is refused mentioning "{text}"')
def step_b01_budget_refused(context, text):
    assert context.b01_budget_refusal and text in context.b01_budget_refusal, context.b01_budget_refusal
