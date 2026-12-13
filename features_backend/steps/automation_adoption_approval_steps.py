from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import automations as au  # noqa: E402
from papyrus_content import review_requests  # noqa: E402
from papyrus_content.automation_adoption import RAISED_BY, adopt, request_id  # noqa: E402
from papyrus_content.command_runner import ApprovalRequired, ToolForbidden  # noqa: E402
from papyrus_content.images.handlers import Caller  # noqa: E402
from papyrus_content.publishing import PublishError  # noqa: E402
from procedures.newsroom.tests.fake_client import FakeAuthoringClient  # noqa: E402

HANDLER_PATH = REPO_ROOT / "amplify/functions/content-actions/handler.py"
ISSUER = "https://cognito-idp.example/pool"
CLIENTS = {"web": "web-client", "cli": "cli-client", "mcp": "mcp-client"}
ENVIRONMENT = {"PAPYRUS_USER_POOL_ISSUER": ISSUER, "CURATION_WEB_CLIENT_ID": CLIENTS["web"], "CURATION_CLI_CLIENT_ID": CLIENTS["cli"], "CURATION_MCP_CLIENT_ID": CLIENTS["mcp"]}
AGENT = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": "Claude Code", "modelName": "Claude", "modelVersionStatus": "unavailable"}
PERSON = {"actorKind": "person"}


def handler_module():
    specification = importlib.util.spec_from_file_location("content_actions_adoption_steps", HANDLER_PATH)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def identity(client: str, sub: str, groups: list[str]) -> dict:
    return {"sub": sub, "username": sub, "issuer": ISSUER, "claims": {"sub": sub, "token_use": "access", "client_id": CLIENTS[client], "cognito:groups": groups}}


def call(context, who: dict, **arguments) -> None:
    context.error, context.response = None, None
    module = handler_module()
    with mock.patch.dict("os.environ", ENVIRONMENT), mock.patch.object(module, "create_authoring_client", return_value=(context.client, {})):
        try:
            context.response = module.adopt_automation_action(arguments, who, client=context.client)
        except PublishError as error:
            context.error = error
        except PermissionError as error:
            context.error = error


def requests(context) -> list[dict]:
    return review_requests.list_reviews(context.client)


@given('a site with the automation "{automation_id}" that is not adopted')
def site(context, automation_id):
    context.client, context.error, context.response = FakeAuthoringClient(), None, None
    record = au.build_record({"id": automation_id, "title": "Release catalog", "enabled": True, "procedureKey": "shipped.release-catalog",
                              "trigger": {"kind": "monitor", "config": {"monitorId": "releases", "publicationId": "shipped"}}}, actor="seed")
    context.client.create_record("Automation", au.stored_payload(record))
    context.automation_id = automation_id


@given('the automation "{automation_id}" is adopted as "{responsibility}"')
def already_adopted(context, automation_id, responsibility):
    adopt(context.client, Caller(kind="person", subject="ada", is_admin=True), automation_id, responsibility, apply=True)


def agent_asks(context, lane, automation_id, responsibility, rung=None):
    arguments = {"automationId": automation_id, "responsibility": responsibility, "provenance": AGENT}
    if rung:
        arguments["rung"] = rung
    call(context, identity(lane, "agent-sub", ["editor"]), **arguments)


@given('an agent over the hosted tools has asked to adopt "{automation_id}" as "{responsibility}"')
def agent_has_asked(context, automation_id, responsibility):
    agent_asks(context, "mcp", automation_id, responsibility)


@given('an agent over the hosted tools has asked for the rung "{rung}" to adopt "{automation_id}" as "{responsibility}"')
def agent_has_asked_rung(context, rung, automation_id, responsibility):
    agent_asks(context, "mcp", automation_id, responsibility, rung)


@when('an agent over the hosted tools asks to adopt "{automation_id}" as "{responsibility}"')
def agent_asks_hosted(context, automation_id, responsibility):
    agent_asks(context, "mcp", automation_id, responsibility)


@when('an agent over the hosted tools asks for the rung "{rung}" to adopt "{automation_id}" as "{responsibility}"')
def agent_asks_hosted_rung(context, rung, automation_id, responsibility):
    agent_asks(context, "mcp", automation_id, responsibility, rung)


@when('an agent over the command line asks to adopt "{automation_id}" as "{responsibility}"')
def agent_asks_cli(context, automation_id, responsibility):
    agent_asks(context, "cli", automation_id, responsibility)


@when('a signed-in command line session asks to adopt "{automation_id}" as "{responsibility}"')
def person_cli_asks(context, automation_id, responsibility):
    call(context, identity("cli", "ada", ["admin"]), automationId=automation_id, responsibility=responsibility, provenance=PERSON)


@when("an admin approves the adoption request")
def person_approves(context):
    (request,) = requests(context)
    review_requests.answer_review(context.client, request["id"], decision="approve", by="Ada Admin", roles=["admin"])


@when("an admin rejects the adoption request")
def person_rejects(context):
    (request,) = requests(context)
    review_requests.answer_review(context.client, request["id"], decision="reject", by="Ada Admin", feedback="Not yet.", roles=["admin"])


@when("the agent answers the review request with approve")
def agent_answers(context):
    (request,) = requests(context)
    from papyrus_content.command_runner import StaffReads, Principal

    context.error = None
    staff = StaffReads.__new__(StaffReads)
    staff.client = context.client
    staff._rows_lack_owner = lambda: False
    staff._scope_review = lambda principal, row: None
    principal = Principal(kind="agent", subject="agent-sub", is_agent=True)
    try:
        staff.review_answer(principal, id=request["id"], expectedRevision=request["updatedAt"], decision="approve")
    except ToolForbidden as error:
        context.error = error


@when('the admin "{sub}" carries out the approval in the newsroom')
def admin_carries_out(context, sub):
    (request,) = requests(context)
    call(context, identity("web", sub, ["admin"]), automationId=context.automation_id, responsibility="intake", approvedRequestId=request["id"])


@when('the admin "{sub}" carries out the approval of "{request_id_value}" as "{responsibility}"')
def admin_carries_out_other(context, sub, request_id_value, responsibility):
    call(context, identity("web", sub, ["admin"]), automationId=context.automation_id, responsibility=responsibility, approvedRequestId=request_id_value)


@when('the admin "{sub}" adopts "{automation_id}" as "{responsibility}" in the newsroom')
def admin_adopts(context, sub, automation_id, responsibility):
    call(context, identity("web", sub, ["admin"]), automationId=automation_id, responsibility=responsibility)


@when('the editor "{sub}" adopts "{automation_id}" as "{responsibility}" in the newsroom')
def editor_adopts(context, sub, automation_id, responsibility):
    call(context, identity("web", sub, ["editor"]), automationId=automation_id, responsibility=responsibility)


@then('the answer is "{code}" naming the review request "{expected}"')
def answer_is(context, code, expected):
    assert isinstance(context.error, PublishError) and context.error.code == code, (context.error, context.response)
    assert context.error.details["reviewRequestId"] == expected, context.error.details
    assert expected == request_id(context.automation_id, context.error.details["responsibility"])


@then("the automation is still not adopted")
def no_responsibility(context):
    assert not context.client.get_record("Automation", context.automation_id).get("responsibility")


@then('the automation is now adopted as "{responsibility}"')
def responsibility_is(context, responsibility):
    assert context.error is None, context.error
    assert context.client.get_record("Automation", context.automation_id)["responsibility"] == responsibility


@then('the review request is a hard gate raised by "{raised_by}" about the automation "{automation_id}" asking for the rung "{rung}"')
def request_shape(context, raised_by, automation_id, rung):
    (request,) = requests(context)
    assert request["mode"] == "hard_gate" and request["raisedBy"] == raised_by == RAISED_BY and request["state"] == "open"
    assert request["subject"] == {"type": "automation", "id": automation_id}
    from papyrus_content.automation_adoption import requested_rung

    assert requested_rung(request) == rung


@then("there is one adoption request")
def one_request(context):
    assert len(requests(context)) == 1


@then("there is no adoption request")
def no_request(context):
    assert requests(context) == []


@then('the newsroom was told to set the rung "{rung}"')
def told_rung(context, rung):
    assert context.response and context.response["ok"] is True and context.response["rung"] == rung, context.response


@then("the newsroom refuses saying {words}")
def newsroom_refuses(context, words):
    assert context.error is not None, context.response
    fragments = {"it is not about adopting \"shipped-release-catalog\" as \"accept\"": "is not about adopting shipped-release-catalog as accept",
                 "it is not approved by a person": "is not approved by a person", "only an admin adopts": "Only an admin adopts"}
    assert fragments[words] in str(context.error), (words, str(context.error))


@then("the answer is refused saying adopting an automation requires a person")
def agent_refused(context):
    assert isinstance(context.error, ToolForbidden) and "requires a person" in str(context.error), context.error


@then("the answer says nothing needs approving")
def nothing_to_approve(context):
    assert context.error is None and context.response["changed"] is False and "nothing to approve" in context.response["note"].lower(), (context.error, context.response)


@then('the request is refused saying it is already adopted as "{responsibility}"')
def already_refused(context, responsibility):
    assert context.error is not None and f"already adopted as {responsibility}" in str(context.error), context.error


@when('an agent over the hosted tools asks to move "{automation_id}" from "{current}" to "{responsibility}"')
def agent_asks_move(context, automation_id, current, responsibility):
    call(context, identity("mcp", "agent-sub", ["editor"]), automationId=automation_id, responsibility=responsibility, moveFrom=current, provenance=AGENT)


@then('the automation is still adopted as "{responsibility}"')
def still_adopted(context, responsibility):
    assert context.client.get_record("Automation", context.automation_id).get("responsibility") == responsibility


@then('the request is refused saying it is adopted as "{responsibility}", not "{named}"')
def wrong_current(context, responsibility, named):
    assert context.error is not None and f"adopted as {responsibility}, not {named}" in str(context.error), context.error
