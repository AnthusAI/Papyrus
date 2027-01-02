"""The asynchronous link preview of a new Reference (PPY-6e7950): scheduled once per Reference the intake created, attached by its own task, retried when the page cannot be read."""
import importlib.util
from pathlib import Path

import pytest

from papyrus_content.link_exploration import Exploration, PageMetadata
from papyrus_content.reference_images import preview_attachment_id

spec = importlib.util.spec_from_file_location("content_actions_handler_previews", Path(__file__).resolve().parents[3] / "amplify/functions/content-actions/handler.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

ROW = {"id": "r-v1", "lineageId": "r", "versionNumber": 1, "versionState": "current", "corpusId": "c", "sourceUri": "https://example.test/a.pdf", "title": "A"}


class Table:
    def __init__(self, **rows):
        self.rows = {"Reference": {"r-v1": dict(ROW, **rows)}, "ReferenceAttachment": {}}

    def get_record(self, model, record_id):
        return self.rows.get(model, {}).get(record_id)

    def upsert(self, model, record):
        self.rows[model][record["id"]] = record

    def update_record(self, *args, **kwargs):
        return None


class Time:
    def __init__(self, seconds):
        self.seconds = seconds

    def get_remaining_time_in_millis(self):
        return int(self.seconds * 1000)


def test_one_task_is_scheduled_for_each_reference_this_request_created(monkeypatch):
    tasks = []
    monkeypatch.setattr(module, "schedule_projection_task", lambda task, error: tasks.append(task) or True)
    answer = module.schedule_reference_previews({"references": [{"id": "a", "created": True}, {"id": "b", "created": False, "matchedBy": ["sourceUri"]},
                                                                {"id": "c", "created": True, "reusedExisting": False}, {"id": "d", "reusedExisting": True}]})
    assert tasks == [{"task": "reference-preview", "referenceId": "a"}, {"task": "reference-preview", "referenceId": "c"}]
    assert answer == {"requested": 2, "scheduled": 2, "ok": True}


def test_a_task_that_cannot_be_scheduled_is_counted_and_reported(monkeypatch):
    monkeypatch.setattr(module, "schedule_projection_task", lambda task, error: task["referenceId"] != "b")
    answer = module.schedule_reference_previews({"references": [{"id": "a", "created": True}, {"id": "b", "created": True}]})
    assert answer == {"requested": 2, "scheduled": 1, "ok": False}


def test_nothing_is_scheduled_when_nothing_was_created(monkeypatch):
    monkeypatch.setattr(module, "schedule_projection_task", lambda task, error: pytest.fail("scheduled"))
    assert module.schedule_reference_previews({"references": []}) == {"requested": 0, "scheduled": 0, "ok": True}


def test_the_task_is_one_the_function_runs_for_itself(monkeypatch):
    seen = {}
    monkeypatch.setattr(module, "authoring_client", lambda: "client")
    monkeypatch.setattr(module, "run_reference_preview_task", lambda client, task, context=None: seen.update(client=client, task=task, context=context) or {"ok": True})
    module.run_projection_task({"task": "reference-preview", "referenceId": "r-v1"}, "lambda-context")
    assert seen == {"client": "client", "task": {"task": "reference-preview", "referenceId": "r-v1"}, "context": "lambda-context"}


def test_the_task_reads_the_page_for_no_longer_than_the_invocation_has_left(monkeypatch):
    reads = []

    def explore(url, **options):
        reads.append(options)
        return Exploration(True, url, via="direct", metadata=PageMetadata(image_url="https://cdn.example.org/a.jpg"))

    monkeypatch.setattr("papyrus_content.reference_images.explore", explore)
    monkeypatch.setattr("papyrus_content.reference_public_fields.card_update", lambda *a, **k: None)
    table = Table()
    assert module.run_reference_preview_task(table, {"referenceId": "r-v1"}, Time(60)) == {"ok": True, "referenceId": "r-v1", "preview": "written"}
    assert reads[0]["deadline_seconds"] == 60 - module.PREVIEW_RESERVE_SECONDS
    assert table.rows["ReferenceAttachment"][preview_attachment_id(ROW)]["sourceUri"] == "https://cdn.example.org/a.jpg"


def test_a_nearly_finished_invocation_still_tries_with_a_short_budget(monkeypatch):
    reads = []
    monkeypatch.setattr("papyrus_content.reference_images.explore", lambda url, **options: reads.append(options) or Exploration(False, None, failure="timeout"))
    with pytest.raises(module.ProjectionTaskFailed):
        module.run_reference_preview_task(Table(), {"referenceId": "r-v1"}, Time(3))
    assert reads[0]["deadline_seconds"] == 5.0


def test_an_unreadable_page_fails_the_task_so_lambda_retries_it(monkeypatch):
    monkeypatch.setattr("papyrus_content.reference_images.explore", lambda url, **options: Exploration(False, None, failure="timeout"))
    table = Table()
    with pytest.raises(module.ProjectionTaskFailed, match="could not be attached"):
        module.run_reference_preview_task(table, {"referenceId": "r-v1"}, Time(60))
    assert table.rows["ReferenceAttachment"] == {}


@pytest.mark.parametrize("changes", [{"versionState": "superseded"}, {"sourceUri": "ftp://example.test/a"}, {"sourceUri": None}])
def test_a_reference_that_cannot_have_a_preview_is_skipped_without_a_retry(monkeypatch, changes):
    monkeypatch.setattr("papyrus_content.reference_images.explore", lambda *a, **k: pytest.fail("read"))
    assert module.run_reference_preview_task(Table(**changes), {"referenceId": "r-v1"}, Time(60))["preview"] == "skipped"


def test_a_missing_reference_is_skipped(monkeypatch):
    monkeypatch.setattr("papyrus_content.reference_images.explore", lambda *a, **k: pytest.fail("read"))
    assert module.run_reference_preview_task(Table(), {"referenceId": "gone"}, Time(60))["preview"] == "skipped"
