"""The deploy render removes only the orphan pages the projector can prove nothing writes any more (the old addresses of an edition's translated segments)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
for entry in (REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.language_serving_steps import LanguageSite  # noqa: E402
from papyrus_content.projection.deploy_render import deploy_render  # noqa: E402
from papyrus_content.projection.engine import project_all, reconcile, remove_superseded_pages  # noqa: E402


def spanish_site(work: Path, *, segments: dict | None = None) -> LanguageSite:
    site = LanguageSite(work)
    site.build()
    site.deploy()   # the layout before any segment is translated
    site.publish("the-sound-v1", lineage="the-sound", slug="the-sound", title="The sound", language="en", group="the-sound")
    site.project("the-sound-v1")
    if segments is not None:
        site.languages["segments"] = segments
        site.build()
    return site


def test_listing_pages_of_the_old_segment_are_removed_with_their_markdown_twin() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = spanish_site(Path(work), segments={"es-419": {"articles": "articulos", "concepts": "conceptos"}})
        assert site.exists("es/articles/index.html") and site.exists("es/concepts/index.html")
        report = deploy_render(site.context)
        assert report.ok and report.drift.orphan_pages == []
        assert report.superseded_removed == ["es/articles/index.html", "es/articles/index.md", "es/concepts/index.html", "es/concepts/index.md"]
        assert site.exists("es/articulos/index.html") and site.exists("es/conceptos/index.html")
        assert not site.exists("es/articles/index.html") and not site.exists("es/concepts/index.md")
        assert report.to_dict()["supersededRemoved"] == 4 and report.drift_count == 0


def test_a_page_the_projector_cannot_explain_is_left_and_reported() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = spanish_site(Path(work), segments={"es-419": {"articles": "articulos"}})
        site.store.put("es/leftover/index.html", b"<html></html>")
        site.store.put("articles/gone/index.html", b"<html></html>")   # the primary language's own layout: never superseded
        report = deploy_render(site.context)
        assert report.drift.orphan_pages == ["articles/gone/index.html", "es/leftover/index.html"]
        assert site.exists("es/leftover/index.html") and site.exists("articles/gone/index.html")


def test_a_page_is_kept_while_its_old_address_does_not_redirect_yet() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = spanish_site(Path(work), segments={"es-419": {"articles": "articulos"}})
        project_all(site.context)
        site.redirects.mapping.clear()
        drift = reconcile(site.context, dry_run=True)
        assert "es/articles/index.html" in drift.orphan_pages
        assert remove_superseded_pages(site.context, drift) == []
        assert site.exists("es/articles/index.html")
        site.context.redirect_store = None   # no redirect store: nothing can be proved either
        assert remove_superseded_pages(site.context, drift) == []


def test_a_page_is_kept_while_the_page_that_replaces_it_is_missing() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = spanish_site(Path(work), segments={"es-419": {"articles": "articulos"}})
        project_all(site.context)
        site.store.delete("es/articulos/index.html")
        drift = reconcile(site.context, dry_run=True)
        assert "es/articles/index.html" in drift.orphan_pages
        removed = remove_superseded_pages(site.context, drift)
        assert "es/articles/index.html" not in removed and site.exists("es/articles/index.html")


def test_a_site_with_no_translated_segments_supersedes_nothing() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = spanish_site(Path(work))
        assert site.context.projector.superseded_page_keys(site.context.source.site_index()) == {}
        report = deploy_render(site.context)
        assert report.superseded_removed == [] and site.exists("es/articles/index.html")


def test_the_paged_reference_lists_of_a_translated_page_move_with_it() -> None:
    from types import SimpleNamespace

    from papyrus_content.projection.standard.projector import StandardMarkusProjector

    class Policy:
        def relative_key(self, key: str):
            return key.removeprefix("es/") if key.startswith("es/") else None

        def key(self, relative: str) -> str:
            return f"es/{relative}"

    new = "reference-lists/hallazgos/untagged/c0032f51a6f"
    edition = SimpleNamespace(
        standard=SimpleNamespace(moved_paths=(("findings", "hallazgos"), ("articles", "articulos"))),
        policy=Policy(),
        _own_listing_inputs=lambda own: {f"es/{new}/index.html": "digest", f"es/{new}.json": "digest", "es/articulos/index.html": "digest"},
        _own_item_page_paths=lambda summary: (),
    )
    projector = StandardMarkusProjector.__new__(StandardMarkusProjector)
    projector._editions_of = lambda site: [(projector, SimpleNamespace(items=())), (edition, SimpleNamespace(items=()))]
    found = projector.superseded_page_keys(None)
    old = "reference-lists/findings/untagged/c0032f51a6f"
    assert found == {
        f"es/{old}/index.html": f"es/{new}/index.html",
        f"es/{old}.json": f"es/{new}.json",
        "es/articles/index.html": "es/articulos/index.html",
    }


# ---- the chunk files of paged Reference lists, in every language edition


def paged_site(work: Path, *, count: int = 30):
    """The synthetic Spanish and Chinese site with a ``wire`` page that places a paged Reference list, which each edition also renders."""
    from procedures.newsroom.tests.reference_list_support import snapshot, snapshot_bytes
    from features_backend.steps.superseded_pages_steps import PAGED_PAGE

    site = LanguageSite(work)
    site.home_page = {"references": {"corpus": "knowledge-corpus-example", "defaultCount": 6, "paging": {"pageSize": 4}}}
    site.pages = [{"id": "wire", "path": "wire", "title": "The wire", "description": "Lists.", "dependsOn": [], "source": "pages/wire.md", "languages": "localize"}]
    site.page_files = {"pages/wire.md": PAGED_PAGE, "pages/wire.es-419.md": PAGED_PAGE, "pages/wire.zh-Hans.md": PAGED_PAGE}
    site.strings["es-419"]["page.wire.title"] = "El cable"
    site.strings["zh-Hans"]["page.wire.title"] = "电报"
    site.store.put("_data/home-page/references.json", snapshot_bytes(snapshot(count, 0)))
    site.build()
    site.deploy()
    return site


def chunk_keys(site, prefix: str) -> set[str]:
    return {key for key in site.keys() if key.startswith(f"{prefix}reference-lists/wire/recent/")}


def test_every_language_edition_writes_its_own_chunk_files_and_the_projector_knows_them_all() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = paged_site(Path(work))
        projector = site.context.projector
        assert projector.reference_list_prefixes() == ("reference-lists/", "es/reference-lists/", "zh/reference-lists/")
        written = projector.reference_list_keys()
        for prefix in ("", "es/", "zh/"):
            assert chunk_keys(site, prefix) and chunk_keys(site, prefix) <= written, prefix
        assert {"es/wire/index.html", "zh/wire/index.html"} <= projector.home_page_reader_keys(), "an edition's page lists the same References, so the snapshot rewrites it"


def test_a_chunk_file_no_list_writes_any_more_is_removed_in_every_edition_and_current_ones_stay() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = paged_site(Path(work))
        current = {prefix: chunk_keys(site, prefix) for prefix in ("", "es/", "zh/")}
        stale = []
        for prefix in ("", "es/", "zh/"):
            for name in ("c0000000001", "c0000000002"):
                for suffix in (".json", "/index.html", "/index.md"):
                    site.store.put(f"{prefix}reference-lists/wire/recent/{name}{suffix}", b"old")
                    stale.append(f"{prefix}reference-lists/wire/recent/{name}{suffix}")
        report = deploy_render(site.context)
        assert report.ok and report.drift.orphan_pages == [] and report.drift_count == 0
        assert sorted(report.superseded_removed) == sorted(stale) and report.to_dict()["supersededRemoved"] == 18
        assert not any(site.exists(key) for key in stale)
        assert {prefix: chunk_keys(site, prefix) for prefix in ("", "es/", "zh/")} == current


def test_a_file_that_is_not_a_chunk_or_sits_under_a_list_the_site_lacks_is_kept_and_reported() -> None:
    with tempfile.TemporaryDirectory() as work:
        site = paged_site(Path(work))
        for key in ("es/reference-lists/gone/recent/c0000000001.json", "es/reference-lists/wire/recent/notes.html", "zh/reference-lists/wire/recent/c0000000001.txt"):
            site.store.put(key, b"x")
        report = deploy_render(site.context)
        assert report.drift.orphan_pages == ["es/reference-lists/gone/recent/c0000000001.json", "es/reference-lists/wire/recent/notes.html"]
        assert report.superseded_removed == [] and site.exists("es/reference-lists/gone/recent/c0000000001.json")
        assert report.to_dict()["drift"]["orphanGroups"] == {"es/reference-lists": 2}


def test_the_home_page_task_lists_the_stale_chunk_files_of_every_edition() -> None:
    from papyrus_content.home_page.task import _stale_list_files

    with tempfile.TemporaryDirectory() as work:
        site = paged_site(Path(work))
        planted = [f"{prefix}reference-lists/wire/recent/c0000000009.json" for prefix in ("", "es/", "zh/")]
        for key in planted:
            site.store.put(key, b"old")
        assert _stale_list_files(site.context) == sorted(planted)
