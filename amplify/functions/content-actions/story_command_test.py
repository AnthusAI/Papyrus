"""``storyCommand``: only a verified editor, and the actor and the right to approve follow the sign-in client (PPY-617c64, PPY-802c06)."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("content_actions_handler", Path(__file__).with_name("handler.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

ISSUER = "https://cognito-idp.test/pool"


def identity(client, groups=("editor",), issuer=ISSUER):
    return {"sub": "sub-1", "issuer": issuer, "username": "sam", "claims": {"sub": "sub-1", "aud": client, "token_use": "id", "cognito:groups": list(groups)}}


@pytest.fixture(autouse=True)
def clients(monkeypatch):
    monkeypatch.setenv("PAPYRUS_USER_POOL_ISSUER", ISSUER)
    monkeypatch.setenv("CURATION_WEB_CLIENT_ID", "web")
    monkeypatch.setenv("CURATION_CLI_CLIENT_ID", "cli")
    monkeypatch.setenv("CURATION_MCP_CLIENT_ID", "mcp")


def test_story_command_requires_a_verified_editor():
    for bad in (identity("web", groups=("reader",)), identity("web", issuer="https://elsewhere"), {}):
        with pytest.raises(PermissionError):
            module.story_command_action({"operation": "publish", "arguments": {}}, {"identity": bad}, client=object(), services=object())


def test_actor_and_approval_follow_the_sign_in_client(monkeypatch):
    monkeypatch.setattr("papyrus_content.signed_in_person.profile_display_name", lambda client, sub: "Sam Editor")
    monkeypatch.setattr("papyrus_content.signed_in_person.public_profile_handle", lambda client, sub: None)   # the test's client is a bare object: the handle read is not what it checks
    seen = {}
    monkeypatch.setattr("papyrus_content.story_operations.run_story_operation", lambda name, arguments, client, caller, services: seen.update(caller=caller) or {"ok": True})
    expected = {"web": ("sam", "sub-1", "newsroom-session"), "cli": ("Sam Editor via cli", None, "cli-session"), "mcp": ("agent:sub-1", None, "mcp-session")}
    for client, (actor, person, lane) in expected.items():
        provenance = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": "Claude Code", "modelName": "test-model", "modelVersionStatus": "unavailable"} if client == "mcp" else {"actorKind": "person"}   # a write declares who made it (the MCP lane takes agents only)
        module.story_command_action({"operation": "publish", "arguments": {}, "provenance": provenance}, {"identity": identity(client)}, client=object(), services=object())
        assert (seen["caller"].actor, seen["caller"].person, seen["caller"].lane) == (actor, person, lane)
    assert module.story_command_caller(identity("mcp")).draft_actor == "AI" and module.story_command_caller(identity("cli"), object()).draft_actor == "Sam Editor via cli"
