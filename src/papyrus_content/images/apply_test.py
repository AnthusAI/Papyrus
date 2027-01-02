from __future__ import annotations

import json
from dataclasses import replace

import pytest

from papyrus_content.appsync_event import amplify_function_event
from papyrus_content.image_service import handle

from .apply import _body_with_cover, _body_with_inline, _body_without_cover, _remove_line, _IMAGE_LINE, directive_for
from .apply_door import door_handlers
from .handlers import Caller, ImageOperationError, Outcome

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


PICTURE = '::image{src="assets/s/new.png" alt="New"}'
ARTICLE = "# Title\n\nOpening one.\n\nOpening two.\n\n## What changed\n\nChange one.\n\nChange two.\n\n## Further sources\n\n- A source\n"


def test_an_inline_picture_goes_at_the_end_of_the_first_section_by_default_not_after_the_sources():
    placed, where = _body_with_inline(ARTICLE, PICTURE, after_heading=None, after_paragraph=None)
    assert placed.index(PICTURE) > placed.index("Opening two.") and placed.index(PICTURE) < placed.index("## What changed")
    assert placed.replace(f"\n\n{PICTURE}", "", 1) == ARTICLE and where == {"after": "first-section", "before": "What changed"}


def test_an_inline_picture_with_no_headings_goes_at_the_end_and_a_text_that_opens_with_a_heading_uses_that_headings_section():
    assert _body_with_inline("One.\n\nTwo.\n", PICTURE, after_heading=None, after_paragraph=None)[0] == f"One.\n\nTwo.\n\n{PICTURE}\n"
    placed, _ = _body_with_inline("## First\n\nA.\n\n## Second\n\nB.\n", PICTURE, after_heading=None, after_paragraph=None)
    assert placed == f"## First\n\nA.\n\n{PICTURE}\n\n## Second\n\nB.\n"


def test_an_inline_picture_goes_right_below_the_named_heading_whatever_its_case_and_hashes():
    placed, where = _body_with_inline(ARTICLE, PICTURE, after_heading="## what CHANGED", after_paragraph=None)
    assert f"## What changed\n\n{PICTURE}\n\nChange one." in placed and where == {"after": "heading", "heading": "What changed"}


def test_an_inline_picture_goes_after_the_numbered_paragraph_counting_prose_only():
    placed, where = _body_with_inline(ARTICLE, PICTURE, after_heading=None, after_paragraph=3)
    assert f"Change one.\n\n{PICTURE}\n\nChange two." in placed and where == {"after": "paragraph", "paragraph": 3}


def test_an_unknown_heading_or_a_paragraph_out_of_range_is_refused_saying_what_there_is():
    import pytest

    with pytest.raises(ImageOperationError) as heading:
        _body_with_inline(ARTICLE, PICTURE, after_heading="Nowhere", after_paragraph=None)
    assert heading.value.details["headings"] == ["Title", "What changed", "Further sources"]
    with pytest.raises(ImageOperationError) as paragraph:
        _body_with_inline(ARTICLE, PICTURE, after_heading=None, after_paragraph=9)
    assert paragraph.value.details["paragraphs"] == 5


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


# A site whose CLI signs in with the same client as the web (no CURATION_CLI_CLIENT_ID), as Anthus is deployed: every user-pool token is an "unseparated-session".
SHARED_CLIENT_ENVIRONMENT = {"CURATION_WEB_CLIENT_ID": "web", "CURATION_MCP_CLIENT_ID": "mcp"}
AGENT_DECLARATION = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": "Claude Code", "modelName": "claude-opus-5-5", "modelVersionStatus": "unavailable"}


APPLY_INPUT = {"target": {"kind": "story", "lineageId": "story-1"}, "use": "cover", "candidateId": "candidate-upload-1", "alt": "A diagram of a sealed room.", "expectedCurrentVersionId": "v21"}
SAVE_INPUT = {"target": {"kind": "story", "lineageId": "story-1"}, "expectedCurrentVersionId": "v21", "body": "Text.", "reason": "Add the picture.", "pictures": [{"upload": "u1"}]}


class NoProfiles:
    def list_by_index(self, *_):
        return []


class Recorder:
    """Stands in for the apply handlers: records who the function ran as, and the provenance it was told to record on the version."""
    def __init__(self):
        self.calls = []

    def handlers(self, *_args, **_kwargs):
        from papyrus_content.story_provenance import current_provenance

        def image_apply(arguments, caller):
            self.calls.append({"arguments": arguments, "caller": caller, "provenance": current_provenance()})
            return Outcome({"applied": True}, "ours")
        return {"image_apply": image_apply}


@pytest.fixture
def recorder(monkeypatch):
    recorded = Recorder()
    monkeypatch.setattr("papyrus_content.images.apply_server.apply_handlers_for_function", recorded.handlers)
    return recorded


def apply_through(identity_: dict, declaration: dict | None, environment: dict) -> dict:
    payload = {**APPLY_INPUT, **({"provenance": declaration} if declaration is not None else {})}
    event = amplify_function_event("Mutation", "imageWrite", {"op": "image_apply", "input": json.dumps(payload), "requestId": "r-1", "actorKind": "person"}, identity_)
    return handle(event, env=environment, client_factory=NoProfiles, files_factory=lambda client: None)


def test_an_editor_on_a_site_that_shares_one_sign_in_client_between_web_and_cli_applies_a_picture_through_the_command_line(recorder):
    answer = apply_through(identity("web"), {"actorKind": "person"}, SHARED_CLIENT_ENVIRONMENT)
    assert answer["ok"] is True, answer
    assert recorder.calls[0]["arguments"] == APPLY_INPUT
    assert recorder.calls[0]["caller"].through == "signed-in"


def test_the_shared_client_apply_records_the_declared_actor_and_the_verified_sign_in_as_the_versions_provenance(recorder):
    answer = apply_through(identity("web"), AGENT_DECLARATION, SHARED_CLIENT_ENVIRONMENT)
    assert answer["ok"] is True, answer
    call = recorder.calls[0]
    assert call["caller"].kind == "agent" and call["caller"].subject == "Edie"
    assert call["provenance"] == {**AGENT_DECLARATION, "actorSub": "sub-1", "onBehalfOfSub": "sub-1"}
    person = apply_through(identity("web"), {"actorKind": "person"}, SHARED_CLIENT_ENVIRONMENT)
    assert person["ok"] is True and recorder.calls[1]["caller"].kind == "person" and recorder.calls[1]["provenance"] == {"actorKind": "person", "actorSub": "sub-1"}


@pytest.mark.parametrize("op", ["image_apply", "image_story_save"])
def test_the_newsroom_console_on_a_shared_client_declares_nothing_and_is_recorded_as_the_signed_in_person(monkeypatch, op):
    calls = []
    monkeypatch.setattr("papyrus_content.images.apply_server.apply_handlers_for_function",
                        lambda *a, **k: {op: lambda arguments, caller: calls.append((caller, __import__("papyrus_content.story_provenance", fromlist=["x"]).current_provenance())) or Outcome({"ok": 1}, "ours")})
    event = amplify_function_event("Mutation", "imageWrite", {"op": op, "input": json.dumps(APPLY_INPUT if op == "image_apply" else SAVE_INPUT), "requestId": "r-1", "actorKind": "person"}, identity("web"))
    answer = handle(event, env=SHARED_CLIENT_ENVIRONMENT, client_factory=NoProfiles, files_factory=lambda client: None)
    assert answer["ok"] is True, answer
    caller, provenance = calls[0]
    assert caller.kind == "person" and caller.through == "signed-in" and provenance == {"actorKind": "person", "actorSub": "sub-1"}


@pytest.mark.parametrize("who,groups", [("web", ("reader",)), ("web", ()), ("other-sites-client", ("editor",)), ("", ("editor",))])
def test_the_shared_client_apply_refuses_a_user_without_edit_rights_and_a_token_of_another_sites_client(recorder, who, groups):
    answer = apply_through(identity(who, groups), {"actorKind": "person"}, SHARED_CLIENT_ENVIRONMENT)
    assert answer["ok"] is False and answer["error"]["code"] == "not_authorized" and recorder.calls == []


@pytest.mark.parametrize("who", [None, {}, {"claims": {"sub": "", "aud": "web", "cognito:groups": ["editor"]}}])
def test_the_shared_client_apply_refuses_no_identity_and_an_unreadable_one(recorder, who):
    answer = apply_through(who, {"actorKind": "person"}, SHARED_CLIENT_ENVIRONMENT)
    assert answer["ok"] is False and answer["error"]["code"] == "not_authorized" and recorder.calls == []


def test_the_shared_client_apply_refuses_an_iam_caller_which_is_not_a_signed_in_editor(recorder):
    answer = apply_through({"userArn": "arn:aws:iam::1:role/x", "accountId": "1"}, {"actorKind": "person"}, SHARED_CLIENT_ENVIRONMENT)
    assert answer["ok"] is False and answer["error"]["code"] == "not_authorized" and recorder.calls == []


def test_a_shared_client_that_is_also_the_mcp_client_is_still_unreadable_and_refused(recorder):
    answer = apply_through(identity("web"), {"actorKind": "person"}, {"CURATION_WEB_CLIENT_ID": "web", "CURATION_MCP_CLIENT_ID": "web"})
    assert answer["ok"] is False and answer["error"]["code"] == "not_authorized" and recorder.calls == []
