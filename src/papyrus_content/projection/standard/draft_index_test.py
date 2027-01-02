"""The ``?drafts`` option of the index pages (PPY-afcd94): the setting, the drafts file and the script that reads it."""
from __future__ import annotations

import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from . import draft_index
from .config import standard_settings_from_mapping


def settings(urls):
    return standard_settings_from_mapping({"site": {"name": "S", "description": "d", "productionUrl": "https://s.example", "language": "en"}, "urls": urls})


def test_the_option_is_on_unless_a_site_turns_it_off_and_only_true_or_false_is_accepted():
    assert settings({"storyAddress": "id"}).draft_index is True
    assert settings({"storyAddress": "id", "draftIndex": False}).draft_index is False
    with pytest.raises(ValueError, match="draftIndex"):
        settings({"storyAddress": "id", "draftIndex": "yes"})


def test_a_card_has_the_title_the_dek_and_the_address():
    summary = SimpleNamespace(title="A draft", page_title=None, slug="a-draft", front_matter={"dek": " Why it matters ", "blurb": "other"}, type="article", section="news", version_number=2)
    assert draft_index.card(SimpleNamespace(summary=summary), "/articles/af602b3e/") == {
        "title": "A draft", "dek": "Why it matters", "href": "/articles/af602b3e/", "type": "article", "section": "news", "version": 2}


def test_the_file_is_the_same_bytes_for_the_same_drafts_in_any_order():
    first, second = {"title": "B", "href": "/b/"}, {"title": "a", "href": "/a/"}
    assert draft_index.manifest([first, second]) == draft_index.manifest([second, first])
    assert [entry["title"] for entry in json.loads(draft_index.manifest([first, second]))["drafts"]] == ["a", "B"]


def test_the_snippet_names_the_file_and_acts_only_on_the_option():
    html = draft_index.snippet("/papyrus-drafts.json")
    assert 'data-manifest="/papyrus-drafts.json"' in html and "[?&]drafts(=|&|$)" in html
    assert "innerHTML" not in html, "a draft's words are put in as text, never as markup"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_script_is_valid_javascript(tmp_path):
    path = tmp_path / "drafts.js"
    path.write_text(draft_index.SCRIPT, encoding="utf-8")
    assert subprocess.run(["node", "--check", str(path)], capture_output=True).returncode == 0
