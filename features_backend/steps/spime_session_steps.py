import io
import json
import os
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.tool_session import AGENT, AGENT_ENV
from papyrus_content import grammar_cli
from papyrus_content.command_runner import Principal, StaffReads
from papyrus_content.mcp_tools import call_tool


class ReadOnlyNewsroom:
    def __init__(self):
        self.requests = []

    def graphql(self, query, variables=None):
        self.requests.append(query)
        return {"todayOverview": json.dumps({"state": "ready", "rows": [], "attention": []})}


@given("an agent has opened a Papyrus connection without a declaration")
def blank_connection(context):
    context.session_cms = ReadOnlyNewsroom()
    context.session_staff = StaffReads(context.session_cms)


@when("it requests provenance setup help and then a newsroom read")
def try_read(context):
    principal = Principal("staff", "editor-authority", is_agent=True)
    staff = context.session_staff
    context.setup_help = call_tool(principal, "papyrus", {"command": "guide provenance"}, staff=staff)
    context.undeclared = call_tool(principal, "papyrus", {"command": "today"}, staff=staff)
    context.false_person = call_tool(principal, "papyrus", {"command": "today", "provenance": {"actorKind": "person"}}, staff=staff)


@then("setup is available and the undeclared read reaches no newsroom operation")
def missing_refused(context):
    assert context.setup_help["ok"] and "PAPYRUS_PROVENANCE" in json.dumps(context.setup_help)
    assert context.undeclared["error"]["code"] == context.false_person["error"]["code"] == "invalid_provenance"
    assert context.session_cms.requests == []


@given("an interactive agent has configured its model identity in the shell")
def configure_cli(context):
    context.session_cms = ReadOnlyNewsroom()
    session = patch.dict(os.environ, AGENT_ENV)
    session.start()
    context.add_cleanup(session.stop)


@when("it requests today's overview twice with the CLI")
def cli_reads(context):
    from papyrus_content.story_provenance import current_provenance

    observed = []
    original = context.session_cms.graphql

    def observe(query, variables=None):
        observed.append(current_provenance())
        return original(query, variables)

    context.observed_actors = observed
    context.session_cms.graphql = observe
    for _ in range(2):
        output = io.StringIO()
        status = grammar_cli.run(["today", "--json"], client=context.session_cms, out=output, err=io.StringIO())
        assert status == 0, output.getvalue()


@then("both requests read the newsroom without writing history or borrowing human authority")
def both_read(context):
    assert context.observed_actors == [AGENT, AGENT]
    assert len(context.session_cms.requests) == 2
    assert all("query TodayOverview" in query and "mutation" not in query for query in context.session_cms.requests)
