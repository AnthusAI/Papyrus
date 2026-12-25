import json

import boto3
import pytest

from .. import command_registry
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import A16, discover
from .audit import audit_captured
from .roles import ADMIN

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
VERB_WORDS = ["system config start-spime-history", "system config set-spime-mode", "system config set-publish-approval"]
WRITABLE_BY_ADMIN = {"EditorialCheckSettings"}
READABLE_BY_EDITOR_ONLY = {"EditorialCheckSettings"}


class SiteThatEnforcesTheGroupRules:
    """A fake site: the admin group may write the settings row and an editor may only read it, as the schema says."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, *, group="admin"):
        self.group = group
        self.rows = {}
        self.writes = []

    def _may_write(self, model):
        if self.group != "admin" or model not in WRITABLE_BY_ADMIN:
            raise PermissionError(f"The site refuses a write to {model} for the {self.group} group.")

    def get_record(self, model, record_id):
        return self.rows.get((model, record_id))

    def create_record(self, model, payload):
        self._may_write(model)
        self.rows[(model, payload["id"])] = dict(payload)
        self.writes.append(("create", model, payload["id"]))

    def update_record(self, model, payload):
        self._may_write(model)
        self.rows[(model, payload["id"])].update(payload)
        self.writes.append(("update", model, payload["id"]))

    def update_record_if(self, model, payload, condition):
        self._may_write(model)
        row = self.rows[(model, payload["id"])]
        if "spimesRolloutAt" in condition and row.get("spimesRolloutAt"):
            return False
        row.update(payload)
        self.writes.append(("update-if", model, payload["id"]))
        return True

    def upsert(self, model, payload):
        self._may_write(model)
        self.rows.setdefault((model, payload["id"]), {}).update(payload)
        self.writes.append(("upsert", model, payload["id"]))
        return payload["id"]


@pytest.fixture(autouse=True)
def poisoned_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)


def staff_for(*, admin, through=None, client=None):
    staff = StaffReads(client or SiteThatEnforcesTheGroupRules(group="admin" if admin else "editor"))
    staff.site_admin = admin
    if through:
        staff.through = through
    staff.available_commands = frozenset(VERB_WORDS)
    return staff


def run(words, principal, staff, **arguments):
    return run_command(principal, words, arguments, staff=staff)


def test_the_module_declares_the_three_verbs_as_admin_writes_on_registered_commands():
    module = next(item for item in discover() if item.name == "A16")
    assert sorted(module.moved) == sorted(VERB_WORDS)
    for words in VERB_WORDS:
        verb = BY_PATH[tuple(words.split())]
        assert not verb.cli_function and verb.route in BY_ROUTE and BY_ROUTE[verb.route].writes == "writes"
        assert A16.MOVED[words].least_role == ADMIN


@pytest.mark.parametrize("words,arguments", [("system config start-spime-history", {}), ("system config set-spime-mode", {"mode": "full"}),
                                             ("system config set-publish-approval", {"approval": "required"})])
def test_an_editor_is_refused_with_one_plain_message_and_nothing_is_written(words, arguments):
    staff = staff_for(admin=False)
    with audit_captured() as records, pytest.raises(ToolForbidden, match="admin group"):
        run(words, EDITOR_PERSON, staff, **arguments)
    assert staff.client.writes == [] and records[0]["outcome"] == "refused" and records[0]["person"] == "ed@example.test"


def test_set_publish_approval_answers_the_same_from_the_command_line_and_the_hosted_tools():
    answers = []
    for through in ("cli", None):
        staff = staff_for(admin=True, through=through)
        answers.append(run("system config set-publish-approval", ADMIN_PERSON, staff, approval="required"))
        stored = json.loads(staff.client.rows[("EditorialCheckSettings", "publish-gate")]["settings"])
        assert stored["approval"] == "required" and stored["updatedBy"] == "ada@example.test"
    assert answers[0] == answers[1] == {"text": "publish-gate\tapproval not_required -> required\twritten\n", "exitCode": 0}


def test_set_publish_approval_dry_run_writes_nothing_and_json_carries_before_and_after():
    staff = staff_for(admin=True)
    answer = run("system config set-publish-approval", ADMIN_PERSON, staff, approval="required", dryRun=True, json=True)
    assert staff.client.writes == [] and answer["json"] == {"ok": True, "dryRun": True, "before": "not_required", "approval": "required", "changed": True}


def test_an_agent_may_not_turn_approval_off_but_may_turn_it_on_when_it_quotes_the_instruction():
    staff = staff_for(admin=True)
    given = {"onInstructionOf": "Ada", "quote": "turn approval on"}
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run("system config set-publish-approval", ADMIN_AGENT, staff, approval="required")
    with audit_captured() as records:
        run("system config set-publish-approval", ADMIN_AGENT, staff, approval="required", **given)
        with pytest.raises(ToolForbidden, match="only a person"):
            run("system config set-publish-approval", ADMIN_AGENT, staff, approval="not_required", **given)
    stored = json.loads(staff.client.rows[("EditorialCheckSettings", "publish-gate")]["settings"])
    assert stored["approval"] == "required" and "agent-1" in stored["updatedBy"] and "ada@example.test" in stored["updatedBy"]
    changed = [record for record in records if record["outcome"] == "changed"][0]
    assert (changed["approvalBefore"], changed["approvalAfter"], changed["person"], changed["agentSubject"], changed["onInstructionOf"]) == (
        "not_required", "required", "ada@example.test", "agent-1", "Ada")


def test_the_audit_record_of_a_person_names_the_person_with_before_and_after():
    staff = staff_for(admin=True)
    with audit_captured() as records:
        run("system config set-publish-approval", ADMIN_PERSON, staff, approval="required")
    changed = [record for record in records if record["outcome"] == "changed"][0]
    assert changed["actorKind"] == "person" and changed["person"] == "ada@example.test" and changed["role"] == "admin" and changed["changed"] is True


def test_start_spime_history_records_one_instant_and_a_second_start_returns_the_same_one():
    staff = staff_for(admin=True)
    first = run("system config start-spime-history", ADMIN_PERSON, staff)
    second = run("system config start-spime-history", ADMIN_PERSON, staff)
    assert first["text"] == second["text"] and first["text"].strip().endswith("Z") and first["exitCode"] == 0
    assert run("system config start-spime-history", ADMIN_PERSON, staff_for(admin=True, through="cli"))["text"].strip().endswith("Z")


def test_set_spime_mode_answers_the_same_on_both_surfaces_and_refuses_a_mode_it_does_not_have():
    answers = [run("system config set-spime-mode", ADMIN_PERSON, staff_for(admin=True, through=through), mode="published") for through in ("cli", None)]
    assert answers[0] == answers[1] and answers[0]["text"].startswith("Story history mode: published.")
    with pytest.raises(InvalidArgument):
        run("system config set-spime-mode", ADMIN_PERSON, staff_for(admin=True), mode="loud")


def test_an_admin_agent_must_quote_the_instruction_for_the_history_verbs():
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run("system config set-spime-mode", ADMIN_AGENT, staff_for(admin=True), mode="off")
    answer = run("system config set-spime-mode", ADMIN_AGENT, staff_for(admin=True), mode="off", onInstructionOf="Ada", quote="turn it off")
    assert answer["exitCode"] == 0


def test_the_connector_refuses_the_flags_that_choose_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run("system config set-spime-mode", ADMIN_PERSON, staff_for(admin=True), mode="off", site="other")


def test_the_verbs_left_in_the_ledger_are_not_declared_here():
    assert not {"system content prune-attachments", "system site create-publication", "system content recount-newsroom-summary",
                "system messages repair-status"} & set(A16.MOVED)
    assert command_registry.BY_PATH[("system", "content", "prune-attachments")].cli_function
