from __future__ import annotations

import copy
import json
from types import SimpleNamespace

import boto3
import pytest

from papyrus_content.door_ops import b01
from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import RUNNER_IDENTITY, SITE, AccountWithAMonitoringTable, DoorWorld, MonitorRows, door_event, person, set_shared_stack
from papyrus_content.tenant_context import build_event_tenant_context

EDITOR_PERSON = person("edie", "editor")
ADMIN_PERSON = person("ada", "admin")
NOBODY = person("nora")
SKIP = {"monitorId": "ttab", "procedureKey": "ruling-analysis", "sourceId": "1-A", "reason": "Done by hand"}
READING = {"publicationId": SITE}
CHANGED_BY_A_SKIP = {"status", "reason", "skippedBy", "skippedAt", "skippedProvenance"}


@pytest.fixture()
def rows(monkeypatch):
    monkeypatch.setenv("PAPYRUS_DOOR_SITE_ID", SITE)
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "alpha")
    monkeypatch.delenv(b01.MONITORING_TABLE_ENVIRONMENT_VARIABLE, raising=False)
    set_shared_stack(monkeypatch, False)
    table = MonitorRows()
    monkeypatch.setattr(b01, "monitoring_table", lambda: table)
    return table


def ask(operation, fields, identity=EDITOR_PERSON, world=None, **arguments):
    world = world or DoorWorld()
    event = door_event(STAFF_DOOR, operation, fields, identity=identity, **arguments)
    return run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=world.services, log=world.logged.append)


@pytest.mark.parametrize("identity", [EDITOR_PERSON, ADMIN_PERSON])
@pytest.mark.parametrize("status", ["deferred", "notRunnable", "startFailed"])
def test_an_editor_and_an_admin_skip_a_waiting_row_and_only_the_five_attributes_change(rows, identity, status):
    row = rows.add("1-A", status)
    before = copy.deepcopy(row)
    answer = ask("trigger.skip", SKIP, identity, actorKind="person")
    assert answer["result"]["from"] == status and answer["result"]["to"] == "skipped"
    assert {name for name in row if row.get(name) != before.get(name)} == CHANGED_BY_A_SKIP
    assert row["reason"] == "Done by hand"


def test_the_row_names_the_person_and_the_agent_acting_for_them(rows):
    row = rows.add("1-A", "deferred")
    ask("trigger.skip", {**SKIP, "agent": "claude"}, actorKind="agent", onInstructionOf="Edie", quote="Skip that one")
    assert row["skippedBy"] == "agent: claude, for edie@example.test"
    assert row["skippedProvenance"] == {"actorKind": "agent", "person": "edie@example.test", "personSub": EDITOR_PERSON["claims"]["sub"], "agent": "claude", "onInstructionOf": "Edie",
                                        "quote": "Skip that one"}


def test_a_row_of_another_publication_is_not_found_and_not_changed(rows):
    other = rows.add("1-A", "deferred", publication="another-site")
    answer = ask("trigger.skip", SKIP)
    assert answer["error"] == "not_found" and other["status"] == "deferred"
    assert rows.updates[0]["Key"]["sk"].startswith(f"TRIGGER#{SITE}#")
    assert ask("trigger.skip", {**SKIP, "publicationId": "another-site"})["error"] == "invalid_input"
    assert ask("trigger.skip", {**SKIP, "procedureKey": "x#y"})["error"] == "invalid_input"
    assert ask("trigger.skip", {**SKIP, "monitorId": "a#b"})["error"] == "invalid_input"


def test_a_row_that_does_not_exist_is_never_made(rows):
    answer = ask("trigger.skip", SKIP)
    assert (answer["error"], rows.rows) == ("not_found", {}) and "no trigger row" in answer["message"]


@pytest.mark.parametrize("status, words", [("running", "is running, not waiting"), ("completed", "is completed, not waiting"), ("skipped", "already skipped")])
def test_a_row_that_does_not_wait_is_refused_with_the_reason(rows, status, words):
    row = rows.add("1-A", status)
    answer = ask("trigger.skip", SKIP)
    assert answer["ok"] is False and words in answer["message"] and row["status"] == status


@pytest.mark.parametrize("operation, fields", [("trigger.skip", SKIP), ("catch_up.listeners", READING), ("catch_up.quiet_window", {**READING, "agent": "finish", "subject": "story-1"}),
                                               ("job.start", {"kind": "catch-up"})])
@pytest.mark.parametrize("identity", [NOBODY, RUNNER_IDENTITY])
def test_an_account_with_no_group_and_an_aws_role_are_refused(rows, operation, fields, identity):
    answer = ask(operation, fields, identity)
    assert answer["error"] == "not_authorized" and answer["message"] and rows.updates == []


def test_no_operation_runs_on_a_shared_stack():
    assert all(not operation.tenant_safe for operation in b01.OPERATIONS)


@pytest.fixture()
def account_with(monkeypatch):
    def connect(parameters, **options):
        account = AccountWithAMonitoringTable(parameters, **options)
        monkeypatch.setattr(boto3, "client", account.client)
        monkeypatch.setattr(boto3, "resource", account.resource)
        return account

    monkeypatch.setenv("PAPYRUS_DOOR_SITE_ID", SITE)
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "alpha")
    monkeypatch.delenv(b01.MONITORING_TABLE_ENVIRONMENT_VARIABLE, raising=False)
    set_shared_stack(monkeypatch, False)
    return connect


@pytest.mark.parametrize("identity", [EDITOR_PERSON, ADMIN_PERSON])
def test_the_tables_name_is_read_from_the_monitoring_stacks_parameter_and_no_other_is_read(account_with, identity):
    account = account_with({"/papyrus/monitoring/table-name": "papyrus-monitoring-MonitoringTable-EXAMPLE"})
    row = account.rows.add("1-A", "deferred")
    assert ask("trigger.skip", SKIP, identity)["result"]["to"] == "skipped" and row["status"] == "skipped"
    assert account.parameters_read == ["/papyrus/monitoring/table-name"] and account.tables_opened == ["papyrus-monitoring-MonitoringTable-EXAMPLE"]


def test_a_name_the_build_gave_is_used_and_no_parameter_is_read(account_with, monkeypatch):
    account = account_with({})
    account.rows.add("1-A", "deferred")
    monkeypatch.setenv(b01.MONITORING_TABLE_ENVIRONMENT_VARIABLE, "papyrus-monitoring-MonitoringTable-GIVEN")
    assert ask("trigger.skip", SKIP)["ok"] is True
    assert (account.parameters_read, account.tables_opened) == ([], ["papyrus-monitoring-MonitoringTable-GIVEN"])


def test_an_account_with_no_monitoring_table_is_refused_in_plain_words(account_with):
    account = account_with({"/papyrus/another/parameter": "x"})
    answer = ask("trigger.skip", SKIP)
    assert answer["error"] == "not_available" and "no monitoring table" in answer["message"] and "nothing was skipped" in answer["message"]
    assert account.parameters_read == ["/papyrus/monitoring/table-name"] and account.tables_opened == []


def test_a_parameter_that_cannot_be_read_is_not_reported_as_a_missing_table(account_with):
    account = account_with({}, refusal_code="AccessDeniedException")
    answer = ask("trigger.skip", SKIP)
    assert answer["ok"] is False and answer["error"] != "not_available" and account.tables_opened == []


def test_a_person_with_no_group_is_refused_before_any_parameter_is_read(account_with):
    account = account_with({"/papyrus/monitoring/table-name": "papyrus-monitoring-MonitoringTable-EXAMPLE"})
    assert ask("trigger.skip", SKIP, NOBODY)["error"] == "not_authorized"
    assert (account.parameters_read, account.tables_opened) == ([], [])


def test_the_listener_index_is_read_by_its_version_in_the_sites_own_folder(rows, monkeypatch):
    read = []
    monkeypatch.setattr(b01, "read_site_object", lambda key: read.append(key) or b'{"changes": {}}')
    assert ask("catch_up.listeners", {**READING, "version": "7"})["result"] == {"document": {"changes": {}}}
    assert read == ["tenants/alpha/site/listeners/7.json"]
    assert ask("catch_up.listeners", READING)["result"] == {"document": None}
    assert ask("catch_up.listeners", {**READING, "version": "../agents"})["error"] == "invalid_input"
    assert ask("catch_up.listeners", {"publicationId": "another-site", "version": "7"})["error"] == "not_found"
    assert len(read) == 1


def test_a_pending_quiet_window_is_read_from_the_sites_own_group_by_a_follow_up_name(rows, monkeypatch):
    asked = []
    group = b01.site_schedules(SITE).group

    def schedules(publication):
        return SimpleNamespace(due_at=lambda name: asked.append((publication, name)) or "2026-12-25T15:36:00Z")

    monkeypatch.setattr(b01, "site_schedules", schedules)
    assert ask("catch_up.quiet_window", {**READING, "agent": "finish", "subject": "story-1"})["result"] == {"dueAt": "2026-12-25T15:36:00Z"}
    assert group == f"papyrus-{SITE}-agent-schedules" and asked[0][0] == SITE and asked[0][1].startswith("follow-up-")


def test_the_audit_record_holds_who_asked_and_no_value_of_the_input(rows):
    world = DoorWorld()
    rows.add("1-A", "deferred")
    ask("trigger.skip", SKIP, world=world, actorKind="agent", onInstructionOf="Edie")
    record = next(iter(world.records.values()))
    assert (record["callerLabel"], record["actorKind"], record["onInstructionOf"]) == ("edie@example.test", "agent", "Edie")
    assert "Done by hand" not in json.dumps(world.records)
