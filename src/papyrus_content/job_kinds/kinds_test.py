"""Every job kind passes these, whoever adds it: the suite runs over the production registry and over example kinds that only tests register."""
from __future__ import annotations

import ast
import dataclasses
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from papyrus_content import job_kinds, spend_ledger
from papyrus_content.door_ops.door import ADMIN, EDITOR, TextField
from papyrus_content.door_ops.door_fakes import RUNNER_IDENTITY
from papyrus_content.job_kinds import JobDeclarationError, JobKind, catch_up, records
from papyrus_content.job_kinds.fakes import ADMIN_PERSON, EDITOR_PERSON, EXAMPLE_KINDS, FREE, PAID, PIPELINE, READER, JobSite, use_the_model

REGISTERED = job_kinds.discovered_kinds()
EXAMPLE_INPUTS = {"catch-up": {"agent": "finish", "storyId": "story-1"}, "knowledge-run": {}, **{key: {"word": "ten"} for key in EXAMPLE_KINDS}}
ALL_KINDS = {**REGISTERED, **EXAMPLE_KINDS}
every_kind = pytest.mark.parametrize("kind", ALL_KINDS.values(), ids=list(ALL_KINDS))
every_paid_kind = pytest.mark.parametrize("kind", [kind for kind in ALL_KINDS.values() if kind.paid and kind is not PIPELINE], ids=lambda kind: kind.key)
HOSTILE_TEXTS = [";rm -rf /", "$(id)", "`id`", "--send", "-x", "../../etc/passwd", "http://169.254.169.254/latest", "a\nb", "a|b", "'; --"]


@pytest.fixture(autouse=True)
def no_quiet_window_is_read(monkeypatch):
    monkeypatch.setattr("papyrus_content.door_ops.b01.due_at_of_quiet_window", lambda agent, subject: None)


def site_with(kind, **options):
    return JobSite(kinds=ALL_KINDS, **options)


def start(site, kind, identity=ADMIN_PERSON, given=None, **arguments):
    return site.start(kind.key, EXAMPLE_INPUTS[kind.key] if given is None else given, identity, **arguments)


@every_kind
def test_only_the_kinds_role_starts_it(kind):
    site = site_with(kind)
    for identity, admitted in ((READER, False), (RUNNER_IDENTITY, False), (EDITOR_PERSON, kind.least_role == EDITOR)):
        answer = start(site, kind, identity)
        assert answer["ok"] is admitted, answer
        if not admitted:
            assert answer["error"] == "not_authorized"
    if kind.least_role == ADMIN:
        assert site.world.runs == {} and site.messages == []
        assert start(site, kind)["ok"] is True


@every_kind
def test_a_start_answers_with_a_run_that_the_list_and_the_read_show_before_and_after_it_ends(kind):
    site = site_with(kind)
    result = start(site, kind)["result"]
    assert (result["kind"], result["status"], result["paid"], result["startedBy"]) == (kind.key, "queued", kind.paid, "person: ada@example.test")
    assert result["estimateUsd"] == float(kind.estimate_usd)
    for status in ("queued", "completed"):
        shown = site.read(result["runId"])["result"]["run"]
        listed = site.ask("job.list", {"kind": kind.key})["result"]["runs"]
        assert shown["status"] == status and [run["runId"] for run in listed] == [result["runId"]]
        site.deliver() if status == "queued" else None


@every_kind
def test_a_second_start_is_refused_and_names_the_first(kind):
    site = site_with(kind)
    first = start(site, kind)["result"]["runId"]
    second = start(site, kind)
    assert (second["error"], second["runId"]) == ("already_running", first) and first in second["message"]
    assert len(site.world.runs) == len(site.messages) == 1


@every_kind
def test_a_queued_job_is_canceled_at_once_and_its_wake_runs_nothing(kind):
    site = site_with(kind)
    run_id = start(site, kind)["result"]["runId"]
    assert site.cancel(run_id, ADMIN_PERSON)["result"] == {"runId": run_id, "status": "completed", "canceled": True}
    assert site.deliver()["duplicate"] is True and site.worked == []
    run = site.world.runs[run_id]
    assert (run["outcome"], run["outcomeReason"]) == ("nothing", "canceled") and "ada@example.test" in run["resultSummary"]


@every_kind
def test_a_job_canceled_while_it_works_stops_at_its_next_check(kind):
    site = site_with(kind)
    run_id = start(site, kind)["result"]["runId"]

    def work(client, given, meter):
        meter.check()
        assert site.cancel(run_id, ADMIN_PERSON)["result"] == {"runId": run_id, "status": "started", "cancelRequested": True}
        assert site.read(run_id)["result"]["run"]["cancelRequested"] is True
        meter.check()
        raise AssertionError("The job went on after the cancel.")

    site.work = work
    site.deliver()
    run = site.world.runs[run_id]
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("completed", "nothing", "canceled") and "ada@example.test" in run["resultSummary"]


@every_kind
def test_a_finished_job_cannot_be_canceled(kind):
    site = site_with(kind)
    run_id = start(site, kind)["result"]["runId"]
    site.deliver()
    before = dict(site.world.runs[run_id])
    assert site.cancel(run_id, ADMIN_PERSON)["error"] == "constraint_conflict" and site.world.runs[run_id] == before


@every_kind
def test_input_the_kind_does_not_declare_or_that_is_not_plain_is_refused(kind):
    site = site_with(kind)
    good = EXAMPLE_INPUTS[kind.key]
    bad = [{**good, "dryRun": "no"}, {**good, "command": "x"}, {**good, "tenantId": "beta"}, [], "not json", '["a"]']
    bad += [{**good, name: value} for name in kind.input_rule for value in (*HOSTILE_TEXTS, 7, {"a": 1}, "x" * 5000)]
    for given in bad:
        assert start(site, kind, given=given)["error"] == "invalid_input", given
    assert site.world.runs == {} and site.messages == []


@every_kind
def test_the_person_and_the_agent_are_in_all_three_records(kind):
    site = site_with(kind)
    if kind.person_only:
        assert start(site, kind, actorKind="agent", onInstructionOf="Ada", quote="please")["error"] == "person_required"
        return
    result = start(site, kind, agent="Claude", actorKind="agent", onInstructionOf="Ada", quote="please run it", request_id="request-of-claude")["result"]
    site.deliver()
    run = site.world.runs[result["runId"]]
    assert run["requestedBy"] == "agent: Claude, for ada@example.test"
    started_by = site.world.bodies[run["id"]]["input"]["startedBy"]
    assert started_by == {"sub": "sub-ada", "label": "ada@example.test", "role": "admin", "actorKind": "agent", "agent": "Claude", "onInstructionOf": "Ada", "quote": "please run it"}
    audit = site.world.records["audit/operations/alpha/staff/request-of-claude/started.json"]
    assert (audit["callerSub"], audit["actorKind"], audit["quote"]) == ("sub-ada", "agent", "please run it")
    assert run["wakeKey"] == f"procedure:{kind.procedure_key}|manual|request-of-claude"


@every_kind
def test_a_run_of_another_tenant_is_not_found(kind):
    site = site_with(kind)
    run_id = start(site, kind)["result"]["runId"]
    site.world.runs[run_id]["tenantId"] = "beta"
    writes = len(site.world.run_writes)
    assert site.read(run_id, ADMIN_PERSON)["error"] == site.cancel(run_id, ADMIN_PERSON)["error"] == "not_found"
    assert site.ask("job.list", {"kind": kind.key})["result"]["runs"] == [] and len(site.world.run_writes) == writes


@every_paid_kind
def test_at_the_budget_a_paid_job_runs_nothing_and_does_not_wait(kind):
    site = site_with(kind, budget_usd="0.05")
    answer = start(site, kind)
    site.deliver()
    run = site.run_of(answer)
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("completed", "nothing", "budget_reached")
    assert "$0.05" in run["resultSummary"] and site.worked == [] and site.committed_usd() == 0


@every_paid_kind
def test_the_cost_cap_stops_a_paid_job_part_way_and_the_real_cost_is_counted(kind):
    site = site_with(kind)
    units = []

    def work(client, given, meter):
        for unit in range(5):
            meter.check()
            use_the_model(float(kind.cost_cap_usd) * 0.6)
            units.append(unit)

    site.work = work
    answer = start(site, kind)
    site.deliver()
    run = site.run_of(answer)
    assert units == [0, 1] and (run["runStatus"], run["outcomeReason"]) == ("failed", "cost_cap")
    assert float(site.committed_usd()) == pytest.approx(float(kind.cost_cap_usd) * 1.2) and site.reserved_usd() == 0


@every_paid_kind
def test_a_killed_paid_job_is_charged_what_was_set_aside(kind):
    site = site_with(kind)
    site.dies = True
    start(site, kind)
    site.deliver()
    assert site.committed_usd() == kind.estimate_usd and site.reserved_usd() == 0


@every_kind
def test_a_redelivered_dead_job_runs_once_more_only_when_it_is_safe_to_repeat(kind):
    site = site_with(kind)
    answer = start(site, kind)
    site.run_of(answer).update(runStatus="started", startedAt="2026-12-25T12:00:01Z")
    site.deliver(receive_count=2)
    run = site.run_of(answer)
    if kind.safe_to_repeat:
        assert len(site.worked) == 1 and run["outcome"] == "acted" and run["attempt"] == 2
    else:
        assert site.worked == [] and (run["runStatus"], run["outcome"]) == ("failed", "unknown")
    assert site.deliver(receive_count=2)["duplicate"] is True and len(site.worked) <= 1


def paused(site):
    site.document["site"].update(paused=True, pausedReason="Moving house")


def halted(site):
    spend_ledger.set_halt(site.ledger, tenant_id="alpha", reason="A leak", by="Ada", moment=datetime.now(timezone.utc))


def on_hold(site):
    site.world.newsroom_hold = {"held": True, "since": None}


def unreadable_policy(site):
    site.policy_failure = RuntimeError("no")


@every_kind
@pytest.mark.parametrize("stop, status, reason", [(paused, "completed", "paused"), (halted, "completed", "halted"), (on_hold, "completed", "newsroom_on_hold"),
                                                   (unreadable_policy, "failed", "policy_unreadable")])
def test_a_hold_a_halt_a_pause_or_an_unreadable_policy_after_the_start_runs_nothing(kind, stop, status, reason):
    site = site_with(kind)
    answer = start(site, kind)
    stop(site)
    site.deliver()
    run = site.run_of(answer)
    assert (run["runStatus"], run["outcomeReason"]) == (status, reason) and site.worked == [] and site.committed_usd() == 0


@pytest.mark.parametrize("wrong", [
    {"key": "Bad Key"}, {"key": "x" * 33}, {"version": 0}, {"summary": " "}, {"command": "os:system"}, {"command": "rm -rf /"}, {"least_role": "reader"}, {"estimate": ""}, {"estimate": "nothing"},
    {"cap_usd": PAID.estimate_usd * 2}, {"cap_usd": PAID.estimate_usd * 0}, {"paid": False}, {"host": "elsewhere"}, {"timeout_seconds": 841}, {"longest_seconds": 10}, {"starts_per_hour": 50},
    {"host": "knowledge_pipeline"}, {"input_rule": {"word": TextField()}},
    *({"input_rule": {name: TextField(pattern="x")}} for name in ("siteBucket", "tenantId", "publication", "endpoint", "dryRun", "model", "limit", "maxCostUsd", "budget", "url", "paid", "command")),
])
def test_a_kind_declared_wrongly_does_not_load(wrong):
    with pytest.raises(JobDeclarationError):
        dataclasses.replace(PAID, **wrong)


def test_the_strict_defaults():
    kind = JobKind("defaults", 1, "Nothing.", FREE.command, estimate="model_call")
    assert (kind.least_role, kind.paid, kind.safe_to_repeat, kind.cost_cap_usd) == (ADMIN, True, False, kind.estimate_usd)


def test_the_registered_kinds_and_who_may_start_them():
    assert {key: kind.least_role for key, kind in REGISTERED.items()} == {"catch-up": EDITOR, "knowledge-run": ADMIN}
    assert not set(REGISTERED) & set(EXAMPLE_KINDS)


def test_every_registered_command_imports_and_no_module_here_runs_a_shell():
    for kind in REGISTERED.values():
        assert callable(job_kinds.command_of(kind))
        assert kind.key in EXAMPLE_INPUTS
    for source in Path(catch_up.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node, ast.Call):
                assert not any(keyword.arg == "shell" for keyword in node.keywords), source
                assert not (isinstance(node.func, ast.Attribute) and node.func.attr in ("system", "popen")), source


def test_run_ids_are_numbered_in_their_kind_and_no_other_id_is_a_jobs():
    assert records.run_id_of(FREE, 7) == "job-free-example-000007"
    assert records.kind_and_number("job-free-example-000007", EXAMPLE_KINDS) == (FREE, 7)
    for other in ("job-free-example-7", "job-free-example-0000007", "job-unknown-000001", "xjob-free-example-000007", "procedure-run-1", "job-free-example-000007\n", None, 7):
        assert records.kind_and_number(other, EXAMPLE_KINDS) is None


def test_the_file_the_child_is_given_names_a_kind_and_never_what_to_run():
    site = JobSite()
    seen = []
    site.start("free-example", {"word": "ten"})
    original = site._execute
    site._execute = lambda kind, job, seconds, **options: seen.append(json.dumps(job)) or original(kind, job, seconds, **options)
    site.deliver()
    assert "command" not in json.loads(seen[0]) and FREE.command not in seen[0]


@every_kind
def test_the_runs_command_lists_and_reads_the_job_on_the_callers_own_token(kind):
    from papyrus_content.mcp_automation_commands import StaffAutomationCommands

    site = site_with(kind)
    run_id = start(site, kind)["result"]["runId"]
    site.world.tenant_id = "alpha"
    reads = StaffAutomationCommands()
    reads.client = site.world
    asked = len(site.world.records)
    for status in ("queued", "completed"):
        with site.connected():
            listed = reads.procedure_runs(SimpleNamespace(), id=kind.procedure_key)["runs"]
        assert [(run["runId"], run["status"], run["requestedBy"]) for run in listed] == [(run_id, status, "person: ada@example.test")]
        site.deliver() if status == "queued" else None
    assert len(site.world.records) == asked


def test_the_runs_command_refuses_a_job_kind_there_is_not():
    from papyrus_content.command_runner import NotFound
    from papyrus_content.mcp_automation_commands import StaffAutomationCommands

    with pytest.raises(NotFound, match="job:catch-up"):
        StaffAutomationCommands().procedure_runs(SimpleNamespace(), id="job:no-such-kind")
