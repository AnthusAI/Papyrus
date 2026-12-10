"""Steps for features_backend/mcp/cli-mcp-parity.feature: one command line through grammar_cli.run and through call_unified_tool, on the same fake staff adapter."""
import io
import json
import os
import shlex
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.tool_session import AGENT_ENV, call_tool as configured_tool
from papyrus_content import grammar_cli
from papyrus_content.command_runner import Principal, StaffReads

SURFACE_ONLY_FIELDS = ()
STORY_CARD = {"id": "story-1-v1", "revision": '["2026-12-01T00:00:00Z",null]', "starRating": 2, "title": "A fixed Story"}
REFERENCE_PAGE = {"items": [{"lineageId": "reference-1", "title": "A fixed Reference"}], "total": 1}
TODAY_ANSWER = {"day": "2026-12-07", "waiting": [], "rows": []}


class FixedStaffAdapter(StaffReads):
    """The staff adapter both surfaces share: it answers every read verb with a fixed card and echoes the arguments it received, so a surface that parses a line differently shows."""

    site_names = set()
    site_admin = False

    def story_get(self, principal, **arguments):
        return {"story": STORY_CARD, "received": arguments}

    def reference_search(self, principal, **arguments):
        return {**REFERENCE_PAGE, "received": arguments}

    def today(self, principal, **arguments):
        return {**TODAY_ANSWER, "received": arguments}

    def _story_current(self, principal, *, lineageId):
        return {"story": STORY_CARD}


def _strip_surface_only(answer):
    return {key: value for key, value in answer.items() if key not in SURFACE_ONLY_FIELDS}


@given("a site whose staff adapter gives fixed answers for stories, references and Today")
def fixed_adapter(context):
    context.parity_staff = FixedStaffAdapter(None)
    environment = patch.dict(os.environ, AGENT_ENV)
    environment.start(); context.add_cleanup(environment.stop)
    for name, replacement in (("_staff", lambda client, verb: context.parity_staff), ("_site_for", lambda verb, site: None)):
        patched = patch.object(grammar_cli, name, replacement)
        patched.start(); context.add_cleanup(patched.stop)


@when('the agent runs "{line}" on the command line with --json and on the {tool} tool')
def runs_on_both(context, line, tool):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        context.parity_status = grammar_cli.run([*shlex.split(line), "--json"], client=object(), out=out, err=err)
    context.parity_cli = json.loads(out.getvalue())
    context.parity_tool = configured_tool(Principal("staff", "editor", is_agent=True), tool, {"command": line}, staff=context.parity_staff)


@then("the two JSON results are equal, and the only fields left out of the comparison are the surface-only ones named here: none")
def results_equal(context):
    assert _strip_surface_only(context.parity_cli) == _strip_surface_only(context.parity_tool), (context.parity_cli, context.parity_tool)
    assert context.parity_cli["ok"] is True, context.parity_cli


@then('both results are the error "{code}" with the same usage line "{usage}"')
def same_usage(context, code, usage):
    for answer in (context.parity_cli, context.parity_tool):
        assert answer["ok"] is False and answer["error"]["code"] == code and answer["error"]["usage"] == usage, answer
    assert context.parity_cli == context.parity_tool
    assert context.parity_status == 2
