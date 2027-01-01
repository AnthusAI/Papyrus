from datetime import datetime, timezone

from behave import given, then, when

from papyrus_content import failed_runs_list
from papyrus_content.failed_runs_list_test import NEW_YORK, SiteInMemory, failed_run
from papyrus_content.today_attention import SITE_TIME_ZONE_ENV

MORNING_OF_JANUARY_SECOND = datetime(2027, 1, 2, 13, 0, tzinfo=timezone.utc)


def _moment(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@given('a site in "{time_zone}" with failed runs on 20 and 21 December, three on 1 January from two causes, and an old run whose outcome is unknown')
def step_site_with_failed_runs(context, time_zone):
    context.failed_runs_site = SiteInMemory([
        failed_run("old-1", "2026-12-20T10:00:00Z"),
        failed_run("old-2", "2026-12-21T10:00:00Z", error="the feed timed out"),
        failed_run("yesterday-1", "2027-01-01T15:00:00Z"),
        failed_run("yesterday-2", "2027-01-01T18:00:00Z"),
        failed_run("yesterday-3", "2027-01-01T19:00:00Z", error="the feed timed out"),
        failed_run("unknown-old", "2026-12-20T11:00:00Z", outcome="unknown"),
    ])
    context.failed_runs_environment = {SITE_TIME_ZONE_ENV: time_zone}
    context.failed_runs_mail = []
    context.failed_runs_refusal = None


@given('a person switched the daily list on for "{address}" at hour {hour:d}')
def step_person_switched_on(context, address, hour):
    failed_runs_list.change_settings(context.failed_runs_site, enabled=True, recipients=[address], hour=hour, by="person: ellie", now=MORNING_OF_JANUARY_SECOND)
    context.failed_runs_site.writes.clear()


@when('the daily list is asked for at "{moment}"')
def step_list_asked_for(context, moment):
    context.failed_runs_mail.clear()
    context.failed_runs_answer = failed_runs_list.send_daily_list(context.failed_runs_site, environment=context.failed_runs_environment, now=_moment(moment), site_name="Shipped",
                                                                  mail=lambda **message: context.failed_runs_mail.append(message))


@then('no list is sent, because it is "{reason}"')
def step_no_list(context, reason):
    assert context.failed_runs_answer["sent"] is False and context.failed_runs_answer["reason"] == reason, context.failed_runs_answer
    assert context.failed_runs_mail == []


@then("nothing was written on the site")
def step_nothing_written(context):
    assert context.failed_runs_site.writes == [], context.failed_runs_site.writes


@when("a person switches the daily list on and names no recipient")
def step_switch_on_with_nobody(context):
    try:
        failed_runs_list.change_settings(context.failed_runs_site, enabled=True, by="person: ellie", now=MORNING_OF_JANUARY_SECOND)
    except failed_runs_list.FailedRunsListError as refused:
        context.failed_runs_refusal = str(refused)


@then("the change is refused, saying there is nobody to receive it")
def step_refused_nobody(context):
    assert "nobody to receive" in (context.failed_runs_refusal or ""), context.failed_runs_refusal


@when('an agent switches the daily list on for "{address}"')
def step_agent_switches_on(context, address):
    site = context.failed_runs_site
    kept = failed_runs_list._client_and_zone, failed_runs_list._who_is_asking
    failed_runs_list._client_and_zone, failed_runs_list._who_is_asking = (lambda: (site, NEW_YORK)), (lambda: ("agent: claude", True))
    try:
        failed_runs_list.set_failed_runs_list_command(["--enabled", "true", "--recipients", address])
    except failed_runs_list.FailedRunsListError as refused:
        context.failed_runs_refusal = str(refused)
    finally:
        failed_runs_list._client_and_zone, failed_runs_list._who_is_asking = kept


@then("the change is refused, saying only a person switches it on")
def step_refused_agent(context):
    assert "only a person" in (context.failed_runs_refusal or ""), context.failed_runs_refusal
    assert context.failed_runs_site.writes == []


@then('one list is sent to "{address}" with the subject "{subject}"')
def step_one_list(context, address, subject):
    assert [(message["to_address"], message["subject"]) for message in context.failed_runs_mail] == [(address, subject)], context.failed_runs_mail


@then("the list says how many older failed runs still wait")
def step_older_named(context):
    assert "2 older failed runs" in context.failed_runs_mail[0]["text"], context.failed_runs_mail[0]["text"]


def _acknowledge(context, before, reason, apply):
    try:
        context.failed_runs_answer = failed_runs_list.acknowledge_failed_runs_before(
            context.failed_runs_site, before=failed_runs_list.moment_before_which(before, NEW_YORK), reason=reason, by="person: ellie", now=MORNING_OF_JANUARY_SECOND,
            time_zone=NEW_YORK, apply=apply)
    except failed_runs_list.FailedRunsListError as refused:
        context.failed_runs_refusal = str(refused)


@when('a person acknowledges every failed run before "{before}" as a dry run, because "{reason}"')
def step_acknowledge_dry_run(context, before, reason):
    _acknowledge(context, before, reason, apply=False)


@when('a person acknowledges every failed run before "{before}" with no reason')
def step_acknowledge_no_reason(context, before):
    _acknowledge(context, before, "", apply=True)


@when('a person acknowledges every failed run before "{before}", because "{reason}"')
def step_acknowledge(context, before, reason):
    _acknowledge(context, before, reason, apply=True)
    context.failed_runs_reason = reason


@then("the answer names {runs:d} runs in {groups:d} groups")
def step_answer_names(context, runs, groups):
    answer = context.failed_runs_answer
    assert answer["dryRun"] and answer["count"] == runs and len(answer["groups"]) == groups, answer


@then("the acknowledgement is refused, asking for a reason")
def step_refused_reason(context):
    assert "needs a reason" in (context.failed_runs_refusal or ""), context.failed_runs_refusal
    assert context.failed_runs_site.writes == []


@then("the {count:d} old failed runs need nobody any more and say who acknowledged them")
def step_old_cleared(context, count):
    cleared = [run for run in context.failed_runs_site.runs.values() if run.get("acknowledgedBy") == "person: ellie" and run.get("attentionKey") is None]
    assert sorted(run["id"] for run in cleared) == ["old-1", "old-2"] and len(cleared) == count


@then("the run whose outcome is unknown and the runs of 1 January still need a person")
def step_others_wait(context):
    runs = context.failed_runs_site.runs
    assert all(runs[run_id].get("attentionKey") for run_id in ("unknown-old", "yesterday-1", "yesterday-2", "yesterday-3"))


@then("the site keeps a record with the reason, who did it and the {count:d} run ids")
def step_record_kept(context, count):
    kept = failed_runs_list.read_acknowledgements(context.failed_runs_site)
    assert len(kept) == 1 and kept[0]["reason"] == context.failed_runs_reason and kept[0]["by"] == "person: ellie" and len(kept[0]["runIds"]) == count, kept
