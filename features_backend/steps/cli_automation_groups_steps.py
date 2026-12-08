"""Steps for features_backend/cli/cli-automation-groups-renamed.feature: the papyrus CLI through papyrus.cli.main. No network, login or AWS."""
import io
import json
import os
import shlex
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from papyrus import cli
from papyrus_content import cli_user_auth, graphql_authoring, grammar_cli
from papyrus_content.command_grammar import usage_line
from papyrus_content.command_registry import BY_PATH


def run_line(context, line, *extra):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            context.status = cli.main([*shlex.split(line)[1:], *extra])
        except SystemExit as stop:
            context.status = int(stop.code or 0)
    context.out, context.err = out.getvalue(), err.getvalue()


@when('someone runs "{line}"')
def runs(context, line):
    context.ran = []
    with patch.object(graphql_authoring, "create_authoring_client", side_effect=lambda *a, **k: context.ran.append("client")):
        run_line(context, line)


@then('the command is refused with "{message}" and the usage of {words}')
def refused(context, message, words):
    assert context.status == 2 and message in context.err, (context.status, context.err)
    assert usage_line(BY_PATH[tuple(words.split())]) in context.err, context.err


@then("no site call was made")
def nothing_ran(context):
    assert context.ran == [] and context.out == ""


class ReviewClient:
    tenant_id = None

    def __init__(self):
        self.row = {"id": "review-1", "subject": json.dumps({"type": "story", "id": "story-1"}), "mode": "soft_review", "reason": "Check", "raisedBy": "an-agent",
                    "raisedAt": "2026-12-07T09:00:00Z", "state": "open", "updatedAt": "2026-12-07T10:00:00Z"}
        self.answers, self.updates = [], []

    def get_record(self, model, record_id):
        return dict(self.row) if model == "ReviewRequest" else None

    def graphql(self, query, variables=None):
        if "ConditionalReview" in query:
            self.updates.append(variables["input"])
            return {"updateReviewRequest": {"id": "review-1"}}
        if "listItemsByLineageAndVersion" in query:
            return {"listItemsByLineageAndVersion": {"items": [{"id": "story-1-v1", "lineageId": "story-1", "versionState": "current", "versionNumber": 1}], "nextToken": None}}
        raise AssertionError(query[:80])


@given('an open review request "{review}" and an editor named "{person}" signed in')
def open_review(context, review, person):
    context.client = ReviewClient()
    for target, name, value in (
        (graphql_authoring, "create_authoring_client", lambda *a, **k: (context.client, {})),
        (grammar_cli, "_site_for", lambda verb, site: type("Choice", (), {"config": type("Config", (), {"publication": "https://news.example"})()})()),
        (cli_user_auth, "enrolled_person", lambda publication: person),
    ):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)


@when('the editor types "{line}"')
def editor_runs(context, line):
    run_line(context, line)


@then('the review is answered by "{person}" and not by an agent')
def answered_by(context, person):
    assert context.status == 0, (context.out, context.err)
    answer = json.loads(context.client.updates[-1]["answer"])
    assert answer["by"] == person and not answer["by"].startswith("agent:"), answer


@given("a folder with no site definitions")
def empty_folder(context):
    temporary = tempfile.TemporaryDirectory()
    context.add_cleanup(temporary.cleanup)
    context.folder = temporary.name


@when('someone runs "{line}" on that folder')
def runs_on_folder(context, line):
    run_line(context, line, "--dir", context.folder)


@then("the command succeeds and lists the core definitions")
def lists_core(context):
    assert context.status == 0, (context.out, context.err)
    result = json.loads(context.out)
    assert result["ok"] is True and result["result"]["definitions"], context.out
