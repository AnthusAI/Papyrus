"""A published Story's slug is locked on a site that addresses its Stories by slug and free on a site that addresses them by id (``urls.storyAddress: "id"``),
and a feed's identities are the ones ``feed_guids.py`` remembers (features_backend/site/story-id-address-editable-slugs.feature)."""

from __future__ import annotations

import json
from unittest import mock

import pytest

from papyrus_content import spime_console
from papyrus_content.projection.feed_guids import FEED_GUIDS_KEY, read_feed_guids, switched_feed_guids, write_feed_guids
from papyrus_content.projection.item_state import ItemState
from papyrus_content.projection.standard.feeds import atom_bytes, rss_bytes
from papyrus_content.publishing import ItemFields, PublishError, publish_item, save_item
from papyrus_content.story_types import stories_addressed_by_id
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

NOW = "2026-12-09T00:00:00Z"
ITEM_ID = "item-1"


def site_environment(tmp_path, monkeypatch, address: str | None) -> None:
    urls = {"types": {"article": {"base": "articles"}}}
    if address is not None:
        urls["storyAddress"] = address
    (tmp_path / "projection.json").write_text(json.dumps({"urls": urls}), encoding="utf-8")
    monkeypatch.setenv("PAPYRUS_SITE_STATIC_DIR", str(tmp_path))


def fields(slug: str) -> ItemFields:
    return ItemFields(type="article", slug=slug, section=None, front_matter_yaml="title: T\ndate: '2026-12-01'\n", body_markus="Body.\n", aliases=[], id=ITEM_ID)


@pytest.mark.parametrize("address,expected", [("id", True), ("slug", False), (None, False)])
def test_the_site_says_whether_its_stories_are_addressed_by_id(tmp_path, monkeypatch, address, expected) -> None:
    site_environment(tmp_path, monkeypatch, address)
    assert stories_addressed_by_id() is expected


def test_no_settings_found_keeps_the_lock(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PAPYRUS_SITE_STATIC_DIR", str(tmp_path / "missing"))
    assert stories_addressed_by_id() is False


def published_client() -> FakeAuthoringClient:
    client = FakeAuthoringClient()
    save_item(client, fields("first"), actor="tester", now=NOW)
    publish_item(client, ITEM_ID, actor="tester", now=NOW)
    return client


def test_save_item_refuses_a_published_slug_change_on_a_slug_site(tmp_path, monkeypatch) -> None:
    site_environment(tmp_path, monkeypatch, "slug")
    client = published_client()
    with pytest.raises(PublishError) as raised:
        save_item(client, fields("second"), actor="tester", now=NOW)
    assert raised.value.code == "slug-locked"


def test_save_item_accepts_a_published_slug_change_on_an_id_site(tmp_path, monkeypatch) -> None:
    site_environment(tmp_path, monkeypatch, "id")
    client = published_client()
    saved = save_item(client, fields("second"), actor="tester", now=NOW)
    assert saved["slug"] == "second" and not saved.get("aliases")


@pytest.mark.parametrize("address,locked", [("slug", True), ("id", False)])
def test_the_console_revision_locks_a_published_slug_only_on_a_slug_site(tmp_path, monkeypatch, address, locked) -> None:
    site_environment(tmp_path, monkeypatch, address)
    existing = {"id": "story-v1", "lineageId": "story", "contentHash": "old", "versionPublishedAt": NOW, "slug": "first", "updatedAt": NOW}
    saved = object()
    with mock.patch.object(spime_console, "current_story_version", return_value=existing), \
            mock.patch.object(spime_console, "save_story_version", return_value=saved):
        if locked:
            with pytest.raises(PublishError) as raised:
                spime_console.save_console_revision(object(), existing, fields("second"), actor="editor", reason="r", expected_hash=None, separate=False)
            assert raised.value.code == "slug-locked"
        else:
            assert spime_console.save_console_revision(object(), existing, fields("second"), actor="editor", reason="r", expected_hash=None, separate=False) is saved


class Store:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get(self, key):
        return self.objects.get(key)

    def put(self, key, body, **_ignored):
        self.objects[key] = body


class Projector:
    @staticmethod
    def canonical_path(key: str) -> str:
        return "/" + key.removesuffix("index.html")


def state(page_keys, former=()):
    return ItemState(summary=object(), page_keys=tuple(page_keys), former_page_keys=tuple(former))


def test_the_switch_remembers_the_slug_address_a_story_had() -> None:
    found = switched_feed_guids(Projector, [
        state(["articles/8100ac59/index.html", "articles/8100ac59/index.md"], ["articles/old/index.html", "articles/old/index.md", "articles/older/index.html"]),
        state(["articles/0a1b2c3d/index.html"]),   # published after the switch: no earlier page
        state(["articles/11111111/index.html"], ["articles/22222222/index.html"]),   # a pinned id that changed: an id address is not a legacy address
    ])
    assert found == {"articles/8100ac59/index.html": "/articles/older/"}


def test_the_register_is_one_small_object() -> None:
    store = Store()
    assert read_feed_guids(store) == {}
    write_feed_guids(store, {"articles/8100ac59/index.html": "/articles/old/"})
    assert list(store.objects) == [FEED_GUIDS_KEY]
    assert read_feed_guids(store) == {"articles/8100ac59/index.html": "/articles/old/"}


class Entry:
    def __init__(self, key: str, url: str) -> None:
        self.key, self.url, self.title, self.summary_text = key, url, "T", "S"
        self.date = self.updated = "2026-12-01"
        self.author_details, self.tags = (), ()


def feed_inputs():
    from procedures.newsroom.tests.standard_frontend_support import ProjectedSite  # noqa: F401  (the settings helper lives beside it)
    from papyrus_content.projection.standard.config import standard_settings_from_mapping
    from papyrus_content.projection.standard.environment import resolve_environment

    standard = standard_settings_from_mapping({"site": {"name": "S", "description": "D", "productionUrl": "https://s.test"}, "urls": {"types": {"article": {"base": "articles"}}}})
    return standard, resolve_environment(standard)


def test_a_feed_without_guids_names_each_entry_by_its_url() -> None:
    standard, environment = feed_inputs()
    entry = Entry("articles/8100ac59/index.html", "/articles/8100ac59/a-slug/")
    assert b'<guid isPermaLink="true">https://s.test/articles/8100ac59/a-slug/</guid>' in rss_bytes([entry], standard, environment)
    assert b"<id>https://s.test/articles/8100ac59/a-slug/</id>" in atom_bytes([entry], standard, environment)


def test_a_feed_with_guids_names_each_entry_by_its_identity() -> None:
    standard, environment = feed_inputs()
    old, new = Entry("articles/8100ac59/index.html", "/articles/8100ac59/a-slug/"), Entry("articles/0a1b2c3d/index.html", "/articles/0a1b2c3d/b-slug/")
    guids = {old.key: ("/articles/old/", True), new.key: ("/articles/0a1b2c3d/", False)}
    rss = rss_bytes([old, new], standard, environment, guids)
    assert b'<guid isPermaLink="true">https://s.test/articles/old/</guid>' in rss
    assert b'<guid isPermaLink="false">https://s.test/articles/0a1b2c3d/</guid>' in rss
    assert b"<link>https://s.test/articles/8100ac59/a-slug/</link>" in rss   # the link still names the slug
    atom = atom_bytes([old, new], standard, environment, guids)
    assert b"<id>https://s.test/articles/old/</id>" in atom and b"<id>https://s.test/articles/0a1b2c3d/</id>" in atom
