"""The sitemap tells which page of a Story is live; it never makes an address (PPY-1905cc, PPY-8086a8)."""
from __future__ import annotations

import pytest

from papyrus_content.announcements import public_paths

ORIGIN = "https://news.example"
SITEMAP = """<urlset><url><loc>https://news.example/</loc></url><url><loc>https://news.example/articles/the-eternal-october/</loc></url>
<url><loc>https://news.example/es/articulos/the-eternal-october/</loc></url><url><loc>https://news.example/articles/slow-water/</loc></url></urlset>"""


@pytest.fixture(autouse=True)
def empty_cache():
    public_paths._cache.clear()


def site(text=SITEMAP, calls=None):
    def fetch(url):
        if calls is not None:
            calls.append(url)
        return text
    return fetch


def test_a_sitemap_index_is_followed_and_the_sitemap_is_read_once():
    calls = []
    def fetch(url):
        calls.append(url)
        return "<sitemapindex><sitemap><loc>https://news.example/sitemap-1.xml</loc></sitemap></sitemapindex>" if url.endswith("/sitemap.xml") else SITEMAP
    assert public_paths.canonical_published_path(ORIGIN, "slow-water", "/articles/slow-water/", fetch=fetch) == "/articles/slow-water/"
    assert public_paths.canonical_published_path(ORIGIN, "the-eternal-october", "/articles/the-eternal-october/", fetch=fetch) == "/articles/the-eternal-october/"
    assert calls == ["https://news.example/sitemap.xml", "https://news.example/sitemap-1.xml"]


def test_a_site_with_only_a_sitemap_index_is_read_from_it():
    calls = []
    def fetch(url):
        calls.append(url)
        if url.endswith("/sitemap.xml"):
            raise ValueError(f"{url} answered 404")
        return "<sitemapindex><sitemap><loc>https://news.example/sitemap-0.xml</loc></sitemap></sitemapindex>" if url.endswith("/sitemap-index.xml") else SITEMAP
    assert "/articles/slow-water/" in public_paths.sitemap_paths(ORIGIN, fetch)
    assert calls == ["https://news.example/sitemap.xml", "https://news.example/sitemap-index.xml", "https://news.example/sitemap-0.xml"]


def test_a_site_with_no_sitemap_at_all_still_fails_on_the_sitemap_address():
    def fetch(url):
        raise ValueError(f"{url} answered 404")
    with pytest.raises(ValueError, match="/sitemap.xml answered 404"):
        public_paths.sitemap_paths(ORIGIN, fetch)


def test_a_page_the_sitemap_does_not_list_is_no_address():
    assert public_paths.canonical_published_path(ORIGIN, "missing", "/x/missing/", fetch=site()) is None


def test_no_origin_means_no_lookup():
    assert public_paths.canonical_published_path("", "slow-water", "/s/slow-water.html", fetch=site()) is None
