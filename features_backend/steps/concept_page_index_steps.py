"""The index of a Concept page (features_backend/site/concept-page-index.feature): thin steps over procedures/newsroom/tests/concept_index_support.py.

A synthetic site in a temporary directory: the in-memory fake CMS, the relation rows and concept nodes the projection reads by index, the public Reference snapshot and
the private Story ratings. Nothing reaches AWS and no model runs."""

from __future__ import annotations

import json
import re
import sys
from datetime import timedelta
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.standard.interface_strings import InterfaceStringsIncomplete  # noqa: E402
from procedures.newsroom.tests import concept_index_support as c  # noqa: E402

CHIP_HOOK = '''
def page_finish(html, page):
    if page.kind != "item" or not getattr(page, "concept_links", None):
        return html
    chips = "".join('<li class="concept-chip" data-concept="%s"></li>' % link["slug"] for link in page.concept_links)
    return html.replace("</main>", '<ul class="concept-chips">' + chips + "</ul></main>", 1)
'''
STALE = "/articles/stale0000/stale-slug/"


def names(text: str) -> list[str]:
    return re.findall(r'"([^"]+)"', text)


def site_of(context) -> c.ConceptSite:
    return context.concept


def stories_of(context) -> str:
    markup = c.section_of(site_of(context).page(), "stories")
    assert markup is not None, "the Concept page has no Stories section"
    return markup


def references_of(context) -> str:
    markup = c.section_of(site_of(context).page(), "references")
    assert markup is not None, "the Concept page has no References section"
    return markup


def slug_of_key(key: str) -> str:
    return key.rstrip("/").rsplit("/", 1)[-1]


# ------------------------------------------------------------------ the site


@given('a Concept site of twelve Stories and the Concept page "{slug}"')
def the_site(context, slug: str) -> None:
    assert slug == c.CONCEPT
    context.concept = c.ConceptSite()
    context.add_cleanup(context.concept.cleanup)
    context.concept.publish_stories()


@given("a Concept site whose Story pages show a chip for each Concept of the Story")
def chip_site(context) -> None:
    site_of(context).hook = CHIP_HOOK


@given("the Concept site has no ratings")
def no_ratings(context) -> None:
    site_of(context).stars = {}


@given("the Concept site has a quality floor of {floor:d} stars")
def floor(context, floor: int) -> None:
    site_of(context).floor = floor


@given("the Concept site addresses its Stories by id")
def by_id(context) -> None:
    site_of(context).address = "id"


@given("the Concept site serves a Spanish edition")
def spanish(context) -> None:
    site_of(context).spanish = True


@given('the Spanish strings of the Concept site lack "{key}"')
def spanish_lacks(context, key: str) -> None:
    c.STRINGS = {**c.STRINGS, "es-419": {name: text for name, text in c.STRINGS["es-419"].items() if name != key}}
    context.add_cleanup(lambda: importlib_reload())


def importlib_reload() -> None:
    import importlib

    importlib.reload(c)


@given('"{first}" and "{second}" are translated into Spanish')
def translated(context, first: str, second: str) -> None:
    site_of(context).publish_spanish([first, second])


@given("thirty Stories are tagged with the Concept")
def thirty(context) -> None:
    site = site_of(context)
    site.publish_stories(extra=18)
    for slug, *_ in c.STORIES:
        site.tag_story(slug)
    for number in range(18):
        site.tag_story(f"x{number:02d}")


@given('a maker page "{slug}" in the wiki section')
def maker_page(context, slug: str) -> None:
    site_of(context).publish(slug, "wiki_page", 20, title="Acme", entity_key=f"maker--{slug}", body="# Acme\n\nA maker.\n", section="wiki")


# ------------------------------------------------------------------ relations


@given("the Stories {slugs} are tagged with the Concept")
def tag_stories(context, slugs: str) -> None:
    for slug in names(slugs):
        site_of(context).tag_story(slug)


@given("the Stories {slugs} are no longer tagged with the Concept")
def untag_stories(context, slugs: str) -> None:
    for slug in names(slugs):
        site_of(context).untag_story(slug)


@given('the Story "{slug}" mentions the Concept')
def mentions(context, slug: str) -> None:
    site_of(context).tag_story(slug, predicate="mentions")


@given('the Story "{slug}" is filed under the Concept through the relation "{predicate}"')
def through(context, slug: str, predicate: str) -> None:
    site_of(context).tag_story(slug, predicate=predicate)


@given('the Story "{slug}" is withdrawn')
def withdrawn(context, slug: str) -> None:
    site_of(context).unpublish(slug)


@given('a Story "{slug}" that was never published is tagged with the Concept')
def never_published(context, slug: str) -> None:
    site = site_of(context)
    site.client.tables.setdefault("Item", {})[c.item_id(slug)] = {"id": c.item_id(slug), "lineageId": c.lineage_of(slug), "type": "article", "slug": slug, "status": "draft", "title": slug}
    site.tag_story(slug)


@given("the public snapshot holds the accepted References {listing}")
def snapshot(context, listing: str) -> None:
    """``"a" with 5 stars and "b" with 3 stars`` or ``"a" and "b" without ratings``: the first Reference was accepted on the projection day, each next one two days before the last."""
    site = site_of(context)
    rated = re.findall(r'"(\w+)" with (\d) stars', listing)
    wanted = [(name, int(stars)) for name, stars in rated] if rated else [(name, None) for name in names(listing)]
    held = [record for record in site.references]
    for name, stars in wanted:
        held.append(c.record(name, 2 * len(held), stars=stars))
    site.set_snapshot(held)


@given('the public snapshot also holds the pending Reference "{name}"')
def snapshot_pending(context, name: str) -> None:
    site = site_of(context)
    site.set_snapshot([*site.references, c.record(name, 0, status="recommended")])


@given("the References {references} are tagged with the Concept")
@given("the Reference {references} is tagged with the Concept")
def tag_references(context, references: str) -> None:
    for name in names(references):
        site_of(context).tag_reference(name)


@given('the Reference "{name}" is no longer tagged with the Concept')
def untag_reference(context, name: str) -> None:
    site_of(context).client.tables["SemanticRelation"].pop(f"ref-{name}-{c.CONCEPT}-tagged_with")


@given('the Reference "{name}" is tagged with the Concept through the relation "{predicate}"')
def tag_reference_through(context, name: str, predicate: str) -> None:
    site_of(context).tag_reference(name, predicate=predicate)


@given('the Reference "{name}" is related to the Reference "{other}" through the relation "{predicate}"')
def related_references(context, name: str, other: str, predicate: str) -> None:
    site_of(context).tag_reference(name, concept=other, predicate=predicate, object_kind="reference")


@given("the knowledge snapshot lists a stale address for a Story of the Concept")
def stale_snapshot(context) -> None:
    root = site_of(context).work / "site" / "_data" / "knowledge"
    (root / "entities").mkdir(parents=True, exist_ok=True)
    (root / "index.json").write_text(json.dumps({"schemaVersion": 1, "entities": [{"key": c.CONCEPT, "name": "Human oversight", "kind": "editor_concept", "href": "/wiki/human-oversight/"}], "kinds": []}), encoding="utf-8")
    (root / "entities" / f"{c.CONCEPT}.json").write_text(json.dumps({"schemaVersion": 1, "key": c.CONCEPT, "name": "Human oversight", "relatedItems": [{"title": "Stale", "url": STALE}]}), encoding="utf-8")


# ------------------------------------------------------------------ projection


@when("the Concept site is projected")
def projected(context) -> None:
    site = site_of(context)
    try:
        site.project()
        context.refusal = None
    except (InterfaceStringsIncomplete, ValueError, AssertionError) as refusal:
        context.refusal = refusal
        if "es-419" not in str(refusal):
            raise


@when('the Story "{slug}" is published again under the slug "{new}" and the Concept site is projected')
def renamed(context, slug: str, new: str) -> None:
    site = site_of(context)
    site.retitle_slug(slug, new)
    site.project()


# ------------------------------------------------------------------ what the page lists


@then("the Concept page lists the Stories {slugs} and no other")
def lists_stories(context, slugs: str) -> None:
    found = c.story_slugs(stories_of(context))
    assert sorted(found) == sorted(names(slugs)) and len(found) == len(set(found)), (found, names(slugs))


@then("each Story page shows the Concept chip exactly when the Concept page lists the Story")
def chips_agree(context) -> None:
    site = site_of(context)
    listed = set(c.story_slugs(stories_of(context)))
    for slug, kind, *_ in c.STORIES:
        base = {"article": "articles", "post": "posts"}[kind]
        key = f"{base}/{slug}/index.html"
        assert site.exists(key), key
        has_chip = f'data-concept="{c.CONCEPT}"' in site.text(key)
        assert has_chip == (slug in listed), (slug, has_chip, sorted(listed))


@then("the Concept page lists the Stories in the order the news index ranks them")
def ranked_order(context) -> None:
    site = site_of(context)
    columns = c.front_columns(stories_of(context))
    briefs = [slug for _tier, slug in columns["rail"]]
    index_order = [slug for slug in c.story_slugs(site.text("listing/index.html")) if slug in briefs]   # a listing include with no prominence is the news index order
    assert briefs and briefs == index_order, (briefs, index_order)
    assert [slug for _tier, slug in columns["main"]] == ["s01", "s02"], columns["main"]


@then('the Concept page shows "{slug}" as lead, "{feature}" as feature and the other Stories as minimum')
def tiers(context, slug: str, feature: str) -> None:
    placed = c.story_tiers(stories_of(context))
    assert (("lead", slug) in placed) and (("feature", feature) in placed), placed
    assert {tier for tier, name in placed if name not in (slug, feature)} == {"minimum"}, placed


@then('the Concept page is a newspaper front with {main} in its main column and {rail} in its side column')
def front(context, main: str, rail: str) -> None:
    columns = c.front_columns(stories_of(context))
    assert [slug for _tier, slug in columns["main"]] == names(main), columns
    assert [slug for _tier, slug in columns["rail"]] == names(rail), columns


@then("nothing is set below the main column of the Concept page")
def nothing_below(context) -> None:
    markup = re.sub(r"<style.*?</style>|<script.*?</script>", "", stories_of(context), flags=re.S)
    rest = markup.split('<div class="papyrus-front-rail">', 1)[1]
    rail, after = rest.split("</div></div></div>", 1)
    assert "papyrus-front-grid" not in markup and 'class="papyrus-slot"' not in after, after[:300]
    assert rail.count('class="papyrus-slot"') == len(c.story_tiers(rail))


@then("the Concept page carries the layout rules once")
def rules_once(context) -> None:
    assert site_of(context).page().count('<style data-papyrus="prominence">') == 1


@then("the Stories of the Concept page are the plain card grid")
def plain_grid(context) -> None:
    markup = stories_of(context)
    assert '<div class="markus-card-grid">' in markup and "papyrus-front" not in markup and "papyrus-slot" not in markup and "data-tier" not in markup, markup[:400]


@then("the cards are the cards a listing include draws for the same Stories")
def cards_match_listing(context) -> None:
    site = site_of(context)
    listing = site.text("listing/index.html")
    cards = {slug: card for card, slug in re.findall(r'(<article class="markus-card"[^>]*><h2 class="markus-card-title"><a href="[^"]*/([^/"]+)/">.*?</article>)', listing, re.S)}
    here = {slug: card for card, slug in re.findall(r'(<article class="markus-card"[^>]*><h2 class="markus-card-title"><a href="[^"]*/([^/"]+)/">.*?</article>)', stories_of(context), re.S)}
    assert here and all(cards[slug] == card for slug, card in here.items()), (sorted(here), sorted(cards))


@then("the Concept page carries no layout rules and no script")
def no_rules(context) -> None:
    index = c.index_of(site_of(context).page())
    assert "<style" not in index and "<script" not in index and "papyrus-front" not in index


@then("every Story of the Concept page is a minimum card in prominence rows")
def all_minimum(context) -> None:
    markup = stories_of(context)
    placed = c.story_tiers(markup)
    assert placed and {tier for tier, _slug in placed} == {"minimum"}, placed
    assert sorted(name for _tier, name in placed) == sorted(c.story_slugs(markup))


@then("the Concept page sends all {count:d} Stories to the page")
def all_sent(context, count: int) -> None:
    found = c.story_slugs(stories_of(context))
    assert len(found) == len(set(found)) == count, len(found)


@then("every Story link of the Concept page is the address of the Story by its id and its current slug")
def id_links(context) -> None:
    hrefs = c.story_hrefs(stories_of(context))
    assert hrefs
    for href in hrefs:
        slug = href.rstrip("/").rsplit("/", 1)[-1]
        kind = next(kind for name, kind, *_ in c.STORIES if name == slug)
        assert href == f"/{ {'article': 'articles', 'post': 'posts'}[kind] }/{c.public_id(slug)}/{slug}/", href


@then("no stale address from the knowledge snapshot is on the Concept page")
def no_stale(context) -> None:
    assert STALE not in site_of(context).page() and "stale-slug" not in site_of(context).page()


@then('the Concept page links "{slug}" at its id with the slug "{new}"')
def renamed_link(context, slug: str, new: str) -> None:
    hrefs = c.story_hrefs(stories_of(context))
    assert f"/articles/{c.public_id(slug)}/{new}/" in hrefs and not [href for href in hrefs if href.endswith(f"/{slug}/")], hrefs


@then('the Spanish Concept page lists the Spanish translations of "{first}" and "{second}" at their own Spanish addresses')
def spanish_lists(context, first: str, second: str) -> None:
    page = site_of(context).text(f"es/concepts/{c.CONCEPT}/index.html")
    hrefs = c.story_hrefs(c.section_of(page, "stories"))
    assert sorted(slug_of_key(href) for href in hrefs) == sorted([f"{first}-es", f"{second}-es"]), hrefs
    assert all(href.startswith("/es/") for href in hrefs), hrefs


@then('the Spanish Concept page lists no English Story and not "{slug}"')
def spanish_none(context, slug: str) -> None:
    page = site_of(context).text(f"es/concepts/{c.CONCEPT}/index.html")
    hrefs = c.story_hrefs(c.section_of(page, "stories"))
    assert not [href for href in hrefs if not href.startswith("/es/")] and not [href for href in hrefs if slug_of_key(href) in (slug, f"{slug}-es")], hrefs


@then("the Spanish Concept page headings are in Spanish")
def spanish_headings(context) -> None:
    page = site_of(context).text(f"es/concepts/{c.CONCEPT}/index.html")
    index = c.index_of(page)
    assert ">Historias</h2>" in index and ">Stories</h2>" not in index


# ------------------------------------------------------------------ References


def reference_names(context) -> dict[str, str]:
    return {c.reference_key(name): name for name in "abcdef"}


@then("the Concept page lists the References {wanted} and no other")
def lists_references(context, wanted: str) -> None:
    keys = [key for _tier, key in c.reference_tiers(references_of(context))]
    found = sorted(reference_names(context)[key] for key in keys)
    assert found == sorted(names(wanted)) and len(keys) == len(set(keys)), found


@then('the Reference "{lead}" is the lead and the Reference "{brief}" a brief')
def reference_tiers(context, lead: str, brief: str) -> None:
    placed = {reference_names(context)[key]: tier for tier, key in c.reference_tiers(references_of(context))}
    assert placed == {lead: "lead", brief: "minimum"}, placed


@then("the Reference cards link out to their sources and show their own summaries")
def reference_cards(context) -> None:
    markup = references_of(context)
    for name in ("a", "b"):
        if f"Finding {name}" in markup:
            assert f'href="https://example.org/{name}"' in markup and f"One sentence about {name}." in markup, name


@then("no captured text is on the Concept page")
def no_capture(context) -> None:
    assert "captured" not in site_of(context).page().lower()


@then("the Reference cards of the Concept page are the plain tiles of a references include")
def plain_tiles(context) -> None:
    markup = references_of(context)
    assert 'data-card="tile"' in markup and "papyrus-front" not in markup and "papyrus-slot" not in markup and 'class="home-page-tile"' in markup, markup[:300]


# ------------------------------------------------------------------ order, empty states, privacy


@then("the Concept page has its description, then the Stories, then the References")
def page_order(context) -> None:
    page = site_of(context).page()
    positions = [page.index("People staying in charge"), page.index('<section class="papyrus-concept-stories"'), page.index('<section class="papyrus-concept-references"')]
    assert positions == sorted(positions), positions


@then("the Markdown twin has the description, the Stories, the References, the neighbourhood and then the trend")
def twin_order(context) -> None:
    twin = site_of(context).text(f"wiki/{c.CONCEPT}/index.md")
    marks = ["People staying in charge", "## Stories", "## Findings", 'part="neighbourhood"', 'part="trend"']
    positions = [twin.index(mark) for mark in marks]
    assert positions == sorted(positions), positions


@then("the Concept page has a Stories heading and no References heading")
def stories_only(context) -> None:
    page = site_of(context).page()
    assert ">Stories</h2>" in page and "papyrus-concept-references" not in page and ">Findings</h2>" not in page


@then("the Concept page has a References heading and no Stories heading")
def references_only(context) -> None:
    page = site_of(context).page()
    assert ">Findings</h2>" in page and "papyrus-concept-stories" not in page and ">Stories</h2>" not in page


@then("the Concept page has no index, no heading, no empty box and no sentence about it")
def nothing(context) -> None:
    page = site_of(context).page()
    assert "papyrus-concept" not in page and ">Stories</h2>" not in page and ">Findings</h2>" not in page and "Nothing is filed" not in page
    assert "People staying in charge" in page   # the rest of the page is untouched


@then('the page of "{slug}" has no Concept index')
def maker_unchanged(context, slug: str) -> None:
    page = site_of(context).text(f"wiki/{slug}/index.html")
    assert "papyrus-concept" not in page and "A maker." in page


@then("an article that includes the Concept index is refused saying it belongs on a wiki page")
def refused_on_article(context) -> None:
    site = site_of(context)
    other = c.ConceptSite()
    context.add_cleanup(other.cleanup)
    other.publish("s01", "article", 0, body=f'::include{{kind="block" name="knowledge-concept-index" key={c.CONCEPT}}}\n')
    try:
        other.project()
    except (ValueError, AssertionError) as refusal:
        assert "belongs on a wiki page" in str(refusal) or "belongs on a wiki page" in " ".join(map(str, getattr(refusal, "args", ()))), refusal
    else:
        report = other.context  # the report's errors name the file when a page fails to render
        raise AssertionError("the article was projected")


@then("the Concept page, its Markdown twin and llms-full.txt carry no star value, no dwell window and no tier except the layout names")
def privacy(context) -> None:
    site = site_of(context)
    index = c.index_of(site.page())
    twin = site.text(f"wiki/{c.CONCEPT}/index.md")
    full = site.text("llms-full.txt")
    for name, text in (("page", re.sub(r"<style.*?</style>|<script.*?</script>", "", index, flags=re.S)), ("twin", twin), ("llms-full", full)):
        for word in (r"\bstars?\b", r"\bdwell", r"\bstarRating\b", r"\bfive-star\b", r"data-stars", r"\brating\b"):
            assert not re.search(word, text, re.I), (name, word)
    assert set(re.findall(r'data-tier="([a-z]+)"', index)) <= {"lead", "feature", "minimum"}


@then("the Markdown twin lists the Stories of the Concept page as links in the order the page reads them")
def twin_stories(context) -> None:
    site = site_of(context)
    twin = site.text(f"wiki/{c.CONCEPT}/index.md")
    columns = c.front_columns(stories_of(context))
    reading = [slug for _tier, slug in (*columns["main"], *columns["rail"])]
    section = twin.split("## Stories", 1)[1].split("## ", 1)[0]
    listed = re.findall(r"\[About (s\d+)\]\(https://machines\.example\.test/[^)]+\)", section)
    assert listed == reading, (listed, reading)


@then("the Markdown twin lists the References of the Concept page as links in the order the page reads them")
def twin_references(context) -> None:
    twin = site_of(context).text(f"wiki/{c.CONCEPT}/index.md")
    reading = [reference_names(context)[key] for _tier, key in c.reference_tiers(references_of(context))]
    section = twin.split("## Findings", 1)[1].split("::include", 1)[0]
    assert re.findall(r"\[Finding (\w)\]\(https://example\.org/\w\)", section) == reading, section


@then("the Markdown twin does not show the include line")
def no_include_line(context) -> None:
    assert "knowledge-concept-index" not in site_of(context).text(f"wiki/{c.CONCEPT}/index.md")


@then("llms-full.txt lists the same Stories under the same headings")
def llms_full(context) -> None:
    site = site_of(context)
    full = site.text("llms-full.txt")
    twin = site.text(f"wiki/{c.CONCEPT}/index.md")
    for heading in ("## Stories", "## Findings"):
        assert heading in full
    stories = lambda text: re.findall(r"\[About (s\d+)\]", text.split("## Stories", 1)[1].split("## ", 1)[0])
    assert stories(full) == stories(twin) and "knowledge-concept-index" not in full


# ------------------------------------------------------------------ re-rendering


def inputs(site: c.ConceptSite) -> str:
    return site.context.projector.shared_inputs(site.context.source.site_index())


@then('tagging the Story "{slug}" changes what the Concept pages are drawn from')
def tag_story_changes(context, slug: str) -> None:
    site = site_of(context)
    before = inputs(site)
    site.tag_story(slug)
    assert inputs(site) != before
    site.untag_story(slug)


@then('tagging the Reference "{name}" changes what the Concept pages are drawn from')
def tag_reference_changes(context, name: str) -> None:
    site = site_of(context)
    before = inputs(site)
    site.tag_reference(name)
    assert inputs(site) != before


@then('rating the Story "{slug}" {stars:d} stars changes what the Concept pages are drawn from')
def rating_changes(context, slug: str, stars: int) -> None:
    site = site_of(context)
    before = inputs(site)
    site.rate(slug, stars)
    assert inputs(site) != before


@then('rating the Story "{slug}" {stars:d} stars, which is not tagged with the Concept, changes nothing the Concept pages are drawn from')
def unrelated_rating(context, slug: str, stars: int) -> None:
    site = site_of(context)
    before = inputs(site)
    site.rate(slug, stars)
    assert inputs(site) == before
    site.publish("unrelated", "post", 0)
    assert inputs(site) == before


@then('the day the five-star display window of "{slug}" ends changes what the Concept pages are drawn from')
def window_ends(context, slug: str) -> None:
    site = site_of(context)
    before = inputs(site)
    projector = site.context.projector
    projector.clock = lambda: c.AS_OF + timedelta(days=60)
    assert inputs(site) != before


@then('the Concept projection is refused naming "{named}"')
def refused(context, named: str) -> None:
    assert context.refusal is not None and named in str(context.refusal), context.refusal


@when('an editor rates the Story "{slug}" {stars:d} stars and the story-stars task runs')
def rate_and_run(context, slug: str, stars: int) -> None:
    from papyrus_content.projection.story_stars_task import run_story_stars_task

    site = site_of(context)
    site.client.tables["Item"][c.item_id(slug)].update(starRating=stars, starRatedAt="2026-12-09T09:00:00Z", starRatedBy="an editor")
    context.task = run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": c.item_id(slug)})


@then('the Concept page shows "{lead}" as lead, "{other}" as minimum')
def shows_lead(context, lead: str, other: str) -> None:
    placed = c.story_tiers(stories_of(context))
    assert ("lead", lead) in placed and ("minimum", other) in placed, placed


@then("the Concept page of a Concept the Story is not tagged with was not drawn again")
def not_redrawn(context) -> None:
    from papyrus_content.projection.story_stars_task import run_story_stars_task

    site = site_of(context)
    site.client.tables["Item"][c.item_id("s09")].update(starRating=4, starRatedAt="2026-12-09T09:00:00Z", starRatedBy="an editor")
    other = run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": c.item_id("s09")})
    assert c.PAGE_KEY not in other.get("rewritten", []), other
