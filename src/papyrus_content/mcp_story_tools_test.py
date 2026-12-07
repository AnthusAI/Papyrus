"""The staff Story tools found wanting in live acceptance testing: PPY-7653f5, PPY-08e5a6, PPY-d0e24e, PPY-3d5a7e, PPY-f8ebe1."""
import json

import pytest

from .mcp_tools import InvalidArgument, NotFound, Principal, StaffReads, StaleRevision, ToolForbidden, call_tool

EDITOR = Principal("staff", "editor", is_agent=True)


def story(n, **fields):
    return {"id": f"s{n}-v1", "lineageId": f"s{n}", "versionNumber": 1, "versionState": "current", "type": "article", "stage": "published", "status": "published",
            "title": f"Story {n}", "headline": f"Headline {n}", "bodyMarkus": "Plain body.", "updatedAt": f"2026-12-01T00:{99 - n:02d}:00.000Z", "tenantId": None, **fields}


class Site:
    """A Story table the way the version-state index serves it: current rows, newest change first, a page at a time."""

    tenant_id = None

    def __init__(self, rows=(), versions=(), relations=(), references=(), nodes=()):
        self.rows, self.versions, self.relations, self.references, self.nodes = list(rows), list(versions), list(relations), list(references), list(nodes)
        self.pages_read = 0

    def iterate_newest_first(self, index_name, key_value, *, page_size=50, sort_before=None):
        assert (index_name, key_value) == ("itemSearchFieldsByVersionState", "current")
        rows = sorted(self.rows, key=lambda row: row["updatedAt"], reverse=True)
        rows = [row for row in rows if sort_before is None or row["updatedAt"] < sort_before]
        for start in range(0, len(rows), page_size):
            self.pages_read += 1
            yield from rows[start:start + page_size]

    def graphql(self, query, variables):
        if "StoryVersions" in query:
            return {"listItemsByLineageAndVersion": {"items": [v for v in self.versions if v["lineageId"] == variables["lineageId"]], "nextToken": None}}
        if "StoryLinks" in query:
            return {"listSemanticRelationsBySubjectState": {"items": self.relations, "nextToken": None}}
        if "CurrentReference" in query:
            return {"listReferencesByLineageAndVersion": {"items": [r for r in self.references if r["lineageId"] == variables["lineageId"]], "nextToken": None}}
        if "Concepts" in query:
            wanted = variables["filter"]["and"][0]["lineageId"]["eq"]
            return {"listSemanticNodes": {"items": [n for n in self.nodes if n["lineageId"] == wanted], "nextToken": None}}
        raise AssertionError(query)


def search(site, query, **arguments):
    return call_tool(EDITOR, "stories_search", {"query": query, **arguments}, staff=StaffReads(site))


# PPY-7653f5

def test_search_loops_over_pages_until_it_finds_a_match_instead_of_returning_an_empty_page():
    rows = [story(n) for n in range(1, 130)]
    rows[-1]["title"] = "An AGENT at the very end"   # the oldest of 129 rows: three pages of 50 before it
    site = Site(rows)
    result = search(site, "agent", limit=5)
    assert [s["lineageId"] for s in result["stories"]] == ["s129"]
    assert result["nextToken"] is None
    assert site.pages_read == 3


def test_search_matches_any_case_across_title_headline_subtitle_blurb_and_body_and_says_where():
    front = "subtitle: A Quiet SUBTITLE\nblurb: The BLURB mentions Zebra\n"
    site = Site([story(1, title="Zebra crossing"), story(2, headline="the ZEBRA headline"), story(3, bodyMarkus="Deep in the body: zEbRa."),
                 story(4, metadata=json.dumps({"frontMatterYaml": front})), story(5, metadata=json.dumps({"frontMatterYaml": "subtitle: zebra herd\n"})), story(6)])
    hits = {s["lineageId"]: s["matchedIn"] for s in search(site, "ZEBRA")["stories"]}
    assert hits == {"s1": ["title"], "s2": ["headline"], "s3": ["body"], "s4": ["blurb"], "s5": ["subtitle"]}


def test_search_returns_newest_first_and_never_the_text():
    site = Site([story(n, bodyMarkus="needle") for n in (3, 1, 2)])
    stories = search(site, "needle")["stories"]
    assert [s["lineageId"] for s in stories] == ["s1", "s2", "s3"]   # s1 changed last
    assert all("bodyMarkus" not in s for s in stories)


def test_search_leaves_out_spiked_and_retired_stories_unless_asked():
    site = Site([story(1, stage="spiked"), story(2, stage="retired"), story(3), story(4, stage="idea", status="draft")])
    assert [s["lineageId"] for s in search(site, "story")["stories"]] == ["s3", "s4"]
    assert {s["lineageId"] for s in search(site, "story", includeInactive=True)["stories"]} == {"s1", "s2", "s3", "s4"}


def test_search_pages_with_a_token_and_stops_exactly_at_the_end():
    site = Site([story(n) for n in range(1, 6)])
    first = search(site, "story", limit=2)
    assert [s["lineageId"] for s in first["stories"]] == ["s1", "s2"] and first["nextToken"]
    second = search(site, "story", limit=2, nextToken=first["nextToken"])
    assert [s["lineageId"] for s in second["stories"]] == ["s3", "s4"] and second["nextToken"]
    last = search(site, "story", limit=2, nextToken=second["nextToken"])
    assert [s["lineageId"] for s in last["stories"]] == ["s5"] and last["nextToken"] is None
    exact = search(Site([story(1), story(2)]), "story", limit=2)
    assert len(exact["stories"]) == 2 and exact["nextToken"] is None   # no token while no match remains


def test_search_skips_other_tenants_rows_and_checklist_steps():
    site = Site([story(1, tenantId="other"), story(2, type="sub-task"), story(3, tenantId="mine")])
    site.tenant_id = "mine"
    assert [s["lineageId"] for s in search(site, "story")["stories"]] == ["s3"]


# PPY-08e5a6

FRONT = "title: Roblox\ndek: The dek\nsubtitle: The subtitle\nblurb: The blurb\nauthors:\n  - Ana Ortiz\n  - Bot Two\n"


def current(**fields):
    return {"id": "x-v3", "lineageId": "x", "versionNumber": 3, "versionState": "current", "type": "article", "stage": "published", "status": "published",
            "title": "T", "headline": "H", "section": "gaming", "slug": "roblox-tests", "publishedAt": "2026-12-02T10:00:00.000Z", "starRating": 3, "starRatedBy": "ana",
            "bodyMarkus": "Body text.", "updatedAt": "2026-12-03T00:00:00.000Z", "metadata": json.dumps({"frontMatterYaml": FRONT}), **fields}


def test_show_returns_the_editorial_metadata_an_editor_needs():
    card = call_tool(EDITOR, "stories_show", {"lineageId": "x"}, staff=StaffReads(Site(versions=[current()])))["story"]
    assert (card["slug"], card["urlPath"], card["section"]) == ("roblox-tests", "/gaming/roblox-tests", "gaming")
    assert (card["subtitle"], card["blurb"], card["dek"]) == ("The subtitle", "The blurb", "The dek")
    assert card["authors"] == ["Ana Ortiz", "Bot Two"] and card["publishedAt"] == "2026-12-02T10:00:00.000Z"
    assert card["frontMatter"] == FRONT and card["bodyMarkus"] == "Body text."


def test_show_lists_linked_references_and_concepts():
    site = Site(versions=[current()], references=[{"id": "r-v1", "lineageId": "ref-1", "versionState": "current", "title": "The paper", "updatedAt": "t"}],
                nodes=[{"lineageId": "con-1", "displayName": "Roblox", "nodeKind": "organization"}],
                relations=[{"id": "1", "predicate": "uses_evidence", "objectKind": "reference", "objectLineageId": "ref-1", "metadata": '{"role":"cited","citationKey":"paper"}'},
                           {"id": "2", "predicate": "tagged_with", "objectKind": "semanticNode", "objectLineageId": "con-1", "metadata": "{}"},
                           {"id": "3", "predicate": "uses_evidence", "objectKind": "reference", "objectLineageId": "gone", "metadata": "{}"}])
    links = call_tool(EDITOR, "stories_show", {"lineageId": "x"}, staff=StaffReads(site))["story"]["links"]
    assert links["references"] == [{"referenceLineageId": "ref-1", "title": "The paper", "role": "cited", "citationKey": "paper"},
                                   {"referenceLineageId": "gone", "title": None, "role": "consulted", "citationKey": None}]
    assert links["concepts"] == [{"conceptLineageId": "con-1", "name": "Roblox", "kind": "organization", "relation": "tagged_with"}]


def test_show_says_so_when_the_backend_cannot_scope_links():
    site = Site(versions=[current(tenantId="mine")])
    site.tenant_id = "mine"
    story_card = call_tool(EDITOR, "stories_show", {"lineageId": "x"}, staff=StaffReads(site))["story"]
    assert story_card["links"] is None and "shared" in story_card["linksNote"]


# PPY-d0e24e

def test_versions_are_metadata_only_and_one_versions_text_is_read_on_demand():
    old = current(id="x-v1", versionNumber=1, versionState="superseded", bodyMarkus="Old body.", changeReason="first", versionCreatedBy="ana", versionCreatedAt="2026-12-01")
    site = Site(versions=[old, current()])
    staff = StaffReads(site)
    listing = call_tool(EDITOR, "stories_versions", {"lineageId": "x"}, staff=staff)["versions"]
    assert [v["versionNumber"] for v in listing] == [3, 1]
    assert listing[1]["changeReason"] == "first" and listing[1]["revision"] and listing[1]["starRating"] == 3
    for version in listing:
        assert not {"bodyMarkus", "metadata", "frontMatter"} & set(version)
    assert call_tool(EDITOR, "stories_show", {"lineageId": "x", "version": 1}, staff=staff)["story"]["bodyMarkus"] == "Old body."
    with pytest.raises(NotFound, match="Version 9"):
        call_tool(EDITOR, "stories_show", {"lineageId": "x", "version": 9}, staff=staff)


# PPY-3d5a7e

def test_next_is_compact_runnable_here_and_knows_the_story_is_rated():
    staff = StaffReads(Site(versions=[current(stage="copywriting", status="draft")]))
    procedure = call_tool(EDITOR, "stories_next", {"lineageId": "x"}, staff=staff)["procedure"]
    text = json.dumps(procedure)
    assert len(text) < 4000
    for unrunnable in ("papyrus ", ".agents/", "docs/", "SKILL.md", "--story"):
        assert unrunnable not in text
    steps = {step["key"]: step for step in procedure["steps"]}
    assert steps["rated"]["state"] == "done"
    assert steps["draft"]["tool"] == "stories_save-draft" and steps["fact_check"]["tool"] is None
    assert procedure["next"]["key"] == next(step["key"] for step in procedure["steps"] if step["state"] not in ("done", "skipped", "not_applicable"))
    assert "role" not in procedure["next"]
    verbose = call_tool(EDITOR, "stories_next", {"lineageId": "x", "verbose": True}, staff=staff)["procedure"]
    assert verbose["steps"][0]["role"] and "\"command\"" not in json.dumps(verbose) and "papyrus " not in json.dumps(verbose)


def test_next_reports_an_unrated_story_as_not_rated():
    steps = call_tool(EDITOR, "stories_next", {"lineageId": "x"}, staff=StaffReads(Site(versions=[current(starRating=None, starRatedBy=None)])))["procedure"]["steps"]
    assert {step["key"]: step["state"] for step in steps}["rated"] == "not_done"


# PPY-f8ebe1

def test_tools_raise_distinct_errors_that_name_the_record_or_the_field():
    staff = StaffReads(Site())
    with pytest.raises(NotFound) as missing:
        call_tool(EDITOR, "stories_show", {"lineageId": "does-not-exist-123"}, staff=staff)
    assert missing.value.code == "not_found" and "'does-not-exist-123' was not found" in missing.value.message
    for name in ("stories_versions", "stories_next"):
        with pytest.raises(NotFound):
            call_tool(EDITOR, name, {"lineageId": "gone"}, staff=staff)
    with pytest.raises(InvalidArgument) as bad:
        call_tool(EDITOR, "stories_search", {"query": "x", "limit": 500}, staff=staff)
    assert bad.value.field == "limit" and "limit" in bad.value.message and "1 to 100" in bad.value.message
    with pytest.raises(InvalidArgument) as unknown:
        call_tool(EDITOR, "stories_show", {"lineageId": "x", "slug": "y"}, staff=staff)
    assert unknown.value.field == "slug"
    with pytest.raises(InvalidArgument) as absent:
        call_tool(EDITOR, "stories_show", {}, staff=staff)
    assert absent.value.field == "lineageId"
    with pytest.raises(StaleRevision, match="stale_revision"):
        call_tool(EDITOR, "stories_set-stars", {"lineageId": "x", "stars": 4, "expectedCurrentVersionId": "old", "expectedRevision": '["a",null]'},
                  staff=StaffReads(Site(versions=[current()])))
    with pytest.raises(InvalidArgument) as revision:
        call_tool(EDITOR, "stories_set-stars", {"lineageId": "x", "stars": 4, "expectedCurrentVersionId": "x-v3", "expectedRevision": "not json"}, staff=StaffReads(Site(versions=[current()])))
    assert revision.value.field == "expectedRevision"
    with pytest.raises(ToolForbidden):
        call_tool(Principal("reader", "r", site_subject="s"), "stories_show", {"lineageId": "x"}, staff=staff)


def test_a_long_or_multiline_argument_is_shortened_in_the_message():
    with pytest.raises(NotFound) as missing:
        call_tool(EDITOR, "stories_show", {"lineageId": "a\n" + "b" * 500}, staff=StaffReads(Site()))
    assert "\n" not in missing.value.message and len(missing.value.message) < 150
