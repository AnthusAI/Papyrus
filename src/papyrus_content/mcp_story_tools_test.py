"""The staff Story tools found wanting in live acceptance testing: PPY-7653f5, PPY-08e5a6, PPY-d0e24e, PPY-3d5a7e, PPY-f8ebe1."""
import json

import pytest

from features_backend.fixtures.tool_session import call_tool
from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, StaleRevision, ToolForbidden, run_command
from .search_document import store
from .search_document.entries import reference_entry, story_entry
from .search_document.fakes import FakeS3

EDITOR = Principal("staff", "editor", is_agent=True)


def story(n, **fields):
    return {"id": f"s{n}-v1", "lineageId": f"s{n}", "versionNumber": 1, "versionState": "current", "type": "article", "stage": "published", "status": "published",
            "title": f"Story {n}", "headline": f"Headline {n}", "bodyMarkus": "Plain body.", "updatedAt": f"2026-12-01T00:{99 - n:02d}:00.000Z", "tenantId": None, **fields}


class Site:
    """The rows a Story's card is read from; search reads the search document, which ``search`` builds from these rows."""

    tenant_id = None

    def __init__(self, rows=(), versions=(), relations=(), references=(), nodes=()):
        self.rows, self.versions, self.relations, self.references, self.nodes = list(rows), list(versions), list(relations), list(references), list(nodes)

    def graphql(self, query, variables):
        if "StoryVersions" in query:
            return {"listItemsByLineageAndVersion": {"items": [v for v in self.versions if v["lineageId"] == variables["lineageId"]], "nextToken": None}}
        if "StoryLinks" in query:
            return {"listSemanticRelationsBySubjectState": {"items": self.relations, "nextToken": None}}
        if "CurrentReference" in query:
            return {"listReferencesByLineageAndVersion": {"items": [r for r in self.references if r["lineageId"] == variables["lineageId"]], "nextToken": None}}
        raise AssertionError(query)

    def list_by_index(self, index, key):
        assert index == "semanticNodesByLineage"   # a concept is read by its lineage index, never by listing the concept table
        return [n for n in self.nodes if n["lineageId"] == key]


def document_staff(site, references=()):
    """A staff adapter over the search document built from the site's rows (what the stream consumer would have written)."""
    s3 = FakeS3()
    writer = store.SearchDocumentWriter(s3, "bucket", sleep=lambda seconds: None)
    entries = [story_entry({**row, "headStageKey": row["stage"]}) for row in site.rows if row.get("type") != "sub-task" and row.get("tenantId") in (None, site.tenant_id)]
    for kind, found in (("stories", entries), ("references", list(references))):
        if found:
            writer.apply(kind, [{"lineageId": entry["lineageId"], "entry": entry, "rowId": entry["id"], "removeIfRowId": None} for entry in found])
    writer.write_built_marker({"stories": len(entries)})
    staff = StaffReads(site, single_publication=True)
    staff.search_store, staff.groups = store.SearchDocumentReader(s3, "bucket"), frozenset({"editor"})
    site.primary_language = lambda: "en"
    return staff


def search(site, query, **arguments):
    return run_command(EDITOR, "stories search", {"query": query, **arguments}, staff=document_staff(site))


# PPY-7653f5

def test_search_finds_a_match_however_old_without_reading_pages():
    rows = [story(n) for n in range(1, 130)]
    rows[-1]["title"] = "An AGENT at the very end"
    result = search(Site(rows), "agent", limit=5)
    assert [s["lineageId"] for s in result["stories"]] == ["s129"] and result["nextToken"] is None


def test_search_matches_any_case_across_title_headline_dek_blurb_and_body_and_says_where():
    front = "dek: A Quiet DEK\nblurb: The BLURB mentions Zebra\n"
    site = Site([story(1, title="Zebra crossing"), story(2, headline="the ZEBRA headline"), story(3, bodyMarkus="Deep in the body: zEbRa."),
                 story(4, metadata=json.dumps({"frontMatterYaml": front})), story(5, metadata=json.dumps({"frontMatterYaml": "dek: zebra herd\n"})), story(6)])
    hits = {s["lineageId"]: s["matchedIn"] for s in search(site, "ZEBRA")["stories"]}
    assert hits == {"s1": ["title"], "s2": ["title"], "s3": ["text"], "s4": ["title"], "s5": ["title"]}   # title, headline, dek and blurb are the title-like fields


def test_search_sorted_by_recent_is_newest_first_and_never_the_text():
    site = Site([story(n, bodyMarkus="needle", publishedAt=f"2026-12-0{n}T00:00:00Z") for n in (3, 1, 2)])
    stories = search(site, "needle", sort="recent")["stories"]
    assert [s["lineageId"] for s in stories] == ["s3", "s2", "s1"]
    assert all("bodyMarkus" not in s and "textTokens" not in s for s in stories)


def test_search_leaves_out_spiked_and_retired_stories_unless_asked():
    site = Site([story(1, stage="spiked"), story(2, stage="retired"), story(3), story(4, stage="idea", status="draft")])
    assert {s["lineageId"] for s in search(site, "story")["stories"]} == {"s3", "s4"}
    assert {s["lineageId"] for s in search(site, "story", includeArchived=True)["stories"]} == {"s1", "s2", "s3", "s4"}


def test_search_pages_with_a_token_and_stops_exactly_at_the_end():
    site = Site([story(n) for n in range(1, 6)])
    first = search(site, "story", limit=2)
    assert len(first["stories"]) == 2 and first["nextToken"] and first["total"] == 5
    second = search(site, "story", limit=2, nextToken=first["nextToken"])
    last = search(site, "story", limit=2, nextToken=second["nextToken"])
    assert len(last["stories"]) == 1 and last["nextToken"] is None
    assert len({s["lineageId"] for page in (first, second, last) for s in page["stories"]}) == 5
    exact = search(Site([story(1), story(2)]), "story", limit=2)
    assert len(exact["stories"]) == 2 and exact["nextToken"] is None   # no token while no match remains


def test_search_lists_only_this_sites_stories_and_never_a_checklist_step():
    site = Site([story(1, tenantId="other"), story(2, type="sub-task"), story(3, tenantId="mine")])
    site.tenant_id = "mine"
    assert [s["lineageId"] for s in search(site, "story")["stories"]] == ["s3"]


# PPY-08e5a6

FRONT = "title: Roblox\ndek: The dek\nblurb: The blurb\nauthors:\n  - Ana Ortiz\n  - Bot Two\n"


def current(**fields):
    return {"id": "x-v3", "lineageId": "x", "versionNumber": 3, "versionState": "current", "type": "article", "stage": "published", "status": "published",
            "title": "T", "headline": "H", "section": "gaming", "slug": "roblox-tests", "publishedAt": "2026-12-02T10:00:00.000Z", "starRating": 3, "starRatedBy": "ana",
            "bodyMarkus": "Body text.", "updatedAt": "2026-12-03T00:00:00.000Z", "metadata": json.dumps({"frontMatterYaml": FRONT}), **fields}


def test_show_returns_the_editorial_metadata_an_editor_needs():
    card = run_command(EDITOR, "stories show", {"lineageId": "x"}, staff=StaffReads(Site(versions=[current()])))["story"]
    assert (card["slug"], card["urlPath"], card["section"]) == ("roblox-tests", "/gaming/roblox-tests", "gaming")
    assert (card["blurb"], card["dek"]) == ("The blurb", "The dek") and "subtitle" not in card
    assert card["authors"] == ["Ana Ortiz", "Bot Two"] and card["publishedAt"] == "2026-12-02T10:00:00.000Z"
    assert card["frontMatter"] == FRONT and card["bodyMarkus"] == "Body text."


def test_show_lists_linked_references_and_concepts():
    site = Site(versions=[current()], references=[{"id": "r-v1", "lineageId": "ref-1", "versionState": "current", "title": "The paper", "updatedAt": "t"}],
                nodes=[{"lineageId": "con-1", "displayName": "Roblox", "nodeKind": "organization"}],
                relations=[{"id": "1", "predicate": "uses_evidence", "objectKind": "reference", "objectLineageId": "ref-1", "metadata": '{"role":"cited","citationKey":"paper"}'},
                           {"id": "2", "predicate": "tagged_with", "objectKind": "semanticNode", "objectLineageId": "con-1", "metadata": "{}"},
                           {"id": "3", "predicate": "uses_evidence", "objectKind": "reference", "objectLineageId": "gone", "metadata": "{}"}])
    links = run_command(EDITOR, "stories show", {"lineageId": "x"}, staff=StaffReads(site))["story"]["links"]
    assert links["references"] == [{"referenceLineageId": "ref-1", "title": "The paper", "role": "cited", "citationKey": "paper"},
                                   {"referenceLineageId": "gone", "title": None, "role": "consulted", "citationKey": None}]
    assert links["concepts"] == [{"conceptLineageId": "con-1", "name": "Roblox", "kind": "organization", "relation": "tagged_with"}]


def test_show_says_so_when_the_backend_cannot_scope_links():
    site = Site(versions=[current(tenantId="mine")])
    site.tenant_id = "mine"
    story_card = run_command(EDITOR, "stories show", {"lineageId": "x"}, staff=StaffReads(site))["story"]
    assert story_card["links"] is None and "shared" in story_card["linksNote"]


# PPY-d0e24e

def test_versions_are_metadata_only_and_one_versions_text_is_read_on_demand():
    old = current(id="x-v1", versionNumber=1, versionState="superseded", bodyMarkus="Old body.", changeReason="first", versionCreatedBy="ana", versionCreatedAt="2026-12-01")
    site = Site(versions=[old, current()])
    staff = StaffReads(site)
    listing = run_command(EDITOR, "stories versions list", {"lineageId": "x"}, staff=staff)["versions"]
    assert [v["versionNumber"] for v in listing] == [3, 1]
    assert listing[1]["changeReason"] == "first" and listing[1]["revision"] and listing[1]["starRating"] == 3
    for version in listing:
        assert not {"bodyMarkus", "metadata", "frontMatter"} & set(version)
    assert run_command(EDITOR, "stories show", {"lineageId": "x", "version": 1}, staff=staff)["story"]["bodyMarkus"] == "Old body."
    with pytest.raises(NotFound, match="Version 9"):
        run_command(EDITOR, "stories show", {"lineageId": "x", "version": 9}, staff=staff)


# PPY-3d5a7e

def test_next_is_compact_runnable_here_and_knows_the_story_is_rated():
    staff = StaffReads(Site(versions=[current(stage="copywriting", status="draft")]))
    procedure = run_command(EDITOR, "stories procedure show", {"lineageId": "x"}, staff=staff)["procedure"]
    text = json.dumps(procedure)
    assert len(text) < 4500   # each template step adds about 200 characters (the coverage step, PPY-f6f19d, raised it from 4000)
    for unrunnable in ("papyrus ", ".agents/", "docs/", "SKILL.md", "--story"):
        assert unrunnable not in text
    steps = {step["key"]: step for step in procedure["steps"]}
    assert steps["rated"]["state"] == "done"
    assert steps["draft"]["command"] == "stories save-revision" and steps["fact_check"]["command"] is None
    assert procedure["next"]["key"] == next(step["key"] for step in procedure["steps"] if step["state"] not in ("done", "skipped", "not_applicable"))
    assert "role" not in procedure["next"]
    verbose = run_command(EDITOR, "stories procedure show", {"lineageId": "x", "verbose": True}, staff=staff)["procedure"]
    assert verbose["steps"][0]["role"] and "papyrus " not in json.dumps(verbose)


def test_next_names_only_commands_the_site_runs():
    from .hints import Facts, select

    staff = StaffReads(Site(versions=[current(stage="copywriting", status="draft", starRating=None, starRatedBy=None)]))
    full = run_command(EDITOR, "stories procedure show", {"lineageId": "x"}, staff=staff)
    runnable = lambda verb: verb.words in staff.available_commands   # noqa: E731 - what this site runs, as the hosted tools ask
    hints = select(Facts("stories procedure show", {"lineageId": "x"}, result=full, surface="mcp", runnable=runnable))
    assert "suggest" not in full and any(hint["command"].startswith("papyrus stories set-rating") for hint in hints)
    staff.available_commands = frozenset(staff.available_commands - {"stories save-revision", "stories set-rating"})
    trimmed = run_command(EDITOR, "stories procedure show", {"lineageId": "x"}, staff=staff)
    hints = select(Facts("stories procedure show", {"lineageId": "x"}, result=trimmed, surface="mcp", runnable=runnable))
    assert not [hint for hint in hints if " stories save-revision " in hint.get("command", "") or " stories set-rating " in hint.get("command", "")]
    assert {step["key"]: step["command"] for step in trimmed["procedure"]["steps"]}["draft"] is None
    assert {step["key"]: step["command"] for step in full["procedure"]["steps"]}["draft"] == "stories save-revision"
    for step in trimmed["procedure"]["steps"]:
        assert step["command"] is None or step["command"] in staff.available_commands


def test_next_reports_an_unrated_story_as_not_rated():
    steps = run_command(EDITOR, "stories procedure show", {"lineageId": "x"}, staff=StaffReads(Site(versions=[current(starRating=None, starRatedBy=None)])))["procedure"]["steps"]
    assert {step["key"]: step["state"] for step in steps}["rated"] == "not_done"


# PPY-f8ebe1

def test_tools_raise_distinct_errors_that_name_the_record_or_the_field():
    staff = StaffReads(Site())
    with pytest.raises(NotFound) as missing:
        run_command(EDITOR, "stories show", {"lineageId": "does-not-exist-123"}, staff=staff)
    assert missing.value.code == "not_found" and "'does-not-exist-123' was not found" in missing.value.message
    for words in ("stories versions list", "stories procedure show"):
        with pytest.raises(NotFound):
            run_command(EDITOR, words, {"lineageId": "gone"}, staff=staff)
    with pytest.raises(InvalidArgument) as bad:
        run_command(EDITOR, "stories search", {"query": "x", "limit": 500}, staff=staff)
    assert bad.value.field == "limit" and "limit" in bad.value.message and "1 to 100" in bad.value.message
    with pytest.raises(InvalidArgument) as unknown:
        run_command(EDITOR, "stories show", {"lineageId": "x", "slug": "y"}, staff=staff)
    assert unknown.value.field == "slug"
    with pytest.raises(InvalidArgument) as absent:
        run_command(EDITOR, "stories show", {}, staff=staff)
    assert absent.value.field == "lineageId"
    with pytest.raises(StaleRevision, match="stale_revision"):
        run_command(EDITOR, "stories set-rating", {"lineageId": "x", "stars": 4, "expectedCurrentVersionId": "old", "expectedRevision": '["a",null]'},
                  staff=StaffReads(Site(versions=[current()])))
    with pytest.raises(InvalidArgument) as revision:
        run_command(EDITOR, "stories set-rating", {"lineageId": "x", "stars": 4, "expectedCurrentVersionId": "x-v3", "expectedRevision": "not json"}, staff=StaffReads(Site(versions=[current()])))
    assert revision.value.field == "expectedRevision"
    with pytest.raises(ToolForbidden):
        call_tool(Principal("reader", "r", site_subject="s"), "papyrus", {"argv": ["stories", "show", "x"]}, staff=staff)


def test_a_long_or_multiline_argument_is_shortened_in_the_message():
    with pytest.raises(NotFound) as missing:
        run_command(EDITOR, "stories show", {"lineageId": "a\n" + "b" * 500}, staff=StaffReads(Site()))
    assert "\n" not in missing.value.message and len(missing.value.message) < 150


# PPY-cda09c: a search never scans, so it has no time budget to run out of

def test_search_with_no_match_returns_empty_cleanly():
    result = search(Site([story(n) for n in range(1, 30)]), "no-such-phrase")
    assert result["stories"] == [] and result["nextToken"] is None and result["total"] == 0


# PPY-54a87e: translations are hidden unless a language is asked for

def translated_site():
    return Site([story(1, title="Original", language="en"),
                 story(2, title="Original es", language="es-419", sourceLineageId="s1"),
                 story(3, title="Original zh", language="zh-Hans", sourceLineageId="s1")])


def test_search_returns_only_originals_by_default():
    assert [s["lineageId"] for s in search(translated_site(), "original")["stories"]] == ["s1"]


def test_search_by_language_code_returns_only_that_language_and_names_it():
    hits = search(translated_site(), "original", language="es-419")["stories"]
    assert [(s["lineageId"], s["language"]) for s in hits] == [("s2", "es-419")]
    assert [s["lineageId"] for s in search(translated_site(), "original", language="en")["stories"]] == ["s1"]


def test_search_with_all_returns_originals_and_translations():
    assert {s["lineageId"] for s in search(translated_site(), "original", language="all")["stories"]} == {"s1", "s2", "s3"}


def test_search_refuses_a_blank_language():
    with pytest.raises(InvalidArgument):
        search(translated_site(), "original", language=" ")


# PPY-f02343: Reference reads carry what the write tools need

def reference(n, **fields):
    return {"id": f"r{n}-v2", "lineageId": f"r{n}", "versionNumber": 2, "versionState": "current", "title": f"Reference {n}", "sourceUri": f"https://Example.org/{n}",
            "curationStatus": "pending", "starRating": 3, "updatedAt": f"2026-12-01T00:{n:02d}:00.000Z", "predictedAcceptProbability": 0.7,
            "predictionDecidedAt": "2026-12-01T00:00:00.000Z", "tenantId": "account", **fields}


class ReferenceTable:
    """The current Reference rows the show tool reads."""

    tenant_id = "account"

    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def graphql(self, query, variables):
        self.queries.append(query)
        assert "CurrentReference" in query
        return {"listReferencesByLineageAndVersion": {"items": [r for r in self.rows if r["lineageId"] == variables["lineageId"]], "nextToken": None}}

    def primary_language(self):
        return "en"


def references_staff(table, rows):
    from .search_document.fakes import reference_row

    entries = [reference_entry(reference_row(r["lineageId"], title=r["title"], sourceUri=r["sourceUri"], curationStatus=r["curationStatus"], starRating=r["starRating"],
                                             predictedAcceptProbability=r["predictedAcceptProbability"], updatedAt=r["updatedAt"], tenantId=r["tenantId"]), text="") for r in rows]
    staff = document_staff(Site(), entries)
    staff.client, staff.single_publication = table, True
    return staff


def references(table, **arguments):
    return run_command(EDITOR, "references search", {"query": "x", **arguments}, staff=references_staff(table, table.rows))


def test_reference_get_and_search_carry_ids_revision_and_prediction():
    table = ReferenceTable([reference(1) | {"curationNeighbours": '{"available":true}'}])
    shown = run_command(EDITOR, "references show", {"lineageId": "r1"}, staff=StaffReads(table, single_publication=True))["reference"]
    hit = references(table, query="reference")["references"][0]
    assert "neighbours" not in hit and "curationNeighbours" not in hit
    assert (shown["id"], shown["updatedAt"], shown["revision"]) == ("r1-v2", "2026-12-01T00:01:00.000Z", "2026-12-01T00:01:00.000Z")
    assert (shown["starRating"], shown["curationStatus"], shown["predictedAcceptProbability"]) == (3, "pending", 0.7)
    assert (hit["lineageId"], hit["updatedAt"], hit["starRating"], hit["status"], hit["prediction"]) == ("r1", "2026-12-01T00:01:00.000Z", 3, "pending", 0.7)
    assert all("predictedAcceptProbability" in query and "sourceUri" in query for query in table.queries)


def test_reference_search_matches_any_case_in_title_and_address():
    rows = [reference(n, title=f"Other {n}") for n in range(1, 9)]
    rows[6]["title"] = "The ZEBRA Report"
    rows[7]["sourceUri"] = "https://zebra.example/x"
    result = references(ReferenceTable(rows), query="zebra", sort="recent")
    assert sorted(r["lineageId"] for r in result["references"]) == ["r7", "r8"] and result["nextToken"] is None


def test_reference_search_pages_with_a_token():
    rows = [reference(n, title=f"Match {n}") for n in range(1, 6)]
    table = ReferenceTable(rows)
    first = references(table, query="match", limit=2)
    second = references(table, query="match", limit=2, nextToken=first["nextToken"])
    third = references(table, query="match", limit=2, nextToken=second["nextToken"])
    assert sorted(r["lineageId"] for r in first["references"] + second["references"] + third["references"]) == ["r1", "r2", "r3", "r4", "r5"]
    assert third["nextToken"] is None


def test_reference_search_refuses_a_shared_backend():
    rows = [reference(1, title="Zebra")]
    staff = references_staff(ReferenceTable(rows), rows)
    staff.single_publication = False
    with pytest.raises(ToolForbidden):
        run_command(EDITOR, "references search", {"query": "zebra"}, staff=staff)


def test_reference_show_help_names_the_write_arguments():
    from .command_registry import VERBS_BY_ROUTE
    verb = VERBS_BY_ROUTE["references:show"][0]
    assert "version-id" in verb.help and "revision" in verb.help


@pytest.fixture(autouse=True)
def default_procedure(monkeypatch):
    """A fake site saved no procedure of its own, so the default list applies (the procedure read is exercised in the behave specs)."""
    from . import newsroom_process

    monkeypatch.setattr(newsroom_process, "procedure_of", lambda client: newsroom_process.DEFAULT_PROCEDURE)
