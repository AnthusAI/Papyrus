from types import SimpleNamespace
from unittest.mock import MagicMock

from .spime_source import load_public_spime
from .spimes import SpimeVersion, build_public_spime


PUBLISHED = "2026-11-04T13:00:00Z"
UPDATED = "2026-11-06T13:00:00Z"
ROLLOUT = "2026-12-01T00:00:00Z"


def history_fixture():
    summary = SimpleNamespace(item_id="v3", lineage_id="story", published_at=PUBLISHED)
    retained = {
        "v1": {"id": "v1", "versionNumber": 1, "versionCreatedAt": "2026-11-02T12:00:00Z", "body": "early draft"},
        "v2": {"id": "v2", "versionNumber": 2, "previousVersionId": "v1", "versionCreatedAt": "2026-11-03T12:00:00Z",
               "versionPublishedAt": PUBLISHED, "body": "first published copy"},
        "v3": {"id": "v3", "versionNumber": 3, "previousVersionId": "v2", "versionCreatedAt": "2026-11-05T12:00:00Z",
               "versionPublishedAt": UPDATED, "body": "updated copy"},
        "v4": {"id": "v4", "versionNumber": 4, "previousVersionId": "v3", "versionCreatedAt": "2026-11-07T12:00:00Z",
               "body": "future private draft"},
    }
    activity = [
        {"kind": "rating", "visibility": "private", "occurredAt": UPDATED},
        {"kind": "revision_saved", "sourceKind": "Item", "sourceId": "v1", "versionId": "v1", "operationId": "edit-1",
         "occurredAt": retained["v1"]["versionCreatedAt"], "visibility": "private",
         "provenance": {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "OpenAI",
                        "agentProduct": "Codex", "modelName": "Sol", "publicDisplayName": "R. Editor"}},
    ]
    return summary, retained, activity


def test_full_history_includes_retained_development_and_releases_before_rollout():
    summary, retained, activity = history_fixture()
    loader = MagicMock(side_effect=lambda row: SpimeVersion(None, "", row["body"]))
    history = build_public_spime(summary, activity, rollout_at=ROLLOUT, current_public_version=2, development=retained,
                                load_development=loader, live_version_published_at=UPDATED)
    assert [event.kind for event in history.events] == [
        "revision_published", "revision_saved", "first_publication", "revision_saved", "revision_saved",
    ]
    assert history.coverage_from is None and not history.development_incomplete
    assert history.updated_at == UPDATED and history.current_public_version == 2
    assert [call.args[0]["id"] for call in loader.call_args_list] == ["v1", "v2", "v3"]
    oldest = history.events[-1]
    assert oldest.after.body_markus == "early draft"
    assert oldest.actor.product == "Codex" and oldest.actor.display_name == "R. Editor"
    assert history.events[1].before.body_markus == "first published copy"
    assert history.events[1].after.body_markus == "updated copy"


def test_off_and_published_modes_do_not_read_development_versions():
    summary, _, _ = history_fixture()
    cms = MagicMock(tenant_id="site")
    source = MagicMock()
    source.published_row.return_value = {"tenantId": "site", "sourceItemId": "v3", "itemLineageId": "story", "versionNumber": 2}
    cms.graphql.return_value = {"storyActivityPage": {"items": [], "cursor": None}}
    assert load_public_spime(source, cms, summary, mode="off", rollout=ROLLOUT) is None
    source.published_row.assert_not_called()
    history = load_public_spime(source, cms, summary, mode="published", rollout=ROLLOUT)
    assert [event.kind for event in history.events] == ["first_publication"]
    cms.list_by_index.assert_not_called()


def test_existing_suppression_applies_to_development_versions():
    summary, retained, activity = history_fixture()
    activity.append({"kind": "suppression", "occurredAt": UPDATED, "suppressedVersionIds": ["v1"]})
    loader = MagicMock()
    history = build_public_spime(summary, activity, rollout_at=ROLLOUT, development=retained, load_development=loader)
    assert all(entry.withheld for entry in history.events if entry.kind == "revision_saved")
    loader.assert_not_called()


def test_reader_expands_a_development_comparison_with_a_recorded_time():
    from ..markus_renderer.convert import convert_text_in_process
    from .standard.spimes import SpimePresentation

    summary, retained, activity = history_fixture()
    history = build_public_spime(summary, activity, rollout_at=ROLLOUT, development=retained,
                                load_development=lambda row: SpimeVersion(None, "", row["body"]))
    presentation = SpimePresentation(lambda: history, convert_text_in_process, {}, "en", "", "", "_story-history/test/")
    rendered = presentation.render()
    assert '<details class="spime"' in rendered and " open>" not in rendered
    assert " open>" in presentation.render(expanded=True)
    payloads = b"".join(presentation.files.values()).decode()
    assert "Development revision" in payloads and "12:00 UTC" in payloads
    assert "spime-before" in payloads and "spime-after" in payloads
    assert "R. Editor · OpenAI · Codex · Sol" in payloads
    assert "future private draft" not in payloads


def test_legacy_missing_predecessor_discloses_a_coverage_gap():
    summary, retained, activity = history_fixture()
    del retained["v2"]
    history = build_public_spime(summary, activity, rollout_at=ROLLOUT, development=retained,
                                load_development=lambda row: SpimeVersion(None, "", row["body"]))
    assert history.development_incomplete
    draft = next(event for event in history.events if event.kind == "revision_saved")
    assert draft.before is None and draft.after.body_markus == "updated copy"
    assert history.events[-1].after.body_markus == "early draft"


def test_retained_video_with_unsupported_address_preserves_the_text_comparison():
    import pytest

    from ..markus_renderer.content_markup import VideoMarkupError, prepare_page
    from ..markus_renderer.convert import convert_text_in_process
    from ..markus_renderer.video import VideoRendering
    from .standard.spimes import SpimePresentation

    summary, retained, activity = history_fixture()
    retained["v1"]["body"] = 'earliest lede\n\n::video{src="https://vimeo.com/123456789/private-hash"}'
    history = build_public_spime(summary, activity, rollout_at=ROLLOUT, development=retained,
                                load_development=lambda row: SpimeVersion(None, "", row["body"]))
    presentation = SpimePresentation(lambda: history, convert_text_in_process, {}, "en", "", "", "_story-history/test/")
    presentation.render()
    rendered = b"".join(presentation.files.values()).decode()

    assert "earliest lede" in rendered and "first published copy" in rendered
    assert "spime-before" in rendered and "spime-after" in rendered
    assert "private-hash" not in rendered
    with pytest.raises(VideoMarkupError):
        prepare_page(retained["v1"]["body"], images=None, citations=None, videos=VideoRendering(("vimeo",)))
