"""A Story page of an id-address site names every asset by a root-absolute URL (features_backend/site/id-page-assets.feature).

The page is stored at ``<base>/<id>/index.html`` but a reader sees ``<base>/<id>/<slug>/``; a path relative to the stored key resolves one level too
shallow from there, so no relative URL may appear on the page.
"""

from __future__ import annotations

import posixpath
import re
from urllib.parse import urlsplit

import pytest

from procedures.newsroom.tests.based_images_support import BasedImageSite, settings

URL_ATTRIBUTE = re.compile(r'\b(?:src|href|srcset|poster|data-src)="([^"]*)"')
SRCSET_ENTRY = re.compile(r"(\S+)\s+\d+w")


def urls_of(html: str) -> list[str]:
    urls: list[str] = []
    for value in URL_ATTRIBUTE.findall(html):
        urls.extend(SRCSET_ENTRY.findall(value) or [value])
    return [url for url in urls if url]


def is_relative(url: str) -> bool:
    parts = urlsplit(url)
    return not (parts.scheme or parts.netloc or url.startswith(("/", "#")))


@pytest.fixture
def id_site():
    site = BasedImageSite(None)
    raw = settings(None)
    raw["urls"].update({"storyAddress": "id", "types": {"article": {"base": "articles"}}})
    site.write_settings(raw)
    site.project_locally()
    yield site
    site.release_function()
    site.cleanup()


def story_directory(site: BasedImageSite):
    directories = [path for path in (site.out / "articles").iterdir() if path.is_dir()]
    assert len(directories) == 1
    return directories[0]


def test_an_id_story_page_has_no_relative_url(id_site):
    html = (story_directory(id_site) / "index.html").read_text(encoding="utf-8")
    assert [url for url in urls_of(html) if is_relative(url)] == []


@pytest.mark.parametrize("visible", ["/articles/{id}/hello/", "/articles/{id}/"])
def test_every_url_resolves_to_an_output_file_from_each_address_the_page_is_served_at(id_site, visible):
    directory = story_directory(id_site)
    address = visible.format(id=directory.name)
    html = (directory / "index.html").read_text(encoding="utf-8")
    images = [url for url in urls_of(html) if "/assets/responsive/" in url]
    assert images
    for url in images:
        path = posixpath.normpath(posixpath.join(address, urlsplit(url).path))
        assert (id_site.out / path.lstrip("/")).is_file(), (address, url)
