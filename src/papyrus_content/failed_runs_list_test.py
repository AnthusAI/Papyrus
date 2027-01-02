import json
from datetime import date, datetime, timezone

import pytest

from papyrus_content import failed_runs_list, run_attention
from papyrus_content.today_attention import SITE_TIME_ZONE_ENV

NEW_YORK = "America/New_York"
ENVIRONMENT = {SITE_TIME_ZONE_ENV: NEW_YORK}
MORNING_OF_JANUARY_SECOND = datetime(2027, 1, 2, 13, 0, tzinfo=timezone.utc)


class SiteInMemory:
    def __init__(self, runs=()):
        self.settings_rows = {}
        self.runs = {run["id"]: dict(run) for run in runs}
        self.writes = []

    def get_record(self, model, record_id):
        return self.settings_rows.get(record_id) if model == failed_runs_list.SETTINGS_MODEL else self.runs.get(record_id)

    def upsert(self, model, row):
        self.writes.append((model, row["id"]))
        self.settings_rows[row["id"]] = dict(row)

    def list_by_index(self, index, key):
        return [dict(run) for run in self.runs.values() if run.get("attentionKey") == key]

    def update_record(self, model, changes):
        self.writes.append((model, changes["id"]))
        self.runs[changes["id"]].update(changes)


def failed_run(run_id, finished_at, error="OpenAI refused the key", outcome="failed"):
    return {"id": run_id, "outcome": outcome, "procedureKey": "monitor-stories", "outcomeReason": "error", "errorSummary": error, "finishedAt": finished_at,
            **run_attention.attention_fields(outcome, finished_at)}


@pytest.fixture
def site():
    return SiteInMemory([
        failed_run("old-1", "2026-12-20T10:00:00Z"),
        failed_run("old-2", "2026-12-21T10:00:00Z", error="the feed timed out"),
        failed_run("yesterday-1", "2027-01-01T15:00:00Z"),
        failed_run("yesterday-2", "2027-01-01T18:00:00Z"),
        failed_run("yesterday-3", "2027-01-01T19:00:00Z", error="the feed timed out"),
        failed_run("unknown-old", "2026-12-20T11:00:00Z", outcome="unknown"),
        failed_run("today-1", "2027-01-02T12:00:00Z"),
    ])


def collected_mail():
    sent = []
    return sent, lambda **message: sent.append(message)


def test_a_site_that_stored_nothing_sends_nothing(site):
    assert failed_runs_list.read_settings(site)["enabled"] is False
    sent, mail = collected_mail()
    answer = failed_runs_list.send_daily_list(site, environment=ENVIRONMENT, now=MORNING_OF_JANUARY_SECOND, site_name="Shipped", mail=mail)
    assert answer["sent"] is False and answer["reason"] == failed_runs_list.SWITCHED_OFF and sent == [] and site.writes == []


def test_the_list_cannot_be_switched_on_with_nobody_to_receive_it(site):
    with pytest.raises(failed_runs_list.FailedRunsListError, match="nobody to receive"):
        failed_runs_list.change_settings(site, enabled=True, by="ellie", now=MORNING_OF_JANUARY_SECOND)
    assert site.writes == []


def test_an_address_that_is_not_one_is_refused(site):
    with pytest.raises(failed_runs_list.FailedRunsListError, match="not an email address"):
        failed_runs_list.change_settings(site, recipients=["not an address"], by="ellie", now=MORNING_OF_JANUARY_SECOND)


def test_a_dry_run_of_a_settings_change_writes_nothing(site):
    answer = failed_runs_list.change_settings(site, enabled=True, recipients=["Editor@Example.com"], hour=8, by="ellie", now=MORNING_OF_JANUARY_SECOND, apply=False)
    assert answer["changed"] and not answer["written"] and answer["after"] == {"enabled": True, "recipients": ["editor@example.com"], "hour": 8}
    assert site.writes == []


def test_the_list_of_a_day_groups_that_days_failures_by_cause(site):
    the_list = failed_runs_list.list_for_the_day(site, date(2027, 1, 1), NEW_YORK)
    assert the_list["failed"] == 3 and the_list["olderStillWaiting"] == 2
    assert sorted(group["count"] for group in the_list["groups"]) == [1, 2]
    subject, text = failed_runs_list.words_of_the_list("Shipped", the_list)
    assert subject == "Shipped: 3 runs failed on Friday 1 January (2 causes)"
    assert "2 x " in text and "OpenAI refused the key" in text and "2 older failed runs" in text


def test_a_clean_day_says_so_in_the_subject():
    the_list = failed_runs_list.list_for_the_day(SiteInMemory(), date(2027, 1, 1), NEW_YORK)
    subject, text = failed_runs_list.words_of_the_list("Shipped", the_list)
    assert subject == "Shipped: nothing failed on Friday 1 January" and text.startswith("No run failed")


def test_the_list_goes_once_for_a_day_and_only_after_its_hour(site):
    failed_runs_list.change_settings(site, enabled=True, recipients=["editor@example.com", "second@example.com"], hour=8, by="ellie", now=MORNING_OF_JANUARY_SECOND)
    sent, mail = collected_mail()
    seven_in_new_york = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
    early = failed_runs_list.send_daily_list(site, environment=ENVIRONMENT, now=seven_in_new_york, site_name="Shipped", mail=mail)
    assert early["reason"] == failed_runs_list.BEFORE_THE_HOUR and sent == []
    first = failed_runs_list.send_daily_list(site, environment=ENVIRONMENT, now=MORNING_OF_JANUARY_SECOND, site_name="Shipped", mail=mail)
    assert first == {"sent": True, "day": "2027-01-01", "recipients": 2, "failed": 3, "causes": 2, "reason": None}
    assert [message["to_address"] for message in sent] == ["editor@example.com", "second@example.com"]
    again = failed_runs_list.send_daily_list(site, environment=ENVIRONMENT, now=MORNING_OF_JANUARY_SECOND, site_name="Shipped", mail=mail)
    assert again["reason"] == failed_runs_list.ALREADY_SENT and len(sent) == 2


def test_a_mailer_that_breaks_does_not_lead_to_a_second_list_for_the_day(site):
    failed_runs_list.change_settings(site, enabled=True, recipients=["editor@example.com"], by="ellie", now=MORNING_OF_JANUARY_SECOND)

    def mail_that_breaks(**message):
        raise RuntimeError("the sender is down")

    with pytest.raises(RuntimeError):
        failed_runs_list.send_daily_list(site, environment=ENVIRONMENT, now=MORNING_OF_JANUARY_SECOND, site_name="Shipped", mail=mail_that_breaks)
    sent, mail = collected_mail()
    assert failed_runs_list.send_daily_list(site, environment=ENVIRONMENT, now=MORNING_OF_JANUARY_SECOND, site_name="Shipped", mail=mail)["reason"] == failed_runs_list.ALREADY_SENT


def acknowledge_before_new_year(site, apply, reason="The key that failed them was replaced."):
    return failed_runs_list.acknowledge_failed_runs_before(site, before=failed_runs_list.moment_before_which("2027-01-01", NEW_YORK), reason=reason, by="ellie",
                                                           now=MORNING_OF_JANUARY_SECOND, time_zone=NEW_YORK, apply=apply)


def test_a_dry_run_names_the_old_failures_and_writes_nothing(site):
    answer = acknowledge_before_new_year(site, apply=False)
    assert answer["dryRun"] and not answer["written"] and answer["runIds"] == ["old-1", "old-2"] and len(answer["groups"]) == 2
    assert site.writes == [] and failed_runs_list.read_acknowledgements(site) == []


def test_a_bulk_acknowledgement_needs_a_reason(site):
    with pytest.raises(failed_runs_list.FailedRunsListError, match="needs a reason"):
        acknowledge_before_new_year(site, apply=True, reason="   ")
    assert site.writes == []


def test_a_bulk_acknowledgement_takes_old_failures_only_and_keeps_a_record(site):
    answer = acknowledge_before_new_year(site, apply=True)
    assert answer["written"] and answer["count"] == 2
    assert site.writes[0] == (failed_runs_list.SETTINGS_MODEL, failed_runs_list.ACKNOWLEDGEMENTS_ID)
    assert site.runs["old-1"]["acknowledgedBy"] == "ellie" and site.runs["old-1"]["attentionKey"] is None
    assert site.runs["unknown-old"]["attentionKey"] and site.runs["yesterday-1"]["attentionKey"]
    kept = failed_runs_list.read_acknowledgements(site)
    assert len(kept) == 1 and kept[0]["reason"] == "The key that failed them was replaced." and kept[0]["by"] == "ellie" and kept[0]["runIds"] == ["old-1", "old-2"]
    assert json.loads(site.settings_rows[failed_runs_list.ACKNOWLEDGEMENTS_ID]["settings"])["acknowledgements"][0]["before"] == "2027-01-01T05:00:00Z"
    assert failed_runs_list.list_for_the_day(site, date(2027, 1, 1), NEW_YORK)["olderStillWaiting"] == 0
    assert acknowledge_before_new_year(site, apply=True)["written"] is False


def test_a_moment_in_the_future_is_refused(site):
    with pytest.raises(failed_runs_list.FailedRunsListError, match="in the future"):
        failed_runs_list.acknowledge_failed_runs_before(site, before=datetime(2027, 2, 1, tzinfo=timezone.utc), reason="why", by="ellie", now=MORNING_OF_JANUARY_SECOND,
                                                        time_zone=NEW_YORK, apply=True)


@pytest.fixture
def at_the_command_line(site, monkeypatch):
    monkeypatch.setattr(failed_runs_list, "_client_and_zone", lambda: (site, NEW_YORK))
    asking = {"who": ("person: ellie", False)}
    monkeypatch.setattr(failed_runs_list, "_who_is_asking", lambda: asking["who"])
    return asking


def test_an_agent_may_not_switch_the_list_on_but_may_name_its_hour(site, at_the_command_line, capsys):
    at_the_command_line["who"] = ("agent: claude", True)
    with pytest.raises(failed_runs_list.FailedRunsListError, match="only a person"):
        failed_runs_list.set_failed_runs_list_command(["--enabled", "true", "--recipients", "editor@example.com"])
    assert site.writes == []
    failed_runs_list.set_failed_runs_list_command(["--hour", "9", "--json"])
    assert json.loads(capsys.readouterr().out)["after"] == {"enabled": False, "recipients": [], "hour": 9}


def test_a_person_switches_the_list_on_and_the_settings_show_it(site, at_the_command_line, capsys):
    failed_runs_list.set_failed_runs_list_command(["--enabled", "true", "--recipients", "editor@example.com, second@example.com"])
    capsys.readouterr()
    failed_runs_list.set_failed_runs_list_command([])
    assert capsys.readouterr().out.strip() == "failed-runs-list\ton\thour 7\trecipients editor@example.com, second@example.com"


def test_the_acknowledge_command_dry_runs_then_writes_and_the_record_can_be_read(site, at_the_command_line, capsys):
    failed_runs_list.acknowledge_failed_runs_command(["--before", "2026-12-25", "--reason", "The key was replaced.", "--dry-run"])
    assert "dry run, nothing written" in capsys.readouterr().out and site.writes == []
    with pytest.raises(failed_runs_list.FailedRunsListError, match="needs --before"):
        failed_runs_list.acknowledge_failed_runs_command(["--reason", "why"])
    failed_runs_list.acknowledge_failed_runs_command(["--before", "2026-12-25", "--reason", "The key was replaced.", "--json"])
    record_id = json.loads(capsys.readouterr().out)["id"]
    failed_runs_list.list_acknowledgements_command(["--id", record_id])
    shown = capsys.readouterr().out
    assert "The key was replaced." in shown and "run\told-1" in shown and "run\told-2" in shown and "by person: ellie" in shown


def test_the_list_command_reads_a_named_day_and_writes_nothing(site, at_the_command_line, capsys):
    failed_runs_list.list_failed_runs_command(["--day", "2027-01-01"])
    assert capsys.readouterr().out.startswith("This site: 3 runs failed on Friday 1 January (2 causes)") and site.writes == []
