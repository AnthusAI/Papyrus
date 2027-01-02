import json
import os
import sys
from pathlib import Path

from behave import given, then, when

ORIGIN = "https://localhost:3001"
STAFF = ("kind", "subject", "idToken")


def stand_ins(context):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import mcp_local_lambdas

    for name in ("PAPYRUS_MCP_DEV_SITE", "PAPYRUS_MCP_DEV_ID_TOKEN"):
        os.environ.pop(name, None)
    saved = os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT")
    os.environ["PAPYRUS_GRAPHQL_ENDPOINT"] = "https://127.0.0.1:9/graphql"
    context.add_cleanup(lambda: os.environ.pop("PAPYRUS_GRAPHQL_ENDPOINT", None) if saved is None else os.environ.__setitem__("PAPYRUS_GRAPHQL_ENDPOINT", saved))
    return mcp_local_lambdas, mcp_local_lambdas.StandIns(ORIGIN, "x" * 40)


def verify(context, token, resource):
    return context.stand_ins.oauth.handler({"operation": "verify", "token": token, "resource": resource}, None)["principal"]


@given("the local MCP stand-ins are running")
def running(context):
    context.module, context.stand_ins = stand_ins(context)


@given("a developer has connected an agent without a browser")
def earlier_connection(context):
    running(context)
    connect(context)


@when("a developer connects an agent without a browser")
def connect(context):
    context.token = context.stand_ins.mint()["access_token"]


@when("the stand-ins are restarted")
def restart(context):
    context.stand_ins = context.module.StandIns(ORIGIN, "x" * 40)


@when('a developer asks the local stand-ins to run as the person signed in to "{host}"')
def ask_for_site(context, host):
    module = stand_ins(context)[0]
    os.environ["PAPYRUS_MCP_DEV_SITE"] = host
    context.add_cleanup(lambda: os.environ.pop("PAPYRUS_MCP_DEV_SITE", None))
    try:
        module.StandIns(ORIGIN, "x" * 40)
        context.refusal = None
    except SystemExit as exit_:
        context.refusal = str(exit_)


@then("the grant service accepts the agent's token for this site's MCP endpoint")
def accepted(context):
    principal = verify(context, context.token, f"{ORIGIN}/api/mcp")
    assert principal and principal["kind"] == "staff", principal
    context.principal = {key: principal[key] for key in STAFF}


@then("the grant service refuses the agent's token for another site's MCP endpoint")
def refused_elsewhere(context):
    assert verify(context, context.token, "https://other.example/api/mcp") is None


@then("the grant service no longer accepts the agent's earlier token")
def forgotten(context):
    assert verify(context, context.token, f"{ORIGIN}/api/mcp") is None


@then("the tools function offers only papyrus and papyrus_write to that agent")
def only_two(context):
    listed = context.stand_ins.tools.handler({"operation": "list", "principal": context.principal}, None)
    assert [tool["name"] for tool in listed["tools"]] == ["papyrus", "papyrus_write"], listed


@then('running "help" on papyrus answers with the commands the agent can use')
def help_answers(context):
    answer = context.stand_ins.tools.handler({"operation": "call", "principal": context.principal, "name": "papyrus", "arguments": {"command": "help"}}, None)
    assert not answer.get("isError"), answer
    text = json.loads(answer["content"][0]["text"])
    assert "stories" in json.dumps(text), text


@then('the stand-ins refuse to start and say to run "{command}"')
def refused_to_start(context, command):
    assert context.refusal and f"`{command}`" in context.refusal, context.refusal
