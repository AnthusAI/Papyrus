"""Steps for features_backend/mcp/mcp-sites-and-today.feature. The connection steps are those of mcp-unified-tools.feature."""
from features_backend.fixtures.tool_session import connection_arguments
import base64
import json

from behave import given, then, when

from papyrus_content.command_runner import StaffReads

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
    context.result = context.handler.handler({"operation": "call", "principal": principal, "name": tool, "arguments": connection_arguments(arguments)}, None)
    context.answer = context.result["structuredContent"]


@given('the editor\'s sign-in carries the group "{group}"')
def carries_group(context, group):
    context.token = token([group])


@given("the site answers Today with one responsibility that ran")
def answers_today(context):
    context.add_cleanup(lambda: delattr(StaffReads, "today"))   # the handler is StaffNavigation's again
    StaffReads.today = lambda self, principal, runs=False, **arguments: OVERVIEW if runs else {**OVERVIEW, "rows": [{"title": "Editing"}]}


@given("the site's Today has {count:d} items that need attention")
def many_attention(context, count):
    overview = {"state": "ready", "day": "2026-12-07", "timeZone": "UTC", "rows": [], "totals": {"runs": 0},
                "attention": [{"id": f"item-{number}"} for number in range(count)]}
    client = context.handler.UserPoolClient
    original = client.graphql
    client.graphql = lambda self, query, variables=None: {"todayOverview": json.dumps(overview)}
    context.add_cleanup(lambda: setattr(client, "graphql", original))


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


@then("asking for sites_list by name is refused")
def named_refused(context):
    ask(context, "sites_list")
    assert context.result["isError"] and context.answer["code"] == "forbidden", context.answer


@then("Today lists {shown:d} items that need attention and says there are {total:d}")
def attention_page(context, shown, total):
    result = context.answer["result"]
    assert len(result["attention"]) == shown and result["attentionCount"] == total, result


@then("Today gives the token for the next page")
def attention_token(context):
    context.token_for_next_page = context.answer["result"]["attentionNextToken"]
    assert context.token_for_next_page == "10"


@then("the next page, read with that token and a limit of {limit:d}, lists the last {shown:d} and gives no token")
def attention_last_page(context, limit, shown):
    ask(context, "papyrus", command=f"today --attention-limit {limit} --attention-next-token {context.token_for_next_page}")
    result = context.answer["result"]
    assert len(result["attention"]) == shown and result["attention"][0]["id"] == "item-10" and "attentionNextToken" not in result, result
