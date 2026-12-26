"""Steps for features_backend/cli/cli-operator-session-grammar.feature. The typing, exit code, error and output steps are those of cli-grammar-front-end.feature."""
from __future__ import annotations

from features_backend.fixtures.tool_session import call_tool as configured_tool
import io
import json
import os
import shlex
import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
for _path in (str(ROOT / "src"), str(ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from papyrus import cli  # noqa: E402
from papyrus_content import cli_user_auth, grammar_cli, command_runner  # noqa: E402
from papyrus_content.figures import design_system_cli, records  # noqa: E402
from papyrus_content.parity import adapter as parity_adapter  # noqa: E402


def _patch(context, target, name, value):
    started = patch.object(target, name, value)
    started.start()
    context.add_cleanup(started.stop)


@given("the checkout guard would refuse every command")
def guard_refuses(context):
    def refuse(args, **options):
        raise ValueError("papyrus-root-guard\tblocked\tcross-root invocation detected")

    _patch(context, cli, "_enforce_root_guard", refuse)


@given('the environment names the site "{host}", which the person has not signed in to')
def ghost_site(context, host):
    context.execute_steps('Given the person has signed in to "alpha.example" only')   # makes the CLI world, which owns the environment
    started = patch.dict(os.environ, {"PAPYRUS_SITE": host})
    started.start()
    context.add_cleanup(started.stop)


@given("the CLI records the functions that commands wrap")
def records_functions(context):
    context.wrapped = []
    _patch(context, grammar_cli, "_call_function", lambda verb, argv: context.wrapped.append((verb.words, list(argv))) or 0)
    _patch(context, parity_adapter, "_function_of", lambda plan: lambda argv: context.wrapped.append((plan.words, list(argv))) or 0)   # a verb moved onto the caller's token


@given("renewing a session is an error")
def renewing_is_an_error(context):
    class Session:
        def __init__(self, config):
            self.config = config

        def headers(self, endpoint):
            raise AssertionError("the session was renewed")

        def status(self):
            return {"signed_in": True}

    _patch(context, cli_user_auth, "session_for", Session)


@then('the CLI succeeds with exit code {code:d}')
def succeeds(context, code):
    assert context.grammar_cli.status == code, (context.grammar_cli.status, context.grammar_cli.err)


@then('the function of "{words}" received the words "{argv}"')
def received(context, words, argv):
    assert (words, shlex.split(argv)) in context.wrapped, context.wrapped


@then("no wrapped function ran")
def nothing_ran(context):
    assert context.wrapped == [], context.wrapped


# --- the design system through the papyrus tool ---------------------------------------------------------------------------------------------------------

DESIGN = {"publication": "pub", "version": 2, "itemId": "item-2", "contentHash": "abc", "savedBy": "Ada", "savedAt": "2026-12-01T00:00:00Z", "reason": "New font",
          "figureRoles": ["accent"], "typeRoles": ["body"], "canvas": {}, "files": ["mapping.json"], "fonts": {}, "examples": ["one"], "settings": {}}


@given("a site that stores a design system at version {number:d}")
def stores_design_system(context, number):
    info = {**DESIGN, "version": number}
    _patch(context, records, "open_records", lambda client=None: object())
    _patch(context, design_system_cli, "read_stored", lambda opened, version: object())
    _patch(context, design_system_cli, "describe_stored", lambda stored, guide=False: info)
    context.design_info = info


@when('the agent runs "{command}" on the papyrus tool')
def tool_runs(context, command):
    staff = command_runner.StaffReads(object())
    context.tool_answer = configured_tool(command_runner.Principal("staff", "agent", is_agent=True), "papyrus", {"command": command}, staff=staff)


@then("the tool answers with the design system at version {number:d}")
def tool_answers(context, number):
    answer = context.tool_answer
    assert answer["ok"] is True and answer["result"]["designSystem"]["version"] == number, answer


@then("the command line prints the same design system as lines")
def command_line_prints(context):
    out = io.StringIO()
    status = grammar_cli.run(["figures", "design", "show"], client=object(), out=out, err=io.StringIO())
    lines = [line for line in out.getvalue().splitlines() if not line.startswith("hint\t")]   # what to do next follows as hint lines
    assert status == 0 and lines == design_system_cli.show_lines(context.design_info), out.getvalue()
