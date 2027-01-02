"""The public id of a Story: the same cases as the TypeScript twin (scripts/test-story-public-id.ts), and the checks that keep ids apart."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from .story_public_id import ID_SEGMENT_KEY_SHAPE, PublicIdError, check_unique, computed_public_id, public_id_of, story_public_id

CASES = json.loads((Path(__file__).resolve().parents[2] / "scripts" / "fixtures" / "story-public-id-cases.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_python_and_typescript_twins_give_the_same_id(case) -> None:
    if "error" in case:
        with pytest.raises(PublicIdError, match=case["error"]):
            story_public_id(case["row"], case.get("tenantId"))
    else:
        assert story_public_id(case["row"], case.get("tenantId")) == case["id"]


def story(group: str, slug: str = "a-story", *, lineage: str | None = None, override: str | None = None):
    return SimpleNamespace(language_group_id=group, lineage_id=lineage or group, item_id=f"item-{group}", slug=slug, public_id_override=override)


def test_a_summary_has_the_id_of_its_language_group() -> None:
    original, translation = story("lineage-1"), story("lineage-1", "una-historia", lineage="lineage-1--es-419")
    assert public_id_of(original) == public_id_of(translation) == "a38bc527"


def test_a_summary_without_a_group_or_lineage_takes_its_id_from_its_item_id() -> None:
    folder = SimpleNamespace(language_group_id=None, lineage_id=None, item_id="file:news/the-sound.md", public_id_override=None)   # a folder of Markdown files has no lineage
    assert public_id_of(folder) == computed_public_id("file:news/the-sound.md")


def test_a_summary_with_no_group_lineage_or_item_id_is_refused() -> None:
    with pytest.raises(PublicIdError, match="language group or lineage"):
        public_id_of(SimpleNamespace(language_group_id=None, lineage_id=None, item_id=None, public_id_override=None))


def test_translations_of_one_story_are_not_a_collision() -> None:
    check_unique([("articles", story("lineage-1")), ("articles", story("lineage-1", "una-historia", lineage="lineage-1--es-419"))])


def test_two_stories_with_one_id_are_refused_naming_both() -> None:
    first, second = story("lineage-1"), story("lineage-2", override="a38bc527")
    with pytest.raises(PublicIdError) as refusal:
        check_unique([("articles", first), ("articles", second)])
    message = str(refusal.value)
    assert "lineage-1" in message and "lineage-2" in message and "a38bc527" in message and "metadata.publicId" in message


def test_an_id_that_is_the_slug_of_another_story_is_refused() -> None:
    mine = story("lineage-1")
    with pytest.raises(PublicIdError, match="also the slug"):
        check_unique([("articles", mine)], {"articles": {"a38bc527"}})
    check_unique([("articles", mine)], {"notes": {"a38bc527"}})   # another base is another address


@pytest.mark.parametrize(
    "key, found",
    [
        ("articles/a38bc527/index.html", False),     # a Story's own key ends at the id
        ("articles/a38bc527/index.md", False),
        ("articles/a38bc527/a-slug/index.html", True),
        ("tags/deadbeef/x.html", True),
        ("articles/deadbeef/page/2/index.html", False),   # two segments after it
        ("deadbeef/something/index.html", False),    # the id is never the first segment (the type base is)
        ("articles/not-hex/x/index.html", False),
        ("articles/A38BC527/x/index.html", False),    # lowercase only
        ("articles/a38bc5278/x/index.html", False),   # exactly 8
    ],
)
def test_the_shape_of_a_key_that_the_edge_would_take_for_a_story(key: str, found: bool) -> None:
    assert ID_SEGMENT_KEY_SHAPE(key) is found


def test_a_storys_picture_folder_is_its_id_never_its_slug():
    """Gherkin: Given a Story whose pictures are stored under assets/<id>/; When its slug changes; Then new pictures go in the same folder, and a new Story with the old slug gets another."""
    from papyrus_content.story_images import src_path_for
    from papyrus_content.story_public_id import computed_public_id, story_asset_folder

    story = {"lineageId": "content-item-a-1", "slug": "field-guide"}
    renamed = {**story, "slug": "pi-oh-my-pi-and-pi-durable"}
    other = {"lineageId": "content-item-b-2", "slug": "field-guide"}
    assert story_asset_folder(story) == story_asset_folder(renamed) == computed_public_id("content-item-a-1")
    assert story_asset_folder(other) != story_asset_folder(story)
    assert src_path_for(story_asset_folder(renamed), "cover.png") == f"assets/{computed_public_id('content-item-a-1')}/cover.png"
    assert story_asset_folder({**story, "metadata": '{"publicId": "0a1b2c3d"}'}) == story_asset_folder(story)   # a pinned id may change; the folder must not
    assert story_asset_folder({**story, "languageGroupId": "content-item-g-9"}) == story_asset_folder(story)   # the folder follows the lineage, as the console's does
