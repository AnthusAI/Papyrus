"""Steps for monitoring-twice-daily-windows.feature: the monitoring template's schedules are read as data.

The Background step ("the monitoring stack template with its parameters") is shared with
monitoring_decision_collection_switch_steps.py and leaves the parsed template in context.template.
"""
import re

from behave import then

TIME_ZONE = "America/New_York"
CRON = re.compile(r"^cron\((?P<minute>\S+) (?P<hour>\S+) \* \* \? \*\)$")
COLLECTORS = ("CollectSchedule", "TtabCollectSchedule", "HuggingFaceCollectSchedule", "PapersArxivAiCollectSchedule",
              "PapersArxivSecurityCollectSchedule", "PapersHuggingfaceCollectSchedule", "FeedMetrCollectSchedule")
MONITOR_STORIES = ("MonitorStoriesSchedule", "DistinctiveMonitorStoriesSchedule")
DRAINS = ("ResearchAssignmentsSchedule", "EmailReferenceSchedule", "ReferencePredictionSchedule")


def schedules(context):
    return {name: r["Properties"] for name, r in context.template["Resources"].items() if r["Type"] == "AWS::Scheduler::Schedule"}


def monitor_schedules(context):
    found = {name: p for name, p in schedules(context).items() if p.get("State") == {"Ref": "ScheduleState"} and name not in DRAINS}
    assert len(found) >= 28, sorted(found)
    return found


def cron(properties):
    match = CRON.match(properties["ScheduleExpression"])
    assert match, properties["ScheduleExpression"]
    return match["minute"], match["hour"]


@then("every monitor schedule on the ScheduleState switch is in the America/New_York time zone")
def step_time_zone(context):
    wrong = {n: p.get("ScheduleExpressionTimezone") for n, p in monitor_schedules(context).items() if p.get("ScheduleExpressionTimezone") != TIME_ZONE}
    assert not wrong, wrong


@then("every monitor schedule on the ScheduleState switch fires only in the 3 AM and 3 PM hours")
def step_hours(context):
    wrong = {n: p["ScheduleExpression"] for n, p in monitor_schedules(context).items() if cron(p)[1] not in ("3,15", "3")}
    assert not wrong, wrong


@then("the collect schedules of hn, ttab, huggingface, papers-arxiv-ai, papers-arxiv-security, papers-huggingface and feed-metr fire at 3:00 AM and 3:00 PM")
def step_collectors(context):
    found = schedules(context)
    assert {n: cron(found[n]) for n in COLLECTORS} == {n: ("0", "3,15") for n in COLLECTORS}
    assert all('"monitorId"' in found[n]["Target"]["Input"] for n in COLLECTORS)


@then("the web-search collect schedule wakes every five minutes from 3:00 to 3:55, AM and PM")
def step_web_collect(context):
    web = schedules(context)["WebCollectSchedule"]
    assert cron(web) == ("0/5", "3,15") and '"sourceType":"web-search"' in web["Target"]["Input"]


@then("every route schedule fires after minute 0 of the 3 AM and 3 PM hours")
def step_routes(context):
    routes = {n: p for n, p in monitor_schedules(context).items()
              if n.endswith("RouteSchedule") or n == "RouteSchedule"}
    assert len(routes) >= 13, sorted(routes)
    for name, properties in routes.items():
        minute, hour = cron(properties)
        first = int(minute.split("/")[0])
        assert hour == "3,15" and first > 0, (name, properties["ScheduleExpression"])


@then("both monitor-stories schedules fire once a day, at 3:30 AM New York time")
def step_monitor_stories(context):
    found = schedules(context)
    assert {n: (cron(found[n]), found[n]["ScheduleExpressionTimezone"]) for n in MONITOR_STORIES} == \
        {n: (("30", "3"), TIME_ZONE) for n in MONITOR_STORIES}


@then("the 2-minute collect schedule, the held monitors' collect schedule and the operator schedules have no time zone and keep their rates")
def step_others(context):
    found = schedules(context)
    assert found["RouterCollectSchedule"]["ScheduleExpression"] == "rate(2 minutes)"
    assert found["HeldRouterCollectSchedule"]["ScheduleExpression"] == "rate(15 minutes)"
    others = [p for n, p in found.items() if n in ("RouterCollectSchedule", "HeldRouterCollectSchedule") or n.startswith("Operator")]
    assert len(others) >= 5 and all("ScheduleExpressionTimezone" not in p and p["ScheduleExpression"].startswith("rate(") for p in others)


@then("the research assignments, email references and reference predictions schedules run every 5 minutes on the ScheduleState switch")
def step_drains(context):
    found = schedules(context)
    for name in DRAINS:
        properties = found[name]
        assert properties["ScheduleExpression"] == "rate(5 minutes)" and "ScheduleExpressionTimezone" not in properties, name
        assert properties["State"] == {"Ref": "ScheduleState"}, name
