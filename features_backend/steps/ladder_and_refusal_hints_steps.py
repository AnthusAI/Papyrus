"""Steps for features_backend/guidance/ladder-and-refusal-hints.feature. The ladder's answers come from ladder_hosted_steps.py; the refusals go through the hosted function's own
handler (its envelope) and the command line's grammar, over a site that refuses the write."""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import shlex
from pathlib import Path
from unittest import mock

from behave import given, then, when

from features_backend.fixtures.tool_session import AGENT, connection_arguments
from papyrus_content import grammar_cli

HANDLER = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"


@given('the deploy registered no definition on "{automation}"')
def no_definition(context, automation):
    context.ladder.rows[automation].pop("definition")


@then("the hosted answer's hint is")
def one_hint(context):
    assert context.answer["ok"], context.answer
    found = [{key: hint[key] for key in ("id", "kind", "command")} for hint in context.answer["hints"]]
    assert found == [row.as_dict() for row in context.table], found


@then("the hosted answer carries no hint")
def no_hint(context):
    assert context.answer["ok"] and "hints" not in context.answer, context.answer


class RefusingSite:
    tenant_id, endpoint = None, "https://site.test/graphql"

    def __init__(self, code):
        self.code = code

    def graphql(self, query, variables=None):
        assert "storyCommand(" in query, query
        return {"storyCommand": json.dumps({"ok": False, "errors": [{"code": self.code, "message": "The site refused it.", "line": None}]})}


@given('a site that refuses a Story write with "{code}"')
def refusing_site(context, code):
    context.refusing = RefusingSite(code)


@when('the agent sends "{line}" on the hosted tools')
def on_hosted_tools(context, line):
    spec = importlib.util.spec_from_file_location("ladder_mcp_handler", HANDLER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    claims = base64.urlsafe_b64encode(json.dumps({"cognito:groups": ["editor"]}).encode()).decode().rstrip("=")
    event = {"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": f"x.{claims}.x"}, "name": "papyrus_write", "arguments": connection_arguments({"command": line})}
    with mock.patch.dict(os.environ, {"PAPYRUS_GRAPHQL_ENDPOINT": context.refusing.endpoint}), mock.patch.object(module, "UserPoolClient", lambda *_: context.refusing):
        context.refused = module.handler(event, None)["structuredContent"]


@when('the agent sends "{line}" on the command line')
def on_command_line(context, line):
    out = io.StringIO()
    with mock.patch.dict(os.environ, {"PAPYRUS_ACTOR_KIND": "agent", "PAPYRUS_PROVENANCE": json.dumps(AGENT)}):
        grammar_cli.run([*shlex.split(line), "--json"], client=context.refusing, out=out, err=out)
    context.refused = json.loads(out.getvalue())


@then('the refusal keeps the code "{code}"')
def keeps_code(context, code):
    assert context.refused["ok"] is False and context.refused["error"]["code"] == code and context.refused["error"]["usage"], context.refused


@then('the refusal\'s hint "{hint_id}" is required and has the command "{command}"')
def refusal_hint(context, hint_id, command):
    found = [(hint["id"], hint["kind"], hint.get("command")) for hint in context.refused.get("hints", [])]
    assert found == [(hint_id, "required", command)], context.refused


@then("the refusal carries no hint")
def refusal_without_hint(context):
    assert context.refused["ok"] is False and "hints" not in context.refused, context.refused
