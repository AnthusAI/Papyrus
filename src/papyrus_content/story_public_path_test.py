from __future__ import annotations

from types import SimpleNamespace

import pytest

from papyrus_content.announcements import public_paths
from papyrus_content.page_refresh.paths import expand_site_paths, forms_of_path, names_story_slug
from papyrus_content.story_public_path import has_slug_segment, id_of_path, id_path, path_by_id, same_story_address, story_public_path

ID = "8100ac59"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (f"/articles/{ID}/the-sound/", f"/articles/{ID}/"),
        (f"/articles/{ID}/the-sound", f"/articles/{ID}/"),
        (f"/articles/{ID}/the-sound/index.html", f"/articles/{ID}/"),
        (f"/articles/{ID}/", f"/articles/{ID}/"),
        (f"/articles/{ID}/?utm=x#top", f"/articles/{ID}/"),
        (f"/es/articles/{ID}/el-sonido/", f"/es/articles/{ID}/"),
        (f"/{ID}/the-sound/", None),   # an id is never the first segment
        (f"/articles/{ID}/the-sound.md", None),   # a file, not a page
        (f"/articles/{ID}/the-sound/extra/", None),   # more than one segment after the id
        ("/articles/the-sound/", None),
        ("/articles/ABCDEF12/the-sound/", None),   # capitals are not an id
        ("/articles/123456789/the-sound/", None),   # nine characters are not an id
    ],
)
def test_id_path(path, expected):
    assert id_path(path) == expected


def test_a_path_names_its_id_and_whether_it_carries_a_slug():
    assert id_of_path(f"/articles/{ID}/old/") == ID
    assert has_slug_segment(f"/articles/{ID}/old/") and not has_slug_segment(f"/articles/{ID}/")
    assert same_story_address(f"/articles/{ID}/old/", f"/articles/{ID}/new/", ID)
    assert not same_story_address(f"/articles/{ID}/old/", f"/es/articles/{ID}/new/", ID)
    assert not same_story_address(f"/articles/{ID}/old/", f"/articles/{ID}/new/", "0a1b2c3d")


def test_the_primary_page_is_the_one_with_fewest_segments_before_the_id():
    paths = [f"/es/articles/{ID}/el-sonido/", f"/articles/{ID}/the-sound-now-and-always/", "/articles/other/"]
    assert path_by_id(paths, ID) == f"/articles/{ID}/the-sound-now-and-always/"
    assert path_by_id(paths, "0a1b2c3d") is None


def test_pages_with_as_few_segments_are_told_apart_by_the_current_slug():
    paths = [f"/articles/{ID}/a/", f"/notes/{ID}/b/"]
    assert path_by_id(paths, ID) is None
    assert path_by_id(paths, ID, "b") == f"/notes/{ID}/b/"


def test_the_bare_id_address_is_not_a_named_page():
    assert path_by_id([f"/articles/{ID}/"], ID) is None


class _Projector:
    def __init__(self, keys, canonical=None, policy=None):
        self._keys = keys
        if canonical is not None:
            self.canonical_path = canonical
        if policy is not None:
            self.policy = policy

    def item_page_paths(self, _summary):
        return self._keys


def test_the_projector_names_the_page():
    assert story_public_path(_Projector([f"articles/{ID}/index.html"], canonical=lambda key: f"/articles/{ID}/now/"), None) == f"/articles/{ID}/now/"
    assert story_public_path(_Projector(["a/index.html"], policy=SimpleNamespace(url_for_key=lambda key: "/" + key)), None) == "/a/index.html"
    assert story_public_path(_Projector(["a.html"]), None) == "/a.html"
    assert story_public_path(_Projector(["a.html"]), None, fallback=lambda key: "/x/" + key) == "/x/a.html"
    assert story_public_path(_Projector([]), None) is None


def test_the_sitemap_names_a_story_by_its_id_and_never_by_a_guess():
    sitemap = f'<urlset><url><loc>https://x.test/articles/{ID}/now/</loc></url><url><loc>https://x.test/articles/plain/</loc></url></urlset>'
    public_paths._cache.clear()
    assert public_paths.id_published_path("https://x.test", "now", ID, fetch=lambda url: sitemap) == f"/articles/{ID}/now/"
    assert public_paths.id_published_path("https://x.test", "plain", "0a1b2c3d", fetch=lambda url: sitemap) is None   # a Story with no id page is not guessed
    public_paths._cache.clear()
    assert public_paths.published_path("https://x.test", "now", "/articles/now/", fetch=lambda url: sitemap, public_id=ID) == f"/articles/{ID}/now/"
    assert public_paths.canonical_published_path("https://x.test", "old", "/articles/old/", fetch=lambda url: sitemap, public_id=ID) == f"/articles/{ID}/now/"
    # without an id the slug finds the page, as it always did
    assert public_paths.published_path("https://x.test", "plain", "/x/plain/", fetch=lambda url: sitemap) == "/articles/plain/"


def test_an_unreadable_sitemap_is_asked_for_once_and_names_nothing():
    calls = []

    def broken(url):
        calls.append(url)
        raise OSError("down")

    public_paths._cache.clear()
    assert public_paths.id_published_path("https://y.test", "a", ID, fetch=broken) is None
    assert public_paths.id_published_path("https://y.test", "b", ID, fetch=broken) is None
    assert len(calls) == 1
    public_paths._cache.clear()


def test_an_editors_path_names_the_stored_page_only_on_an_id_site():
    assert forms_of_path(f"/articles/{ID}/the-sound/", id_addresses=True) == [f"/articles/{ID}/", f"/articles/{ID}/index.html", f"/articles/{ID}/index.md"]
    assert forms_of_path(f"/articles/{ID}/the-sound/index.md", id_addresses=True) == [f"/articles/{ID}/", f"/articles/{ID}/index.html", f"/articles/{ID}/index.md"]
    assert forms_of_path(f"/articles/{ID}/the-sound/")[0] == f"/articles/{ID}/the-sound/"   # any other site: an ordinary page
    assert expand_site_paths([f"/articles/{ID}/a/", f"/articles/{ID}/b/"], id_addresses=True) == [f"/articles/{ID}/", f"/articles/{ID}/index.html", f"/articles/{ID}/index.md"]
    assert names_story_slug(f"/articles/{ID}/a/") and not names_story_slug(f"/articles/{ID}/") and not names_story_slug("/about/") and not names_story_slug("/a/*")


def test_the_public_urls_of_a_story_name_its_slug_on_an_id_site_and_are_as_before_elsewhere():
    from papyrus_content.publish_stages import public_urls_for

    named = {"itemPaths": [f"articles/{ID}/index.html"], "url": f"https://x.test/articles/{ID}/now/"}
    assert public_urls_for(named, {}) == [f"https://x.test/articles/{ID}/now/", f"https://x.test/articles/{ID}/index.html", f"https://x.test/articles/{ID}/"]
    assert public_urls_for(named, {"PAPYRUS_SITE_PUBLIC_URL": "https://x.test"})[0] == f"https://x.test/articles/{ID}/now/"
    plain = {"itemPaths": ["articles/a/index.html"], "url": "https://x.test/articles/a/index.html"}
    assert public_urls_for(plain, {}) == ["https://x.test/articles/a/index.html", "https://x.test/articles/a/"]
