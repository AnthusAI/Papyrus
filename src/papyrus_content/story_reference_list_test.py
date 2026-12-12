import pytest

from features_backend.fixtures.tool_session import call_tool
from .command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from .hosted_commands import hosted_commands
from .list_index_fakes import IndexOnlyClient, TrapSearchDocument

EDITOR = Principal("staff", "someone", is_agent=True)


def story(lineage, updated, **fields):
    return {"id": f"{lineage}-v1", "lineageId": lineage, "versionState": "current", "type": "article", "stage": "published", "status": "published", "title": lineage,
            "updatedAt": updated, "publishedAt": updated, **fields}


def reference(lineage, arrived, **fields):
    return {"id": f"{lineage}-v1", "lineageId": lineage, "versionState": "current", "title": lineage, "curationStatus": "pending", "feedArrivalAt": arrived, "updatedAt": arrived,
            "sourceUri": f"https://example.org/{lineage}", **fields}


def site(partitions, groups=("editor",)):
    staff = StaffReads(IndexOnlyClient(partitions), single_publication=True)
    staff.search_store, staff.groups = TrapSearchDocument(), frozenset(groups)
    staff.available_commands = hosted_commands({"PAPYRUS_SEARCH_DOCUMENT_BUCKET": ""}, tenant=None, single_publication=True)
    staff.site_names = frozenset({"x"})
    return staff


def test_stories_list_reads_only_the_version_state_index_and_never_the_search_document():
    staff = site({("itemsByVersionStateForList", "current"): [story("b", "2026-12-02T00:00:00.000Z"), story("a", "2026-12-01T00:00:00.000Z"), story("page", "2026-11-01T00:00:00.000Z", type="page")]})
    answer = call_tool(EDITOR, "papyrus", {"command": "stories list"}, staff=staff)["result"]
    assert [row["lineageId"] for row in answer["stories"]] == ["b", "a"] and answer["sort"] == "recent"
    assert [call[0] for call in staff.client.index_calls] == ["itemsByVersionStateForList"] and staff.client.other_calls == []


def test_stories_list_reads_the_stage_index_and_the_type_status_index_and_pages_with_the_cursor():
    rows = [story(f"s{n}", f"2026-12-0{9 - n}T00:00:00.000Z") for n in range(5)]
    staff = site({("itemsByStageForList", "reporting"): rows, ("itemsByTypeStatusForList", "article#published"): rows})
    first = run_command(EDITOR, "stories list", {"stage": "reporting", "limit": 2}, staff=staff)
    second = run_command(EDITOR, "stories list", {"stage": "reporting", "limit": 2, "nextToken": first["nextToken"]}, staff=staff)
    assert [row["lineageId"] for row in first["stories"] + second["stories"]] == ["s0", "s1", "s2", "s3"]
    typed = run_command(EDITOR, "stories list", {"type": "article", "status": "published", "since": "2026-12-01"}, staff=staff)
    assert typed["index"] == "itemsByTypeStatusForList" and staff.client.index_calls[-1][1:] == ("article#published", 20, None, "2026-12-01T00:00:00.000Z")


def test_a_story_filter_no_index_serves_is_refused_and_points_to_search():
    staff = site({})
    for arguments in ({"stage": "reporting", "status": "draft"}, {"type": "article"}, {"status": "draft"}):
        with pytest.raises(InvalidArgument, match="search"):
            run_command(EDITOR, "stories list", arguments, staff=staff)
    assert staff.client.index_calls == []


def test_references_list_reads_the_feed_status_and_prediction_indexes_and_never_the_search_document():
    feed, corpus = "references", "knowledge-corpus-site"
    staff = site({("referencesByNewsroomFeedForList", feed): [reference("new", "2026-12-02T00:00:00.000Z"), reference("old", "2026-12-01T00:00:00.000Z", versionState="superseded")],
                  ("referencesByCurationStatusKeyForList", f"{corpus}#accepted"): [reference("yes", "2026-12-02T00:00:00.000Z", curationStatus="accepted")],
                  ("referencesByFeedStateAndPredictionForList", f"{corpus}#unrated"): [reference("likely", "2026-12-02T00:00:00.000Z", predictedAcceptProbability=0.9)]})
    assert [row["lineageId"] for row in run_command(EDITOR, "references list", {}, staff=staff)["references"]] == ["new"]
    assert [row["lineageId"] for row in run_command(EDITOR, "references list", {"status": "accepted"}, staff=staff)["references"]] == ["yes"]
    answer = run_command(EDITOR, "references list", {"sort": "prediction"}, staff=staff)
    assert [(row["lineageId"], row["prediction"]) for row in answer["references"]] == [("likely", 0.9)]
    assert [call[0] for call in staff.client.index_calls] == ["referencesByNewsroomFeedForList", "referencesByCurationStatusKeyForList", "referencesByFeedStateAndPredictionForList"]


def test_a_reference_filter_no_index_serves_is_refused_and_a_list_is_for_editors():
    staff = site({})
    with pytest.raises(InvalidArgument, match="search"):
        run_command(EDITOR, "references list", {"sort": "prediction", "status": "accepted"}, staff=staff)
    with pytest.raises(InvalidArgument, match="search"):
        run_command(EDITOR, "references list", {"sort": "prediction", "since": "7d"}, staff=staff)
    with pytest.raises(ToolForbidden, match="editors and admins"):
        run_command(EDITOR, "stories list", {}, staff=site({}, groups=("reader",)))


def test_the_list_queries_are_index_queries_never_a_scan():
    from .graphql_authoring import LIST_INDEX_DEFINITIONS as INDEX_DEFINITIONS

    for name in ("itemsByVersionStateForList", "itemsByStageForList", "itemsByTypeStatusForList", "referencesByNewsroomFeedForList", "referencesByCurationStatusKeyForList",
                 "referencesByFeedStateAndPredictionForList"):
        definition = INDEX_DEFINITIONS[name]
        assert definition["field"].startswith(("listItemsBy", "listReferencesBy")) and definition["partitionKey"] and definition["sortKey"]


def test_the_client_sends_one_newest_first_key_condition_query_and_returns_the_cursor():
    from .graphql_authoring import PapyrusGraphQLAuthoringClient

    sent = []
    client = PapyrusGraphQLAuthoringClient.__new__(PapyrusGraphQLAuthoringClient)
    client.tenant_id = None
    client.graphql = lambda query, variables=None: sent.append((query, variables)) or {"listItemsByVersionStateAndUpdatedAt": {"items": [{"lineageId": "a"}, None], "nextToken": "next"}}
    rows, token = client.index_page_newest_first("itemsByVersionStateForList", "current", limit=5, next_token="cursor", sort_at_least="2026-12-01T00:00:00.000Z")
    assert rows == [{"lineageId": "a"}] and token == "next" and len(sent) == 1
    query, variables = sent[0]
    assert "listItemsByVersionStateAndUpdatedAt(versionState: $versionState, updatedAt: $sortBound, sortDirection: DESC" in query
    assert variables == {"versionState": "current", "limit": 5, "nextToken": "cursor", "sortBound": {"ge": "2026-12-01T00:00:00.000Z"}}


def test_a_status_list_since_a_date_bounds_the_status_change_time_the_index_sorts_by():
    from .graphql_authoring import PapyrusGraphQLAuthoringClient

    sent = []
    client = PapyrusGraphQLAuthoringClient.__new__(PapyrusGraphQLAuthoringClient)
    client.tenant_id = None
    client.graphql = lambda query, variables=None: sent.append(query) or {}
    client.index_page_newest_first("referencesByCurationStatusKeyForList", "corpus#accepted", limit=5, sort_at_least="2026-12-08T00:00:00.000Z")
    assert "listReferencesByCurationStatusKeyAndUpdatedAt(curationStatusKey: $curationStatusKey, curationStatusUpdatedAt: $sortBound" in sent[0]

def _evening(monkeypatch):
    """A clock at 10 PM on 10 December in New York, already 11 December in UTC."""
    from datetime import datetime, timezone
    from . import story_reference_list

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 11, 3, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(story_reference_list, "datetime", Clock)


def test_since_today_is_the_start_of_the_day_in_the_zone_papyrus_today_uses(monkeypatch):
    from . import story_reference_list

    _evening(monkeypatch)
    assert story_reference_list._since_value("today", "America/New_York") == "2026-12-10T05:00:00.000Z"
    assert story_reference_list._since_value("Today") == "2026-12-11T00:00:00.000Z"


def test_the_hosted_path_reads_the_zone_from_its_environment_and_the_command_line_asks_the_site(monkeypatch):
    from . import story_reference_list

    monkeypatch.setenv("PAPYRUS_PUBLICATION_TIME_ZONE", "America/New_York")
    asked = IndexOnlyClient({}, time_zone="Europe/London")
    assert story_reference_list.list_time_zone(asked, "today", hosted=True) == "America/New_York"
    assert asked.other_calls == []
    monkeypatch.delenv("PAPYRUS_PUBLICATION_TIME_ZONE")
    assert story_reference_list.list_time_zone(asked, "today", hosted=False) == "Europe/London"
    assert asked.other_calls == [("graphql", "schedule_settings")]
    assert story_reference_list.list_time_zone(asked, "7d", hosted=False) is None   # no ask unless the list says today
    assert len(asked.other_calls) == 1
    assert story_reference_list.list_time_zone(IndexOnlyClient({}), "today", hosted=False) is None   # a site that names no zone: the hosted default


def test_the_command_line_lists_since_today_in_the_sites_day_with_no_local_zone(monkeypatch):
    monkeypatch.delenv("PAPYRUS_PUBLICATION_TIME_ZONE", raising=False)
    _evening(monkeypatch)
    rows = {("referencesByNewsroomFeedForList", "references"): [reference("evening", "2026-12-11T01:00:00.000Z"), reference("afternoon", "2026-12-10T20:00:00.000Z"),
                                                       reference("yesterday", "2026-12-10T04:00:00.000Z")]}
    staff = StaffReads(IndexOnlyClient(rows, time_zone="America/New_York"), single_publication=True)
    assert staff.groups is None
    listed = run_command(EDITOR, "references list", {"since": "today"}, staff=staff)["references"]
    assert [row["lineageId"] for row in listed] == ["evening", "afternoon"]


def test_the_command_line_has_no_groups_and_lists_without_the_hosted_staff_check():
    """The command line leaves ``groups`` unset (None): the data API's own access rules decide, so a signed-in editor is not refused (PPY-27f8fb)."""
    rows = {("itemsByVersionStateForList", "current"): [story("b", "2026-12-02T00:00:00.000Z")],
            ("referencesByNewsroomFeedForList", None): []}
    staff = StaffReads(IndexOnlyClient(rows), single_publication=True)
    assert staff.groups is None
    assert [row["lineageId"] for row in run_command(EDITOR, "stories list", {}, staff=staff)["stories"]] == ["b"]


def test_a_page_is_filled_to_the_limit_past_rows_the_list_drops():
    rows = [story("a", "2026-12-05T00:00:00.000Z"), story("p1", "2026-12-04T00:00:00.000Z", type="page"), story("p2", "2026-12-03T00:00:00.000Z", type="page"),
            story("b", "2026-12-02T00:00:00.000Z"), story("c", "2026-12-01T00:00:00.000Z"), story("d", "2026-11-30T00:00:00.000Z")]
    staff = site({("itemsByVersionStateForList", "current"): rows})
    first = run_command(EDITOR, "stories list", {"limit": 3}, staff=staff)
    assert [row["lineageId"] for row in first["stories"]] == ["a", "b", "c"]
    assert [call[2] for call in staff.client.index_calls] == [3, 2]   # each read asks only for the rows still missing
    second = run_command(EDITOR, "stories list", {"limit": 3, "nextToken": first["nextToken"]}, staff=staff)
    assert [row["lineageId"] for row in second["stories"]] == ["d"] and second["nextToken"] is None


def test_a_list_footer_counts_the_rows_shown_and_search_counts_every_match():
    from .grammar.search_verbs import _footer

    assert _footer({"stories": [], "nextToken": "t"}, 3) == "3 shown; more: add --next-token t"
    assert _footer({"total": 9}, 3) == "total 9"
