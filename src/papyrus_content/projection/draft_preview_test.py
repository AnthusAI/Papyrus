"""The draft preview (PPY-42cd42): a saved version drawn by the projector's own single-Story build, writing nothing."""
from __future__ import annotations

import pytest

from features_backend.fixtures.story_preview_site import FIRST_DRAFT_TEXT, LINEAGE, ORIGIN, SECOND_DRAFT_TEXT, StoryPreviewSite
from papyrus_content.projection.draft_preview import PreviewUnavailable, render_saved_version
from papyrus_content.projection.writers import LocalDirectoryWriter, ReadOnlyPageWriter


@pytest.fixture()
def preview_site():
    site = StoryPreviewSite()
    yield site
    site.cleanup()


def test_a_saved_draft_is_drawn_by_the_projector_that_draws_the_public_page(preview_site):
    drawn = render_saved_version(preview_site.client, preview_site.versions[3], preview_site.environ, s3_client=preview_site.store)
    by_the_projector = preview_site.drawn_by_the_projector(3)
    assert drawn["markup"] == by_the_projector["article"]["markup"]
    assert "data-papyrus-page-actions" in by_the_projector["page"], "the public page keeps its page actions"
    assert "data-papyrus-page-actions" not in drawn["markup"] and "markus-copy-md" not in drawn["markup"], "the preview leaves them out: they do nothing in the view"
    assert drawn["markup"].split("<article", 1)[1] in by_the_projector["page"], "the article itself is what the public page holds"
    assert "The third version crosses the river" in drawn["markup"] and "A second paragraph" not in drawn["markup"]


def test_an_earlier_version_is_its_own_text(preview_site):
    drawn = render_saved_version(preview_site.client, preview_site.versions[2], preview_site.environ, s3_client=preview_site.store)
    assert "A second paragraph that only version two has" in drawn["markup"] and "third version" not in drawn["markup"]


def test_the_stylesheets_are_addresses_on_the_sites_public_origin(preview_site):
    drawn = render_saved_version(preview_site.client, preview_site.versions[3], preview_site.environ, s3_client=preview_site.store)
    assert drawn["origin"] == ORIGIN
    assert drawn["stylesheets"] and all(address.startswith(f"{ORIGIN}/css/") for address in drawn["stylesheets"]), drawn["stylesheets"]
    assert drawn["bodyClass"]


def test_drawing_a_draft_writes_nothing(preview_site):
    before = {table: dict(rows) for table, rows in preview_site.client.tables.items()} if hasattr(preview_site.client, "tables") else None
    render_saved_version(preview_site.client, preview_site.versions[3], preview_site.environ, s3_client=preview_site.store)
    assert preview_site.store.writes == []
    if before is not None:
        assert {table: dict(rows) for table, rows in preview_site.client.tables.items()} == before


def test_a_read_only_store_refuses_every_write(tmp_path):
    store = ReadOnlyPageWriter(LocalDirectoryWriter(tmp_path))
    with pytest.raises(PermissionError):
        store.put("index.html", b"x")
    with pytest.raises(PermissionError):
        store.delete("index.html")
    assert store.get("index.html") is None and list(tmp_path.iterdir()) == []


def test_a_site_with_no_public_address_cannot_draw_a_preview():
    site = StoryPreviewSite(origin=None)
    try:
        with pytest.raises(PreviewUnavailable, match="no public address"):
            render_saved_version(site.client, site.versions[3], site.environ, s3_client=site.store)
    finally:
        site.cleanup()


def test_the_publish_path_still_writes_the_same_page(preview_site):
    """The page build was split so the preview could share it; the page the publish path writes is still the one the build draws."""
    page = preview_site.drawn_by_the_projector(1)["page"]
    assert FIRST_DRAFT_TEXT.splitlines()[0] in page or "Fords predate bridges." in page
    assert SECOND_DRAFT_TEXT not in page and LINEAGE


def test_a_site_hook_sees_preview_true_in_the_preview_and_false_on_the_public_render(tmp_path):
    from papyrus_content.projection.source import PublishedContentSource, with_saved_version
    from procedures.newsroom.tests.standard_frontend_support import FIXTURES, ProjectedSite, fixture_settings

    hooks = 'def main(page):\n    return f\'<p id="seen" data-preview="{page.preview}"></p>\' + page.fragment\n'
    settings = {**fixture_settings("sectioned"), "hooks": "hooks.py"}
    site = ProjectedSite(settings=settings, extra_files={"hooks.py": hooks}, content=FIXTURES / "sectioned" / "content")
    try:
        source = PublishedContentSource(site.client)
        item = source.published_item("item-essays-fords")
        index = source.site_index()
        public = site.projector.item_pages(item, index)
        assert 'data-preview="False"' in next(iter(public.values())).decode()
        assert 'data-preview="True"' in site.projector.item_article(item, index)["markup"]
        assert 'data-preview="False"' in next(iter(site.projector.item_pages(item, index).values())).decode(), "the flag is off again after a preview"
    finally:
        site.cleanup()


def test_pending_review_does_not_load_the_corpus_and_uses_the_same_article_renderer(preview_site, monkeypatch):
    from papyrus_content.projection.source import PublishedContentSource

    row = preview_site.versions[3]
    want = render_saved_version(preview_site.client, row, preview_site.environ, s3_client=preview_site.store)

    def forbidden(*_args, **_kwargs):
        pytest.fail("a pending review tried to load the whole site")

    monkeypatch.setattr(PublishedContentSource, "site_index", forbidden)
    monkeypatch.setattr(preview_site.client, "list_published_item_summaries", forbidden)
    got = render_saved_version(preview_site.client, row, preview_site.environ, s3_client=preview_site.store, bounded=True)
    assert got == want
    assert preview_site.store.writes == []


def test_bounded_article_keeps_headings_figures_and_numbered_citations(preview_site, monkeypatch):
    import json

    from papyrus_content.projection.source import PublishedContentSource

    row = dict(preview_site.versions[3])
    metadata = json.loads(row["metadata"])
    metadata["frontMatterYaml"] = """title: River crossings
citations:
  law:
    title: The crossing decision
    URL: https://source.example/opinion
  history:
    title: Earlier bridges
    URL: https://source.example/archive
"""
    row["metadata"] = json.dumps(metadata)
    row["bodyMarkus"] = """An introduction to crossings.[@law]

## Crossing rules

![River ford](https://news.example/images/fords.png)

## Earlier practice

Read the earlier account.[@history]

## What changed

[Another story](/articles/89abcdef/) and the decision again.[@law]
"""
    want = render_saved_version(preview_site.client, row, preview_site.environ, s3_client=preview_site.store)
    monkeypatch.setattr(PublishedContentSource, "site_index", lambda _self: pytest.fail("corpus scan"))
    got = render_saved_version(preview_site.client, row, preview_site.environ, s3_client=preview_site.store, bounded=True)
    assert got == want
    for text in ("Crossing rules", "Earlier practice", "What changed", "River ford", "Another story", "The crossing decision", "Earlier bridges"):
        assert text in got["markup"]
    assert 'href="#citation-1"' in got["markup"] and 'href="#citation-2"' in got["markup"]
