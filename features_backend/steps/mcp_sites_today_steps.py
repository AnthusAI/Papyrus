"""Steps for features_backend/mcp/mcp-sites-and-today.feature. The connection steps are those of mcp-unified-tools.feature."""
import base64
import json

from behave import given, then, when

from papyrus_content.mcp_tools import StaffReads

OVERVIEW = {
    "state": "ready", "day": "2026-12-07", "timeZone": "UTC", "rows": [
        {"title": "Editing", "runs": [{"runId": "run-1"}]}], "totals": {"runs": 1},
}


def token(groups):
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'cognito:groups': groups})}.signature"


def ask(context, tool, **arguments):
    principal = {"kind": "staff", "subject": "editor", "idToken": getattr(context, "token", "token")}
    context.result = context.handler.handler({"operation": "call", "principal": principal, "name": tool, "arguments": arguments}, None)
    context.answer = context.result["structuredContent"]


@given('the editor\'s sign-in carries the group "{group}"')
def carries_group(context, group):
    context.token = token([group])


@given("the site answers Today with one responsibility that ran")
def answers_today(context):
    context.add_cleanup(lambda: delattr(StaffReads, "today"))   # the handler is StaffNavigation's again
    StaffReads.today = lambda self, principal, runs=False, **arguments: OVERVIEW if runs else {**OVERVIEW, "rows": [{"title": "Editing"}]}


@when('the editor runs "{command}" on papyrus')
def run_on_papyrus(context, command):
    ask(context, "papyrus", command=command)


@then('the answer lists one site with the domain "{domain}" and the role "{role}"')
def one_site(context, domain, role):
    result = context.answer["result"]
    assert result["count"] == 1 and result["sites"][0]["domain"] == domain and result["sites"][0]["role"] == role and result["sites"][0]["default"] is True, result


@then('the answer is Today for the day "{day}" with its runs listed')
def today_with_runs(context, day):
    result = context.answer["result"]
    assert result["day"] == day and result["rows"][0]["runs"] == [{"runId": "run-1"}], result


@then("the same command without --runs leaves the runs out")
def today_without_runs(context):
    ask(context, "papyrus", command="today")
    assert context.answer["result"]["rows"] == [{"title": "Editing"}], context.answer


@then("no tool is named sites_list or today_show")
def no_named_tools(context):
    assert not {"sites_list", "today_show"} & set(context.tools)


@then("asking for sites_list by name is refused")
def named_refused(context):
    ask(context, "sites_list")
    assert context.result["isError"] and context.answer["code"] == "forbidden", context.answer
