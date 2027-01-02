"""Steps for features_backend/guidance/picture-guidance-hints.feature: the lead-up hints for pictures, on the papyrus tool and from the hint table."""
from __future__ import annotations

import json
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.tool_session import call_tool
from papyrus_content import command_runner
from papyrus_content.figures.figures_test import METADATA, SOURCE
from papyrus_content.hints import Facts, select
from papyrus_content.hosted_commands import hosted_commands


class _Records:
    def __init__(self, version):
        self.version = version

    def current_row(self):
        return None if self.version is None else {"versionNumber": self.version}


def _site(context, version):
    from papyrus_content.figures import records
    from papyrus_content.guidelines import figure_rules

    for target, name, value in ((records, "open_records", lambda client=None: _Records(version)),
                                (figure_rules, "figure_rules", lambda client, packaged, guidelines=None: {"text": packaged, "source": "packaged", "reference": None}),
                                (command_runner.StaffReads, "_design_system", lambda self, neutral: __import__("papyrus_content.figures.neutral", fromlist=["x"]).neutral_design_system())):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)


@given("a site with MCP that stores a design system at version {version:d}")
def stores_one(context, version):
    _site(context, version)


@given("a site with MCP that stores no design system")
def stores_none(context):
    _site(context, None)


@when('an agent sends "{command}" to the papyrus tool for picture guidance')
def send(context, command):
    staff = command_runner.StaffReads(object())
    staff.available_commands = hosted_commands({}, tenant=None, single_publication=True)
    argv = command.split()
    arguments = {}
    if argv[:2] == ["figures", "check"]:
        argv += ["--metadata", json.dumps({**METADATA, "slug": "flow"})]
        arguments["body"] = SOURCE
    context.envelope = call_tool(command_runner.Principal("staff", "an-agent", is_agent=True), "papyrus", {"argv": argv, **arguments}, staff=staff)
    assert context.envelope["ok"] is True, context.envelope
    context.found = context.envelope.get("hints", [])


def _hint(context, hint_id):
    found = [hint for hint in context.found if hint["id"] == hint_id]
    assert len(found) == 1, context.found
    context.hint = found[0]
    return found[0]


@then('a hint "{hint_id}" of kind "{kind}" has the command "{command}"')
def kind_and_command(context, hint_id, kind, command):
    hint = _hint(context, hint_id)
    assert hint["kind"] == kind and hint["command"] == command, hint


@then("its why says the site has a design system for figures at version {version:d}")
def why_version(context, version):
    assert f"has a design system for figures (version {version})" in context.hint["why"], context.hint


@then('a hint "{hint_id}" of kind "{kind}" has no command')
def no_command(context, hint_id, kind):
    hint = _hint(context, hint_id)
    assert hint["kind"] == kind and "command" not in hint, hint


@then("its why says never to invent a brand and to use --neutral-default")
def why_never(context):
    assert "never invent a brand" in context.hint["why"] and "--neutral-default" in context.hint["why"], context.hint


@then('no hint names "{words}"')
def no_hint_names(context, words):
    assert not [hint for hint in context.found if words in hint.get("command", "")], context.found


ARGUMENTS = {
    'the Story "story-1"': {"story": "story-1"},
    'a JPEG for the Story "story-1"': {"story": "story-1", "filename": "a.jpg", "mediaType": "image/jpeg", "byteSize": 10, "sha256": "0" * 64},
    'an SVG for the Story "story-1"': {"story": "story-1", "filename": "a.svg", "mediaType": "image/svg+xml", "byteSize": 10, "sha256": "0" * 64},
    'the Story "story-1" and the image type "cover-photo"': {"story": "story-1", "imageType": "cover-photo", "upload": "picture-upload-1"},
    "the design system asked for": {"withDesignSystem": True},
}


@when('the answer to "{command}" is built with {arguments}')
def build(context, command, arguments):
    result = {"ok": True, "figureDesignSystem": {"stored": True}} if arguments == "the design system asked for" else {"ok": True}
    context.found = select(Facts(command, ARGUMENTS[arguments], result=result, surface="mcp", runnable=lambda verb: True))


@then('a hint "{hint_id}" has the command "{command}"')
def has_command(context, hint_id, command):
    assert _hint(context, hint_id)["command"] == command, context.hint


@then('its why says "{words}"')
def why_says(context, words):
    assert words in context.hint["why"], context.hint


@then('the hint "{hint_id}" lists "{flag}" among the flags to add')
def lists_flag(context, hint_id, flag):
    assert flag in _hint(context, hint_id)["needs"], context.hint


@then('no hint is "{hint_id}"')
def no_hint(context, hint_id):
    assert not [hint for hint in context.found if hint["id"] == hint_id], context.found


@given("a site for candidates that stores {what}")
def site_that_stores(context, what):
    from papyrus_content.images.profile_fakes import FakeBackend, profile_copy

    if what not in ("no image guidelines", "image guidelines"):
        raise NotImplementedError(what)
    context.image_client = FakeBackend("ours", profile=profile_copy() if what == "image guidelines" else None)


@when('an agent adds a candidate picture to the Story "{story}" under the image type "{image_type}"')
def add_candidate(context, story, image_type):
    staff = command_runner.StaffReads(context.image_client)
    started = patch.object(command_runner.StaffReads, "image_add_candidate", lambda self, principal, **arguments: {"ok": True, "op": "image_candidate_add", "result": {"candidate": {"id": "c-1"}}})
    started.start()
    context.add_cleanup(started.stop)
    result = command_runner.run_command(command_runner.Principal("staff", "someone"), "images candidates create",
                                        {"story": story, "imageType": image_type, "upload": "picture-upload-1"}, staff=staff)
    context.found = select(Facts("images candidates create", {"story": story, "imageType": image_type}, result=result, surface="mcp", runnable=lambda verb: True))


@then('a hint "{hint_id}" has no command and says not to make up style rules')
def no_style(context, hint_id):
    hint = _hint(context, hint_id)
    assert "command" not in hint and "do not make up style rules" in hint["why"], hint
