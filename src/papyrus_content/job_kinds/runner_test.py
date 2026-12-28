"""The runner's side of a job: what a wake may not make it do, and that money and records come out right."""
from __future__ import annotations

import os
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from papyrus_content import procedure_runner, site_runtime_record, spend_ledger
from papyrus_content.agent_wakes import WakeSiteRejected
from papyrus_content.job_kinds.fakes import ADMIN_PERSON, PAID, SITE, JobSite, use_the_model
from papyrus_content.job_kinds.runner import JobNotRunnable, execute_in_child


def started_site(kind="free-example", **options):
    site = JobSite(**options)
    answer = site.start(kind, {"word": "ten"}, ADMIN_PERSON)
    return site, site.run_of(answer)


def set_field(path, value):
    def change(body):
        target = body
        for name in path[:-1]:
            target = target[name]
        target[path[-1]] = value

    return change


def test_a_job_runs_and_its_record_says_what_came_of_it():
    site, run = started_site("paid-example")
    site.work = lambda client, given, meter: use_the_model(0.03) or {"summary": f"Counted {given['word']}."}
    result = site.deliver()
    assert (run["runStatus"], run["outcome"], run["costUsd"], run["attempt"]) == ("completed", "acted", 0.03, 1) and "Counted ten." in run["resultSummary"]
    assert run["startedAt"] and run["finishedAt"] and result["outcome"] == "acted"
    assert float(site.committed_usd()) == pytest.approx(0.03) and site.reserved_usd() == 0
    shown = site.read(run["id"])["result"]["run"]
    assert (shown["costUsd"], shown["summary"], shown["canCancel"]) == (0.03, run["resultSummary"], False)


def test_the_model_key_is_read_from_the_sites_record_and_only_for_a_paid_kind():
    for kind, keys in (("paid-example", ["a-model-key"]), ("free-example", [None])):
        site, _run = started_site(kind)
        site.deliver()
        assert site.keys_given == keys and site.parameters_read == (["/example/openai-key"] if keys[0] else [])


@pytest.mark.parametrize("path, value", [
    (("request", "appsyncEndpoint"), "https://other99.appsync-api.us-east-1.amazonaws.com/graphql"), (("request", "tenantId"), "beta"), (("request", "siteBucket"), "another-bucket"),
    (("request", "openaiKeyParameter"), "/another/key"), (("request", "publicationId"), "another-site"),
])
def test_a_job_wake_aimed_at_another_site_runs_nothing(path, value):
    site, run = started_site()
    with pytest.raises(WakeSiteRejected):
        site.deliver(change=set_field(path, value))
    assert site.worked == [] and run["runStatus"] == "queued"


def test_a_job_wake_from_another_sites_queue_runs_nothing():
    site, run = started_site()
    with pytest.raises(WakeSiteRejected):
        site.deliver(queue_arn="arn:aws:sqs:us-east-1:123456789012:papyrus-another-site-agent-wakes.fifo")
    assert site.worked == [] and run["runStatus"] == "queued"


def test_a_job_needs_the_sites_record_even_while_other_wakes_do_not(monkeypatch):
    monkeypatch.setattr(site_runtime_record, "SITE_RECORD_REQUIRED", False)
    site, run = started_site()
    site.record = None
    with pytest.raises(WakeSiteRejected, match="has no record"):
        site.deliver()
    assert site.worked == [] and run["runStatus"] == "queued"


def another_kind(body):
    body["request"]["job"]["kind"] = "paid-example"


def another_starter(body):
    body["request"]["job"]["startedBy"].update(label="someone@example.test")


def another_run(body):
    body["request"]["job"]["runId"] = "job-free-example-000002"


def another_request(body):
    body["wake"].update(key="procedure:job:free-example|manual|request-9999", subject="request-9999")


@pytest.mark.parametrize("change", [
    another_kind, another_starter, another_run, another_request, set_field(("request", "job", "command"), "os:system"), set_field(("request", "job", "paid"), False),
    set_field(("request", "job", "estimate"), "0.01"), set_field(("request", "job"), "free-example"), set_field(("request", "job", "input"), "text"), set_field(("request", "job", "startedBy"), {}),
])
def test_a_wake_that_disagrees_with_its_record_or_carries_more_raises_and_writes_nothing(change):
    site, run = started_site()
    writes = len(site.world.run_writes)
    with pytest.raises((JobNotRunnable, procedure_runner.ProcedureNotRunnable)):
        site.deliver(change=change)
    assert site.worked == [] and len(site.world.run_writes) == writes and run["runStatus"] == "queued"


def test_a_wake_for_a_run_that_was_never_recorded_raises():
    site, run = started_site()
    del site.world.runs[run["id"]]
    with pytest.raises(JobNotRunnable, match="not found"):
        site.deliver()


@pytest.mark.parametrize("path, value, reason", [
    (("request", "job", "startedBy", "role"), "editor", "job_refused"), (("request", "job", "startedBy", "role"), "owner", "job_refused"),
    (("request", "job", "input"), {"word": "$(id)"}, "job_refused"), (("request", "job", "input"), {"word": "ten", "dryRun": "no"}, "job_refused"),
    (("request", "job", "version"), 2, "unknown_kind"),
])
def test_the_runner_checks_the_role_the_input_and_the_version_again(path, value, reason):
    site, run = started_site("admin-example")
    site.deliver(change=set_field(path, value))
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("failed", "failed", reason) and site.worked == [] and run["attentionKey"]


def test_a_kind_this_runner_does_not_know_is_closed_and_costs_nothing():
    site, run = started_site("paid-example")
    del site.kinds["paid-example"]
    site.deliver()
    assert run["outcomeReason"] == "unknown_kind" and site.committed_usd() == 0


def test_a_free_flag_added_to_the_trigger_changes_nothing_about_what_is_set_aside():
    site, _run = started_site("paid-example")
    seen = []
    site.work = lambda client, given, meter: seen.append(site.reserved_usd()) or {}
    site.deliver(change=set_field(("request", "trigger", "paid"), False))
    assert seen == [PAID.estimate_usd]


@pytest.mark.parametrize("tenant", ["alpha", None])
def test_two_paid_jobs_cannot_both_take_the_last_of_the_budget(tenant):
    site = JobSite(budget_usd="0.15", tenant=tenant)
    first, second = site.run_of(site.start("paid-example")), site.run_of(site.start("paid-example-two"))

    def work(client, given, meter):
        if len(site.worked) == 1:
            site.deliver(1)
        return {}

    site.work = work
    site.deliver(0)
    assert len(site.worked) == 1
    assert first["outcome"] == "acted" and (second["outcome"], second["outcomeReason"]) == ("nothing", "budget_reached")


def test_the_same_message_delivered_twice_runs_once():
    site, run = started_site()
    site.deliver()
    assert site.deliver()["duplicate"] is True and len(site.worked) == 1
    working, live = started_site()
    live["runStatus"] = "started"
    assert working.deliver()["duplicate"] is True and working.worked == []
    raced, taken = started_site()
    raced.world.before_run_write = lambda: taken.update(runStatus="started")
    assert raced.deliver()["duplicate"] is True and raced.worked == []


def test_a_cancel_asked_for_while_the_job_finishes_does_not_replace_its_outcome():
    site, run = started_site()
    site.work = lambda client, given, meter: site.cancel(run["id"]) and {"summary": "Counted."}
    site.deliver()
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("completed", "acted", None)


def test_a_dead_paid_job_is_charged_when_its_second_delivery_settles_it():
    site, run = started_site("paid-example")
    run["runStatus"] = "started"
    spend_ledger.reserve(site.ledger, tenant_id="alpha", run_id=run["id"], period="month", estimate_usd=PAID.estimate_usd, budget_usd=5, moment=datetime.now(timezone.utc))
    site.deliver(receive_count=2)
    assert run["outcome"] == "unknown" and site.worked == [] and site.committed_usd() == PAID.estimate_usd and site.reserved_usd() == 0


def test_work_handed_to_the_pipeline_leaves_the_run_running_with_its_money_set_aside_until_its_own_time():
    site, run = started_site("pipeline-example")
    site.work = lambda client, given, meter: {"handedOver": True}
    site.deliver()
    assert run["runStatus"] == "running" and not run.get("outcome") and site.reserved_usd() == PAID.estimate_usd
    now = datetime.now(timezone.utc)
    for later, given_back in ((timedelta(hours=1), []), (timedelta(hours=3), [run["id"]])):
        assert spend_ledger.release_stale_reservations(site.ledger, tenant_id="alpha", set_aside_before=now + later - timedelta(minutes=32), moment=now + later) == given_back
    assert site.start("pipeline-example")["error"] == "already_running"
    assert site.cancel(run["id"])["result"] == {"runId": run["id"], "status": "running", "cancelRequested": True}
    assert site.deliver(receive_count=2)["runStatus"] == "running" and len(site.worked) == 1


def test_a_kind_that_runs_here_cannot_leave_its_run_open_by_saying_it_handed_over():
    site, run = started_site()
    site.work = lambda client, given, meter: {"handedOver": True}
    site.deliver()
    assert run["runStatus"] == "completed"


def test_whether_the_newsroom_is_held_must_be_known():
    site, run = started_site()
    for unknown in (RuntimeError("no"), None, {}):
        site.world.newsroom_hold = unknown
        with pytest.raises(Exception):
            site.deliver()
    assert run["runStatus"] == "queued" and site.worked == []


def test_an_ordinary_wake_may_not_use_a_jobs_key_and_a_job_may_not_use_an_ordinary_one():
    site, run = started_site()
    with pytest.raises(procedure_runner.ProcedureNotRunnable, match="staff door"):
        site.deliver(change=lambda body: body["request"].pop("job"))

    def ordinary_key(body):
        body["request"]["procedureKey"] = "ruling_finish"

    with pytest.raises(JobNotRunnable):
        site.deliver(change=ordinary_key)
    for key in ("job:free-example", "JOB:free-example", " job:x"):
        with pytest.raises(procedure_runner.ProcedureNotRunnable):
            procedure_runner.validate_request({"appsyncEndpoint": site.record["appsyncEndpoint"], "procedureKey": key, "wakeKey": "a|manual|request-1"})
    assert site.worked == [] and run["runStatus"] == "queued"


def test_the_real_child_process_refuses_a_kind_it_does_not_know(tmp_path):
    source = str(procedure_runner.Path(procedure_runner.__file__).parents[1])
    environment = {**os.environ, "PYTHONPATH": source, "PAPYRUS_GRAPHQL_ENDPOINT": "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql", "PAPYRUS_GRAPHQL_AUTH": "iam",
                   "AWS_ACCESS_KEY_ID": "example", "AWS_SECRET_ACCESS_KEY": "example", "AWS_REGION": "us-east-1"}
    job = {"kind": "paid-example", "version": 1, "runId": "job-paid-example-000001", "input": {}, "facts": {}, "site": {"publicationId": SITE}}
    outcome = execute_in_child(PAID, job, 120, environment=environment, workroot=tmp_path)
    assert outcome["success"] is False and "does not know" in outcome["error"] and outcome["usageReported"] is True and list(tmp_path.iterdir()) == []


def test_a_child_that_leaves_no_result_reports_no_usage(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "run", lambda *given, **named: subprocess.CompletedProcess([], -9, "", ""))
    outcome = execute_in_child(PAID, {"kind": "x"}, 120, environment={}, workroot=tmp_path)
    assert outcome["success"] is False and outcome["usageReported"] is False
