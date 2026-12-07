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


@when("the deploy render runs")
def deploy_render_runs(context) -> None:
    site = _site(context)
    if site.context is None:
        site.build()
    context.deploy_report = deploy_render(site.context)


@when("the superseded pages are removed while the redirect store is empty")
def removed_without_redirects(context) -> None:
    site = _site(context)
    project_all(site.context)   # writes the new pages and the redirects ...
    site.redirects.mapping.clear()   # ... and the redirect store has lost them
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
