"""Stories addressed by a stable id (``urls.storyAddress: "id"``): the URL policy, the settings, the links on a Story page and the redirect helpers."""

from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path

import pytest

from papyrus_content.projection.engine import _collapse_chains, _store_key
from papyrus_content.projection.standard.config import standard_settings_from_mapping
from papyrus_content.projection.standard.urls import UrlPolicy
from procedures.newsroom.tests.standard_frontend_support import ProjectedSite

ARTICLE = "---\ntitle: One\ndate: '2026-01-02'\ndescription: First.\ntags: [alpha]\n---\nBody with [a link](/articles/).\n"


def settings(storyAddress=None, **urls):
    mapping = {"site": {"name": "S", "description": "D"}, "urls": {"style": "directory", "types": {"article": {"base": "articles", "label": "Articles"}}, **urls}}
    if storyAddress is not None:
        mapping["urls"]["storyAddress"] = storyAddress
    return mapping


def policy(storyAddress=None) -> UrlPolicy:
    return UrlPolicy(standard_settings_from_mapping(settings(storyAddress)))


def test_the_default_is_the_slug_address_and_only_slug_or_id_are_accepted() -> None:
    assert standard_settings_from_mapping(settings()).story_address == "slug"
    assert standard_settings_from_mapping(settings("id")).story_address == "id"
    with pytest.raises(ValueError, match="urls.storyAddress"):
        standard_settings_from_mapping(settings("random"))


def test_item_key_and_url_by_id() -> None:
    by_id = policy("id")
    section = by_id.settings.type_group("article")
    assert by_id.item_key(section, "my-slug", "a38bc527") == "articles/a38bc527/index.html"
    assert by_id.item_url(section, "a38bc527", "my-slug") == "/articles/a38bc527/my-slug/"


def test_item_key_without_the_flag_or_without_an_id_is_by_slug() -> None:
    plain = policy()
    section = plain.settings.type_group("article")
    assert plain.item_key(section, "my-slug", "a38bc527") == "articles/my-slug/index.html"
    assert policy("id").item_key(section, "my-slug") == "articles/my-slug/index.html"


def test_the_store_key_of_a_long_redirect_path_is_hashed() -> None:
    long_path = "/articles/" + "é" * 300
    assert _store_key("/articles/short/") == "/articles/short/"
    assert _store_key(long_path) == "h:" + hashlib.sha256(long_path.encode("utf-8")).hexdigest()


def test_a_chain_of_redirects_is_made_one_hop_in_the_plan_and_in_the_store() -> None:
    existing = {"/a/": "/b/", "/c/": "/b/"}
    planned = {"/b/": "/articles/1234abcd/b/"}
    collapsed, rewritten = _collapse_chains(existing, planned, served=set())
    assert collapsed == planned
    assert rewritten == {"/a/": "/articles/1234abcd/b/", "/c/": "/articles/1234abcd/b/"}


def test_a_loop_or_a_path_that_is_a_page_is_not_followed() -> None:
    collapsed, rewritten = _collapse_chains({"/a/": "/b/"}, {"/b/": "/a/"}, served=set())
    assert collapsed == {} and rewritten == {}
    collapsed, rewritten = _collapse_chains({"/a/": "/b/"}, {"/b/": "/c/"}, served={"/b/"})
    assert rewritten == {}


@pytest.fixture
def id_site():
    work = Path(tempfile.mkdtemp(prefix="story-id-"))
    content = work / "content" / "articles"
    content.mkdir(parents=True)
    (content / "one.md").write_text(ARTICLE, encoding="utf-8")
    site = ProjectedSite(settings=settings("id"), content=work / "content")
    yield site
    site.cleanup()


def test_a_story_page_at_its_id_address_links_only_by_root_relative_or_absolute_urls(id_site) -> None:
    key = next(key for key in id_site.tree if re.fullmatch(r"articles/[0-9a-f]{8}/index\.html", key))
    html = id_site.text(key)
    page_links = [value for value in re.findall(r'(?:href|src)="([^"]*)"', html) if value and not value.startswith(("/", "http://", "https://", "#", "mailto:", "data:", "tel:"))]
    assert page_links == [], page_links
    assert not any(link.startswith("..") or link.startswith("./") for link in page_links), page_links
