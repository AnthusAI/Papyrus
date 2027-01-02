"""A signed-in editor moves an Assignment with the data API's status mutations (features_backend/stories/assignment-status-commands.feature,
PPY-b69bba76).

Real code: the `papyrus` command line, `papyrus assignments claim|release|complete|cancel|reopen`, the lane choice and both writers (the
status mutation request on the signed-in lane, the direct rows on the operator lane). Stood in for: the data API, as one in-memory site
that answers the status mutations the way amplify/functions/assignment-action/handler.ts does and records every mutation it is sent,
including the raw model writes (`updateAssignment`, `createAssignmentEvent`, `createModelAttachment`) the signed-in lane may not use."""
from __future__ import annotations

import contextlib
import copy
import io
import os
import re
import shlex
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.operator_errors import GraphQLRequestError  # noqa: E402

NEXT_STATUS = {"claim": "claimed", "release": "open", "complete": "completed", "cancel": "canceled", "reopen": "open"}
RAW_WRITES = ("updateAssignment", "createAssignmentEvent", "createModelAttachment")


class StatusSite:
    """The data API of one site: its rows and every mutation it was sent, by field name, with the variables or row it carried."""

    tenant_id = None
    endpoint = "https://example.appsync-api.us-east-1.amazonaws.com/graphql"

    def __init__(self):
        self.rows: dict[str, dict[str, dict]] = {}
        self.sent: list[tuple[str, dict]] = []
        self.refusal: str | None = None

    def get_record(self, model, record_id):
        row = self.rows.get(model, {}).get(record_id)
        return copy.deepcopy(row) if row else None

    def list_by_index(self, index, key, limit=100):
        return []

    def upsert(self, model, row):
        table = self.rows.setdefault(model, {})
        field = ("update" if row["id"] in table else "create") + model
        self.sent.append((field, copy.deepcopy(row)))
        table[row["id"]] = {**table.get(row["id"], {}), **row}
        return row["id"]

    def create_model_attachment_upload(self, attachment):
        return {"uploadUrl": "https://uploads.example/metadata.json"}

    def graphql(self, query, variables=None):
        match = re.search(r"\{\s*(\w+)\(", query)
        assert query.lstrip().startswith("mutation") and match, query
        field, variables = match.group(1), dict(variables or {})
        self.sent.append((field, variables))
        if self.refusal:
            raise GraphQLRequestError(f"GraphQL request failed: {self.refusal}")
        action = field.removesuffix("Assignment")
        assignment = self.rows["Assignment"][variables["assignmentId"]]
        assignment["status"] = NEXT_STATUS[action]
        return {field: {"ok": True, "assignmentId": assignment["id"], "eventId": "event-1", "status": assignment["status"], "action": action,
                        "assigneeKey": variables.get("assigneeKey"), "claimExpiresAt": None}}


def _assignment(context, assignment_id):
    return context.status_site.rows["Assignment"][assignment_id]


@given('an Assignment "{assignment_id}" in the "{queue}" queue with status "{status}"')
def an_assignment(context, assignment_id, queue, status):
    context.status_site = StatusSite()
    context.status_site.rows["Assignment"] = {assignment_id: {
        "id": assignment_id, "assignmentTypeKey": queue, "queueKey": queue, "status": status, "queueStatusKey": f"{queue}#{status}",
        "assigneeKey": "agent-ada" if status == "claimed" else None, "createdAt": "2026-12-01T00:00:00Z", "metadata": {"sectionId": "news"}}}


@given('the Assignment "{assignment_id}" has status "{status}"')
def assignment_has_status(context, assignment_id, status):
    _assignment(context, assignment_id).update({"status": status, "assigneeKey": "agent-ada" if status == "claimed" else None})


@given('the Assignment "{assignment_id}" is claimed by "{holder}" with no expiry')
def assignment_claimed_by(context, assignment_id, holder):
    _assignment(context, assignment_id).update({"status": "claimed", "assigneeKey": holder, "claimExpiresAt": None})


@given('the data API refuses with "{message}"')
def data_api_refuses(context, message):
    context.status_site.refusal = message


def _run(context, line, lane):
    from papyrus import cli

    words = shlex.split(line)
    assert words[0] == "papyrus", words
    out, err = io.StringIO(), io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(os.environ, {"PAPYRUS_GRAPHQL_AUTH": lane}))
        stack.enter_context(mock.patch("papyrus_content.assignments_commands.create_authoring_client", lambda *a, **k: (context.status_site, {})))
        stack.enter_context(mock.patch("papyrus_content.assignments.upload_attachment_body", lambda client, attachment, body: {}))
        stack.enter_context(contextlib.redirect_stdout(out))
        stack.enter_context(contextlib.redirect_stderr(err))
        try:
            context.status_exit = cli.main(words[1:]) or 0
        except SystemExit as exit_:
            context.status_exit = exit_.code if isinstance(exit_.code, int) else 2
    context.status_stdout, context.status_stderr = out.getvalue(), err.getvalue()


@when('a signed-in editor runs the assignment command "{line}"')
def editor_runs(context, line):
    _run(context, line, "user")


@when('an operator on the IAM lane runs the assignment command "{line}"')
def operator_runs(context, line):
    _run(context, line, "iam")


@then("the assignment command succeeds")
def command_succeeds(context):
    assert context.status_exit == 0, (context.status_exit, context.status_stdout, context.status_stderr)


@then('the assignment command fails saying "{message}"')
def command_fails(context, message):
    assert context.status_exit != 0, (context.status_exit, context.status_stdout)
    assert message in context.status_stderr, context.status_stderr
    assert "Traceback" not in context.status_stderr, context.status_stderr


def _asked(context, field, assignment_id):
    calls = [variables for name, variables in context.status_site.sent if name == field]
    assert len(calls) == 1, (field, context.status_site.sent)
    assert calls[0]["assignmentId"] == assignment_id, calls[0]
    return calls[0]


@then('the data API was asked "{field}" for "{assignment_id}" with the note "{note}"')
def asked_with_note(context, field, assignment_id, note):
    assert _asked(context, field, assignment_id)["note"] == note


@then('the data API was asked "{field}" for "{assignment_id}"')
def asked(context, field, assignment_id):
    _asked(context, field, assignment_id)


@then('no raw "{first}", "{second}" or "{third}" mutation was sent')
def no_raw_writes(context, first, second, third):
    sent = [name for name, _ in context.status_site.sent]
    assert not {first, second, third} & set(sent), sent


@then('no "{field}" mutation was sent')
def no_field_sent(context, field):
    sent = [name for name, _ in context.status_site.sent]
    assert field not in sent, sent


@then("no assignment mutation was sent")
def nothing_sent(context):
    assert context.status_site.sent == [], context.status_site.sent


@then('the assignment command prints that "{action}" moved "{assignment_id}" from "{before}" to "{after}"')
def prints_move(context, action, assignment_id, before, after):
    assert f"assignment\t{action}\t{assignment_id}\t{before}->{after}" in context.status_stdout.splitlines(), context.status_stdout


@then('the claim named assignee key "{key}", type "{kind}", id "{identifier}", a lifetime of {seconds:d} seconds and the actor label "{label}"')
def claim_variables(context, key, kind, identifier, seconds, label):
    variables = _asked(context, "claimAssignment", "assignment-7")
    assert (variables["assigneeKey"], variables["assigneeType"], variables["assigneeId"]) == (key, kind, identifier), variables
    assert variables["claimTtlSeconds"] == seconds, variables
    assert variables["actorLabel"] == label, variables


@then('the Assignment "{assignment_id}" was written with status "{status}"')
def written_with_status(context, assignment_id, status):
    writes = [row for name, row in context.status_site.sent if name == "updateAssignment" and row["id"] == assignment_id]
    assert writes and writes[-1]["status"] == status, context.status_site.sent


@then('an AssignmentEvent "{action}" from "{before}" to "{after}" was written for "{assignment_id}"')
def event_written(context, action, before, after, assignment_id):
    events = [row for name, row in context.status_site.sent if name == "createAssignmentEvent"]
    assert any((row["assignmentId"], row["eventType"], row["fromStatus"], row["toStatus"]) == (assignment_id, action, before, after) for row in events), events
