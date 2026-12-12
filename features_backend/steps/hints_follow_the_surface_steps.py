"""Steps for features_backend/guidance/hints-follow-the-surface.feature: hints over MCP and on the command line, and the check that keeps them honest."""
from __future__ import annotations

import io
import json
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.design_system_index import DesignSystemIndex
from features_backend.fixtures.tool_session import call_tool
from papyrus_content import command_runner, grammar_cli
from papyrus_content.hints import Entry
from papyrus_content.hints.checks import guidance_features, table_problems
from papyrus_content.hosted_commands import hosted_commands


@given("a site that stores a design system at version {version:d} with a guide")
def stored(context, version):
    from papyrus_content.figures import design_system_cli

    shown = {"publication": "ours", "version": version, "itemId": "ds-v3", "contentHash": "sha256:x", "savedBy": "Ada", "savedAt": "2026-12-11", "reason": "First",
             "figureRoles": ["ink"], "typeRoles": ["label"], "canvas": {}, "files": ["mapping.json"], "fonts": {}, "examples": [], "settings": {}, "layout": "native",
             "guide": ["README.md"]}
    for name, value in (("read_stored", lambda opened, wanted: object()), ("describe_stored", lambda stored, guide=False: dict(shown))):
        started = patch.object(design_system_cli, name, value)
        started.start()
        context.add_cleanup(started.stop)
    context.client = DesignSystemIndex(version)


@when('the agent reads "{command}" over MCP')
def over_mcp(context, command):
    staff = command_runner.StaffReads(context.client)
    staff.available_commands = hosted_commands({}, tenant=None, single_publication=True)
    context.envelope = call_tool(command_runner.Principal("staff", "an-agent", is_agent=True), "papyrus", {"command": command}, staff=staff)
    assert context.envelope["ok"] is True, context.envelope
    context.found = context.envelope.get("hints", [])


@when('the agent reads "{command}" on the command line')
def on_cli(context, command):
    out, err = io.StringIO(), io.StringIO()
    status = grammar_cli.run([*command.split(), "--json"], client=context.client, out=out, err=err)
    assert status == 0, err.getvalue()
    context.envelope = json.loads(out.getvalue())
    context.found = context.envelope.get("hints", [])


def _hint(context, hint_id):
    found = [hint for hint in context.found if hint["id"] == hint_id]
    assert len(found) == 1, context.found
    return found[0]


# 'a hint ... has the command ...' is shared with picture_guidance_hints_steps.py; it reads context.found.


@then('no hint names "{first}" or "{second}" as a command')
def none_named(context, first, second):
    assert not [hint for hint in context.found if first in hint.get("command", "") or second in hint.get("command", "")], context.found


@then('a hint "{hint_id}" is words for a person on the command line')
def words(context, hint_id):
    hint = _hint(context, hint_id)
    assert "command" not in hint and hint["for"] == "command-line" and "person's machine" in hint["why"], hint


@then("the result names no papyrus command")
def result_clean(context):
    assert "papyrus " not in json.dumps(context.envelope["result"]), context.envelope["result"]


@given('a hint entry "{hint_id}" after "{words}" names "{command}" with words for a person "{elsewhere}"')
def entry(context, hint_id, words, command, elsewhere):
    context.entry = Entry(id=hint_id, after=words, when="design_system_shown", kind="related", why="A plain reason.", command=command,
                          elsewhere=None if elsewhere == "none" else elsewhere)
    context.features = guidance_features() + f"\n      | {hint_id} |\n"
