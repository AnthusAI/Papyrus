"""The draft post of a Story is built by the site's function, which has the site's address, URL settings and model key (features_backend/mcp/mcp-unified-automation.feature)."""
from __future__ import annotations

import json

import pytest

from papyrus_content.images.handlers import Caller, ImageOperationError  # first: the images package imports the announcements handlers in its own order
from papyrus_content.announcements import handlers, list_handlers, review_handlers


class Client:
    tenant_id = "t"

    def __init__(self, envelope):
        self.envelope, self.calls = envelope, []

    def graphql(self, query, variables):
        self.calls.append((query, variables))
        return {"announcementsRead": json.dumps(self.envelope)}


def test_the_command_asks_the_read_door_and_answers_what_the_site_built(monkeypatch):
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    client = Client({"ok": True, "result": {"lineageId": "s", "post": "text https://news.example/a/1/s/", "sent": False}, "publication": "pub"})
    answer = handlers.signed_in_handlers(lambda: client, door=True)["announcements_dry_run"]({"story": "s"}, Caller(kind="agent", subject="a"))
    assert answer.result["post"].endswith("/a/1/s/")
    query, variables = client.calls[0]
    assert "announcementsRead" in query and variables["op"] == "announcements_dry_run" and variables["actorKind"] == "agent" and json.loads(variables["input"]) == {"story": "s"}


def test_a_refusal_of_the_door_is_the_commands_refusal(monkeypatch):
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    client = Client({"ok": False, "error": {"code": "service_unavailable", "message": "Set SITE_ORIGIN."}})
    with pytest.raises(ImageOperationError) as refused:
        handlers.signed_in_handlers(lambda: client, door=True)["announcements_dry_run"]({"story": "s"}, Caller(kind="person", subject="p"))
    assert "SITE_ORIGIN" in str(refused.value)


def test_the_aws_lane_and_a_spec_client_do_not_use_the_door(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert not review_handlers.uses_read_door("announcements_dry_run", None, None)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH")
    assert not review_handlers.uses_read_door("announcements_dry_run", lambda: None, None)
    assert not review_handlers.uses_read_door("announcements_pause", None, None)


def test_the_door_serves_the_draft_post_with_the_functions_own_environment():
    served = list_handlers.with_client(Client({}), environ={"SITE_ORIGIN": "https://news.example"})
    assert "announcements_dry_run" in served


def test_the_hosted_tools_on_the_aws_lane_still_use_the_door_for_a_persons_own_session(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert review_handlers.uses_read_door("announcements_dry_run", lambda: None, review_handlers.PERSON_SESSION)
    assert not review_handlers.uses_read_door("announcements_pause", lambda: None, review_handlers.PERSON_SESSION)


def test_the_hosted_tools_preview_asks_the_read_door_even_though_the_function_runs_on_the_aws_lane(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    client = Client({"ok": True, "result": {"lineageId": "s", "post": "text https://news.example/a/1/s/", "sent": False}, "publication": "pub"})
    answer = handlers.signed_in_handlers(lambda: client, door=review_handlers.PERSON_SESSION)["announcements_dry_run"]({"story": "s"}, Caller(kind="agent", subject="a"))
    assert answer.result["post"].endswith("/a/1/s/")
    assert client.calls and client.calls[0][1]["op"] == "announcements_dry_run"
