import json

import boto3
import pytest

from .. import parity_ledger
from ..agent_definitions import cli as agent_cli
from ..agent_policy import AgentPolicyStore
from ..agent_policy.function import handle
from ..agent_policy.function_test import Catalogue, Bucket, ENVIRONMENT, event
from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..images import profile_handlers
from ..site_store import SiteStore
from . import B01_budget
from .audit import audit_captured
from .roles import ADMIN

WORDS = B01_budget.SET_BUDGET_WORDS
EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "raise the weekly budget to 25"}
SITE_BUDGET = {"amount": 25, "period": "week", "reason": "Launch week"}


class SiteWithAnAgentPolicyFunction:
    """A fake site whose client holds a person's token: every policy change is sent to the real agent-policy function, which writes with its own role."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = "alpha"
    person_session = True

    def __init__(self, *, admin=True):
        self.admin = admin
        self.policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))
        self.requests = []
        self.sent_wakes = []

    def graphql(self, query, variables):
        request = json.loads(variables["input"])
        self.requests.append(request)
        return {"agentPolicyChange": json.dumps(handle(event(request, groups=("admin",) if self.admin else ()), self.policy, ENVIRONMENT, "alpha"))}

    def list_by_index(self, index, value, **_):
        return [{"id": "run-1", "tenantId": "alpha", "runStatus": "waiting", "waitingFor": "budget cycle", "requestedAt": "2026-11-23T08:00:00Z", "wakeKey": "early",
                 "wake": json.dumps({"wakeKey": "early", "publicationId": "mom"})}]

    def budget(self):
        return self.policy.read("alpha").document["site"].get("budget")


@pytest.fixture(autouse=True)
def signed_in_with_poisoned_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.setattr(profile_handlers, "groups_from_token", lambda authorization: ("admin",))


def staff_for(site, *, through=None):
    staff = StaffReads(site)
    staff.site_admin = site.admin
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    return staff


def remote_policy(site):
    from ..agent_policy.remote import RemoteAgentPolicyStore

    return RemoteAgentPolicyStore(site.policy.site_store, agent_cli._policy_function_sender(site))


@pytest.fixture
def run_as(monkeypatch):
    from .. import cli_user_auth

    def call(principal, site, *, through=None, **arguments):
        monkeypatch.setattr(cli_user_auth, "selected_headers", lambda endpoint: {"Authorization": "token"})
        monkeypatch.setattr(cli_user_auth, "signed_in_label", lambda endpoint: principal.subject)
        monkeypatch.setattr(agent_cli, "_policy_store_for_site", lambda client: remote_policy(client))
        monkeypatch.setattr(agent_cli, "_wake_sender", lambda: lambda wake, deduplication=None: site.sent_wakes.append(wake["wakeKey"]))
        return run_command(principal, WORDS, arguments, staff=staff_for(site, through=through))

    return call


def test_the_verb_moves_for_admins_and_is_offered_on_the_hosted_tools():
    assert set(B01_budget.MOVED) == {WORDS} and B01_budget.MOVED[WORDS].least_role == ADMIN and not B01_budget.MOVED[WORDS].person_only
    assert BY_ROUTE[BY_PATH[tuple(WORDS.split())].route].writes == "writes"
    assert WORDS not in PARITY.withheld_words(shared_stack=False, tenant=None, single_publication=True)


def test_the_verb_is_no_longer_in_the_command_line_only_ledger():
    assert WORDS not in parity_ledger.load_ledger_files()["B01"]["verbs"]


@pytest.mark.parametrize("through", ["cli", None])
def test_a_dry_run_writes_nothing_and_names_the_waiting_wakes(run_as, through):
    site = SiteWithAnAgentPolicyFunction()
    answer = run_as(ADMIN_PERSON, site, through=through, **SITE_BUDGET)
    result = json.loads(answer["text"])["result"]
    assert answer["exitCode"] == 0 and result["action"] == "dry-run" and result["waiting"] == ["early"] and result["applied"] is False
    assert site.budget() is None and site.sent_wakes == [] and site.requests == []


@pytest.mark.parametrize("through", ["cli", None])
def test_apply_goes_through_the_policy_function_and_releases_the_waiting_wakes(run_as, through):
    site = SiteWithAnAgentPolicyFunction()
    answer = run_as(ADMIN_PERSON, site, through=through, apply=True, **SITE_BUDGET)
    assert answer["exitCode"] == 0 and json.loads(answer["text"])["result"]["applied"] is True
    assert site.budget() == {"amountUsd": 25, "period": "week"}
    assert [(request["op"], request["field"], request["actorKind"]) for request in site.requests] == [("set_value", "budget", "person")]
    assert site.sent_wakes == ["early"]


def test_one_agents_budget_for_a_run_is_set_the_same_way(run_as):
    site = SiteWithAnAgentPolicyFunction()
    answer = run_as(ADMIN_PERSON, site, agent="improve", perRun=0.5, reason="Cost check", apply=True)
    assert answer["exitCode"] == 0 and site.requests[0]["responsibility"] == "improve" and site.sent_wakes == []


def test_the_flags_that_make_no_sense_together_exit_with_the_commands_own_code(run_as):
    site = SiteWithAnAgentPolicyFunction()
    answer = run_as(ADMIN_PERSON, site, amount=25, period="week", reason="x", agent="improve", perRun=0.5)
    assert answer["exitCode"] == 2 and "Give one or the other" in answer["text"] and site.requests == []


def test_an_agent_of_an_admin_quotes_the_instruction_and_is_recorded_as_an_agent(run_as):
    site = SiteWithAnAgentPolicyFunction()
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run_as(ADMIN_AGENT, site, apply=True, **SITE_BUDGET)
    assert site.requests == []
    with audit_captured() as records:
        answer = run_as(ADMIN_AGENT, site, apply=True, **SITE_BUDGET, **INSTRUCTION)
    assert answer["exitCode"] == 0 and site.requests[0]["actorKind"] == "agent"
    assert (records[0]["person"], records[0]["agentSubject"], records[0]["onInstructionOf"], records[0]["outcome"]) == ("ada@example.test", "agent-1", "Ada", "done")


def test_an_editor_and_a_signed_in_person_without_the_group_are_refused_before_anything_is_sent(run_as):
    site = SiteWithAnAgentPolicyFunction(admin=False)
    for principal in (EDITOR_PERSON, Principal("staff", "nobody@example.test")):
        with pytest.raises(ToolForbidden, match="admin group"):
            run_as(principal, site, through="cli", apply=True, **SITE_BUDGET)
    assert site.requests == [] and site.sent_wakes == [] and site.budget() is None


def test_a_token_without_the_admin_group_changes_nothing_even_if_the_gate_were_open(monkeypatch):
    from .. import cli_user_auth

    site = SiteWithAnAgentPolicyFunction(admin=False)
    monkeypatch.setattr(profile_handlers, "groups_from_token", lambda authorization: ())
    monkeypatch.setattr(cli_user_auth, "selected_headers", lambda endpoint: {"Authorization": "token"})
    monkeypatch.setattr(cli_user_auth, "signed_in_label", lambda endpoint: "ada@example.test")
    monkeypatch.setattr(agent_cli, "_policy_store_for_site", lambda client: remote_policy(client))
    staff = staff_for(site)
    staff.site_admin = True
    answer = run_command(ADMIN_PERSON, WORDS, {**SITE_BUDGET, "apply": True}, staff=staff)
    assert answer["exitCode"] == 2 and "Only an admin" in answer["text"] and site.requests == [] and site.budget() is None


def test_with_aws_credentials_the_command_runs_as_before(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    seen = []
    monkeypatch.setattr(agent_cli, "set_budget_command", lambda flags, *a, **k: seen.append((flags, B01_budget._ACTOR_KIND_OF_THE_CALL.get())) or 0)
    site = SiteWithAnAgentPolicyFunction()
    answer = run_command(OPERATOR, WORDS, {**SITE_BUDGET, "apply": True}, staff=staff_for(site, through="cli"))
    assert answer["exitCode"] == 0 and seen == [(["--period", "week", "--reason", "Launch week", "--apply", "--amount", "25"], None)]
