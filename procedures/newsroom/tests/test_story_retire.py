"""`papyrus stories retire`: the plan, the writes, and what the projection does with a retired Story."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from papyrus_content.content_item_lifecycle import RETIRED_INTO_KEY, RETIRED_STAGE
from papyrus_content.cross_story_boilerplate import latest_stories
from papyrus_content.projection.engine import ProjectionContext, project_all, reconcile
from papyrus_content.story_retire import RetireRefused, apply_retire, plan_retire
from procedures.newsroom.tests.incremental_site import Site, add_item

OLD = "item-old"
POST = "item-post"
NEW = "item-new"


@pytest.fixture
def site(tmp_path: Path) -> Site:
    site = Site("feed", tmp_path)
    add_item(site, OLD, "old-article", section="articles")
    add_item(site, POST, "old-post", section="notes")
    add_item(site, NEW, "merged", section="articles")
    for item_id in (OLD, POST, NEW):
        site.project_item(item_id)
    return site


def retire(site: Site, story: str) -> None:
    plan = plan_retire(site.client, story)
    apply_retire(site.client, plan, actor="tester")
    site.published.discard(story)
    site.project_item(story)


def page_store_keys(site: Site) -> set[str]:
    return {entry.key for entry in site.store.list()}


def test_retire_takes_an_article_and_a_post_in_another_folder_down_and_writes_no_redirect(site: Site) -> None:
    retire(site, OLD)
    retire(site, POST)
    assert not (Path(site.work) / "incremental" / "articles/old-article.html").exists()
    assert not (Path(site.work) / "incremental" / "notes/old-post.html").exists()
    assert "articles/old-article.html" not in page_store_keys(site)
    assert "notes/old-post.html" not in page_store_keys(site)
    assert not hasattr(site, "redirects")
    assert not hasattr(ProjectionContext, "redirect_store")


def test_retired_story_leaves_listings_and_sitemap(site: Site) -> None:
    retire(site, OLD)
    for key in ("index.html", "articles/index.html", "sitemap.xml"):
        path = Path(site.work) / "incremental" / key
        if path.exists():
            assert "old-article" not in path.read_text()


def test_retire_records_stage_and_keeps_every_version(site: Site) -> None:
    before = len(site.client.list_by_index("itemsByLineageAndVersion", OLD))
    retire(site, OLD)
    rows = site.client.list_by_index("itemsByLineageAndVersion", OLD)
    assert len(rows) == before
    head = site.client.get_record("Item", OLD)
    assert head["stage"] == RETIRED_STAGE
    record = json.loads(head["metadata"])[RETIRED_INTO_KEY]
    assert set(record) == {"liveItemId", "previousStage", "at", "by"}


def test_a_full_projection_and_a_reconcile_leave_a_retired_address_gone(site: Site) -> None:
    retire(site, OLD)
    report = reconcile(site.context, dry_run=True)
    assert "redirectsRepaired" not in report.to_dict()
    full = project_all(site.context)
    assert "redirectsWritten" not in full.to_dict()
    assert "articles/old-article.html" not in page_store_keys(site)


def test_undo_restores_the_page(site: Site) -> None:
    retire(site, OLD)
    plan = plan_retire(site.client, OLD, undo=True)
    assert plan.republish
    apply_retire(site.client, plan, actor="tester")
    site.published.add(OLD)
    site.project_item(OLD)
    assert (Path(site.work) / "incremental" / "articles/old-article.html").exists()
    assert site.client.get_record("Item", OLD)["stage"] == "published"


def test_retire_refuses_a_missing_story(site: Site) -> None:
    with pytest.raises(RetireRefused, match="No story found"):
        plan_retire(site.client, "item-nowhere")


def test_retiring_again_changes_nothing(site: Site) -> None:
    retire(site, OLD)
    assert plan_retire(site.client, OLD).unchanged


def test_the_dry_run_plan_names_no_redirect(site: Site) -> None:
    plan = plan_retire(site.client, OLD)
    text = " ".join(f"{label} {line}" for label, line in plan.changes)
    assert "redirect" not in {label for label, _ in plan.changes}
    assert "there is no redirect" in text


def test_a_story_that_was_never_published_is_refused(site: Site) -> None:
    site.drafts["item-idea"] = site.drafts[NEW].__class__(slug="idea", section="articles", title="Idea", date="2026-03-01", description="d", body="b\n")
    site.save("item-idea")
    with pytest.raises(RetireRefused, match="never published"):
        plan_retire(site.client, "item-idea")


def test_boilerplate_check_ignores_a_retired_story() -> None:
    rows = [
        {"id": "a", "lineageId": "a", "versionState": "current", "versionNumber": 1, "slug": "a", "bodyMarkus": "text", "stage": "copywriting"},
        {"id": "b", "lineageId": "b", "versionState": "current", "versionNumber": 1, "slug": "b", "bodyMarkus": "text", "stage": RETIRED_STAGE},
    ]
    assert [story.lineage_id for story in latest_stories(rows)] == ["a"]
