"""Steps for features_backend/agents/ladder-over-hosted-tools.feature: ``procedures adopt`` and ``procedures set-rung`` through ``call_unified_tool``.

The policy change goes where a signed-in session's goes: the ``agentPolicyChange`` mutation, answered here by the site's own agent-policy function code
(``agent_policy.function.handle``) with the token's groups, over an in-memory policy document."""
from __future__ import annotations

import json
import os
from unittest import mock

from behave import given, then, when

from features_backend.fixtures.tool_session import call_tool
from papyrus_content import automations
from papyrus_content.agent_definitions import cli as definitions_cli
from papyrus_content.agent_policy import AgentPolicyStore, effective
from papyrus_content.agent_policy.console_rungs import core_definitions
from papyrus_content.agent_policy.function import handle
from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import Principal, StaffReads, ToolError, ToolForbidden
from papyrus_content.hosted_commands import hosted_commands
from papyrus_content.site_store import SiteStore
from papyrus_content.site_store_test import FakeS3, FakeTable

TENANT = "alpha"


class Site:
    """The site's API for one signed-in session: Automation rows as they are stored, and the agent-policy function behind its mutation."""

    tenant_id = TENANT

    def __init__(self):
        self.rows, self.groups = {}, ["admin"]
        self.policy = AgentPolicyStore(SiteStore(FakeS3(), "bucket", FakeTable()))

    def get_record(self, model, record_id):
        return self.rows.get(record_id) if model == "Automation" else None

    def update_record(self, model, payload):
        self.rows[payload["id"]] = {**self.rows[payload["id"]], **payload}

    def list_tenant_rows(self, model, fields):
        return list(self.rows.values())

    def graphql(self, query, variables=None):
        assert "agentPolicyChange(" in query, query
        event = {"arguments": variables, "identity": {"username": "ada", "groups": self.groups, "claims": {}}}
        return {"agentPolicyChange": json.dumps(handle(event, self.policy, {}, TENANT))}


def _staff(context, admin):
    staff = StaffReads(context.ladder)
    staff.site_names, staff.site_admin = frozenset({"site.test"}), admin
    staff.available_commands = hosted_commands({}, tenant=TENANT, single_publication=True, shared_stack=False)
    return staff


def _send(context, line, *, admin):
    context.ladder.groups = ["admin"] if admin else ["editor"]
    with mock.patch.dict(os.environ, {"PAPYRUS_GRAPHQL_AUTH": "user"}), mock.patch.object(definitions_cli, "_site_store_for", lambda client: context.ladder.policy.site_store):
        try:
            context.answer = call_tool(Principal("staff", "ada" if admin else "ed", is_agent=True), "papyrus_write", {"command": line}, staff=_staff(context, admin))
        except (ToolError, ToolForbidden) as error:
            context.answer = {"ok": False, "error": {"message": str(error)}}


@given('a site with the registered agent "{agent}", never adopted, and no agent policy')
def ladder_site(context, agent):
    context.ladder = Site()
    definition = next(item for item in core_definitions() if item.id == agent)
    row = automations.stored_payload(automations.build_record({"id": agent, "title": "Rating agent", "enabled": True, "procedureKey": definition.data["procedure"], "trigger": {"kind": "manual"}}, actor="release"))
    context.ladder.rows[agent] = {**row, "definition": json.dumps(definition.data)}


@given('the automation "{automation}" already fills "{responsibility}"')
def already_fills(context, automation, responsibility):
    context.ladder.rows[automation]["responsibility"] = responsibility


@when("the hosted tools list what they offer on {site}")
def offered(context, site):
    context.offered = hosted_commands({}, tenant=None if "no tenant key" in site else TENANT, single_publication=False, shared_stack=False)


@then('they offer "{first}" and "{second}" on papyrus_write')
def offers_both(context, first, second):
    for words in (first, second):
        assert words in context.offered and BY_PATH[tuple(words.split())].access == "write", words


@when('an agent in an admin\'s session sends "{line}" to papyrus_write')
def admin_sends(context, line):
    _send(context, line, admin=True)


@when('an agent in an editor\'s session sends "{line}" to papyrus_write')
def editor_sends(context, line):
    _send(context, line, admin=False)


@when("a session whose token is an editor's sends the rung change to the site's agent-policy function")
def token_is_editors(context):
    context.ladder.groups = ["editor"]
    request = {"op": "set_rung", "tenantId": TENANT, "responsibility": "rate", "rung": "observe", "reason": "x"}
    answer = json.loads(context.ladder.graphql("agentPolicyChange(", {"input": json.dumps(request)})["agentPolicyChange"])
    context.answer = {"ok": answer["ok"], "error": {"message": answer["message"]}}


@then('the automation "{automation}" fills the responsibility "{responsibility}" and the ladder policy is still version {version:d}')
def fills(context, automation, responsibility, version):
    assert context.answer["ok"], context.answer
    assert context.ladder.rows[automation]["responsibility"] == responsibility and context.ladder.policy.read(TENANT).version == version


@then('the automation "{automation}" fills no responsibility')
def fills_none(context, automation):
    assert not context.ladder.rows[automation].get("responsibility"), context.ladder.rows[automation]


@then('the agent policy is version {version:d} with "{agent}" at "{rung}"')
def policy_at(context, version, agent, rung):
    state = context.ladder.policy.read(TENANT)
    assert context.answer["ok"] and context.answer["result"]["applied"], context.answer
    assert state.version == version and state.document["agents"][agent]["rung"] == rung, state


@then('that version records the admin "{who}" and the reason "{reason}"')
def version_records(context, who, reason):
    record = context.ladder.policy.version_record(TENANT, context.ladder.policy.read(TENANT).version)
    assert record["by"] == who and record["reason"] == reason and record["at"], record


@then('the answer says "{action}", shows "{agent}" at "{rung}" as policy version {version:d}, and the ladder policy is still version {now:d}')
def dry_answer(context, action, agent, rung, version, now):
    result = context.answer["result"]
    assert (result["action"], result["id"], result["after"]["entry"]["rung"], result["after"]["policyVersion"], result["applied"]) == (action, agent, rung, version, False), result
    assert context.ladder.policy.read(TENANT).version == now


@then('the ladder command is refused saying "{words}"')
def refused_saying(context, words):
    assert context.answer["ok"] is False and words in context.answer["error"]["message"], context.answer


@then("the ladder policy is still version {version:d}")
def policy_still(context, version):
    assert context.ladder.policy.read(TENANT).version == version


@then('"{agent}" is at "{rung}" for the section "{section}" and "{other}" elsewhere')
def scoped_rung(context, agent, rung, section, other):
    state = context.ladder.policy.read(TENANT)
    assert effective(state, agent, {"section": section}).rung == rung and effective(state, agent, {}).rung == other, state


@then('the automation "{automation}" records that "{who}" adopted it')
def adopted_by(context, automation, who):
    assert who in json.dumps(context.ladder.rows[automation]), context.ladder.rows[automation]
