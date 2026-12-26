"""The attacks a signed-in editor can try on the jobs operations of the staff door, and what each one gets."""
from __future__ import annotations

import json

import pytest

from papyrus_content.door_ops.door_fakes import SITE, set_shared_stack
from papyrus_content.job_kinds.fakes import ADMIN_PERSON, EDITOR_PERSON, ENDPOINT, QUEUE_URL, SITE_BUCKET, JobSite

FORGED_FIELDS = ("wake", "request", "procedureKey", "appsyncEndpoint", "openaiKeyParameter", "trigger", "paid", "estimate", "publicationId", "siteBucket", "facts", "startedBy", "requestedBy", "actorLabel")


def test_the_whole_wake_is_built_by_the_door():
    site = JobSite()
    site.start("free-example", {"word": "ten"}, agent="Claude", actorKind="agent", onInstructionOf="Ada", quote="please", request_id="request-golden")
    message = site.messages[0]
    assert message["QueueUrl"] == QUEUE_URL and set(message) == {"QueueUrl", "MessageBody", "MessageGroupId", "MessageDeduplicationId"}
    assert json.loads(message["MessageBody"]) == {
        "wake": {"key": "procedure:job:free-example|manual|request-golden", "agent": "procedure:job:free-example", "subject": "request-golden",
                 "why": "Count something. Asked for by agent: Claude, for edie@example.test.", "scope": "*"},
        "request": {
            "publicationId": SITE, "procedureKey": "job:free-example", "appsyncEndpoint": ENDPOINT, "tenantId": "alpha", "siteBucket": SITE_BUCKET,
            "siteOrigin": "https://news.example.test", "siteUrls": {"items": "/stories"},
            "job": {"kind": "free-example", "version": 1, "runId": "job-free-example-000001", "input": {"word": "ten"}, "facts": {},
                    "startedBy": {"sub": "sub-edie", "label": "edie@example.test", "role": "editor", "actorKind": "agent", "agent": "Claude", "onInstructionOf": "Ada", "quote": "please"}},
            "trigger": {"kind": "job", "title": "Count something.", "summary": "Count something. Asked for by agent: Claude, for edie@example.test.", "serialBy": "agent"}}}


@pytest.mark.parametrize("name", FORGED_FIELDS)
def test_a_field_that_would_forge_the_wake_is_refused_at_both_levels(name):
    site = JobSite()
    assert site.start("free-example", {"word": "ten", name: "x"})["error"] == "invalid_input"
    assert site.ask("job.start", {"kind": "free-example", name: "x"})["error"] == "invalid_input"
    assert site.world.runs == {} and site.messages == []


def test_an_editor_may_not_start_or_cancel_an_admins_kind():
    site = JobSite()
    assert site.start("admin-example")["error"] == "not_authorized" and site.world.runs == {}
    run_id = site.start("admin-example", identity=ADMIN_PERSON)["result"]["runId"]
    writes = len(site.world.run_writes)
    assert site.cancel(run_id)["error"] == "not_authorized" and len(site.world.run_writes) == writes
    assert site.read(run_id)["result"]["run"]["canCancel"] is False and site.read(run_id, ADMIN_PERSON)["result"]["run"]["canCancel"] is True


def test_an_agent_of_an_admin_says_whose_instruction_it_followed():
    site = JobSite()
    for arguments in ({"actorKind": "agent"}, {"actorKind": None}, {"actorKind": "agent", "onInstructionOf": "Ada"}):
        assert site.start("admin-example", identity=ADMIN_PERSON, **arguments)["error"] == "invalid_input"
    assert site.start("admin-example", identity=ADMIN_PERSON, actorKind="agent", onInstructionOf="Ada", quote="please")["ok"] is True


def test_a_kind_that_is_not_registered_is_refused():
    site = JobSite()
    for kind in ("knowledge-run", "job:free-example", "FREE-EXAMPLE", "../free-example"):
        assert site.start(kind)["error"] == "unknown_kind"
    assert site.ask("job.list", {"kind": "knowledge-run"})["error"] == "unknown_kind"


ORDINARY_RUN = {"runStatus": "started", "tenantId": "alpha", "requestedAt": "2026-12-25T11:59:00Z", "requestedBy": "agent: finish"}


@pytest.mark.parametrize("run", [
    {"id": "procedure-run-1", "procedureKey": "ruling_finish"},
    {"id": "job-free-example-000001", "procedureKey": "ruling_finish"},
    {"id": "job-free-example-000001", "procedureKey": "job:paid-example"},
    {"id": "job-free-example-000001", "procedureKey": "ruling_job:free-example"},
    {"id": "image-round-1", "procedureKey": "image-round"},
    {"id": "job-free-example-000001", "procedureKey": "job:free-example", "tenantId": "beta"},
    {"id": "job-free-example-000001", "procedureKey": "job:free-example", "tenantId": None},
    {"id": "job-not-registered-000001", "procedureKey": "job:not-registered"},
])
def test_a_run_that_is_not_a_job_of_this_site_is_not_found_and_not_changed(run):
    site = JobSite()
    stored = {**ORDINARY_RUN, "procedureId": run["procedureKey"], **run}
    site.world.runs[run["id"]] = dict(stored)
    unknown = site.read("job-free-example-000099")
    for answer in (site.read(run["id"]), site.cancel(run["id"]), site.cancel(run["id"], ADMIN_PERSON)):
        assert answer == unknown and answer["error"] == "not_found"
    assert site.world.runs[run["id"]] == stored and site.world.run_writes == []
    assert site.ask("job.list", {})["result"]["runs"] == []


def test_the_list_reads_only_the_partitions_of_registered_kinds():
    site = JobSite()
    site.start("free-example"), site.start("paid-example")
    assert {run["kind"] for run in site.ask("job.list", {})["result"]["runs"]} == {"free-example", "paid-example"}
    assert len(site.ask("job.list", {"limit": "1"})["result"]["runs"]) == 1
    assert set(site.world.partitions_read) <= {kind.procedure_key for kind in site.kinds.values()}
    for limit in ("0", "21", "99", "-1", "ten", "1.5"):
        assert site.ask("job.list", {"limit": limit})["error"] == "invalid_input"


def test_a_cancel_that_loses_to_the_runners_finish_changes_nothing():
    site = JobSite()
    run_id = site.start("free-example")["result"]["runId"]
    run = site.world.runs[run_id]
    run["runStatus"] = "started"
    site.world.before_run_write = lambda: run.update(runStatus="completed", outcome="acted", resultSummary="Counted.")
    assert site.cancel(run_id)["error"] == "constraint_conflict"
    assert (run["outcome"], run["resultSummary"], run.get("outcomeReason")) == ("acted", "Counted.", None)


def test_a_cancel_of_a_queued_job_the_runner_just_took_becomes_a_request_to_stop():
    site = JobSite()
    run_id = site.start("free-example")["result"]["runId"]
    site.world.before_run_write = lambda: site.world.runs[run_id].update(runStatus="started")
    assert site.cancel(run_id)["result"] == {"runId": run_id, "status": "started", "cancelRequested": True}
    assert site.cancel(run_id)["result"]["cancelRequested"] is True


@pytest.mark.parametrize("index_is_behind", [False, True])
def test_many_starts_at_once_make_one_run_and_one_message(index_is_behind):
    site = JobSite()
    if index_is_behind:
        site.world.missing_from_the_index = {f"job-free-example-{number:06d}" for number in range(1, 60)}
    others = []

    def another_start_first():
        others.append(site.start("free-example"))

    site.world.before_run_write = another_start_first
    answers = [site.start("free-example") for _ in range(50)] + others
    assert sum(1 for answer in answers if answer["ok"]) == 1 and {answer["error"] for answer in answers if not answer["ok"]} == {"already_running"}
    assert len(site.world.runs) == len(site.messages) == 1


def test_a_late_index_costs_a_second_look_and_never_a_second_run():
    site = JobSite()
    for number in range(1, 4):
        assert site.start("free-example")["result"]["runId"] == f"job-free-example-{number:06d}"
        site.deliver()
    site.world.missing_from_the_index = set(site.world.runs)
    assert site.start("free-example")["result"]["runId"] == "job-free-example-000004"
    assert site.start("free-example")["runId"] == "job-free-example-000004"


def test_starting_and_canceling_in_a_loop_stops_at_the_hourly_limit():
    site = JobSite()
    codes = []
    for _ in range(12):
        answer = site.start("free-example")
        codes.append(answer.get("error"))
        if answer["ok"]:
            site.cancel(answer["result"]["runId"])
    assert codes == [None] * 10 + ["too_many_starts"] * 2
    site.now = "2026-12-25T13:00:01Z"
    assert site.start("free-example")["ok"] is True


def test_the_same_request_twice_makes_one_run():
    site = JobSite()
    assert site.start("free-example", request_id="request-twice")["ok"] is True
    assert site.start("free-example", request_id="request-twice")["error"] == "already_received"
    assert len(site.world.runs) == len(site.messages) == 1


def test_a_wake_that_cannot_be_sent_closes_its_run_and_frees_the_kind():
    site = JobSite()
    site.queue_failure = RuntimeError("denied: a-secret-detail")
    answer = site.start("free-example")
    assert (answer["error"], answer["runId"]) == ("not_sent", "job-free-example-000001") and "secret" not in json.dumps([answer, site.world.logged])
    run = site.world.runs[answer["runId"]]
    assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("failed", "failed", "not_sent")
    site.queue_failure = None
    assert site.start("free-example")["result"]["runId"] == "job-free-example-000002"


def test_a_site_with_no_agents_a_shared_stack_and_a_hold_start_nothing(monkeypatch):
    no_agents = JobSite()
    no_agents.has_a_queue = False
    assert no_agents.start("free-example")["error"] == "not_available"
    held = JobSite()
    held.world.hold = {"held": True, "since": None}
    assert held.start("free-example")["error"] == "newsroom_on_hold"
    set_shared_stack(monkeypatch, True)
    shared = JobSite()
    editor_of_a_tenant = {**EDITOR_PERSON, "claims": {**EDITOR_PERSON["claims"], "papyrus_tenant_editor": "alpha"}}
    assert shared.start("free-example", identity=editor_of_a_tenant)["error"] == "not_available"
    assert no_agents.world.runs == held.world.runs == shared.world.runs == {}


@pytest.mark.parametrize("kind, status, since, after, closed_as", [
    ("free-example", "queued", "requestedAt", "12:29:00", None), ("free-example", "queued", "requestedAt", "12:31:00", ("failed", "never_started")),
    ("free-example", "started", "startedAt", "12:31:00", None), ("free-example", "started", "startedAt", "12:33:00", ("unknown", "expired")),
    ("pipeline-example", "running", "startedAt", "13:59:00", None), ("pipeline-example", "running", "startedAt", "14:01:00", ("unknown", "expired")),
])
def test_a_run_that_can_no_longer_be_running_does_not_block_its_kind(kind, status, since, after, closed_as):
    site = JobSite()
    run_id = site.start(kind)["result"]["runId"]
    run = site.world.runs[run_id]
    run.update({"runStatus": status, since: "2026-12-25T12:00:00Z"})
    site.now = f"2026-12-25T{after}Z"
    answer = site.start(kind)
    if closed_as is None:
        assert (answer["error"], answer["runId"]) == ("already_running", run_id)
        return
    assert answer["ok"] is True and (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("failed", *closed_as)


def test_the_wake_of_a_run_closed_as_never_started_runs_nothing_when_it_arrives_late():
    site = JobSite()
    site.start("free-example")
    site.now = "2026-12-25T12:31:00Z"
    site.start("free-example")
    assert site.deliver(0)["duplicate"] is True and site.worked == []
    site.deliver(1)
    assert len(site.worked) == 1


def test_a_row_is_written_with_fixed_columns_only():
    site = JobSite()
    run_id = site.start("free-example")["result"]["runId"]
    site.cancel(run_id)
    (_, created), (_, canceled) = site.world.run_writes
    assert set(created) == {"id", "procedureId", "procedureKey", "procedureVersionId", "procedureVersionNumber", "runStatus", "wakeKey", "requestedBy", "requestedAt", "newsroomFeedKey", "tenantId"}
    assert set(canceled) == {"id", "runStatus", "outcome", "outcomeReason", "resultSummary", "finishedAt"}


def test_a_site_with_no_tenant_starts_and_reads_its_own_jobs():
    site = JobSite(tenant=None)
    run_id = site.start("free-example")["result"]["runId"]
    assert "tenantId" not in site.world.runs[run_id] and "tenantId" not in site.wake()["request"]
    assert site.read(run_id)["ok"] is True
