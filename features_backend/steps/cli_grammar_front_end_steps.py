"""Steps for features_backend/cli/cli-grammar-front-end.feature: the papyrus CLI through papyrus.cli.main. No network, login or AWS."""
from features_backend.fixtures.tool_session import call_tool as configured_tool
import base64
import dataclasses
import io
import json
import re
import os
import shlex
import sys
import types
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from papyrus import cli
from papyrus_content import command_grammar, grammar_cli, grammar_help, command_runner, mcp_tools, navigation_commands, site_document
from papyrus_content import cli_user_auth, graphql_authoring
from papyrus_content.cli_user_auth import save_selection
from papyrus_content.command_registry import BY_PATH, GRAMMAR, OPERATOR_WRITE, Verb
from procedures.newsroom.tests.test_cli_multisite_auth import site

OVERVIEW = {
    "state": "ready", "asOf": "2026-12-07T09:00:00Z", "day": "2026-12-07", "timeZone": "UTC", "timeZoneNote": None, "waiting": [], "goingOut": [],
    "attention": [], "due": [], "overdue": [], "didNotRun": [], "sends": [],
    "rows": [{"key": "responsibility:edit", "kind": "responsibility", "title": "Editing", "automationIds": [], "reasons": {}, "costUsd": 0.5,
              "costKnownRuns": 1, "costUnknownRuns": 0,
              "counts": {"acted": 1, "nothing": 0, "asked": 0, "failed": 0, "unknown": 0, "notFinished": 0, "beforeOutcomes": 0},
              "runs": [{"runId": "run-1", "requestedAt": "2026-12-07T08:00:00Z", "outcomeShown": "Did it", "costUsd": 0.5, "error": None}]}],
    "totals": {"runs": 1, "counts": {"acted": 1, "nothing": 0, "asked": 0, "failed": 0, "unknown": 0, "notFinished": 0, "beforeOutcomes": 0},
               "costUsd": 0.5, "costKnownRuns": 1, "costUnknownRuns": 0},
}
WRAPPED = []


def run_wrapped(argv):
    WRAPPED.append(argv)


class Backend:
    """A fake site: it answers todayOverview and records which endpoint the front end chose."""

    def __init__(self, endpoint=None):
        self.endpoint, self.asked = endpoint, []

    def graphql(self, query, variables=None):
        self.asked.append(self.endpoint)
        return {"todayOverview": json.dumps(OVERVIEW)}


def _world(context):
    if getattr(context, "grammar_cli", None) is not None:
        return context.grammar_cli
    temporary = tempfile.TemporaryDirectory()
    context.add_cleanup(temporary.cleanup)
    root = Path(temporary.name)
    (root / "work").mkdir()
    world = type("World", (), {})()
    world.roles, world.tenants, world.backends, world.answers_today = {}, {}, [], False
    world.status, world.out, world.err = None, "", ""
    environment = {name: value for name, value in os.environ.items() if name == "PAPYRUS_PROVENANCE" or not name.startswith(("PAPYRUS_", "AWS_"))}
    environment["PAPYRUS_CLI_STATE_DIR"] = str(root / "state")
    patcher = patch.dict(os.environ, environment, clear=True)
    patcher.start(); context.add_cleanup(patcher.stop)
    here = os.getcwd()
    os.chdir(root / "work"); context.add_cleanup(lambda: os.chdir(here))

    class Session:
        def __init__(self, config):
            self.config = config

        def status(self):
            return {"signed_in": self.config.publication[len("https://"):] in world.roles}

        def headers(self, endpoint):
            groups = [world.roles[self.config.publication[len("https://"):]]]
            part = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
            return {"Authorization": f"{part({'alg': 'none'})}.{part({'cognito:groups': groups})}.signature"}

    def create_client(*arguments, **options):
        endpoint = os.environ.get("PAPYRUS_SITE") or ""
        backend = Backend(endpoint)
        world.backends.append(backend)
        return backend, {}

    for target, name, value in (
        (cli_user_auth, "session_for", Session),
        (site_document, "for_site", lambda origin, **options: {"tenant_id": world.tenants[origin[len("https://"):]]} if origin[len("https://"):] in world.tenants else {}),
        (graphql_authoring, "create_authoring_client", create_client),
    ):
        started = patch.object(target, name, value)
        started.start(); context.add_cleanup(started.stop)
    context.grammar_cli = world
    return world


def run_line(context, line):
    world = _world(context)
    arguments = shlex.split(line)[1:]
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            world.status = cli.main(arguments)
        except SystemExit as stop:
            world.status = int(stop.code or 0)
    world.out, world.err = out.getvalue(), err.getvalue()


@given('the person has signed in to "{first}" and "{second}"')
def signed_in_two(context, first, second):
    world = _world(context)
    for host in (first, second):
        save_selection(site(host))
        world.roles[host] = "editor"


@given('the person has signed in to "{host}" only')
def signed_in_one(context, host):
    world = _world(context)
    save_selection(site(host))
    world.roles[host] = "editor"


@given('the sign-in to "{host}" carries the group "{group}"')
def carries_group(context, host, group):
    _world(context).roles[host] = group


@given('the site "{host}" has the tenant id "{tenant}"')
def publishes_tenant(context, host, tenant):
    _world(context).tenants[host] = tenant


@given('the person has signed out of "{host}"')
def signed_out(context, host):
    _world(context).roles.pop(host, None)


@given("the site reports one responsibility that ran today")
def answers_today(context):
    _world(context).answers_today = True


@given('the group "{group}" has the operator command "{words}" that wraps a CLI function')
def operator_command(context, group, words):
    _world(context)
    verb = Verb("", group, words.split()[-1], "Discover", "Tidy up.", "Tidies up.", (f"papyrus {words}",), lane=OPERATOR_WRITE,
                cli_function="feature_fake_cli_function:run_wrapped")
    fake = types.ModuleType("papyrus_content.feature_fake_cli_function")   # behave runs this file on its own, so the function lives in a module the CLI can import
    fake.run_wrapped = run_wrapped
    module = patch.dict(sys.modules, {fake.__name__: fake})
    module.start(); context.add_cleanup(module.stop)
    started = patch.dict(BY_PATH, {verb.path: verb})
    started.start(); context.add_cleanup(started.stop)
    for module in (command_grammar, grammar_help, mcp_tools):
        patched = patch.object(module, "GRAMMAR", (*GRAMMAR, verb))
        patched.start(); context.add_cleanup(patched.stop)
    WRAPPED.clear()


@when('the person types "{line}"')
def agent_runs(context, line):
    run_line(context, line)


@then('running "{line}" prints that guide')
def prints_guide(context, line):
    run_line(context, line)
    assert context.grammar_cli.out.startswith("# "), context.grammar_cli.out[:100]


@then('running "{line}" asks the backend of "{host}"')
def asks_backend(context, line, host):
    world = context.grammar_cli
    world.backends.clear()
    run_line(context, line)
    assert world.status == 0 and world.backends and world.backends[-1].endpoint == host, (world.status, world.err, [b.endpoint for b in world.backends])


@then("the CLI output lists the groups today and sites under their newsroom job headings")
def groups_by_job(context):
    out = context.grammar_cli.out
    assert out.index("Daily & Discovery") < out.index("  today ") < out.index("System & Navigation") < out.index("  sites ")


@then("the CLI output then lists no group as not yet in the new grammar")
def no_group_not_yet(context):
    out = context.grammar_cli.out
    assert "Not yet in the new grammar" not in out and "Signing in (which lane a command calls the site with):" in out and "  editorial " not in out


@then('the CLI output lists "{word}" under the stage "{stage}" tagged read')
def lists_under_stage(context, word, stage):
    out = context.grammar_cli.out
    assert out.index(stage) < out.index(f"  {word}  [read]"), out


@then('the CLI output lists "{word}" under the stage "{stage}" tagged write')
def lists_under_stage_write(context, word, stage):
    out = context.grammar_cli.out
    assert out.index(stage) < out.index(f"  {word}  [write]"), out


@then('the first line of the CLI output is "{line}"')
def first_line(context, line):
    assert context.grammar_cli.out.splitlines()[0] == line, context.grammar_cli.out


@then("the CLI output says it reads only, and shows the flags and an example")
def reads_only(context):
    out = context.grammar_cli.out
    assert "[read] Reads only. Lane: editorial." in out and "--time-zone" in out and "papyrus today --day 2026-12-07" in out


@then('the CLI output starts with "{text}"')
def output_starts(context, text):
    assert context.grammar_cli.out.startswith(text), context.grammar_cli.out[:200]


@then("the CLI output lists the workflow guides, the task recipes among them, and no second list")
def lists_guides(context):
    out = context.grammar_cli.out
    assert out.startswith("Workflow guides") and "getting-started" in out and "write-story" in out and "Older task recipes" not in out, out[:300]


VERSIONS = {"versions": [{"id": "story-1-v1", "versionNumber": 1, "versionState": "draft"}]}


@given('the hosted handler of "stories versions list" answers with one saved version')
def versions_handler(context):
    _world(context)
    started = patch.object(command_runner.StaffReads, "story_versions_list", lambda self, principal, **arguments: dict(VERSIONS))
    started.start()
    context.add_cleanup(started.stop)


@then("the CLI succeeds with the answer of the hosted handler")
def succeeds_with_the_answer(context):
    assert context.grammar_cli.status == 0, context.grammar_cli.err
    assert json.loads(context.grammar_cli.out)["result"] == VERSIONS, context.grammar_cli.out


@then('the CLI output is the envelope the papyrus tool returns for "{command}"')
def same_envelope(context, command):
    staff = command_runner.StaffReads(Backend())
    expected = configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus", {"command": command}, staff=staff)
    assert json.loads(context.grammar_cli.out) == expected


@then("the CLI fails with exit code {code:d}")
def fails_with(context, code):
    assert context.grammar_cli.status == code, (context.grammar_cli.status, context.grammar_cli.err)


@then('the CLI error says "{text}" and shows the usage line of today')
def error_with_usage(context, text):
    err = context.grammar_cli.err
    assert text in err and "Usage: papyrus today [--day VALUE] [--time-zone VALUE] [--runs] [--attention-limit N] [--attention-next-token VALUE]" in err, err


@then('the CLI error says "{text}"')
def error_says(context, text):
    assert text in context.grammar_cli.err, context.grammar_cli.err


@then('the CLI error names only current commands, and no removed one')
def error_names_current_commands(context):
    err = context.grammar_cli.err
    named = set(re.findall(r"\b[a-z]+(?:-[a-z]+)+\b", err.split("Usage:", 1)[-1])) if "Usage:" in err else set()
    current = {word for verb in GRAMMAR for word in verb.path}
    assert named <= current and "is now" not in err and "was removed" not in err, err


@then('the CLI succeeds and asked the backend of "{host}"')
def succeeds_asked(context, host):
    world = context.grammar_cli
    assert world.status == 0 and world.backends[-1].endpoint == host, (world.status, world.err, world.out[:200])


@then('the CLI output has the line "{line}"')
def has_line(context, line):
    assert line in context.grammar_cli.out.splitlines(), context.grammar_cli.out


@then('the CLI output has a line for "{title}" with its count and its cost')
def has_group_line(context, title):
    assert any(line.startswith(f"  {title}: ") and "Did it 1" in line and "$0.50" in line for line in context.grammar_cli.out.splitlines()), context.grammar_cli.out


@then("the CLI output has no run lines")
def no_run_lines(context):
    assert not [line for line in context.grammar_cli.out.splitlines() if line.startswith("run\t")]


@then('the CLI output has a run line for "{title}"')
def run_line_for(context, title):
    assert any(line.startswith(f"run\t{title}\t") for line in context.grammar_cli.out.splitlines()), context.grammar_cli.out


@then('the CLI function received the words "{words}"')
def function_received(context, words):
    assert WRAPPED == [shlex.split(words)], WRAPPED
