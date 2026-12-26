from __future__ import annotations

from types import SimpleNamespace

import pytest

from papyrus_content.localize import run as localize_run

REQUEST_ID = "story-waymo#es-419"


class RequestTableClient:
    def __init__(self):
        self.rows = {REQUEST_ID: {"id": REQUEST_ID, "sourceVersionNumber": 3, "state": "started", "reason": None}}

    def get_record(self, model, record_id):
        return self.rows.get(record_id)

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
