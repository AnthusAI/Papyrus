"""Steps for features_backend/search/ranked-discovery.feature. An in-memory bucket, the real stream consumer, reader and command line (PPY-388a28)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ranked_discovery_support import SearchSite, days_ago, lineages  # noqa: E402

from papyrus_content.command_runner import ToolForbidden  # noqa: E402
from papyrus_content.search_document import store  # noqa: E402


def _site(context) -> SearchSite:
    if getattr(context, "search_site", None) is None:
        context.search_site = SearchSite()
    return context.search_site


def _built(context) -> SearchSite:
    site = _site(context)
    site.built()
    return site


def _story_lines(out: str) -> list[list[str]]:
    return [line.split("\t") for line in out.splitlines() if "\t" in line]


def _list(context, *flags):
    status, out, err = context.search_site.cli("stories", "search", "title", *flags)
    context.status, context.out, context.err = status, out, err
    context.listed = [columns[5] for columns in _story_lines(out)]


@given("a site with a fresh unrated Story, a three-week-old five-star Story and a five-week-old five-star Story")
def _(context):
    site = _built(context)
    site.add_story("fresh", publishedAt=days_ago(0))
    site.add_story("three-weeks", publishedAt=days_ago(21), starRating=5)
    site.add_story("five-weeks", publishedAt=days_ago(35), starRating=5)


@given("a site with a fresh two-star Story and a year-old unrated Story")
def _(context):
    site = _built(context)
    site.add_story("two-stars", publishedAt=days_ago(0), starRating=2)
    site.add_story("year-old", publishedAt=days_ago(365))


@when("an editor asks for the Story list")
def _(context):
    _list(context)


@then('the Stories come in the order "{names}"')
def _(context, names):
    assert context.status == 0, context.err
    assert context.listed == names.split(", "), context.out


@given("a site with unrated References predicted at 0.9, 0.2 and none")
def _(context):
    site = _built(context)
    for name, prediction in (("likely", 0.9), ("unlikely", 0.2), ("unpredicted", None)):
        site.add_reference(name, feedArrivalAt=days_ago(1), predictedAcceptProbability=prediction)


@when("an editor asks for the Reference list")
def _(context):
    status, out, err = context.search_site.cli("references", "search", "title")
    context.status, context.out, context.err = status, out, err
    context.listed = [line.split("\t")[5] for line in out.splitlines() if "\t" in line]


@then('the References come in the order "{names}"')
def _(context, names):
    assert context.status == 0, context.err
    assert context.listed == names.split(", "), context.out


@given("a site with a rated Story and a predicted Reference")
def _(context):
    site = _built(context)
    site.add_story("rated", publishedAt=days_ago(2), starRating=4, section="local", status="ready", bodyMarkus="The secret body text.")
    site.add_reference("predicted", text="The secret captured text.", predictedAcceptProbability=0.7, starRating=3, curationSectionId="local", feedArrivalAt=days_ago(2))


@when("an editor asks for the Story list and the Reference list as JSON")
def _(context):
    site = context.search_site
    context.story_json = json.loads(site.cli("stories", "search", "title", "--json")[1])["result"]["stories"]
    context.reference_json = json.loads(site.cli("references", "search", "title", "--json")[1])["result"]["references"]


@then("each Story row has its rating, stage, status, section, type and dates and no text")
def _(context):
    row = context.story_json[0]
    assert (row["starRating"], row["stage"], row["status"], row["section"], row["type"]) == (4, "published", "ready", "local", "article")
    assert row["publishedAt"] and row["updatedAt"] and "secret" not in json.dumps(row)


@then("each Reference row has its rating, prediction, arrival date, status, section and type and no text")
def _(context):
    row = context.reference_json[0]
    assert (row["starRating"], row["prediction"], row["status"], row["section"], row["type"]) == (3, 0.7, "pending", "local", "reference")
    assert row["arrivedAt"] and "secret" not in json.dumps(row)


@given("a site with a published, a spiked and a retired Story")
def _(context):
    site = _built(context)
    site.add_story("live")
    site.add_story("spiked", stage="spiked")
    site.add_story("retired", stage="retired")


@then("the listing holds only the published Story")
def _(context):
    assert context.listed == ["live"], context.out


@when("an editor asks for the Story list including archived ones")
def _(context):
    _list(context, "--include-archived")


@then("the listing holds all three Stories")
def _(context):
    assert sorted(context.listed) == ["live", "retired", "spiked"], context.out


@given("a site with an original Story and a Spanish translation of it")
def _(context):
    site = _built(context)
    site.add_story("original", language="en")
    site.add_story("translation", language="es-419", sourceLineageId="original")


@when('an editor asks for the Story list in the language "{language}"')
def _(context, language):
    _list(context, "--language", language)


@then("the listing holds only the original")
def _(context):
    assert context.listed == ["original"], context.out


@then("the listing holds only the translation")
def _(context):
    assert context.listed == ["translation"], context.out


@then("the listing holds both Stories")
def _(context):
    assert sorted(context.listed) == ["original", "translation"], context.out


@given('a site with a Story titled "School board votes" and a Story that mentions a school and a board only in its text')
def _(context):
    site = _built(context)
    site.add_story("in-title", title="School board votes", publishedAt=days_ago(1))
    site.add_story("in-text", title="Weather", bodyMarkus="A school closing and a board game.", publishedAt=days_ago(3))


@when('an editor searches the Story list for "{words}"')
def _(context, words):
    status, out, err = context.search_site.cli("stories", "search", *words.split())
    context.status, context.out, context.err = status, out, err
    context.rows = _story_lines(out)


@then("both Stories are found and the first matched in the title and the second in the text")
def _(context):
    assert [(row[5], row[-1]) for row in context.rows] == [("in-title", "title"), ("in-text", "text")], context.out


@then("no Story is found")
def _(context):
    assert context.rows == [] and "total 0" in context.out, context.out


@given("a site with seven published Stories")
def _(context):
    site = _built(context)
    for number in range(7):
        site.add_story(f"story-{number}", publishedAt=days_ago(number))


@when("an editor pages through the Stories three at a time")
def _(context):
    site, token, pages, seen = context.search_site, None, [], []
    while True:
        words = ["stories", "search", "title", "--limit", "3", "--json", *(["--next-token", token] if token else [])]
        result = json.loads(site.cli(*words)[1])["result"]
        pages.append(len(result["stories"]))
        seen += lineages(result, "stories")
        token = result["nextToken"]
        if not token:
            break
    context.pages, context.seen = pages, seen


@then("there are three pages, none empty, and every Story appears once")
def _(context):
    assert context.pages == [3, 3, 1] and len(set(context.seen)) == 7, (context.pages, context.seen)


@given('a site with a published Story titled "{title}"')
def _(context, title):
    site = _built(context)
    context.story = site.add_story("the-story", title=title)
    site.cli("stories", "search", "body")   # read once, so the reader holds a copy that has to expire


@when('the Story is saved again as a new version titled "{title}"')
def _(context, title):
    from papyrus_content.search_document.fakes import story_row

    new = story_row("the-story", version=2, title=title)
    old = {**context.story, "headStageKey": None, "versionState": "superseded"}
    context.search_site.stream("Item", None, new)
    context.search_site.stream("Item", context.story, old)


@when("the Story is deleted")
def _(context):
    context.search_site.stream("Item", context.story, None)


@when("the cached copy has expired")
def _(context):
    context.search_site.after_the_cache_expires()


@then('the search finds "{found}" and not "{missing}"')
def _(context, found, missing):
    _, out, _ = context.search_site.cli("stories", "search", "body")
    assert found in out and missing not in out, out


@then("the search no longer finds it")
def _(context):
    _, out, _ = context.search_site.cli("stories", "search", "body")
    assert "the-story" not in out and "total 0" in out, out


@given("a site whose search document was never built")
def _(context):
    _site(context)


@then('the command fails saying an operator runs "{command}"')
def _(context, command):
    assert context.status != 0 and command in context.err, (context.status, context.err)


@when("a reader of the hosted tool lists the Stories")
def _(context):
    try:
        context.search_site.call("stories search", groups=("reader",), query="private")
        context.refusal = None
    except ToolForbidden as error:
        context.refusal = str(error)


@then("the tool refuses, saying finding Stories is for editors and admins")
def _(context):
    assert context.refusal and "editors and admins" in context.refusal


class _Source:
    """The rows a rebuild reads, and the corpora a deploy lists."""

    def __init__(self, heads, references, corpora):
        self.heads, self.references, self.corpora = heads, references, corpora

    def list_by_index(self, name, key):
        if name == "itemsByHeadStage":
            return [{"id": row["id"]} for row in self.heads if row["stage"] == key]
        return self.references if key == "knowledge-corpus-x#pending" else []

    def get_records_by_id(self, model, ids):
        return {row["id"]: row for row in self.heads if row["id"] in ids}

    def list_records(self, model, *args, **kwargs):
        return [{"id": corpus} for corpus in self.corpora]


@given("a site whose Stories and References exist but whose search document was never built")
def _(context):
    from papyrus_content.search_document.fakes import reference_row, story_row

    _site(context)
    context.source = _Source([story_row("one"), story_row("two", stage="spiked")], [reference_row("ref-one")], ["knowledge-corpus-x"])


def _rebuild(context, dry_run):
    from papyrus_content.search_document.backfill import rebuild

    site = context.search_site
    site.s3.puts.clear()
    rebuild(context.source, site.writer, dry_run=dry_run, corpus_ids=["knowledge-corpus-x"], reference_text=lambda row: "text")
    context.puts = list(site.s3.puts)


@when("an operator previews the search rebuild")
def _(context):
    _rebuild(context, True)


@then("no search object is written")
def _(context):
    assert context.puts == [], context.puts


@when("an operator runs the search rebuild with --write")
def _(context):
    _rebuild(context, False)


@when("an operator runs the search rebuild with --write again")
def _(context):
    _rebuild(context, False)


@then("the document holds every Story and Reference and the built marker")
def _(context):
    site = context.search_site
    assert store.BUILT_KEY in context.puts and site.reader.built()["counts"] == {"stories": 2, "references": 1}
    site.after_the_cache_expires()
    assert len(site.reader.entries("stories")) == 2 and len(site.reader.entries("references")) == 1


@then("only the built marker is written")
def _(context):
    assert context.puts == [store.BUILT_KEY], context.puts


@given("a site whose Stories exist and whose corpus does not yet")
def _(context):
    from papyrus_content.search_document.fakes import story_row

    _site(context)
    context.source = _Source([story_row("one"), story_row("two", stage="spiked")], [], [])


@when("the deploy checks the search document")
def _(context):
    from papyrus_content.search_document.ensure import ensure_search_document

    site = context.search_site
    site.s3.puts.clear()
    context.scheduled = []
    context.ensure_result = ensure_search_document(site.writer, lambda task: context.scheduled.append(task) or True)
    context.puts = list(site.s3.puts)


@then("the build is started and nothing is written yet")
def _(context):
    assert context.ensure_result == {"searchDocument": "build started"} and context.scheduled and context.puts == [], (context.ensure_result, context.puts)


@when("the started build runs")
def _(context):
    from papyrus_content.search_document.ensure import BUILD_TASK, build_search_document

    assert context.scheduled == [{"task": BUILD_TASK}], context.scheduled
    site = context.search_site
    site.s3.puts.clear()
    build_search_document(context.source, site.writer, echo=lambda line: None)
    context.puts = list(site.s3.puts)


@then("no build is started")
def _(context):
    assert context.ensure_result == {"searchDocument": "already built"} and context.scheduled == []


@then("the document holds the Stories and the built marker")
def _(context):
    site = context.search_site
    assert site.reader.built()["counts"] == {"stories": 2, "references": 0}
