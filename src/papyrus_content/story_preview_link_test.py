"""``stories preview link`` (PPY-afcd94): the address a draft is shared at before it is published, or why there is none."""
from __future__ import annotations

import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from features_backend.fixtures.story_preview_site import LINEAGE, StoryPreviewSite

from .command_runner import Principal, StaffReads, run_command
from .grammar.stories import _preview_link_lines
from .projection import draft_preview
from .story_operations import STORY_COMMAND_MUTATION

STAFF = Principal("staff", "editor", is_agent=True)
ENVIRON = {draft_preview.PUBLIC_URL_ENV: "https://news.example/"}


class Client:
    def __init__(self, published: bool) -> None:
        self.published = published

    def get_record(self, table, _key):
        return {"id": "x"} if table == "PublishedItem" and self.published else None


def fake_context(*, previews_on=True, paths=("articles/af602b3e/index.html",), draft=object()):
    projector = SimpleNamespace(draft_previews_on=previews_on, item_page_paths=lambda _summary: list(paths),
                                policy=SimpleNamespace(url_for_key=lambda key: "/" + key.removesuffix("index.html")))
    source = SimpleNamespace(saved_version_item=lambda row: SimpleNamespace(summary=row), draft_item=lambda _id: draft)
    return SimpleNamespace(projector=projector, source=source)


def link(monkeypatch, context, *, published=False):
    monkeypatch.setattr(draft_preview, "read_context_from_environment", lambda *_a, **_k: context)
    return draft_preview.preview_link(Client(published), {"id": "item-1", "lineageId": "lineage-1"}, ENVIRON)


def test_a_draft_is_at_its_id_address_on_the_public_origin(monkeypatch):
    answer = link(monkeypatch, fake_context())
    assert answer["state"] == "draft-preview" and answer["url"] == "https://news.example/articles/af602b3e/"
    assert "DRAFT" in answer["note"] and "Anyone with this address" in answer["note"]


def test_a_published_story_gives_its_live_address_and_no_preview(monkeypatch):
    answer = link(monkeypatch, fake_context(), published=True)
    assert answer["state"] == "published" and answer["url"] == "https://news.example/articles/af602b3e/"


def test_a_slug_site_gives_no_address_and_says_why(monkeypatch):
    answer = link(monkeypatch, fake_context(previews_on=False))
    assert answer == {"state": "unavailable", "url": None, "note": answer["note"]} and "slug" in answer["note"]


def test_a_story_no_preview_shows_gives_no_address(monkeypatch):
    answer = link(monkeypatch, fake_context(draft=None))
    assert answer["state"] == "unavailable" and answer["url"] is None


def test_a_site_without_a_public_address_cannot_make_a_link():
    with pytest.raises(draft_preview.PreviewUnavailable):
        draft_preview.preview_link(Client(False), {"id": "i"}, {})


def test_the_command_line_prints_the_state_and_the_address():
    result = {"previewLink": {"lineageId": "s1", "state": "draft-preview", "url": "https://news.example/articles/af602b3e/", "note": "n"}}
    assert _preview_link_lines(result, {}) == ["stories\tpreview-link\ts1\tdraft-preview\thttps://news.example/articles/af602b3e/", "note\tn"]


def test_the_command_runs_through_the_site_for_a_published_story():
    site = StoryPreviewSite()
    try:
        class SiteClient:
            tenant_id = None
            graphql = site.graphql

        reads = StaffReads(client=SiteClient())
        reads.available_commands = frozenset({"stories preview link"})
        answer = run_command(STAFF, "stories preview link", {"lineageId": LINEAGE}, staff=reads)["previewLink"]
        assert answer["lineageId"] == LINEAGE and answer["state"] in ("published", "unavailable")
        assert site.store.writes == []
    finally:
        site.cleanup()


def test_the_explicit_pending_link_opens_the_same_verified_pair():
    site = StoryPreviewSite()
    try:
        class SiteClient:
            tenant_id = None
            graphql = site.graphql

        reads = StaffReads(client=SiteClient())
        reads.available_commands = frozenset({"stories preview link"})
        answer = run_command(STAFF, "stories preview link", {"lineageId": LINEAGE, "version": 3}, staff=reads)["previewLink"]
        assert answer["state"] == "pending-review" and answer["versionNumber"] == 3, answer
        assert "markup" not in answer
        url = urlsplit(answer["url"])
        assert (url.scheme, url.netloc) == ("https", "news.example")
        public_id, version = url.path.split("/")[-2:]
        revision = parse_qs(url.query)["revision"][0]
        rendered = json.loads(site.graphql(STORY_COMMAND_MUTATION, {"input": json.dumps({
            "operation": "preview_revision", "arguments": {"publicId": public_id, "version": version, "revision": revision},
        })})["storyCommand"])
        assert rendered["ok"] and rendered["version"] == 3
        assert rendered["revision"] == revision and "The third version crosses" in rendered["markup"]
        assert site.store.writes == []
    finally:
        site.cleanup()
