"""`papyrus stories create --type` and `stories update`: a story's type is chosen from the CLI, checked against the site's list when it is known."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from papyrus_content import story_commands
from papyrus_content.story_reporting import create_story
from procedures.newsroom.tests.fake_client import FakeAuthoringClient


def site_directory(tmp_path: Path, types=("article", "post"), default="article") -> Path:
    (tmp_path / "projection.json").write_text(json.dumps({"storyTypes": {"default": default, "types": list(types)}}))
    return tmp_path


def test_create_story_takes_a_type_and_without_one_uses_the_default_or_untyped():
    client = FakeAuthoringClient()
    assert create_story(client, title="A post", section_key=None, actor="AI", item_type="post")["type"] == "post"
    assert create_story(client, title="No type", section_key=None, actor="AI")["type"] == "untyped"
    assert create_story(client, title="Typed", section_key=None, actor="AI", item_type="article")["typeStatus"] == "article#draft"

