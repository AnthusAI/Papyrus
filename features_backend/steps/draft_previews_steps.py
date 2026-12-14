"""Steps for features_backend/site/draft-previews.feature: the id site of story-id-addresses.feature (in-memory CMS, the real standard projector, a recording
store), with Stories saved as drafts and projected through the engine's own entry point (``project``, the ``item`` task a save asks for). No AWS, no model."""

from __future__ import annotations

import json
import re

from behave import given, then, when

from papyrus_content.projection.engine import project, project_all, reconcile
from papyrus_content.projection.standard.draft_marking import is_draft_page


def _harness():
    """The id site harness of story_id_addresses_steps, imported when a step runs: imported while the step files load it would register its steps before
    others that must come first (behave matches steps in the order they are registered)."""
    from features_backend.steps import story_id_addresses_steps

    return story_id_addresses_steps


def _site(context):
    return _harness()._site(context)


def _built(context):
    return _harness()._built(context)


def public_id(lineage: str) -> str:
    return _harness().public_id(lineage)

NOW = "2026-12-11T12:00:00Z"


def _save_draft(site, slug: str) -> str:
    item_id = f"draft-{slug}"
    metadata = {"frontMatterYaml": f"title: {json.dumps('About ' + slug)}\ndate: '2026-11-01'\ndescription: {json.dumps('About ' + slug)}\n"}
    site.client.tables.setdefault("Item", {})[item_id] = {
        "id": item_id, "lineageId": item_id, "type": "article", "slug": slug, "section": None, "title": f"About {slug}", "status": "draft", "stage": "copywriting",
        "versionState": "current", "versionNumber": 1, "language": "en", "languageGroupId": item_id, "contentHash": f"{slug}-draft", "updatedAt": NOW,
        "metadata": metadata, "bodyMarkus": f"A draft about {slug}.\n", "aliases": [],
    }
    report = project(site.context, item_id)
    assert report.ok, report.errors
    return item_id


@when('the English article "{slug}" is saved as a draft and projected')
def step_save_draft(context, slug):
    context.draft_ids = {**getattr(context, "draft_ids", {}), slug: _save_draft(_built(context), slug)}


@when('the English article "{slug}" is published and projected')
def step_publish_draft(context, slug):
    from papyrus_content.publishing import project_item_to_published

    site = _site(context)
    item = site.client.tables["Item"][f"draft-{slug}"]
    item.update(status="published", stage="published")
    published, _media = project_item_to_published(item, [], published_at=NOW, version_published_at=NOW, version_published_by="t", version_number=1)
    site.client.tables.setdefault("PublishedItem", {})[published["id"]] = published
    site.project(item["id"])


@when('the draft "{slug}" is spiked and projected')
def step_spike(context, slug):
    site = _site(context)
    site.client.tables["Item"][f"draft-{slug}"]["stage"] = "spiked"
    site.project(f"draft-{slug}")


@when("the site turns draft previews off and renders everything")
def step_previews_off(context):
    site = _site(context)
    site.draft_previews = False
    site.build()
    report = project_all(site.context)
    assert report.ok, report.errors


@when("the id site is reconciled")
def step_reconcile(context):
    reconcile(_site(context).context)


@then('the id site page "{key}" is a draft preview of "{slug}"')
def step_is_draft(context, key, slug):
    site = _site(context)
    assert site.exists(key), site.keys()
    html = site.text(key)
    assert is_draft_page(html.encode()), html[:400]
    assert f'content="draft-{slug}"' in html and f"A draft about {slug}." in html, "the page is the Story's own draft text"
    context.draft_html = html


@then("the draft page has the DRAFT overlay, noindex and no canonical link")
def step_marks(context):
    html = context.draft_html
    assert re.search(r'<div class="papyrus-draft-overlay"[^>]*>DRAFT</div>', html), "the overlay is in the page"
    assert "pointer-events:none" in html and "prefers-color-scheme:dark" in html, "it takes no clicks and is drawn for dark mode too"
    assert html.count('<meta name="robots" content="noindex, nofollow">') == 1, "noindex once"
    assert 'rel="canonical"' not in html, "no canonical names the draft as published"
    assert 'type="text/markdown"' not in html, "no Markdown twin is linked"


@then("no Markdown twin is written for the draft")
def step_no_twin(context):
    assert not any(key.startswith(f"articles/{public_id('draft-work-in-progress')}/") and key.endswith(".md") for key in _site(context).keys())


@then('no id site sitemap, feed, llms.txt or listing names the draft "{slug}"')
def step_not_listed(context, slug):
    site = _site(context)
    draft_id = public_id(f"draft-{slug}")
    for key in site.keys():
        if key.startswith(f"articles/{draft_id}/") or key.startswith("state/"):
            continue
        if key.endswith((".xml", ".txt", ".html", ".json")) and not key.endswith("papyrus-drafts.json"):
            assert draft_id not in site.text(key), f"{key} names the draft"


@then('the edge serves "{uri}" from "{target}"')
def step_edge(context, uri, target):
    from features_backend.steps.edge_id_routes_steps import _function

    context.edge_story_address_id = True
    response = _function(context, uri)
    assert "statusCode" not in response and response["uri"] == target, response


@then('the id site page "{key}" is not a draft preview')
def step_not_draft(context, key):
    site = _site(context)
    assert site.exists(key), site.keys()
    html = site.text(key)
    assert not is_draft_page(html.encode()) and "papyrus-draft-overlay" not in html and 'rel="canonical"' in html, html[:400]


@then('the id site has no page "{key}"')
def step_no_page(context, key):
    assert not _site(context).exists(key), _site(context).keys()


@then('the id site has no page for the draft "{slug}"')
def step_no_draft_page(context, slug):
    draft_id = public_id(f"draft-{slug}")
    assert not any(key.startswith(f"articles/{draft_id}/") for key in _site(context).keys()), _site(context).keys()


@given("the site offers ?drafts on its index pages")
def step_offers_drafts(context):
    site = _site(context)
    site.draft_index = True
    site.build()


@when("the site stops offering ?drafts and renders everything")
def step_stops_offering(context):
    site = _site(context)
    site.draft_index = False
    site.build()
    report = project_all(site.context)
    assert report.ok, report.errors


def _drafts(context) -> list[dict]:
    site = _site(context)
    assert site.exists("papyrus-drafts.json"), site.keys()
    return json.loads(site.text("papyrus-drafts.json"))["drafts"]


@then('the drafts file lists "{slug}" at "{href}"')
def step_drafts_lists(context, slug, href):
    found = [entry for entry in _drafts(context) if entry["href"] == href]
    assert len(found) == 1 and found[0]["title"] == f"About {slug}" and found[0]["dek"] == f"About {slug}", _drafts(context)


@then("the drafts file lists no draft")
def step_drafts_empty(context):
    assert _drafts(context) == []


@then("the site has no drafts file")
def step_no_drafts_file(context):
    assert not _site(context).exists("papyrus-drafts.json"), _site(context).keys()


@then("the article index page offers ?drafts by reading the drafts file only when the address has it")
def step_index_script(context):
    html = _site(context).text("articles/index.html")
    assert 'data-papyrus="drafts"' in html and 'data-manifest="/papyrus-drafts.json"' in html, "the index page carries the script"
    assert "[?&]drafts(=|&|$)" in html, "it acts only when the address asks"
    assert "fetch(" in html and "DRAFT" in html, "it reads the file and draws the pill"
    assert "A draft about" not in html and "About work-in-progress" not in html, "the static page names no draft"


@then("the article index page carries no ?drafts script")
def step_no_index_script(context):
    assert 'data-papyrus="drafts"' not in _site(context).text("articles/index.html")


@then('the Story page "{key}" carries no ?drafts script')
def step_story_no_script(context, key):
    assert 'data-papyrus="drafts"' not in _site(context).text(key)
