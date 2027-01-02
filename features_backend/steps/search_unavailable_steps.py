"""Steps for features_backend/search/search-unavailable.feature: search on a site with no search document bucket, through the papyrus tool (PPY-27f8fb)."""
from __future__ import annotations

from behave import given, then, when

from features_backend.fixtures.tool_session import call_tool as call_unified_tool
from papyrus_content.command_runner import Principal, StaffReads
from papyrus_content.hosted_commands import hosted_commands
from papyrus_content.list_index_fakes import IndexOnlyClient

EDITOR = Principal("staff", "editor", is_agent=True)


def _ask(context, command, groups=("editor",)):
    context.staff.groups = frozenset(groups)
    try:
        return call_unified_tool(EDITOR, "papyrus", {"command": command}, staff=context.staff)
    except Exception as error:   # the hosted handler turns a tool error into its envelope; here the error carries the same code and message
        return {"error": {"code": getattr(error, "code", type(error).__name__), "message": str(error)}}


@given("a site with no search document bucket")
def _(context):
    staff = StaffReads(IndexOnlyClient({}), single_publication=True)
    staff.search_store, staff.search_document_not_wired, staff.site_names = None, True, frozenset({"x"})
    staff.available_commands = hosted_commands({"PAPYRUS_SEARCH_DOCUMENT_BUCKET": ""}, tenant=None, single_publication=True)
    context.staff, context.answers = staff, []


@when('an editor searches the Stories for "{word}" through the papyrus tool')
def _(context, word):
    context.answers.append(_ask(context, f"stories search {word}"))


@when('an editor searches the References for "{word}" through the papyrus tool')
def _(context, word):
    context.answers.append(_ask(context, f"references search {word}"))


@then("both searches fail as unavailable and name papyrus system search-document rebuild")
def _(context):
    for answer in context.answers:
        error = answer["error"]
        assert error["code"] == "unavailable" and "papyrus system search-document rebuild" in error["message"], answer


@then("the help still lists stories search and references search")
def _(context):
    for group, verb in (("stories", "search"), ("references", "search")):
        help_text = str(_ask(context, group))
        assert verb in help_text, help_text[:400]


@when('a reader searches the Stories for "{word}" through the papyrus tool')
def _(context, word):
    context.answers = [_ask(context, f"stories search {word}", groups=("reader",))]


@then("the search is refused, saying finding Stories is for editors and admins")
def _(context):
    assert "editors and admins" in str(context.answers[0]), context.answers[0]
