"""Pages written before an edition's path segments were translated (features_backend/translation/language-segments-stale-pages.feature): the synthetic
multilingual site of language_serving_steps.py, the deploy render of the post-deploy resource, and its drift check. Nothing reaches AWS."""

from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.language_serving_steps import _site  # noqa: E402
from papyrus_content.projection.deploy_render import deploy_render  # noqa: E402
from papyrus_content.projection.engine import project_all, reconcile, remove_superseded_pages  # noqa: E402


@given('the Spanish edition still has its pages at the old addresses "{first}" and "{second}"')
def old_pages_present(context, first: str, second: str) -> None:
    site = _site(context)
    assert site.exists(first) and site.exists(second), site.keys()


@given('the store holds a page "{key}" that no address of the site explains')
def stray_page(context, key: str) -> None:
    _site(context).store.put(key, b"<html><body>left by an earlier layout</body></html>")


PAGED_PAGE = """::band{size="bare"}

::include{kind="references" select="recent" count="3" paged="true" heading="Accepted" empty="Nothing has been accepted yet."}
"""


@given('the site has a page "{page}" with paged Reference lists over {count:d} accepted References')
def paged_lists(context, page: str, count: int) -> None:
    from procedures.newsroom.tests.reference_list_support import snapshot, snapshot_bytes

    site = _site(context)
    site.home_page = {"references": {"corpus": "knowledge-corpus-example", "defaultCount": 6, "paging": {"pageSize": 4}}}
    site.pages = [{"id": page, "path": page, "title": "The wire", "description": "Long Reference lists.", "dependsOn": [], "source": f"pages/{page}.md", "languages": "localize"}]
    site.page_files = {f"pages/{page}.md": PAGED_PAGE, f"pages/{page}.es-419.md": PAGED_PAGE, f"pages/{page}.zh-Hans.md": PAGED_PAGE}   # a page an edition renders has a file in its language
    site.strings["es-419"][f"page.{page}.title"] = "El cable"
    site.strings["zh-Hans"][f"page.{page}.title"] = "电报"
    site.store.put("_data/home-page/references.json", snapshot_bytes(snapshot(count, 0)))
    site.build()
    site.deploy()
    context.stale_keys = []


def chunk_files(site, prefix: str) -> list[str]:
    return sorted(key for key in site.keys() if key.startswith(f"{prefix}reference-lists/wire/recent/"))


@given("every language edition still holds the files of {count:d} chunks that the lists no longer have")
def stale_chunks(context, count: int) -> None:
    site = _site(context)
    for prefix in ("", "es/", "zh/"):
        assert chunk_files(site, prefix), (prefix, site.keys())
        for number in range(count):
            old = f"{prefix}reference-lists/wire/recent/c{number:08x}ab"   # c + ten hex digits, as a chunk is named
            site.store.put(f"{old}.json", b"{}")
            site.store.put(f"{old}/index.html", b"<html><body>a chunk the list no longer has</body></html>")
            site.store.put(f"{old}/index.md", b"a chunk the list no longer has\n")
            context.stale_keys.extend([f"{old}.json", f"{old}/index.html", f"{old}/index.md"])
    context.current_keys = {prefix: chunk_files(site, prefix) for prefix in ("", "es/", "zh/")}
    for key in context.stale_keys:
        assert site.exists(key), key


@then("the stale chunk files are gone from the primary language, Spanish and Chinese, and the current chunk files are kept")
def stale_chunks_gone(context) -> None:
    site = _site(context)
    still = [key for key in context.stale_keys if site.exists(key)]
    assert not still, still
    for prefix, keys in context.current_keys.items():
        assert chunk_files(site, prefix) == [key for key in keys if key not in context.stale_keys], prefix


@then("the home-page task finds the {count:d} stale chunk files in all three editions, and no current one")
def task_finds_stale(context, count: int) -> None:
    from papyrus_content.home_page.task import _stale_list_files

    found = _stale_list_files(_site(context).context)
    assert sorted(found) == sorted(context.stale_keys) and len(found) == count, (len(found), found[:5])


@when("the deploy render runs")
def deploy_render_runs(context) -> None:
    site = _site(context)
    if site.context is None:
        site.build()
    context.deploy_report = deploy_render(site.context)


@when("the superseded pages are removed before the new pages are written")
def removed_without_replacements(context) -> None:
    site = _site(context)
    if site.context is None:
        site.build()
    assert not site.exists("es/articulos/index.html"), site.keys()   # the replacements are not in the store
    context.drift = reconcile(site.context, dry_run=True)
    context.removed = remove_superseded_pages(site.context, context.drift)


@then("the deploy render report lists no orphan page and counts {count:d} pages removed as superseded")
@then("the deploy render report lists no orphan page and counts {count:d} pages removed as superseded (each listing and its Markdown twin)")
def no_orphans(context, count: int) -> None:
    report = context.deploy_report
    assert report.ok and report.drift.orphan_pages == [], report.drift.orphan_pages
    assert len(report.superseded_removed) == count, report.superseded_removed
    assert report.to_dict()["supersededRemoved"] == count
    assert report.drift_count == 0, report.to_dict()


@then('the page "{key}" is kept and reported as the only orphan page')
def only_orphan(context, key: str) -> None:
    assert _site(context).exists(key)
    assert context.deploy_report.drift.orphan_pages == [key], context.deploy_report.drift.orphan_pages
    assert context.deploy_report.drift_count == 1


@then('the page "{key}" is kept and reported as an orphan page')
def kept_orphan(context, key: str) -> None:
    assert _site(context).exists(key) and key in context.drift.orphan_pages and key not in context.removed, (context.drift.orphan_pages, context.removed)
