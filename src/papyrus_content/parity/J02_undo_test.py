import json

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import J02_undo, discover
from .audit import audit_captured
from .roles import ADMIN

WORDS = "references undo-automatic-acceptance"
EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
ARGUMENTS = {"corpusKey": "anth-us", "since": "2026-12-26T00:00:00Z", "reason": "Ryan asked to undo the first run"}


class SiteWithAcceptedReferences:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, *, group):
        self.group = group
        self.reopened = []
        self.accepted = [
            {"id": "by-machine", "versionState": "current", "curationStatus": "accepted", "curationStatusUpdatedBy": "auto:cyclotron", "curationActorKind": "cyclotron",
             "curationStatusUpdatedAt": "2026-12-26T03:41:00Z", "title": "Accepted by the machine"},
            {"id": "by-person", "versionState": "current", "curationStatus": "accepted", "curationStatusUpdatedBy": "ada@example.test", "curationActorKind": "human",
             "curationStatusUpdatedAt": "2026-12-26T05:00:00Z", "title": "Accepted by a person since"},
        ]

    def list_by_index(self, index, key):
        return self.accepted if key.endswith("#accepted") else []

    def graphql(self, query, variables):
        if self.group != "admin":
            raise PermissionError(f"The site refuses reviewReferenceCuration for the {self.group} group.")
        self.reopened.append((variables["referenceId"], variables["action"], variables["note"]))
        return {"reviewReferenceCuration": {"id": variables["referenceId"]}}


@pytest.fixture(autouse=True)
def poisoned_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)


def staff_for(group, through=None):
    staff = StaffReads(SiteWithAcceptedReferences(group=group))
    staff.site_admin = group == "admin"
    if through:
        staff.through = through
    staff.available_commands = frozenset({WORDS})
    return staff


def run(principal, staff, **arguments):
    return run_command(principal, WORDS, {**ARGUMENTS, **arguments}, staff=staff)


def test_the_module_declares_the_verb_as_an_admin_write_on_a_registered_command():
    module = next(item for item in discover() if item.name == "J02_undo")
    assert list(module.moved) == [WORDS]
    verb = BY_PATH[tuple(WORDS.split())]
    assert not verb.cli_function and verb.route in BY_ROUTE and BY_ROUTE[verb.route].writes == "writes"
    assert J02_undo.MOVED[WORDS].least_role == ADMIN


def test_an_editor_is_refused_and_nothing_is_reopened():
    staff = staff_for("editor")
    with audit_captured() as records, pytest.raises(ToolForbidden, match="admin group"):
        run(EDITOR_PERSON, staff)
    assert staff.client.reopened == [] and records[0]["outcome"] == "refused"


def test_a_signed_in_account_with_no_group_is_refused():
    staff = staff_for("none")
    with pytest.raises(ToolForbidden):
        run(Principal("staff", "nobody@example.test"), staff)
    assert staff.client.reopened == []


def test_without_apply_it_only_lists_and_reopens_nothing():
    staff = staff_for("admin")
    answer = run(ADMIN_PERSON, staff, json=True)
    assert staff.client.reopened == []
    assert json.loads(answer["text"])["dryRun"] is True and [row["referenceId"] for row in answer["json"]["references"]] == ["by-machine"]


def test_with_apply_it_reopens_only_what_the_machine_decided_and_records_the_reason_the_same_on_both_surfaces():
    for through in ("cli", None):
        staff = staff_for("admin", through=through)
        run(ADMIN_PERSON, staff, apply=True)
        assert staff.client.reopened == [("by-machine", "reopen", ARGUMENTS["reason"])]


def test_an_admin_agent_must_name_the_persons_instruction():
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run(ADMIN_AGENT, staff_for("admin"), apply=True)
    staff = staff_for("admin")
    run(ADMIN_AGENT, staff, apply=True, onInstructionOf="Ada", quote="undo the first run")
    assert [item[0] for item in staff.client.reopened] == ["by-machine"]
