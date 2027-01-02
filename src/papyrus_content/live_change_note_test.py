"""A site can require a note on every change to a live Story (publish_gate.live_change_record; features_backend/stories/live-change-note.feature)."""
from __future__ import annotations

import pytest

from papyrus_content import publish_gate
from papyrus_content.publishing import PublishError
from procedures.newsroom.tests.fake_client import FakeAuthoringClient


def statement_about(client, **given) -> dict | None:
    asked = {"replaces_a_live_version": True, "has_public_correction": False, "no_factual_change": False, "declared_by": "Ada Editor", **given}
    return publish_gate.live_change_record(client, **asked)


def site_requiring_the_note() -> FakeAuthoringClient:
    client = FakeAuthoringClient()
    publish_gate.set_live_change_note(client, publish_gate.LIVE_CHANGE_NOTE_REQUIRED, by="admin")
    return client


def test_a_site_with_nothing_stored_asks_for_no_note():
    client = FakeAuthoringClient()
    assert publish_gate.live_change_note(client) == "optional"
    assert statement_about(client) is None


def test_a_required_note_refuses_a_new_version_of_a_live_story_that_gives_none_and_names_both_ways():
    with pytest.raises(PublishError) as refused:
        statement_about(site_requiring_the_note())
    assert refused.value.code == "live-change-note-required"
    assert "--public-correction" in refused.value.message and "--no-factual-change" in refused.value.message


def test_either_statement_is_recorded_with_who_made_it_under_either_setting():
    for client in (FakeAuthoringClient(), site_requiring_the_note()):
        assert statement_about(client, no_factual_change=True) == {"kind": "no_factual_change", "declaredBy": "Ada Editor"}
        assert statement_about(client, has_public_correction=True) == {"kind": "public_correction", "declaredBy": "Ada Editor"}


def test_a_correction_and_a_declaration_that_no_fact_changed_cannot_both_be_given():
    with pytest.raises(PublishError):
        statement_about(FakeAuthoringClient(), has_public_correction=True, no_factual_change=True)


def test_a_first_publish_or_the_same_version_again_needs_no_note():
    assert statement_about(site_requiring_the_note(), replaces_a_live_version=False) is None


def test_each_setting_is_written_beside_the_other_never_over_it():
    client = site_requiring_the_note()
    publish_gate.set_publish_approval(client, publish_gate.REQUIRED, by="admin")
    publish_gate.set_live_change_note(client, publish_gate.LIVE_CHANGE_NOTE_OPTIONAL, by="admin")
    assert publish_gate.publish_approval(client) == "required" and publish_gate.live_change_note(client) == "optional"
    publish_gate.set_live_change_note(client, publish_gate.LIVE_CHANGE_NOTE_REQUIRED, by="admin")
    publish_gate.set_publish_approval(client, publish_gate.NOT_REQUIRED, by="admin")
    assert publish_gate.publish_approval(client) == "not_required" and publish_gate.live_change_note(client) == "required"
    with pytest.raises(publish_gate.PublishGateError):
        publish_gate.set_live_change_note(client, "sometimes", by="admin")


def test_the_change_answer_names_only_the_settings_that_were_given():
    stored_before = {"approval": "not_required", "liveChangeNote": "optional"}
    payload, line = publish_gate.change_answer(stored_before, "required", None, written=True)
    assert payload == {"ok": True, "dryRun": False, "before": "not_required", "approval": "required", "changed": True}
    assert line == "publish-gate\tapproval not_required -> required\twritten"
    payload, line = publish_gate.change_answer(stored_before, None, "required", written=False)
    assert payload == {"ok": True, "dryRun": True, "liveChangeNoteBefore": "optional", "liveChangeNote": "required", "changed": True}
    assert line == "publish-gate\tlive-change-note optional -> required\tdry run (nothing written)"
    with pytest.raises(ValueError):
        publish_gate.require_a_setting_to_change(None, None)
