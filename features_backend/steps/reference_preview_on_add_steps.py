"""Steps for features_backend/references/reference-preview-on-add.feature. The Lambda handler is loaded as it is deployed; the Reference table, the page and the
function's own asynchronous invocation are in memory."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from papyrus_content.link_exploration import Exploration, PageMetadata
from papyrus_content.reference_images import preview_attachment_id
from procedures.newsroom.tests.test_reference_intake import ENV, IDENTITY, payload

HANDLER = Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py"
REFERENCE_ID = "reference-1-v1"


def load_handler():
    spec = importlib.util.spec_from_file_location("content_actions_for_previews", HANDLER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Remaining:
    """What Lambda tells the invocation about its own time."""

    def __init__(self, seconds):
        self.seconds = seconds

    def get_remaining_time_in_millis(self):
        return int(self.seconds * 1000)


def _watch(context):
    context.tasks, context.page_reads, context.invocation_fails = [], [], getattr(context, "invocation_fails", False)


@given("the site has no cloud predictions configured")
def no_predictions(context):
    _watch(context)
    context.store_factory = lambda: None   # no monitoring table to queue a prediction into


def _action(context):
    _watch(context) if not hasattr(context, "tasks") else None
    handler = load_handler()
    client = context.intake_client

    def schedule(task, error):
        context.tasks.append(task)
        return not context.invocation_fails

    def read(*args, **kwargs):
        context.page_reads.append((args, kwargs))
        raise AssertionError("the source page was read inside the request")

    with patch.dict("os.environ", ENV), patch.object(handler, "create_authoring_client", return_value=(client, {})), patch.object(handler, "schedule_projection_task", schedule), \
            patch("papyrus_content.reference_intake.upload_attachment_body", client.upload), patch("papyrus_content.reference_images.explore", side_effect=read), \
            patch("papyrus_content.monitoring_view.default_email_store_factory", return_value=getattr(context, "store_factory", lambda: None)):
        return handler.handler({"fieldName": "intakePendingReferences", "arguments": {"input": json.dumps(payload())}, "identity": IDENTITY}, None)


@given("the invocation of the task fails")
def invocation_fails(context):
    _watch(context)
    context.invocation_fails = True


@given("its editor added a reporting source through the site's intake action")
def registered_once(context):
    _watch(context)
    context.first_answer = _action(context)
    context.tasks.clear()


@when("its editor adds a reporting source through the site's intake action")
def registers(context):
    context.answer = _action(context)


@when("its editor adds the same source through the site's intake action again")
def registers_again(context):
    context.answer = _action(context)


@then("one reference-preview task was scheduled, for the new Reference")
def one_task(context):
    reference_id = context.answer["references"][0]["id"]
    assert context.answer["references"][0]["created"] is True
    assert context.tasks == [{"task": "reference-preview", "referenceId": reference_id}], context.tasks


@then("the answer says one preview was requested and scheduled")
def answer_scheduled(context):
    assert context.answer["preview"] == {"requested": 1, "scheduled": 1, "ok": True}, context.answer["preview"]


@then("the answer says one preview was requested and none was scheduled")
def answer_not_scheduled(context):
    assert context.answer["preview"] == {"requested": 1, "scheduled": 0, "ok": False}, context.answer["preview"]


@then("no page was read in the request")
def nothing_read(context):
    assert context.page_reads == [] and not context.intake_client.tables.get("ReferenceAttachment")


@then("no reference-preview task was scheduled for the second request")
def no_second_task(context):
    assert context.answer["references"][0]["created"] is False and context.tasks == [], context.tasks
    assert context.answer["preview"]["requested"] == 0


# --- the task ----------------------------------------------------------------------------------------------------------------------------------------------


def _reference(context, **changes):
    context.intake_client = getattr(context, "intake_client", None) or __import__("procedures.newsroom.tests.test_reference_intake", fromlist=["IntakeClient"]).IntakeClient()
    row = {"id": REFERENCE_ID, "lineageId": "reference-1", "versionNumber": 1, "versionState": "current", "corpusId": "corpus-one",
           "sourceUri": "https://example.test/alpha.pdf", "title": "Alpha", **changes}
    context.intake_client.tables.setdefault("Reference", {})[REFERENCE_ID] = row
    context.page_reads = []
    return row


def _page(context, exploration):
    def read(url, **kwargs):
        context.page_reads.append({"url": url, **kwargs})
        return exploration

    context.explore = read


@given('a Reference with no preview whose page declares the picture "{image}"')
def with_picture(context, image):
    _reference(context)
    _page(context, Exploration(True, "https://example.test/alpha.pdf", via="direct", metadata=PageMetadata(image_url=image, description="Regulators approved a scheme.")))


@given("a Reference that already has a preview")
def has_preview(context):
    row = _reference(context)
    context.intake_client.tables["ReferenceAttachment"] = {preview_attachment_id(row): {"id": preview_attachment_id(row), "role": "preview"}}
    _page(context, Exploration(False, None, failure="offline"))


@given("a Reference with no preview whose page cannot be read")
def unreadable(context):
    _reference(context)
    _page(context, Exploration(False, None, failure="timeout"))


@given("a Reference that has been superseded by a newer version")
def superseded(context):
    _reference(context, versionState="superseded")
    _page(context, Exploration(False, None, failure="offline"))


@when("the reference-preview task runs with {seconds:d} seconds left")
def run_task(context, seconds):
    handler = load_handler()
    context.task_failed = None
    context.task_answer = None
    with patch("papyrus_content.reference_images.explore", context.explore), patch("papyrus_content.reference_public_fields.card_update", lambda *a, **k: None):
        try:
            context.task_answer = handler.run_reference_preview_task(context.intake_client, {"task": "reference-preview", "referenceId": REFERENCE_ID}, Remaining(seconds))
        except handler.ProjectionTaskFailed as error:
            context.task_failed = error
    context.seconds_left = seconds
    context.reserve = handler.PREVIEW_RESERVE_SECONDS


@then('the task wrote the preview with the image "{image}"')
def preview_image(context, image):
    row = context.intake_client.tables["ReferenceAttachment"][preview_attachment_id({"id": REFERENCE_ID})]
    assert row["role"] == "preview" and row["sourceUri"] == image, row
    assert context.task_answer == {"ok": True, "referenceId": REFERENCE_ID, "preview": "written"}


@then("the page was read for no longer than the time the task had left")
def page_budget(context):
    assert len(context.page_reads) == 1
    assert context.page_reads[0]["deadline_seconds"] == context.seconds_left - context.reserve, context.page_reads


@then("the task reports the preview exists and no page was read")
def exists(context):
    assert context.task_answer["preview"] == "exists" and context.page_reads == []


@then("the task failed and Lambda would retry it")
def failed(context):
    assert context.task_failed is not None and context.task_answer is None


@then("no preview was written for the Reference")
def none_attached(context):
    assert not context.intake_client.tables.get("ReferenceAttachment")


@then("the task reports it skipped and no page was read")
def skipped(context):
    assert context.task_answer["preview"] == "skipped" and context.page_reads == []
