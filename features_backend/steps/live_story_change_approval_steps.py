"""Steps for features_backend/stories/live-story-change-approval.feature: an agent's change to a live Story waits for a person (publish_gate.py)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import publish_gate, review_requests  # noqa: E402
from papyrus_content.command_runner import ApprovalRequired  # noqa: E402
from papyrus_content.hints import Facts, select  # noqa: E402
from papyrus_content.publishing import ItemFields, PublishError, publish_item, save_item, unpublish_item  # noqa: E402
from papyrus_content.story_provenance import editing_as  # noqa: E402
from procedures.newsroom.tests.fake_client import FakeAuthoringClient  # noqa: E402

# The same article and site as publish-approval-gate.feature, so its steps (the item is published, no review request exists, ...) read these too.
ITEM_ID = "item-articles-gate"
NOW = "2026-10-05T12:00:00Z"
HANDLER_PATH = REPO_ROOT / "amplify/functions/content-actions/handler.py"


def reviews(context) -> list[dict]:
    return review_requests.list_reviews(context.client)

AGENT = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Example vendor", "agentProduct": "Example assistant",
         "modelName": "Example model", "modelVersionStatus": "unavailable"}
PERSON = {"actorKind": "person"}
EDITOR = {"sub": "editor-sub-1", "username": "editor", "issuer": "https://cognito-idp.example/pool", "claims": {}}


def titled(title: str, body: str = "Hello world.\n") -> ItemFields:
    return ItemFields(type="article", slug="gate", section="articles", front_matter_yaml=f"title: {title}\n", body_markus=body, aliases=[], id=ITEM_ID)


def _as(context, provenance, action) -> None:
    context.error = None
    try:
        with editing_as(provenance):
            context.result = action()
    except PublishError as error:
        context.error = error


def _live_title(context) -> str | None:
    row = context.client.tables.get("PublishedItem", {}).get("published-" + ITEM_ID)
    return None if row is None else row.get("title")


@given('a published article titled "{title}" on a site with no publish gate setting')
def published_titled(context, title: str) -> None:
    context.client = FakeAuthoringClient()
    save_item(context.client, titled(title), actor="behave", now=NOW)
    publish_item(context.client, ITEM_ID, actor="editor", now=NOW, approved_by="editor-sub-1")


@given('a new version of it titled "{title}"')
@given('the new version is changed again to "{title}"')
def new_version(context, title: str) -> None:
    save_item(context.client, titled(title, "Hello again, world.\n"), actor="behave", now=NOW)


@given("an agent has tried to publish the new version")
@when("an agent publishes the new version")
@when("an agent publishes the draft")
def agent_publishes(context) -> None:
    _as(context, AGENT, lambda: publish_item(context.client, ITEM_ID, actor="Example assistant", now=NOW))


@when("a person publishes the new version from the command line")
def person_publishes(context) -> None:
    _as(context, PERSON, lambda: publish_item(context.client, ITEM_ID, actor="editor", now=NOW))


@when("a signed-in editor publishes the new version from the console")
def console_publishes(context) -> None:
    _as(context, None, lambda: publish_item(context.client, ITEM_ID, actor="editor", now=NOW, approved_by="editor-sub-1"))


@when("an agent unpublishes the Story")
def agent_unpublishes(context) -> None:
    _as(context, AGENT, lambda: unpublish_item(context.client, ITEM_ID, actor="Example assistant", now=NOW))


@when("a person approves the request in the Notification Center")
def person_approves_in_console(context) -> None:
    """What the Notification Center does: save the person's answer, then ask the site to carry it out with the request's id (publishGateAction)."""
    context.error = None
    (request,) = [row for row in reviews(context) if row["state"] == "open"]
    review_requests.answer_review(context.client, request["id"], decision="approve", by="editor-sub-1", roles=["editor"])
    field = "unpublishItem" if request["id"].startswith(publish_gate.UNPUBLISH_PREFIX) else "publishItem"
    version = next(link["id"] for link in request["links"] if link.get("type") == "story")
    specification = importlib.util.spec_from_file_location("content_actions_live_gate_steps", HANDLER_PATH)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    event = {"fieldName": field, "arguments": {"input": json.dumps({"id": version, "approvedRequestId": request["id"]})}, "identity": EDITOR}
    with mock.patch.object(module, "create_authoring_client", return_value=(context.client, {})):
        context.response = module.handler(event, None)


@then('the live page reads "{title}"')
def live_reads(context, title: str) -> None:
    assert context.error is None, context.error
    assert (getattr(context, "response", None) or {}).get("ok", True) is True, context.response
    assert _live_title(context) == title, _live_title(context)


@then('the live page still reads "{title}"')
def live_still_reads(context, title: str) -> None:
    assert _live_title(context) == title, _live_title(context)


@then("the Story is not live")
def not_live(context) -> None:
    assert context.response.get("ok") is True, context.response
    assert _live_title(context) is None


@then('the console is refused with code "{code}"')
def console_refused(context, code: str) -> None:
    assert context.response["ok"] is False and context.response["errors"][0]["code"] == code, context.response


@then("one open hard gate review request is about the new version")
def one_open_about_version(context) -> None:
    (request,) = reviews(context)
    assert request["state"] == "open" and request["mode"] == "hard_gate" and request["raisedBy"] == "publish-gate", request
    assert request["id"].startswith(publish_gate.PUBLISH_PREFIX) and request["subject"] == {"type": "story", "id": ITEM_ID}, request
    assert any(link.get("id") == ITEM_ID for link in request["links"]), request


@then("one open hard gate review request asks to take the Story down")
def one_open_unpublish(context) -> None:
    (request,) = reviews(context)
    assert request["state"] == "open" and request["mode"] == "hard_gate" and request["id"].startswith(publish_gate.UNPUBLISH_PREFIX), request
    assert "taking a live Story down" in request["reason"] and "unpublish" in request["ask"], request


@then('the request names the Story, version {version:d} and the title change from "{old}" to "{new}"')
def request_names_change(context, version: int, old: str, new: str) -> None:
    (request,) = reviews(context)
    assert request["reason"] == f"Approve a change to a live Story: {new}", request["reason"]
    assert f"version {version} of this live Story" in request["ask"] and f'title "{old}" -> "{new}"' in request["ask"], request["ask"]
    assert "body changed" in request["ask"] and "Nothing public has changed" in request["ask"], request["ask"]


@then("the refusal names the review request and says nothing public changed")
def refusal_names_request(context) -> None:
    (request,) = reviews(context)
    assert request["id"] in context.error.message and "Nothing public changed" in context.error.message, context.error.message
    assert context.error.details["reviewRequestId"] == request["id"] and context.error.details["live"] is True, context.error.details


@then("the agent's answer is approval-required with a usage line saying a person approves it in the Notification Center")
def agent_answer(context) -> None:
    """The command grammar's form of the refusal (mcp_story_commands raises it from the site's answer; the CLI and the hosted tools print it)."""
    refused = ApprovalRequired(context.error.code, context.error.message, context.error.details)
    context.refusal = refused
    assert refused.code == "approval-required", refused.code
    assert "Notification Center" in refused.usage and context.error.details["reviewRequestId"] in refused.usage, refused.usage


@then("the answer's hint says a person approves the request and that approving it publishes version {version:d}")
def answer_hint(context, version: int) -> None:
    hints = select(Facts("stories publish", {}, result=context.refusal.finding, error=context.refusal.code, surface="cli", is_agent=True))
    person = next(hint for hint in hints if hint["id"] == "stories.approval.person")
    assert person["for"] == "person" and context.refusal.finding["reviewRequestId"] in person["why"], person
    assert f"publishes version {version}" in person["why"] and "do not publish again" in person["why"], person
    assert any(hint.get("command") == f"papyrus reviews show {context.refusal.finding['reviewRequestId']}" for hint in hints), hints


@given('the publish gate refused an agent\'s "{command}" with review request "{request}" for version {version:d} to {action}')
def gate_refused(context, command: str, request: str, version: int, action: str) -> None:
    finding = {"reviewRequestId": request, "versionNumber": version, "action": action, "lineageId": "story-1", "versionId": f"story-1-v{version}"}
    context.hints = select(Facts(command, {}, result=finding, error="approval-required", surface="cli", is_agent=True))


@given('the publish gate refused an agent\'s "{command}" with no review request')
def gate_refused_without_request(context, command: str) -> None:
    context.hints = select(Facts(command, {}, result={}, error="approval-required", surface="cli", is_agent=True))


@then('the hint "{hint_id}" of kind "{kind}" says "{words}"')
def hint_says(context, hint_id: str, kind: str, words: str) -> None:
    found = next((hint for hint in context.hints if hint["id"] == hint_id), None)
    assert found is not None and found["kind"] == kind, context.hints
    assert words in f"{found.get('command') or ''} {found['why']}", found


@then("no hint names an approval")
def no_approval_hint(context) -> None:
    assert not [hint for hint in context.hints if hint["id"].startswith("stories.approval.")], context.hints
