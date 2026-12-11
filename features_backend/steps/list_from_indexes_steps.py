"""Steps for features_backend/search/list-from-indexes.feature: the lists through the papyrus tool on a site with no search document (PPY-27f8fb)."""
from __future__ import annotations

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
