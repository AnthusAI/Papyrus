"""A run's bodies in S3 (features_backend/agents/run-bodies-in-s3.feature)."""
from __future__ import annotations

from behave import given, then, when

import json

from papyrus_content import automations, cloud_procedures, run_bodies, run_body_conversion

BODY_FIELDS = ("input", "normalizedInput", "output", "error")


class BodyStore:
    """The site's run rows and their stored bodies, in memory: what the run code asks of the backend, and every write it makes."""

    def __init__(self):
        self.attachments, self.files, self.rows, self.row_writes, self.uploads = [], {}, {}, [], 0

    def list_by_index(self, index, key, limit=100):
        return [attachment for attachment in self.attachments if attachment["ownerId"] == key]

    def get_record(self, model, record_id):
        return dict(self.rows[record_id]) if record_id in self.rows else None

    def graphql(self, query, variables):
        if "listProcedureRuns" in query:
            return {"listProcedureRuns": {"items": [dict(row) for row in self.rows.values()], "nextToken": None}}
        fields = variables["input"]
        self.row_writes.append(dict(fields))
        self.rows.setdefault(fields["id"], {"id": fields["id"]}).update(fields)
        return {"updateProcedureRun": {"id": fields["id"]}}


@given("a store for run bodies")
def store(context):
    context.store, context.read, context.failure = BodyStore(), None, None

    def upload(client, attachment, body):
        context.store.uploads += 1
        context.store.attachments = [row for row in context.store.attachments if row["id"] != attachment["id"]] + [attachment]
        context.store.files[attachment["id"]] = body
        return attachment

    original_upload, original_download = run_bodies.upload_attachment_body, run_bodies.download_attachment_buffer
    run_bodies.upload_attachment_body = upload
    run_bodies.download_attachment_buffer = lambda client, attachment: context.store.files[attachment["id"]]
    context.add_cleanup(setattr, run_bodies, "upload_attachment_body", original_upload)
    context.add_cleanup(setattr, run_bodies, "download_attachment_buffer", original_download)


@when('the body of run "{run_id}" is stored with the input "{given_input}" and the output "{output}"')
def stored(context, run_id, given_input, output):
    run_bodies.write_run_body(context.store, run_id, {"input": {"story": given_input}, "output": {"title": output}}, now="2026-11-20T00:00:00Z")


@when('the body of run "{run_id}" is read')
def read(context, run_id):
    try:
        context.read = run_bodies.read_run_body(context.store, run_id)
    except run_bodies.RunBodyMissing as error:
        context.failure = error


@then('reading the body of run "{run_id}" gives the input "{given_input}" and the output "{output}"')
def reads_back(context, run_id, given_input, output):
    body = run_bodies.read_run_body(context.store, run_id)
    assert body["input"] == {"story": given_input} and body["output"] == {"title": output}, body


@then("the run has exactly one stored body")
def one_body(context):
    assert len(context.store.attachments) == 1, context.store.attachments


@then('the read fails saying that run "{run_id}" has no stored body')
def missing(context, run_id):
    assert isinstance(context.failure, run_bodies.RunBodyMissing) and run_id in str(context.failure) and "no stored body" in str(context.failure), context.failure


def finish(context, run_id, story, title):
    cloud_procedures.update_cloud_procedure_run_record(context.store, {
        "id": run_id, "runStatus": "completed", "outcome": "acted", "finishedAt": "2026-11-20T00:01:00Z", "output": {"story": story, "title": title}})


@when('run "{run_id}" is recorded as finished with the output naming story "{story}" and the title "{title}"')
def recorded_finished(context, run_id, story, title):
    finish(context, run_id, story, title)


@given('run "{run_id}" finished with the output naming story "{story}" and the title "{title}"')
def finished(context, run_id, story, title):
    finish(context, run_id, story, title)


@given('the body of run "{run_id}" is stored with the input "{given_input}" and the output "{output}"')
def given_stored(context, run_id, given_input, output):
    stored(context, run_id, given_input, output)


@given('the run "{run_id}" has a row but no stored body')
def row_without_body(context, run_id):
    context.store.rows[run_id] = {"id": run_id, "runStatus": "completed", "outcome": "acted"}


@given('the run "{run_id}" is an old one whose row holds the input "{given_input}" and the output "{output}"')
def old_run(context, run_id, given_input, output):
    context.store.rows[run_id] = {"id": run_id, "runStatus": "completed", "outcome": "acted", "input": json.dumps({"story": given_input}),
                                  "normalizedInput": None, "output": json.dumps({"title": output}), "error": None}


@given('the run "{run_id}" is an old one whose row holds no body at all')
def old_empty_run(context, run_id):
    context.store.rows[run_id] = {"id": run_id, "runStatus": "completed", "outcome": "acted", "input": None, "normalizedInput": None, "output": None, "error": None}


@when("the old runs are converted")
def convert(context):
    context.before = (len(context.store.row_writes), context.store.uploads)
    context.converted = run_body_conversion.convert_all(context.store, apply=True, now="2026-11-21T00:00:00Z")


@when('the run view is built for run "{run_id}"')
def run_view(context, run_id):
    run = automations.read_run(context.store, run_id)
    context.view = automations.run_entry({"runId": run_id}, run)


@then('the row written for run "{run_id}" holds no input, output or error')
def row_has_no_bodies(context, run_id):
    written = [fields for fields in context.store.row_writes if fields["id"] == run_id]
    assert written, "the run's row was written"
    assert all(name not in fields for fields in written for name in BODY_FIELDS), written


@then('the row of run "{run_id}" holds no input, output or error')
def stored_row_has_no_bodies(context, run_id):
    assert all(context.store.rows[run_id].get(name) is None for name in BODY_FIELDS), context.store.rows[run_id]


@then('the stored output of run "{run_id}" names story "{story}" and the title "{title}"')
def stored_output(context, run_id, story, title):
    assert run_bodies.read_run_body(context.store, run_id)["output"] == {"story": story, "title": title}


@then('the run view names story "{story}" and the title "{title}"')
def view_names(context, story, title):
    assert context.view["storyId"] == story and context.view["storyTitle"] == title, context.view


@then('the run view shows the error "{words}" and no title')
def view_error(context, words):
    assert words in (context.view["error"] or "") and context.view["storyTitle"] is None, context.view


@then("{converted:d} run is converted and {filled:d} is given an empty body")
def counts(context, converted, filled):
    assert (context.converted["converted"], context.converted["filled"]) == (converted, filled), context.converted


@then("no run is converted and the store is as it was")
def nothing_more(context):
    assert (context.converted["converted"], context.converted["filled"]) == (0, 0), context.converted
    assert (len(context.store.row_writes), context.store.uploads) == context.before, "the second conversion wrote"


@then('the stored input of run "{run_id}" is still "{given_input}"')
def stored_input(context, run_id, given_input):
    assert run_bodies.read_run_body(context.store, run_id)["input"] == {"story": given_input}
