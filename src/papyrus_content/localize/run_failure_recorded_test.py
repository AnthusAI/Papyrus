from __future__ import annotations

from types import SimpleNamespace

import pytest

from papyrus_content.localize import run as localize_run

REQUEST_ID = "story-waymo#es-419"


class RequestTableClient:
    def __init__(self):
        self.rows = {REQUEST_ID: {"id": REQUEST_ID, "sourceVersionNumber": 3, "state": "started", "reason": None}}

    def get_record(self, model, record_id):
        return dict(self.rows[record_id]) if record_id in self.rows else None

    def update_record(self, model, fields):
        self.rows[fields["id"]].update(fields)


class FinishedLocalizer:
    def __init__(self, *arguments, **keywords):
        pass

    def run(self):
        return {"outcome": "saved", "reason": "done", "rounds": 1, "costUsd": 0.0, "findings": {}, "provenance": {"reportBack": {}}}


def a_collected_request():
    source = SimpleNamespace(lineage_id="story-waymo", version_number=3, images_with_text=[])
    return SimpleNamespace(source=source, language="es-419", run_key="run-key", localization_lineage="story-waymo--es-419")


@pytest.fixture
def run_up_to_the_save(monkeypatch):
    monkeypatch.setattr(localize_run, "collect", lambda *arguments, **keywords: a_collected_request())
    monkeypatch.setattr(localize_run, "stage_store_for", lambda *arguments, **keywords: object())
    monkeypatch.setattr(localize_run, "Localizer", FinishedLocalizer)
    monkeypatch.setattr(localize_run, "post_translator_for", lambda *arguments, **keywords: None)
    monkeypatch.setattr(localize_run, "ResponsesModels", lambda spend: SimpleNamespace())


def test_a_run_the_site_refuses_to_save_leaves_its_request_failed_with_the_reason(run_up_to_the_save, monkeypatch):
    def refused(*arguments, **keywords):
        raise RuntimeError("the site's gated write door refused the create of a Item (responsibility_mismatch)")

    monkeypatch.setattr(localize_run, "save", refused)
    client = RequestTableClient()

    with pytest.raises(RuntimeError):
        localize_run.localize_story(client, story="story-waymo", language="es-419", models=lambda spend: SimpleNamespace(judge=None))

    assert client.rows[REQUEST_ID]["state"] == "failed"
    assert "responsibility_mismatch" in client.rows[REQUEST_ID]["reason"]


def test_a_run_whose_request_was_settled_by_an_import_while_it_worked_saves_nothing_and_leaves_the_request(run_up_to_the_save, monkeypatch):
    saved = []
    monkeypatch.setattr(localize_run, "save", lambda *arguments, **keywords: saved.append(keywords) or {"id": "late-machine-version"})
    client = RequestTableClient()
    client.rows[REQUEST_ID].update(updatedAt="2026-12-26T18:11:10Z", runKey="started-run")

    class LocalizerDuringWhichAnImportSettlesTheRequest(FinishedLocalizer):
        def run(self):
            client.rows[REQUEST_ID].update(state="saved", runKey="import-key", updatedAt="2026-12-26T19:50:00Z")
            return super().run()

    monkeypatch.setattr(localize_run, "Localizer", LocalizerDuringWhichAnImportSettlesTheRequest)

    answer = localize_run.localize_story(client, story="story-waymo", language="es-419", models=lambda spend: SimpleNamespace(judge=None))

    assert answer["outcome"] == "stopped" and answer["version"] == "" and "settled by someone else" in answer["reason"]
    assert saved == []
    assert client.rows[REQUEST_ID]["state"] == "saved" and client.rows[REQUEST_ID]["runKey"] == "import-key"


def test_a_run_whose_request_nobody_touched_saves_and_reports_as_before(run_up_to_the_save, monkeypatch):
    saved = []
    monkeypatch.setattr(localize_run, "save", lambda *arguments, **keywords: saved.append(keywords) or {"id": "machine-version"})
    monkeypatch.setattr(localize_run, "report_back", lambda *arguments, **keywords: None)
    monkeypatch.setattr(localize_run, "finish", lambda *arguments, **keywords: None)

    class SavedLocalizer(FinishedLocalizer):
        def run(self):
            return {**super().run(), "provenance": {"reportBack": {}, "blocks": {"sourceCharactersTranslated": 10}}}

    monkeypatch.setattr(localize_run, "Localizer", SavedLocalizer)
    client = RequestTableClient()

    localize_run.localize_story(client, story="story-waymo", language="es-419", models=lambda spend: SimpleNamespace(judge=None))

    assert len(saved) == 1 and client.rows[REQUEST_ID]["state"] == "saved"
