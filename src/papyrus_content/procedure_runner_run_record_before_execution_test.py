"""An agent's run records its responsibility, policy version and rung before its procedure runs, so the gated write door finds the run recorded for the responsibility it writes as."""
from pathlib import Path
from unittest import mock

import pytest

from papyrus_content import procedure_runner
from papyrus_content.agent_gate import door
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.agent_policy.run_gate import PersonStart, RunDecision

ENDPOINT = "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql"
RUN_ID = "procedure-run-wake-e9a44047c4ed3534bab53097cba4e38b"
POLICY_STATE = PolicyState(7, {"agents": {"announce": {"rung": "prepare"}}})


def wake(origin):
    return {"appsyncEndpoint": ENDPOINT, "procedureKey": "announce_story", "wakeKey": f"announce|s|s-v1|{origin}", "tenantId": "alpha", "siteBucket": "bucket",
            "actorLabel": "announce", "input": {}, "trigger": {"kind": origin, "automationId": "automation-announce", "referenceId": "reference-1"}}


class SitesRunRecords:
    def __init__(self):
        self.rows = {RUN_ID: {"id": RUN_ID, "runStatus": "started", "responsibility": None, "policyVersion": None}}

    def get_record_with_fields(self, model, record_id, fields):
        return self.rows.get(record_id)

    def graphql(self, query, variables):
        return {"startNewsroomProcedureRun": {"runId": RUN_ID, "duplicate": False, "procedureVersionId": "version-1"}}

    def record_update(self, payload):
        row = self.rows[payload["id"]]
        row.update({name: value for name, value in payload.items() if name in ("runStatus", "responsibility", "policyVersion", "rung")})
        return {}


@pytest.fixture
def site(monkeypatch):
    records = SitesRunRecords()
    monkeypatch.setattr(procedure_runner, "update_cloud_procedure_run_record", lambda client, payload: records.record_update(payload))
    monkeypatch.setattr(procedure_runner, "load_published_procedure", lambda client, key, version: {"source": "", "skills": {}, "version": {"id": "version-1"}})
    monkeypatch.setattr(procedure_runner, "materialize", lambda workdir, source, skills: Path(workdir) / "procedure.tac")
    monkeypatch.setattr(procedure_runner.run_end, "settle", lambda *arguments, **keywords: None)
    return records


class AnnounceIsAdopted:
    def decide(self, request):
        return RunDecision(True, "announce", "prepare", 7, state=POLICY_STATE, paid=False)


def procedure_that_writes_through_the_door(site):
    def execute(workdir, source_path, input_payload, *, timeout_seconds, environment):
        request = door.DoorRequest(RUN_ID, "announce", 7, ("announcements_compose",), "AnnouncementDecision", "create", {}, None)
        door._check_run(site, request)
        return {"success": True, "output": {"outcome": "nothing", "outcomeReason": "nothing_to_do"}, "seconds": 1}
    return execute


@pytest.mark.parametrize("origin", ["event", "monitor", "schedule", "manual", "catch_up"])
def test_every_way_a_run_starts_records_its_responsibility_before_the_procedure_writes_through_the_door(site, origin):
    result = procedure_runner.run_procedure_request(wake(origin), client=site, policy=AnnounceIsAdopted(), execute=procedure_that_writes_through_the_door(site),
                                                    seconds_available=300, environment={}, now=lambda: "2026-12-25T21:09:00Z")
    assert result["error"] is None and result["runStatus"] == "completed"
    assert (site.rows[RUN_ID]["responsibility"], site.rows[RUN_ID]["policyVersion"]) == ("announce", 7)


def test_the_door_still_refuses_a_run_recorded_for_another_responsibility(site):
    site.rows[RUN_ID]["responsibility"] = "rate"
    request = door.DoorRequest(RUN_ID, "announce", 7, ("announcements_compose",), "AnnouncementDecision", "create", {}, None)
    with pytest.raises(door.DoorRefused) as refused:
        door._check_run(site, request)
    assert refused.value.code == "responsibility_mismatch"


def test_a_person_started_run_has_no_responsibility_to_record(site):
    recorded = []
    site.record_update = lambda payload: recorded.append(payload) or {}
    procedure_runner.run_procedure_request(wake("manual"), client=site, policy=PersonStart(), execute=lambda *a, **k: {"success": True, "output": {"outcome": "nothing", "outcomeReason": "x"}, "seconds": 1},
                                           seconds_available=300, environment={}, now=lambda: "2026-12-25T21:09:00Z")
    assert all(payload.get("responsibility") is None for payload in recorded)
