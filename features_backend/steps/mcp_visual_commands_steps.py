"""Steps for features_backend/mcp/mcp-visual-commands.feature: the private tools function with the site's backend replaced by in-memory fakes."""
from __future__ import annotations

from features_backend.fixtures.tool_session import connection_arguments
import importlib.util
import json
import os
import re
import shlex
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from papyrus_content import editorial_checks as editorial
from papyrus_content.guidelines.handlers import with_client as guideline_handlers
from papyrus_content.images.candidates import InMemoryCandidateStore
from papyrus_content.images.generation import generation_handlers
from papyrus_content.images.profile_fakes import FakeBackend
from papyrus_content.command_runner import StaffReads

ENVIRONMENT = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_SITE_HOST")


class Backend(FakeBackend):
    def create_model_attachment_download(self, attachment_id):
        return {"downloadUrl": f"https://example.invalid/preview/{attachment_id}"}


def _handler():
    path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"
    spec = importlib.util.spec_from_file_location("papyrus_mcp_handler_visuals", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def connect(context):
    saved = {key: os.environ.get(key) for key in ENVIRONMENT}

    def restore():
        for key, value in saved.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)

    context.add_cleanup(restore)
    for key in ENVIRONMENT:
        os.environ.pop(key, None)
    os.environ.update({"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", "PAPYRUS_SITE_HOST": "news.example"})
    context.backend, context.store, context.saved_stories = Backend("ours"), InMemoryCandidateStore(), []
    context.handler = _handler()
    context.handler.UserPoolClient = lambda endpoint, token, tenant: context.backend
    for target, name, value in (
        (StaffReads, "document_files", context.backend.document_files),
        (StaffReads, "_bound", lambda self: {**generation_handlers(context.backend, context.store, {}, now=lambda: "2026-12-08T10:00:00Z"),
                                              **guideline_handlers(context.backend, context.backend.document_files)}),
    ):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)


def ask(context, tool, command, **arguments):
    principal = {"kind": "staff", "subject": "an-agent", "idToken": "token"}
    context.result = context.handler.handler({"operation": "call", "principal": principal, "name": tool, "arguments": connection_arguments({"command": command, **arguments})}, None)
    context.answer = context.result["structuredContent"]


@given("a site with MCP with a finished round of two pictures")
def round_of_two(context):
    connect(context)
    context.store.save_round({"roundId": "round-1", "use": "cover", "imageType": "cover-illustration", "brief": "A cabinet", "target": {"kind": "story", "lineageId": "story-1"}})
    for number in (1, 2):
        path = f"newsroom/image-candidates/round-1/candidate-{number}.png"
        context.store.put_file(path, b"png")
        context.store.save_candidate({"id": f"candidate-{number}", "roundId": "round-1", "position": number, "status": "ready", "imageType": "cover-illustration", "model": "image-model",
                                      "provider": "fake", "costUsd": 0.04, "filePath": path, "mediaType": "image/png", "width": 10, "height": 10})
    context.store.picture_attachment = lambda path: {"id": "attachment-for-" + path.rsplit("/", 1)[-1]} if path in context.store.files else None


@when('the agent runs "{command}" on {tool}')
def run_on(context, command, tool):
    ask(context, tool, command)


@then('the answer lists the pictures "{first}" and "{second}" and says the round is done')
def lists_round(context, first, second):
    result = context.answer["result"]
    assert [row["id"] for row in result["candidates"]] == [first, second] and result["done"] is True, context.answer


@then("the answer holds the picture's model and a preview address and not its file path")
def candidate_record(context):
    result = context.answer["result"]
    assert result["candidate"]["model"] == "image-model" and result["previewUrl"].startswith("https://example.invalid/preview/") and "filePath" not in result["candidate"], context.answer


@then('the answer records the pick of "{candidate}" by an agent with the reason "{reason}"')
def pick(context, candidate, reason):
    selection = context.answer["result"]["selection"]
    assert context.answer["result"]["candidateId"] == candidate and selection["byKind"] == "agent" and selection["reason"] == reason, context.answer


@then('the picture "{candidate}" is still ready and no Story was saved')
def still_ready(context, candidate):
    assert context.store.get_candidate(candidate)["status"] == "ready" and not [write for write in context.backend.writes if "Item" in write[1:2]], context.backend.writes


@then('the help lists "{first}" and "{second}" and not "{third}" or "{fourth}"')
def help_lists(context, first, second, third, fourth):
    text = context.answer["result"]["text"]
    assert first in text and second in text and f" {third} " not in text and f" {fourth} " not in text, text


@then('the help lists "{first}" and "{second}"')
def help_lists_two(context, first, second):
    text = context.answer["result"]["text"]
    assert f" {first} " in text and f" {second} " in text, text


# --- figures -----------------------------------------------------------------------------------------------------------------------------------

@given("a site with MCP that stores the neutral design system")
def neutral_site(context):
    from papyrus_content.figures.neutral import neutral_design_system
    from papyrus_content.guidelines import figure_rules

    connect(context)
    for target, name, value in ((StaffReads, "_design_system", lambda self, neutral: neutral_design_system()),
                                (figure_rules, "figure_rules", lambda client, packaged, guidelines=None: {"text": packaged, "source": "packaged", "reference": None})):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)


@when("the agent checks the figure source with a missing alt text on papyrus")
def check_figure(context):
    from papyrus_content.figures.figures_test import METADATA, SOURCE

    ask(context, "papyrus", "figures check --metadata " + shlex.quote(json.dumps({**METADATA, "alt": ""})), body=SOURCE)


@then("the answer is not ok and names the missing alt text")
def not_ok(context):
    result = context.answer["result"]
    assert result["ok"] is False and any("alt" in problem for problem in result["problems"]), context.answer


@then("the answer names the design system and the figure rules it checked against")
def names_rules(context):
    result = context.answer["result"]
    assert result["designSystem"] and result["rules"]["source"] == "packaged", context.answer


# --- guidelines --------------------------------------------------------------------------------------------------------------------------------

RULE = """---
id: https://example.org/id/plain
type: papyrus:Guideline
name: plain-claims
description: No hype words.
kind: writing
scope: publication
severity: error
avoid:
  - game-changing
---
Say what happened, plainly.
"""


@given('a site with MCP whose writing guidelines avoid "{word}"')
def guidelines_site(context, word):
    from papyrus_content.command_runner import Principal

    connect(context)
    adapter = StaffReads(context.backend)
    adapter.site_admin = True
    adapter.guideline_save_version(Principal("staff", "Ada", is_agent=False), kind="writing", files={"plain-claims/GUIDELINE.md": RULE.replace("game-changing", word)},
                                   reason="Rules", expectedCurrentVersionId="none")


@when('the agent checks the draft "{text}" with guidelines drafts check on papyrus')
def check_draft(context, text):
    ask(context, "papyrus", "guidelines drafts check", body=text)


@then('the answer has one error finding for "{word}"')
def one_finding(context, word):
    result = context.answer["result"]
    assert result["summary"]["errors"] == 1 and result["findings"][0]["match"] == word, context.answer


class SiteStore:
    def __init__(self, revision):
        self.row = {"id": "settings", "settings": json.dumps({"languages": {"primary": "en", "enabled": ["en", "es-419"]}}), "updatedAt": revision}
        self.puts = []

    def get_settings(self):
        return self.row

    def list_policies(self):
        return []

    def put_settings(self, values, *, exists, expected_updated_at=None):
        self.puts.append(values)


@given('a site with MCP whose language settings have the revision "{revision}"')
def languages_site(context, revision):
    connect(context)
    context.settings_store = SiteStore(revision)
    started = patch.object(editorial, "GraphQLEditorialStore", lambda **kwargs: context.settings_store)
    started.start()
    context.add_cleanup(started.stop)
    context.backend.graphql = lambda *args, **kwargs: {}


@then('the answer is the error "stale_revision"')
def stale(context):
    assert context.answer["error"]["code"] == "stale_revision", context.answer


@then("the language settings were not written")
def not_written(context):
    assert context.settings_store.puts == []
