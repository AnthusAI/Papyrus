"""Translate on publish, the request side: what is logged, and that the publish itself asks (the rules are in
features_backend/translation/story-localize-on-publish.feature)."""
from __future__ import annotations

import json
from unittest.mock import patch

from procedures.newsroom.tests.fake_client import FakeAuthoringClient

from ..publishing import DryRunClient, ItemFields, publish_item, save_item
from . import auto, desired_state

SETTINGS = {"languages": {"primary": "en", "enabled": ["en", "es-419"], "auto": {"enabled": True, "automation": "site.story-localize", "publish": True}}}


def _events(capsys) -> list[dict]:
    return [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]


def _saved(client, story="story-x"):
    save_item(client, ItemFields(id=story, type="article", slug=story, section="articles", front_matter_yaml=f"title: {story}\n", body_markus="Body.\n", aliases=[]),
              actor="papyrus-cli", now="2026-11-14T00:00:00Z")
    return story


def test_a_publish_requests_translations_and_logs_them(capsys):
    client = FakeAuthoringClient()
    story = _saved(client)
    with patch("papyrus_content.localize.auto.settings_from", lambda store: SETTINGS):
        publish_item(client, story, actor="papyrus-cli", now="2026-11-14T00:00:00Z")
    assert [event for event in _events(capsys) if event["event"] == "papyrus_translations_requested"] == [
        {"event": "papyrus_translations_requested", "itemId": story, "requests": [f"{story}#es-419"]}]
    assert client.tables["LocalizationRequest"][f"{story}#es-419"]["automationId"] == "site.story-localize"


def test_a_dry_run_publish_requests_nothing(capsys):
    client = FakeAuthoringClient()
    story = _saved(client)
    dry = DryRunClient(client)
    with patch("papyrus_content.localize.auto.settings_from", lambda store: SETTINGS):
        publish_item(dry, story, actor="papyrus-cli", now="2026-11-14T00:00:00Z")
    assert not client.tables.get("LocalizationRequest") and not _events(capsys)


def test_every_skip_is_logged_with_its_reason(capsys):
    client = FakeAuthoringClient()
    story = _saved(client)
    off = {"languages": {"primary": "en", "enabled": ["en", "es-419"]}}
    with patch("papyrus_content.localize.auto.settings_from", lambda store: off):
        publish_item(client, story, actor="papyrus-cli", now="2026-11-14T00:00:00Z")
    assert _events(capsys) == [{"event": "papyrus_translations_skipped", "itemId": story, "reason": "translation on publish is off"}]


def test_a_failure_is_logged_with_its_cause_and_never_raises(capsys):
    with patch("papyrus_content.localize.auto.request_translations", side_effect=RuntimeError("the table is unavailable")):
        auto.request_after_publish(FakeAuthoringClient(), "story-x")
    assert _events(capsys) == [{"event": "papyrus_translation_request_failed", "itemId": "story-x", "error": "RuntimeError: the table is unavailable"}]


def test_the_site_automation_is_the_one_languages_auto_names():
    assert auto.site_automation(FakeAuthoringClient(), SETTINGS) == "site.story-localize"
    assert auto.site_automation(FakeAuthoringClient(), {"languages": {"primary": "en", "enabled": ["en", "es-419"]}}) is None


def _row(**fields):
    return {"id": "s#es-419", "languageGroupId": "s", "language": "es-419", "sourceVersionId": "s-v1", "sourceVersionNumber": 1, "sourceContentHash": "h", "state": "started",
            "requestedAt": "2026-11-14T00:00:00Z", "updatedAt": "2026-11-14T00:00:00Z", **fields}


def test_a_put_back_request_gets_a_new_requested_at_and_an_automation_it_lacked():
    client = FakeAuthoringClient({"LocalizationRequest": [_row()]})
    assert desired_state.requeue(client, _row(), run_key="k", reason="time window", automation_id="site.story-localize")
    stored = client.tables["LocalizationRequest"]["s#es-419"]
    assert stored["state"] == "wanted" and stored["automationId"] == "site.story-localize" and stored["requestedAt"] > "2026-11-14T00:00:00Z"


def test_a_put_back_request_keeps_the_automation_it_names():
    client = FakeAuthoringClient({"LocalizationRequest": [_row(automationId="own.automation")]})
    desired_state.requeue(client, _row(automationId="own.automation"), run_key="k", reason="time window", automation_id="site.story-localize")
    assert client.tables["LocalizationRequest"]["s#es-419"]["automationId"] == "own.automation"
