"""`papyrus stories retire`: the pieces behind the command (the feature features_backend/story-retirement.feature drives it end to end)."""

from __future__ import annotations

import pytest

from papyrus_content.cross_story_boilerplate import latest_stories
from papyrus_content.projection.model import ItemSummary, SiteIndex
from papyrus_content.projection.retirement import RetiredRedirect, read_retired, redirects_for, sources_for, write_retired
from papyrus_content.projection.writers import STATE_PREFIX
from papyrus_content.story_reporting import move_story_stage
from papyrus_content.story_retirement import retirement_of
from story_retirement_support import RetireWorld


@pytest.fixture
def world(tmp_path):
    site = RetireWorld(tmp_path)
    site.article, site.post, site.target = site.story("a-face-match"), site.story("detroit-police", "post"), site.story("a-computer-picked")
    return site


def test_the_record_of_a_retirement_is_on_the_head_row_and_names_what_it_was(world):
    world.retire(world.article, world.target)
    row = world.head(world.article)
    record = retirement_of(row)
    assert record["redirectTo"] == world.target
    assert record["previous"] == {"stage": "published", "status": "published", "wasLive": True}
    assert row["status"] == "draft" and row["stage"] == "retired" and row["headStageKey"] == "retired"
    assert not world.is_live(world.article)


def test_nothing_is_deleted_by_retiring_and_the_text_stays(world):
    before = world.head(world.article)["bodyMarkus"]
    world.retire(world.article, world.target)
    assert world.head(world.article)["bodyMarkus"] == before
    assert world.is_live(world.target)


def test_the_retirement_is_remembered_beside_the_item_states(world):
    world.retire(world.post, world.target)
    record = read_retired(world.writer, world.post)
    assert record == RetiredRedirect(world.post, world.target, record.sources)
    assert {"/posts/detroit-police/", "/posts/detroit-police", "/posts/detroit-police/index.md"} <= set(record.sources)
    assert [key for key in world.writer._state if key.startswith(STATE_PREFIX + "retired/")] == [f"{STATE_PREFIX}retired/{world.post}.json"]


def test_a_page_always_wins_over_a_redirect(world):
    world.retire(world.article, world.target)
    record = read_retired(world.writer, world.article)
    site = world.context.source.site_index()
    live_now = frozenset({"/articles/a-face-match/"})
    mapping = redirects_for(world.context.projector, site, [record], live_now)
    assert "/articles/a-face-match/" not in mapping and mapping["/articles/a-face-match"] == "/articles/a-computer-picked/"


def test_a_target_without_a_page_makes_no_redirect(world):
    world.retire(world.article, world.target)
    record = read_retired(world.writer, world.article)
    empty = SiteIndex(items=(), load_item=lambda _id: None)
    assert redirects_for(world.context.projector, empty, [record], frozenset()) == {}


def test_a_new_page_at_a_retired_address_takes_it_over(world):
    world.retire(world.article, world.target)
    assert world.redirects.get("/articles/a-face-match/") == "/articles/a-computer-picked/"
    world.story("a-face-match-again", "article")
    world.rename(world.id_of("a-face-match-again"), "a-face-match")
    assert world.redirects.get("/articles/a-face-match/") is None
    assert "articles/a-face-match/index.html" in world.pages()


def test_undo_of_a_story_that_was_not_live_makes_it_a_draft_again(world):
    draft = world.story("a-draft", publish=False)
    world.retire(draft, world.target)
    assert world.head(draft)["stage"] == "retired"
    world.undo(draft)
    assert world.error is None, world.error
    assert world.head(draft)["stage"] == "copywriting" and not world.is_live(draft)
    assert retirement_of(world.head(draft)) is None


def test_undo_then_retire_somewhere_else(world):
    world.retire(world.article, world.target)
    world.undo(world.article)
    world.retire(world.article, world.post)
    assert world.redirects.get("/articles/a-face-match/") == "/posts/detroit-police/"
    assert world.redirects.get("/articles/a-face-match") == "/posts/detroit-police/"


def test_both_stories_redirect_to_one_target_and_the_target_can_move_type_folders(world):
    world.retire(world.article, world.target)
    world.retire(world.post, world.target)
    world.rename(world.target, "a-computer-picked", item_type="post")
    for source in ("/articles/a-face-match/", "/posts/detroit-police/"):
        assert world.redirects.get(source) == "/posts/a-computer-picked/", world.redirects.mapping
    assert world.redirects.get("/articles/a-face-match/index.md") == "/posts/a-computer-picked/index.md"


def test_the_batch_removal_path_keeps_the_redirects_too(world):
    """`project_removals` (the reconcile's way of taking unpublished items off the site) must not take a retirement's redirects down."""
    from papyrus_content.projection.engine import project_removals

    world.retire(world.article, world.target)
    project_removals(world.context, [world.article])
    assert world.redirects.get("/articles/a-face-match/") == "/articles/a-computer-picked/"


def test_a_stage_move_of_a_retired_story_is_refused(world):
    world.retire(world.article, world.target)
    with pytest.raises(ValueError, match="retire --story .* --undo"):
        move_story_stage(world.client, world.article, "copywriting", actor="test")


def test_sources_cover_pages_former_pages_and_aliases(world):
    sources = sources_for(world.context.projector, ["posts/x/index.html", "articles/x/index.html"], ["old-slug", "/another/"])
    assert sources[:2] == ("/posts/x/", "/posts/x")
    assert "/articles/x/" in sources and "/old-slug" in sources and "/another/" in sources


def test_the_boilerplate_check_leaves_a_retired_lineage_out_whole():
    rows = [
        {"id": "a-v1", "lineageId": "a", "versionState": "current", "versionNumber": 1, "stage": "retired", "slug": "a", "bodyMarkus": "text"},
        {"id": "a-v2", "lineageId": "a", "versionState": "draft", "versionNumber": 2, "stage": "copywriting", "slug": "a", "bodyMarkus": "later text"},
        {"id": "b-v1", "lineageId": "b", "versionState": "current", "versionNumber": 1, "stage": "published", "slug": "b", "bodyMarkus": "text"},
    ]
    assert [story.lineage_id for story in latest_stories(rows)] == ["b"]


def test_a_summary_finds_its_target_by_lineage(world):
    site = world.context.source.site_index()
    assert {summary.lineage_id for summary in site.items} >= {world.target}
    assert isinstance(site.items[0], ItemSummary)
