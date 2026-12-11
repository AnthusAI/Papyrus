"""Steps for features_backend/search/list-from-indexes.feature: the lists through the papyrus tool on a site with no search document (PPY-27f8fb)."""
from __future__ import annotations

import os

from behave import given, then, when

from features_backend.fixtures.tool_session import call_tool as call_unified_tool
from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads
from papyrus_content.hosted_commands import hosted_commands
from papyrus_content.list_index_fakes import IndexOnlyClient, TrapSearchDocument
from papyrus_content.story_reference_list_test import reference, story

EDITOR = Principal("staff", "editor", is_agent=True)
CORPUS = "knowledge-corpus-site"


def _site(context, partitions):
    staff = StaffReads(IndexOnlyClient(partitions, CORPUS), single_publication=True)
    staff.search_store, staff.groups, staff.site_names = TrapSearchDocument(), frozenset({"editor"}), frozenset({"x"})
    staff.available_commands = hosted_commands({"PAPYRUS_SEARCH_DOCUMENT_BUCKET": ""}, tenant=None, single_publication=True)
    context.staff = staff


def _ask(context, command):
    return call_unified_tool(EDITOR, "papyrus", {"command": command}, staff=context.staff)


@given("a site with no search document and three current Stories and a page")
def _(context):
    rows = [story("newest", "2026-12-03T00:00:00.000Z"), story("middle", "2026-12-02T00:00:00.000Z"), story("oldest", "2026-12-01T00:00:00.000Z"),
            story("a-page", "2026-11-01T00:00:00.000Z", type="page")]
    _site(context, {("itemsByVersionStateForList", "current"): rows})


@when("an editor lists the Stories through the papyrus tool")
def _(context):
    context.answer = _ask(context, "stories list")["result"]


@when("a signed-in editor lists the Stories from the papyrus command line")
def _(context):
    context.staff.groups = None   # the command line carries no groups; the data API's access rules decide
    context.answer = _ask(context, "stories list")["result"]


@then('the listed Stories are in the order "{names}"')
def _(context, names):
    assert [row["lineageId"] for row in context.answer["stories"]] == names.split(", "), context.answer


@then("only the version-state index was read and the search document was never touched")
def _(context):
    assert [call[0] for call in context.staff.client.index_calls] == ["itemsByVersionStateForList"] and context.staff.client.other_calls == []


@given("a site with no search document and five Stories in the reporting stage")
def _(context):
    _site(context, {("itemsByStageForList", "reporting"): [story(f"s{n}", f"2026-12-0{9 - n}T00:00:00.000Z", stage="reporting") for n in range(5)]})


@when('an editor lists the Stories in the "{stage}" stage two at a time through the papyrus tool')
def _(context, stage):
    context.pages, token = [], None
    while True:
        command = f"stories list --stage {stage} --limit 2" + (f" --next-token {token}" if token else "")
        answer = _ask(context, command)["result"]
        context.pages.append(", ".join(row["lineageId"] for row in answer["stories"]))
        token = answer["nextToken"]
        if not token:
            return


@then('the pages hold "{first}" then "{second}" then "{third}"')
def _(context, first, second, third):
    assert context.pages == [first, second, third], context.pages


@given("a site with no search document and two References and a predicted pending Reference")
def _(context):
    _site(context, {("referencesByNewsroomFeedForList", "references"): [reference("arrived-last", "2026-12-02T00:00:00.000Z"), reference("arrived-first", "2026-12-01T00:00:00.000Z")],
                    ("referencesByFeedStateAndPredictionForList", f"{CORPUS}#unrated"): [reference("likely", "2026-12-02T00:00:00.000Z", predictedAcceptProbability=0.9)]})


@when("an editor lists the References through the papyrus tool")
def _(context):
    context.answer = _ask(context, "references list")["result"]


@when("an editor lists the References sorted by prediction through the papyrus tool")
def _(context):
    context.answer = _ask(context, "references list --sort prediction")["result"]


@then('the listed References are in the order "{names}"')
def _(context, names):
    assert [row["lineageId"] for row in context.answer["references"]] == names.split(", "), context.answer


@then("only the reference indexes were read and the search document was never touched")
def _(context):
    assert [call[0] for call in context.staff.client.index_calls] == ["referencesByNewsroomFeedForList", "referencesByFeedStateAndPredictionForList"]
    assert {call[0] for call in context.staff.client.other_calls} == {"list_by_index"}


@when("an editor lists the Stories in a section through the papyrus tool")
def _(context):
    context.refusal = None
    try:
        context.answer = _ask(context, "stories list --section local")
    except Exception as error:
        context.refusal = error
        context.answer = None


@then("the tool refuses the section filter and points to papyrus stories search")
def _(context):
    message = str(context.refusal) if context.refusal else str(context.answer)
    assert "section" in message and "papyrus stories search" in message, message
    assert context.staff.client.index_calls == []


@given("a site with no search document and Stories with pages among them")
def _(context):
    rows = [story("a", "2026-12-05T00:00:00.000Z"), story("p1", "2026-12-04T00:00:00.000Z", type="page"), story("p2", "2026-12-03T00:00:00.000Z", type="page"),
            story("b", "2026-12-02T00:00:00.000Z"), story("c", "2026-12-01T00:00:00.000Z"), story("d", "2026-11-30T00:00:00.000Z")]
    _site(context, {("itemsByVersionStateForList", "current"): rows})


@when("an editor lists the Stories three at a time through the papyrus tool")
def _(context):
    first = _ask(context, "stories list --limit 3")["result"]
    context.pages = [first, _ask(context, f"stories list --limit 3 --next-token {first['nextToken']}")["result"]]


@then('the first page holds "{first}" and the next page holds "{second}"')
def _(context, first, second):
    assert [[row["lineageId"] for row in page["stories"]] for page in context.pages] == [first.split(", "), second.split(", ")], context.pages


@given("a site in New York at 10 PM on 10 December with a Reference from that afternoon and one from the day before")
def _(context):
    from datetime import datetime, timezone
    from unittest import mock

    from papyrus_content import story_reference_list

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 11, 3, 0, tzinfo=timezone.utc)   # 10 PM in New York, already 11 December in UTC

    patch = mock.patch.object(story_reference_list, "datetime", Clock)
    patch.start()
    context.add_cleanup(patch.stop)
    rows = [reference("afternoon", "2026-12-10T20:00:00.000Z"), reference("day-before", "2026-12-10T04:00:00.000Z")]
    staff = StaffReads(IndexOnlyClient({("referencesByNewsroomFeedForList", "references"): rows}, CORPUS, time_zone="America/New_York"), single_publication=True)
    staff.available_commands = hosted_commands({"PAPYRUS_SEARCH_DOCUMENT_BUCKET": ""}, tenant=None, single_publication=True)
    staff.site_names = frozenset({"x"})
    context.staff = staff


@when("a signed-in editor lists the References since today from the papyrus command line with no local time zone")
def _(context):
    os.environ.pop("PAPYRUS_PUBLICATION_TIME_ZONE", None)
    assert context.staff.groups is None   # the command line carries no groups
    context.answer = _ask(context, "references list --since today")["result"]


@when("the list indexes are compared with the data schema")
def _(context):
    import re
    from pathlib import Path

    from papyrus_content.graphql_authoring import LIST_INDEX_DEFINITIONS

    schema = (Path(__file__).resolve().parents[2] / "amplify" / "data" / "resource.ts").read_text()
    declared = {field: sort for sort, field in re.findall(r'\.sortKeys\(\["(\w+)"\]\)\.queryField\("(\w+)"\)', schema)}
    context.sort_keys = {name: (definition["sortKey"], declared.get(definition["field"])) for name, definition in LIST_INDEX_DEFINITIONS.items()}


@then("each list bounds the sort key the schema declares for its query field")
def _(context):
    mismatched = {name: keys for name, keys in context.sort_keys.items() if keys[0] != keys[1]}
    assert context.sort_keys and not mismatched, mismatched


@then("a References list in one status since a date bounds the time its status last changed")
def _(context):
    from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient

    sent = []
    client = PapyrusGraphQLAuthoringClient.__new__(PapyrusGraphQLAuthoringClient)
    client.tenant_id = None
    client.graphql = lambda query, variables=None: sent.append(query) or {}
    client.index_page_newest_first("referencesByCurationStatusKeyForList", f"{CORPUS}#accepted", limit=5, sort_at_least="2026-12-08T00:00:00.000Z")
    assert "curationStatusKey: $curationStatusKey, curationStatusUpdatedAt: $sortBound" in sent[0], sent[0]
