from __future__ import annotations

import json
from dataclasses import replace

import pytest

from papyrus_content.appsync_event import amplify_function_event
from papyrus_content.image_service import handle

from .apply import _body_with_cover, _body_without_cover, _remove_line, _IMAGE_LINE, directive_for
from .apply_door import door_handlers
from .handlers import Caller, ImageOperationError

ENVIRONMENT = {"CURATION_WEB_CLIENT_ID": "web", "CURATION_CLI_CLIENT_ID": "cli", "CURATION_MCP_CLIENT_ID": "mcp"}


def test_a_directive_names_the_picture_its_dark_twin_alt_caption_and_credit_without_breaking_out_of_its_attributes():
    line = directive_for("assets/s/a.png", alt='A "quoted" {chart}', dark="assets/s/a.dark.png", caption="Fig 1", credit="Photo: A. Person")
    assert line == '::image{src="assets/s/a.png" srcDark="assets/s/a.dark.png" alt="A quoted chart" caption="Fig 1" credit="Photo: A. Person"}'


def test_a_new_cover_takes_the_place_of_the_earlier_covers_line_and_a_first_cover_goes_above_everything():
    body = 'Intro.\n\n::image{src="assets/s/old.png" alt="Old"}\n\nMore.\n'
    replaced, line = _body_with_cover(body, '::image{src="assets/s/new.png" alt="New"}', {"assets/s/old.png"})
    assert replaced == 'Intro.\n\n::image{src="assets/s/new.png" alt="New"}\n\nMore.\n' and line == '::image{src="assets/s/old.png" alt="Old"}'
    first, none = _body_with_cover("Intro.\n", '::image{src="assets/s/new.png" alt="New"}', set())
    assert first == '::image{src="assets/s/new.png" alt="New"}\n\nIntro.\n' and none is None


def test_taking_a_cover_off_puts_back_the_line_it_replaced_or_removes_its_own():
    body = 'Intro.\n\n::image{src="assets/s/new.png" alt="New"}\n\nMore.\n'
    assert _body_without_cover(body, "assets/s/new.png", '::image{src="assets/s/old.png" alt="Old"}') == 'Intro.\n\n::image{src="assets/s/old.png" alt="Old"}\n\nMore.\n'
    assert _body_without_cover(body, "assets/s/new.png", None) == "Intro.\n\nMore.\n"
    found = next(_IMAGE_LINE.finditer(body))
    assert _remove_line(body, found) == "Intro.\n\nMore.\n"


def identity(client: str, groups=("editor",)) -> dict:
    return {"claims": {"sub": "sub-1", "name": "Edie", "aud": client, "token_use": "id", "cognito:groups": list(groups)}, "groups": list(groups)}


def door(op: str, identity_: dict, input_: dict) -> dict:
    event = amplify_function_event("Mutation", "imageWrite", {"op": op, "input": json.dumps(input_), "requestId": "r-1", "actorKind": "person"}, identity_)
    return handle(event, env=ENVIRONMENT, client_factory=lambda: object(), files_factory=lambda client: None)


@pytest.mark.parametrize("client,groups", [("unknown-client", ("editor",)), ("web", ("reader",))])
def test_the_door_refuses_a_sign_in_that_is_not_a_staff_session_of_a_known_client(client, groups):
    answer = door("image_apply", identity(client, groups), {})
    assert answer["ok"] is False and answer["error"]["code"] == "not_authorized"


def test_the_door_refuses_a_declaration_that_does_not_fit_the_sign_in_client():
    event = amplify_function_event("Mutation", "imageWrite", {"op": "image_apply", "input": json.dumps({"provenance": {"actorKind": "person"}}), "requestId": "r-1", "actorKind": "person"}, identity("mcp"))
    answer = handle(event, env=ENVIRONMENT, client_factory=lambda: object(), files_factory=lambda client: None)
    assert answer["error"]["code"] == "invalid_input" and answer["error"]["details"]["path"] == "provenance"


class Client:
    def __init__(self, answer):
        self.answer, self.sent = answer, []

    def graphql(self, query, variables=None):
        self.sent.append(variables)
        return {"imageWrite": json.dumps(self.answer)}


def test_the_command_side_hands_back_the_functions_refusal_unchanged():
    refusal = {"ok": False, "error": {"code": "stale_version", "message": "The Story has changed.", "retryable": False, "details": {"currentVersionId": "v2"}}}
    client = Client(refusal)
    with pytest.raises(ImageOperationError) as caught:
        door_handlers(lambda: client)["image_apply"]({"candidateId": "c"}, Caller(kind="person", subject="Edie"))
    assert caught.value.code == "stale_version" and caught.value.details == {"currentVersionId": "v2"}
    assert json.loads(client.sent[0]["input"]) == {"candidateId": "c"} and client.sent[0]["op"] == "image_apply" and client.sent[0]["actorKind"] == "person"


def test_the_command_side_returns_the_functions_result():
    client = Client({"ok": True, "op": "image_unapply", "publication": "ours", "result": {"restored": "placeholder"}, "warnings": []})
    outcome = door_handlers(lambda: client)["image_unapply"]({"mediaAssetId": "m"}, replace(Caller(kind="agent", subject="AI"), request_id="same"))
    assert outcome.result == {"restored": "placeholder"} and client.sent[0]["requestId"] == "same" and client.sent[0]["actorKind"] == "agent"
