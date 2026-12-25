from __future__ import annotations

import posixpath
import sys
from pathlib import Path
from urllib.parse import urlsplit

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from procedures.newsroom.tests.based_images_support import BasedImageSite, settings  # noqa: E402
from procedures.newsroom.tests.test_id_page_assets import is_relative, story_directory, urls_of  # noqa: E402


@given('an id site with a story "hello" holding a light and dark chart, a lone picture and a Markdown picture')
def id_site(context) -> None:
    site = BasedImageSite(None)
    context.add_cleanup(site.cleanup)
    raw = settings(None)
    raw["urls"].update({"storyAddress": "id", "types": {"article": {"base": "articles"}}})
    site.write_settings(raw)
    context.id_assets_site = site


@when("the id site is projected with the local command")
def project(context) -> None:
    context.id_assets_site.project_locally()


def page(context) -> tuple[Path, str]:
    directory = story_directory(context.id_assets_site)
    return directory, (directory / "index.html").read_text(encoding="utf-8")


@then("the id story page has no relative URL")
def no_relative(context) -> None:
    relative = [url for url in urls_of(page(context)[1]) if is_relative(url)]
    assert relative == [], relative


@then('every picture URL of the id story page is a file of the output when read from "{address}"')
def pictures_load(context, address: str) -> None:
    directory, html = page(context)
    address = address.replace("<id>", directory.name)
    pictures = [url for url in urls_of(html) if "/assets/responsive/" in url]
    assert pictures
    for url in pictures:
        path = posixpath.normpath(posixpath.join(address, urlsplit(url).path))
        assert (context.id_assets_site.out / path.lstrip("/")).is_file(), (address, url)
