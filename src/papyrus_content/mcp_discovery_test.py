import json
from datetime import datetime, timedelta, timezone

import pytest

from . import mcp_discovery
from features_backend.fixtures.tool_session import call_tool
from .command_runner import InvalidArgument, Principal, SearchNotBuilt, StaffReads, ToolForbidden, run_command
from .search_document import store
from .search_document.entries import reference_entry, story_entry
from .search_document.fakes import FakeS3, reference_row, story_row
from .search_document.query import discover

NOW = datetime.now(timezone.utc)
EDITOR = Principal("staff", "someone", is_agent=True)


def ago(days: float) -> str:
    return (NOW - timedelta(days=days)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Client:
    tenant_id = None
    endpoint = "https://site.example/graphql"

    def __init__(self, sections=None):
        self.sections = sections or {}

    def primary_language(self):
        return "en"

    def get_record(self, model, record_id):
        return self.sections.get(record_id) if model == "NewsroomSection" else None


def document(stories=(), references=()):
    s3 = FakeS3()
    writer = store.SearchDocumentWriter(s3, "b", sleep=lambda seconds: None)
    if stories:
        writer.apply("stories", [{"lineageId": e["lineageId"], "entry": e, "rowId": e["id"], "removeIfRowId": None} for e in stories])
    if references:
        writer.apply("references", [{"lineageId": e["lineageId"], "entry": e, "rowId": e["id"], "removeIfRowId": None} for e in references])
    writer.write_built_marker({"stories": len(stories), "references": len(references)})
    return store.SearchDocumentReader(s3, "b")


def staff(reader, groups=("editor",), **options):
    found = StaffReads(Client(**options), single_publication=True)
    found.search_store, found.groups = reader, frozenset(groups)
    return found


def story(lineage, days=1, **fields):
    return story_entry(story_row(lineage, publishedAt=ago(days), **fields))


def reference(lineage, days=1, **fields):
    return reference_entry(reference_row(lineage, feedArrivalAt=ago(days), **fields), text=fields.pop("text", ""))


def list_stories(found, **arguments):
    return run_command(EDITOR, "stories search", {"query": "title", **arguments}, staff=found)   # ranking, filters and the document's paging are `search` (PPY-27f8fb)


def test_list_defaults_to_originals_in_the_primary_language_without_spiked_or_retired():
    reader = document([story("orig", language="en"), story("blank"), story("translation", language="es-419", sourceLineageId="orig"), story("spiked", stage="spiked"),
                       story("retired", stage="retired"), story("spanish", language="es-419")])
    answer = list_stories(staff(reader))
    assert {row["lineageId"] for row in answer["stories"]} == {"orig", "blank"} and answer["total"] == 2
    assert answer["filters"]["language"] == "en" and answer["filters"]["originalsOnly"] is True and answer["sort"] == "quality"


def test_include_archived_and_language_all():
    reader = document([story("orig"), story("spiked", stage="spiked"), story("t", language="es-419", sourceLineageId="orig")])
    found = staff(reader)
    assert {row["lineageId"] for row in list_stories(found, includeArchived=True)["stories"]} == {"orig", "spiked"}
    assert {row["lineageId"] for row in list_stories(found, language="all")["stories"]} == {"orig", "t"}
    assert [row["lineageId"] for row in list_stories(found, language="ES-419")["stories"]] == ["t"]
    assert [row["lineageId"] for row in list_stories(found, stage="spiked")["stories"]] == ["spiked"]


def test_story_filters():
    reader = document([story("a", 2, type="post", starRating=4, status="Ready", section="sec-1"), story("b", 30, type="article", starRating=2, section="sec-2"),
                       story("c", 3, type="post", stage="reporting", section="sec-1")])
    found = staff(reader, sections={"local": {"id": "sec-1"}, "sec-1": {"id": "sec-1"}})
    lineages = lambda **arguments: sorted(row["lineageId"] for row in list_stories(found, **arguments)["stories"])
    assert lineages(type="post") == ["a", "c"] and lineages(stage="reporting") == ["c"] and lineages(status="ready") == ["a"]
    assert lineages(minStars=3) == ["a"] and lineages(minStars=2) == ["a", "b"] and lineages(since="7d") == ["a", "c"] and lineages(section="sec-1") == ["a", "c"]
    with pytest.raises(InvalidArgument, match="section"):
        list_stories(found, section="nowhere")


def test_reference_filters():
    reader = document(references=[reference("p", 1, predictedAcceptProbability=0.9), reference("q", 2, curationStatus="accepted", starRating=5, curationSectionId="sec-1"),
                                  reference("r", 40, curationStatus="rejected", predictedAcceptProbability=0.2)])
    found = staff(reader, sections={"sec-1": {"id": "sec-1"}})
    ask = lambda **arguments: sorted(row["lineageId"] for row in run_command(EDITOR, "references search", {"query": "title", **arguments}, staff=found)["references"])
    assert ask(status="pending") == ["p"] and ask(status="accepted") == ["q"] and ask(minStars=4) == ["q"] and ask(minPrediction=0.5) == ["p"]
    assert ask(since="7d") == ["p", "q"] and ask(section="sec-1") == ["q"] and ask(since="2020-01-01") == ["p", "q", "r"]


def test_every_row_carries_its_signals_and_no_text():
    reader = document([story("a", starRating=3, section="s", metadata='{"frontMatterYaml": "dek: Dek\\nblurb: Blurb"}')], [reference("r", predictedAcceptProbability=0.7, text="secret body words")])
    found = staff(reader)
    row = list_stories(found)["stories"][0]
    assert {"starRating", "stage", "status", "section", "type", "updatedAt", "publishedAt", "dek", "blurb", "prediction", "score"} <= set(row) and row["dek"] == "Dek"
    reference_row_ = run_command(EDITOR, "references search", {"query": "title"}, staff=found)["references"][0]
    assert {"starRating", "prediction", "predictionDecidedAt", "arrivedAt", "publishedAt", "status", "section", "type", "captureState", "sourceUri", "summary"} <= set(reference_row_)
    assert "secret" not in json.dumps(reference_row_) and "bodyMarkus" not in row and "textTokens" not in row and "fieldTokens" not in row


def test_search_needs_every_word_and_says_where_it_matched():
    reader = document([story("a", title="School board votes", bodyMarkus="The budget was tight."), story("b", title="Weather", bodyMarkus="School closings and a board game."),
                       story("c", title="School news", bodyMarkus="Nothing relevant.")])
    found = staff(reader)
    answer = list_stories(found, query="school board")
    assert {row["lineageId"]: row["matchedIn"] for row in answer["stories"]} == {"a": ["title"], "b": ["text"]}
    assert [row["lineageId"] for row in answer["stories"]][0] == "a"   # every word in the title ranks first
    assert [row["lineageId"] for row in list_stories(found, query="budget tight")["stories"]] == ["a"]
    assert [row["lineageId"] for row in list_stories(found, query="boa")["stories"]] == ["a", "b"]
    assert {row["lineageId"] for row in list_stories(found, query="scho")["stories"]} == {"a", "b", "c"}   # a prefix of three or more letters
    assert list_stories(found, query="zebra")["stories"] == []
    assert list_stories(found, query="the school")["stories"]   # a stop word is not searched for unless it is all there is
    with pytest.raises(InvalidArgument, match="at least one word"):
        list_stories(found, query="!!!")


def test_pages_are_never_empty_while_matches_remain():
    reader = document([story(f"s{n:02d}", days=n) for n in range(7)])
    found = staff(reader)
    seen, token, pages = [], None, 0
    while True:
        answer = list_stories(found, limit=3, **({"nextToken": token} if token else {}))
        assert answer["stories"], "an empty page while a token was offered"
        seen += [row["lineageId"] for row in answer["stories"]]
        pages += 1
        token = answer["nextToken"]
        if not token:
            break
    assert pages == 3 and len(seen) == len(set(seen)) == 7 and answer["total"] == 7


def test_next_token_is_bound_to_its_list():
    found = staff(document([story(f"s{n}", days=n) for n in range(5)]))
    token = list_stories(found, limit=2)["nextToken"]
    with pytest.raises(InvalidArgument, match="different list"):
        list_stories(found, limit=2, sort="recent", nextToken=token)
    with pytest.raises(InvalidArgument, match="nextToken"):
        list_stories(found, nextToken="garbage")


def test_since_takes_a_date_or_a_span():
    found = staff(document([story("new", 1), story("old", 20)]))
    assert [row["lineageId"] for row in list_stories(found, since="36h")["stories"]] == ["new"]
    assert {row["lineageId"] for row in list_stories(found, since="2w")["stories"]} == {"new"}
    assert len(list_stories(found, since="2020-01-01")["stories"]) == 2
    with pytest.raises(InvalidArgument, match="--since takes a date"):
        list_stories(found, since="last tuesday")


def test_an_unbuilt_document_is_reported():
    reader = store.SearchDocumentReader(FakeS3(), "b")
    with pytest.raises(SearchNotBuilt, match="papyrus system search-document rebuild --write") as caught:
        list_stories(staff(reader))
    assert caught.value.code == "unavailable"


def test_callers_outside_editor_and_admin_are_refused():
    reader = document([story("a")])
    for groups in ((), ("reader",), ("member",)):
        with pytest.raises(ToolForbidden, match="editors and admins"):
            list_stories(staff(reader, groups=groups))
    assert list_stories(staff(reader, groups=("admin",)))["total"] == 1
    assert list_stories(staff(reader, groups=("Editor",)))["total"] == 1
    operator = Principal("staff", "cli", is_operator=True)
    assert run_command(operator, "stories search", {"query": "title"}, staff=staff(reader, groups=()))["total"] == 1


def test_references_are_refused_on_a_shared_backend():
    found = staff(document(references=[reference("r")]))
    found.client.tenant_id, found.single_publication = "tenant", False
    with pytest.raises(ToolForbidden, match="tenant"):
        run_command(EDITOR, "references search", {"query": "title"}, staff=found)


def test_the_papyrus_tool_and_run_command_run_the_same_handler():
    from .command_grammar import parse_command, tokenize
    from .mcp_tools import list_tools

    found = staff(document([story("a", title="School board")], [reference("r", title="School board")]))
    found.site_names = frozenset({"x"})
    for words, command, key in (("stories search", "stories search school board", "stories"), ("references search", "references search school board", "references")):
        direct = run_command(EDITOR, words, parse_command(tokenize(command)).arguments, staff=found)
        through_the_tool = call_tool(EDITOR, "papyrus", {"command": command}, staff=found)["result"]
        assert direct[key] and direct == through_the_tool
    assert [tool["name"] for tool in list_tools(EDITOR, staff=found)] == ["papyrus", "papyrus_write"]


def test_the_primary_language_is_asked_once_in_ten_minutes():
    mcp_discovery._PRIMARY_LANGUAGE.clear()
    calls = []

    class Counting(Client):
        def primary_language(self):
            calls.append(1)
            return "fr"
    client, now = Counting(), [0.0]
    assert mcp_discovery.primary_language_of(client, clock=lambda: now[0]) == "fr"
    mcp_discovery.primary_language_of(client, clock=lambda: now[0])
    assert len(calls) == 1
    now[0] = 601.0
    mcp_discovery.primary_language_of(client, clock=lambda: now[0])
    assert len(calls) == 2


def test_discover_refuses_a_sort_the_kind_does_not_have():
    with pytest.raises(InvalidArgument, match="quality, recent, stars"):
        discover([], kind="stories", sort="prediction")


def test_a_hosted_search_on_a_site_with_no_document_bucket_says_it_is_not_built():
    found = staff(None)
    found.search_document_not_wired = True
    for command, arguments in (("stories search", {"query": "school"}), ("references search", {"query": "school"})):
        with pytest.raises(SearchNotBuilt, match="papyrus system search-document rebuild --write") as caught:
            run_command(EDITOR, command, arguments, staff=found)
        assert caught.value.code == "unavailable"
    unwired = staff(None, groups=())
    unwired.search_document_not_wired = True
    with pytest.raises(ToolForbidden, match="editors and admins"):
        run_command(EDITOR, "stories search", {"query": "school"}, staff=unwired)


def test_list_and_search_check_the_type_against_the_types_the_site_offers(tmp_path, monkeypatch):
    (tmp_path / "projection.json").write_text(json.dumps({"storyTypes": {"types": ["release", "article"]}}))
    monkeypatch.setenv("PAPYRUS_SITE_STATIC_DIR", str(tmp_path))
    staff = mcp_discovery.StaffDiscovery()
    for call in (lambda: staff.story_list(Principal("staff", "cli"), type="essay", status="published"), lambda: staff.story_search(Principal("staff", "cli"), query="q", type="essay")):
        with pytest.raises(InvalidArgument, match=r"not one of this site's Story types \(release, article\)"):
            call()
