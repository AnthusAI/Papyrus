import boto3
from behave import given, then, when
from moto import mock_aws

from papyrus_content.monitor_settings import Caller, Roster, handle
from papyrus_content.monitor_settings_test import ENDPOINT, OTHER, ROUTE, X_READ, BINDING, news

_COUNTER = iter(f"2026-12-14T11:{m:02d}:{s:02d}Z" for m in range(60) for s in range(60))


def caller(groups, endpoint=ENDPOINT, scope="publication"):
    return Caller(groups, endpoint, "someone", scope=scope, now=lambda: next(_COUNTER))


def fresh(context):
    context.mock = mock_aws()
    context.mock.start()
    context.add_cleanup(context.mock.stop)
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
    context.roster = Roster(table)


@given("a site admin")
def admin(context):
    fresh(context)
    context.who = caller(("admin",))


@given("an X news monitor made by the site's admin")
def made(context):
    fresh(context)
    assert "error" not in handle(context.roster, caller(("admin",)), "create", news())


@given("a shared monitor that routes to the site")
def shared(context):
    fresh(context)
    top = caller(("admin",), scope="all")
    handle(context.roster, top, "create", {"id": "hn", "sourceType": "hn-rss", "settings": {}})
    handle(context.roster, top, "update", {"id": "hn", "routing": {**ROUTE, "appsyncEndpoint": ENDPOINT}})


@when("the admin creates an X news monitor with valid settings and routing to the site")
def create(context):
    context.answer = handle(context.roster, context.who, "create", news())


@then("the monitor exists, is disabled and the answer says how to enable it")
def exists(context):
    assert context.answer["monitor"]["enabled"] is False and "monitors enable" in context.answer["hint"], context.answer


@then("the change is recorded with who made it and that it touched spend settings")
def audited(context):
    rows = [i for i in context.roster.table.scan()["Items"] if i["sk"].startswith("AUDIT#")]
    assert len(rows) == 1 and rows[0]["actor"] == "someone" and set(rows[0]["spend"]) == {"binding", "xRead"}, rows


@when("the admin creates a feed monitor with two settings that do not exist and no address")
def bad_feed(context):
    context.answer = handle(context.roster, context.who, "create", {"id": "f", "sourceType": "feed", "settings": {"nonsense": 1, "color": 2}, "routing": ROUTE})


@then("the refusal names both unknown settings and the missing address")
def lists_all(context):
    problems = " | ".join(context.answer["problems"])
    assert context.answer["error"] == "invalid" and "nonsense" in problems and "color" in problems and "sourceUrl is needed" in problems, context.answer


@then("no monitor exists")
def none(context):
    assert context.roster.ids() == []


@when("a site editor raises its read cap")
def raise_cap(context):
    context.answer = handle(context.roster, caller(("editor",)), "update", {"id": "news-mine", "settings": {"xRead": {**X_READ, "cycleCap": "999"}}})


@then("the change is refused saying the spend settings are an admin's")
def refused_spend(context):
    assert context.answer["error"] == "forbidden" and "spend settings" in context.answer["message"], context.answer


@then("the cap is unchanged")
def cap(context):
    assert context.roster.get("news-mine", "CONFIG")["xRead"]["cycleCap"] == "1.00"


@when("a site editor changes the monitor's source settings")
def source(context):
    context.answer = handle(context.roster, caller(("editor",)), "update", {"id": "hn", "settings": {"intervalSeconds": 120}})


@then("the change is refused saying the source is shared")
def shared_refused(context):
    assert context.answer["error"] == "forbidden" and "shared" in context.answer["message"], context.answer


@when("a site editor changes the site's routing entry")
def own_routing(context):
    context.answer = handle(context.roster, caller(("editor",)), "update", {"id": "hn", "routing": {"criteriaSince": "3"}})


@then("the routing entry changes")
def routing_changed(context):
    assert context.answer["changed"] == ["routing"] and context.answer["monitor"]["routing"][0]["criteriaSince"] == "3", context.answer


@when("an editor of another site lists the monitors")
def other_list(context):
    context.answer = handle(context.roster, caller(("editor",), endpoint=OTHER), "list", {})


@then("the monitor list shows nothing")
def empty(context):
    assert context.answer["monitors"] == []


@when("that editor changes the routing")
def other_change(context):
    context.answer = handle(context.roster, caller(("editor",), endpoint=OTHER), "update", {"id": "hn", "routing": {"criteriaSince": "9"}})


@then("the change is refused")
def refused(context):
    assert context.answer["error"] == "forbidden", context.answer


@when("a site editor disables the shared monitor")
def pause(context):
    context.answer = handle(context.roster, caller(("editor",)), "disable", {"id": "hn"})


@then("the monitor is paused for the site and still enabled for everyone else")
def paused(context):
    assert context.answer["monitor"]["paused"] is True and context.answer["changed"] == ["routing.paused"], context.answer
    assert "paused" not in context.roster.get("hn", "CONFIG")   # the monitor's own record is not the site's to change: the pause is in the site's routing entry


@when("a site editor enables the shared monitor")
def resume(context):
    context.answer = handle(context.roster, caller(("editor",)), "enable", {"id": "hn"})


@then("the monitor is no longer paused for the site")
def resumed(context):
    assert context.answer["monitor"]["paused"] is False


@when("a site editor enables it and runs it now for the searches mode")
def run_now(context):
    context.collector = []
    handle(context.roster, caller(("editor",)), "enable", {"id": "news-mine"})
    context.answer = handle(context.roster, caller(("editor",)), "run", {"id": "news-mine", "modes": ["searches"]}, invoke=context.collector.append)


@then("the collector was asked to run it once, ignoring the interval, for that mode only")
def collector_asked(context):
    assert context.collector == [{"monitorId": "news-mine", "force": True, "modes": ["searches"]}], context.collector


@then("the answer says the run started in the background")
def background(context):
    assert "background" in context.answer["hint"]


@given("a site that refuses a monitor with two problems")
def refusing_site(context):
    import json

    from papyrus_content.mcp_automation_commands_test import Client, staff

    context.refusal_problems = ["binding.accountId is needed", "xRead.connectionFunction is the name of the site's X connection function"]
    answer = {"error": "invalid", "message": "The settings were refused: 2 problems.", "problems": context.refusal_problems}
    context.refusing_adapter = staff(Client(MonitorsChange=lambda variables: {"monitorsChange": json.dumps(answer)}))


@when("an editor runs the monitor create command")
def editor_creates(context):
    from papyrus_content import command_runner
    from papyrus_content.command_registry import VERBS_BY_ROUTE
    from papyrus_content.command_runner import Principal, run_command

    try:
        run_command(Principal("staff", "Ada Editor"), VERBS_BY_ROUTE["monitors:create"][0], {"id": "news-mom", "type": "x-news"}, staff=context.refusing_adapter)
        context.command_error = None
    except command_runner.ToolError as error:
        context.command_error = error


@then("the command's error says why and names both problems")
def error_says_why(context):
    assert context.command_error is not None and "The settings were refused: 2 problems." in context.command_error.message
    assert all(problem in context.command_error.message for problem in context.refusal_problems)


LEGACY_HN = {"enabled": True, "limit": 30, "sourceUrl": "https://news.ycombinator.com/rss", "intervalSeconds": 900}


@given("a Hacker News monitor whose record names no type")
def legacy_hn(context):
    fresh(context)
    context.roster.put("hn", "CONFIG", LEGACY_HN)
    context.roster.table.put_item(Item={"pk": "MONITORS", "sk": "MONITOR#hn", "sourceType": ""})
    context.top = caller(("admin",), scope="all")


@when("an admin asking for the whole pipeline shows it")
def show_legacy(context):
    context.answer = handle(context.roster, context.top, "show", {"id": "hn"})


@then("the answer is its settings, as a hn-rss monitor")
def legacy_shown(context):
    assert "error" not in context.answer and context.answer["monitor"]["sourceType"] == "hn-rss" and context.answer["monitor"]["settings"]["limit"] == 30, context.answer


@when("that admin enables it")
def enable_legacy(context):
    context.answer = handle(context.roster, context.top, "enable", {"id": "hn"})


@then("its record names its type and the roster row names it too")
def legacy_mended(context):
    assert context.roster.get("hn", "CONFIG")["sourceType"] == "hn-rss"
    assert context.roster.table.get_item(Key={"pk": "MONITORS", "sk": "MONITOR#hn"})["Item"]["sourceType"] == "hn-rss"


@then("changing its interval is accepted although the record still holds a field its type no longer declares")
def legacy_interval(context):
    answer = handle(context.roster, context.top, "update", {"id": "hn", "settings": {"intervalSeconds": 1800}})
    assert answer["changed"] == ["intervalSeconds"] and context.roster.get("hn", "CONFIG")["limit"] == 30, answer


@then("an unknown setting of that monitor is still refused")
def legacy_unknown(context):
    answer = handle(context.roster, context.top, "update", {"id": "hn", "settings": {"nonsense": 1}})
    assert answer["error"] == "invalid" and any("nonsense" in p for p in answer["problems"]), answer
