"""Steps for features_backend/guidance/refusal-usage-says-how-to-fix.feature: the usage line of each kind of refusal, on the command line and the hosted tools."""
from __future__ import annotations

import io
import json
import os
import shlex
import tempfile

from behave import given, then, when

from features_backend.fixtures.tool_session import AGENT
from papyrus_content import command_runner, grammar_cli
from papyrus_content.mcp_tools import call_tool

REQUIRED = ("actorKind", "executionMode", "agentVendor", "agentProduct", "modelName", "modelVersionStatus")
INCOMPLETE = {key: value for key, value in AGENT.items() if key != "modelVersionStatus"}


def _set_environment(context, name, value):
    saved = os.environ.get(name)
    context.add_cleanup(lambda: os.environ.pop(name, None) if saved is None else os.environ.__setitem__(name, saved))
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


@given("the command line declares provenance without modelVersionStatus")
def incomplete_cli(context):
    _set_environment(context, "PAPYRUS_PROVENANCE", json.dumps(INCOMPLETE))


@given("no site is signed in and no site is configured")
def nothing_signed_in(context):
    from papyrus_content import env

    _set_environment(context, "PAPYRUS_CLI_STATE_DIR", tempfile.mkdtemp())
    for name in ("PAPYRUS_SITE", "PAPYRUS_GRAPHQL_ENDPOINT"):
        _set_environment(context, name, None)
    missing = tempfile.mkdtemp() + "/amplify_outputs.json"
    original = env.amplify_outputs_path
    env.amplify_outputs_path = lambda *args, **kwargs: __import__("pathlib").Path(missing)
    context.add_cleanup(lambda: setattr(env, "amplify_outputs_path", original))


@when('the agent types "{command}" at the command line, asking for JSON')
def run_json(context, command):
    out, err = io.StringIO(), io.StringIO()
    context.status = grammar_cli.run([*shlex.split(command), "--json"], out=out, err=err)
    context.envelope = json.loads(out.getvalue())


@when('the agent sends "{command}" to the papyrus tool with provenance that lacks modelVersionStatus')
def send_incomplete(context, command):
    staff = command_runner.StaffReads(object())
    context.envelope = call_tool(command_runner.Principal("staff", "an-agent", is_agent=True), "papyrus", {"command": command, "provenance": INCOMPLETE}, staff=staff)


@then('the refusal is "{code}"')
def refusal(context, code):
    assert context.envelope["ok"] is False and context.envelope["error"]["code"] == code, context.envelope
    context.usage = context.envelope["error"]["usage"]


@then("its usage is the export of PAPYRUS_PROVENANCE with actorKind, executionMode, agentVendor, agentProduct, modelName and modelVersionStatus")
def export_form(context):
    assert context.usage.startswith("export PAPYRUS_PROVENANCE='{"), context.usage
    declared = json.loads(context.usage.split("'")[1])
    assert set(REQUIRED) <= set(declared) and declared["actorKind"] == "agent", declared


@then("its usage gives the provenance argument and the X-Papyrus-Provenance header with every required key")
def hosted_form(context):
    assert context.usage.startswith("provenance: {") and "X-Papyrus-Provenance" in context.usage, context.usage
    declared = json.loads(context.usage[len("provenance: "):context.usage.index("}") + 1])
    assert set(REQUIRED) <= set(declared), declared


@then('its usage names "{words}"')
def names(context, words):
    assert words in context.usage, context.usage


@then('its usage starts with "{words}"')
def starts(context, words):
    assert context.usage.startswith(words), context.usage


@then('its usage is "{words}"')
def usage_is(context, words):
    assert context.usage == words, context.usage
