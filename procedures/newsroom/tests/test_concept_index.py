"""The index of a Concept page: the block, its three states, the publish check, the Reference page seam and ``only_keys`` (the scenarios are in concept-page-index.feature)."""

from __future__ import annotations

import pytest

from papyrus_content.markus_renderer.external_links import without_tails
from papyrus_content.projection.standard import home_page_blocks, knowledge_blocks
from papyrus_content.projection.standard.page_ledger import PageLedger
from procedures.newsroom.tests import concept_index_support as c

BLOCK = {"kind": "block", "name": "knowledge-concept-index", "key": c.CONCEPT}


@pytest.fixture
def site():
    created = c.ConceptSite()
    created.publish_stories()
    created.set_snapshot([c.record("a", 0, stars=5), c.record("b", 2, stars=3)])
    yield created
    created.cleanup()


def test_the_block_needs_a_key_and_reads_no_entity_file():
    knowledge_blocks.check(BLOCK, "page.md")
    with pytest.raises(ValueError, match="needs key"):
        knowledge_blocks.check({k: v for k, v in BLOCK.items() if k != "key"}, "page.md")
    assert knowledge_blocks.entity_keys([BLOCK]) == []
    assert knowledge_blocks.render_block(BLOCK, None, "page.md") == ""   # the projector draws it


def test_the_three_states_both_stories_only_and_neither(site):
    site.tag_story("s01")
    site.tag_reference("a")
    site.project()
    page = site.page()
    assert 'class="papyrus-concept-stories"' in page and 'class="papyrus-concept-references"' in page
    site.client.tables["SemanticRelation"].pop("ref-a-human-oversight-tagged_with")
    site.project()
    assert "papyrus-concept-references" not in site.page() and "papyrus-concept-stories" in site.page()
    site.untag_story("s01")
    site.project()
    assert "papyrus-concept" not in site.page()


def test_the_publish_check_accepts_the_block_on_a_wiki_page_and_refuses_it_elsewhere(site):
    site.build()
    projector = site.context.projector
    body = f'# Page\n\n::include{{kind="block" name="knowledge-concept-index" key={c.CONCEPT}}}\n'
    assert projector.preflight_fragment(body, 1, "wiki/x.md", "wiki_page")
    with pytest.raises(ValueError, match="needs key"):
        projector.preflight_fragment('::include{kind="block" name="knowledge-concept-index"}\n', 1, "wiki/x.md", "wiki_page")


def test_a_reference_with_a_page_of_its_own_links_to_it_and_to_the_original(site):
    site.tag_reference("a")
    site.tag_story("s01")
    site.build()
    projector = site.context.projector
    projector.reference_page_path = lambda key: f"/findings/{key}/" if key == c.reference_key("a") else None
    site.project()
    markup = c.section_of(site.page(), "references")
    assert f'<a href="/findings/{c.reference_key("a")}/">Finding a</a>' in markup
    markup = without_tails(markup)   # the icon's unbreakable group splits a link's last letter: read the words whole
    assert 'Read the original' in markup and 'href="https://example.org/a" rel="noopener" target="_blank"' in markup
    assert 'href="https://example.org/b"' not in markup   # not tagged


def test_only_keys_keeps_the_ranked_order_and_none_changes_nothing(site):
    document = {"references": [c.record("a", 0, stars=5), c.record("b", 2, stars=3), c.record("c", 4, stars=4)]}
    attributes = {"select": "recent", "count": "10"}
    everything = home_page_blocks.select_references(document, attributes, PageLedger(), 10)
    only = home_page_blocks.select_references(document, attributes, PageLedger(), 10, None, None, frozenset({c.reference_key("c"), c.reference_key("a")}))
    assert [r["key"] for r in only] == [r["key"] for r in everything if r["key"] in {c.reference_key("c"), c.reference_key("a")}]
    assert home_page_blocks.select_references(document, attributes, PageLedger(), 10, None, None, None) == everything
    assert home_page_blocks.select_references(document, attributes, PageLedger(), 10, None, None, frozenset()) == []


def test_a_rating_projects_the_concept_pages_that_list_the_story_again(site):
    from papyrus_content.projection.story_stars_task import run_story_stars_task

    site.tag_story("s03")
    site.tag_story("s04")
    site.project()
    assert c.story_tiers(c.section_of(site.page(), "stories")) != [] and ("lead", "s04") not in c.story_tiers(c.section_of(site.page(), "stories"))
    site.client.tables["Item"][c.item_id("s04")].update(starRating=5, starRatedAt="2026-12-09T09:00:00Z", starRatedBy="an editor")
    result = run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": c.item_id("s04")})
    assert result["published"] and c.PAGE_KEY in result["rewritten"]
    assert ("lead", "s04") in c.story_tiers(c.section_of(site.page(), "stories"))
    unrelated = run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": c.item_id("s09")})
    assert c.PAGE_KEY not in unrelated.get("rewritten", [])


def test_the_concept_headings_are_required_only_where_the_site_has_a_wiki_section():
    from papyrus_content.projection.standard.config import standard_settings_from_mapping
    from papyrus_content.projection.standard.interface_strings import CONCEPT_KEYS, missing_keys, required_keys

    base = {"site": {"name": "N", "productionUrl": "https://n.example", "description": "d"}}
    with_wiki = standard_settings_from_mapping({**base, "urls": {"sections": {"wiki": {"base": "wiki", "label": "Wiki"}}}})
    without = standard_settings_from_mapping({**base, "urls": {"sections": {"essays": {"base": "essays", "label": "Essays"}}}})
    assert set(CONCEPT_KEYS) <= set(required_keys(with_wiki, {}, ()))
    assert not set(CONCEPT_KEYS) & set(required_keys(without, {}, ()))
    assert missing_keys({"concept.references": "Hallazgos"}, CONCEPT_KEYS) == ("concept.stories",)
