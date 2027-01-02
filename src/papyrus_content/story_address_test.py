"""``story_address`` names the page the projector names (PPY-8086a8): the same answer over every URL setting, and nothing when there is no page."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from papyrus_content import story_address
from papyrus_content.projection.standard.config import standard_settings_from_mapping
from papyrus_content.projection.standard.entries import story_page_path
from papyrus_content.projection.standard.urls import UrlPolicy
from papyrus_content.story_address import SiteAddresses

ID = "0a1b2c3d4e"
MOM = {"style": "directory", "types": {"post": {"base": "posts", "label": "Posts"}, "article": {"base": "articles", "label": "Articles"}},
       "sections": {"wiki": {"label": "Wiki", "feed": False, "sort": "order"}}}
SETTINGS = [
    {},
    {"style": "clean"},
    {"style": "directory", "basePath": "posts"},
    MOM,
    {**MOM, "storyAddress": "id"},
    {"style": "html", "sections": {"security": {"aliases": ["Security"]}, "links": {"pages": False}}},
    {"style": "directory", "storyAddress": "id", "types": {"article": {"base": "articles"}}, "sections": {"desk": {"base": "d"}}},
]
STORIES = [(item_type, section, slug, public_id)
           for item_type in ("article", "post", "wiki_page", "page", None)
           for section in (None, "ai-safety", "security", "Security", "wiki", "links", "desk")
           for slug in ("yoshua-bengio", "index", "")
           for public_id in (ID, "")]


@pytest.mark.parametrize("urls", SETTINGS, ids=[json.dumps(urls, sort_keys=True)[:60] for urls in SETTINGS])
def test_the_address_is_the_one_the_projector_gives_the_page(urls):
    projector = standard_settings_from_mapping({"site": {"name": "test"}, "urls": urls})
    policy = UrlPolicy(projector)
    addresses = SiteAddresses.from_urls(urls)
    for item_type, section, slug, public_id in STORIES:
        expected = story_page_path(projector, policy, section_name=section, item_type=item_type, slug=slug, public_id=public_id)
        assert addresses.path(item_type=item_type, section=section, slug=slug, public_id=public_id) == expected, (item_type, section, slug, public_id)


def test_machines_on_machines_posts_live_under_posts_whatever_their_section():
    addresses = SiteAddresses.from_urls(MOM)
    assert addresses.path(item_type="post", section="ai-safety", slug="yoshua-bengio-ai-motive-to-escape-control", public_id=ID) == "/posts/yoshua-bengio-ai-motive-to-escape-control/"
    assert addresses.path(item_type="article", section="security", slug="the-eternal-october", public_id=ID) == "/articles/the-eternal-october/"


def test_an_id_site_names_the_story_by_its_id_and_a_story_without_one_has_no_address():
    addresses = SiteAddresses.from_urls({**MOM, "storyAddress": "id"})
    assert addresses.path(item_type="article", section=None, slug="now", public_id=ID) == f"/articles/{ID}/now/"
    assert addresses.path(item_type="article", section=None, slug="now", public_id="") is None


def test_settings_come_from_the_environment_and_their_absence_is_no_settings():
    assert story_address.from_environment({}) is None
    assert story_address.from_environment({"SITE_URLS_JSON": json.dumps(MOM)}) == SiteAddresses.from_urls(MOM)
    with pytest.raises(ValueError):
        story_address.from_environment({"SITE_URLS_JSON": "[]"})
    with pytest.raises(ValueError):
        SiteAddresses.from_urls({"style": "pretty"})


def test_the_module_imports_nothing_beyond_the_standard_library():
    """The announcements function bundles only the standard library and Caducus beside papyrus_content."""
    source = Path(__file__).resolve().parents[1]
    program = ("import sys; before = set(sys.modules); import papyrus_content.story_address as a; "
               "a.SiteAddresses.from_urls({'style': 'clean'}).path(item_type='article', section=None, slug='x', public_id=''); "
               "extra = {m.split('.')[0] for m in set(sys.modules) - before} - set(sys.stdlib_module_names) - {'papyrus_content'}; "
               "print(','.join(sorted(m for m in extra if not m.startswith('_'))))")
    found = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(source)!r}); {program}"], capture_output=True, text=True, check=True)
    assert found.stdout.strip() == ""
