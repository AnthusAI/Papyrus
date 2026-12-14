from decimal import Decimal

from behave import given, then, when

from papyrus_content.announcements.x_account import AnnouncementError
from papyrus_content.announcements.x_news import Meter, SectionProfile, is_due, run, validate_modes

DAY = 86_400
NOW = 10_000_000
STORY = {"id": "77", "name": "A headline", "summary": "Summary", "disclaimer": "This story is a summary of posts on X and may evolve over time.",
         "cluster_posts_results": [{"post_id": "900"}, {"post_id": "800"}]}


def start(context, modes, last_run=None):
    context.modes = modes
    context.state = {name: {"lastRunAt": NOW - last_run * DAY} for name in modes} if last_run is not None else {}
    context.asked, context.room, context.profiles, context.trend_refusal = [], None, [], None


def execute(context, manual):
    left = [context.room]

    def reserve(amount):
        if left[0] is None:
            return True
        if amount > left[0]:
            return False
        left[0] -= amount
        return True

    def refuse():
        raise AnnouncementError("x_news_forbidden", context.trend_refusal)

    context.outcome = run({"newsModes": context.modes}, context.state, now=NOW, manual=manual, only=None,
                          meter=Meter(reserve, Decimal("0.005"), Decimal("0.010")), profiles=lambda mode: context.profiles,
                          news=lambda query, count, hours: context.asked.append((query, count, hours)) or [STORY],
                          trends=refuse if context.trend_refusal else (lambda: []))


@given("an X news monitor with a weekly sections mode and a daily searches mode that looks back one week")
def mixed(context):
    context.checked_modes = validate_modes({"sections": {}, "searches": {"queries": ["a"], "everyDays": 1, "windowHours": 168}})


@then("the sections mode looks back {hours:d} hours")
def sections_window(context, hours):
    assert context.checked_modes["sections"]["windowHours"] == hours


@then("the searches mode runs every {days:d} day and looks back {hours:d} hours")
def searches_window(context, days, hours):
    assert (context.checked_modes["searches"]["everyDays"], context.checked_modes["searches"]["windowHours"]) == (days, hours)


@when("a site sets a lookback window of {hours:d} hours")
def bad_window(context, hours):
    try:
        validate_modes({"searches": {"queries": ["a"], "windowHours": hours}})
        context.refusal = None
    except ValueError as error:
        context.refusal = str(error)


@then("the setting is refused saying the window must be between 1 and 720 hours")
def refused(context):
    assert "windowHours must be a whole number between 1 and 720" in context.refusal, context.refusal


@given("an X news monitor with a weekly searches mode that last ran {days:d} days ago")
def weekly(context, days):
    start(context, {"searches": {"queries": ["first"]}}, last_run=days)


@when("the shared schedule ticks")
def tick(context):
    execute(context, manual=False)


@when("a person runs the monitor by hand")
@when("the monitor runs by hand")
def by_hand(context):
    execute(context, manual=True)


@then('the searches mode is skipped with the words "{words}"')
def skipped(context, words):
    assert context.outcome.report["modes"]["searches"]["message"].startswith(words), context.outcome.report


@then("X was asked nothing")
def nothing(context):
    assert context.asked == []


@then("X was asked for the searches mode's news")
def asked(context):
    assert [q for q, _, _ in context.asked] == ["first"], context.asked


@given("an X news monitor by Section with a busy Section holding {busy:d} recent References and an empty Section holding none")
def sections(context, busy):
    start(context, {"sections": {}})
    context.profiles = [SectionProfile("busy", "Busy Title", ("Busy Concept",), busy), SectionProfile("empty", "Empty Title", ("Empty Concept",), 0)]


@then("the {name} Section asked X for {count:d} stories")
def asked_for(context, name, count):
    assert dict((q.split(" OR ")[0].strip('"').split()[0].lower(), n) for q, n, _ in context.asked)[name] == count, context.asked


@then("each Section's query is made of that Section's own terms")
def own_terms(context):
    assert sorted(q for q, _, _ in context.asked) == ['"Busy Title" OR "Busy Concept"', '"Empty Title" OR "Empty Concept"'], context.asked


@given('an X news monitor with searches "first" and "second" and room in the budget for one call')
def tight(context):
    start(context, {"searches": {"queries": ["first", "second"], "maxResults": 10}})
    context.room = Decimal("0.06")


@then('X was asked for "first" only')
def first_only(context):
    assert [q for q, _, _ in context.asked] == ["first"]


@then("the run records that the next call would pass the site's X read budget and that no call was made over budget")
def budget_recorded(context):
    message = context.outcome.report["modes"]["searches"]["message"]
    assert "would pass the site's X read budget" in message and "No call was made over budget." in message, message
    assert context.outcome.report["reservedUsd"] == "0.050"


@given("X returns the same news story for two searches")
def same_story(context):
    start(context, {"searches": {"queries": ["one", "two"]}})


@then("one candidate Reference is filed for the story")
def one_filed(context):
    assert len(context.outcome.items) == 1


@then("it is titled with the headline and addressed by the story's oldest post")
def titled(context):
    item = context.outcome.items[0]
    assert item.title == "A headline" and item.canonical_url == "https://x.com/i/status/800" and item.aliases == ("https://x.com/i/status/900",)


@then("it carries X's disclaimer and says the summary was written by Grok")
def labelled(context):
    detail = context.outcome.items[0].details["xNews"]
    assert detail["disclaimer"].startswith("This story is a summary of posts on X") and "written by Grok" in detail["summaryBy"]


@given("an X news monitor with a trends mode and X refuses personalized trends because the account lacks Premium")
def trends_refused(context):
    start(context, {"trends": {}})
    context.trend_refusal = "X refused the personalized trends request (HTTP 403): the account needs X Premium. Nothing was retried."


@then("the trends mode fails with X's reason")
def failed_with_reason(context):
    entry = context.outcome.report["modes"]["trends"]
    assert entry["status"] == "failed" and "needs X Premium" in entry["message"]


@then("no news search replaces it")
def no_fallback(context):
    assert context.asked == [] and context.outcome.items == []
