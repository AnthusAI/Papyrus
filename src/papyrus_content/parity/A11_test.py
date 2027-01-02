import json
from pathlib import Path

import pytest

from .. import command_registry
from ..command_registry import BY_PATH
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import A11
from .audit import audit_captured
from .probe import Recorder, poisoned_world
from .roles import ADMIN, EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "decide against the vote"}
MOVED_WORDS = ("readers file-proposal", "readers list-proposals", "readers show-proposal", "readers move-proposal", "readers approve-proposal",
               "readers decline-proposal", "readers override-proposal", "readers pin-proposal")
ROLE_OF_WORDS = {words: (ADMIN if words == "readers override-proposal" else EDITOR) for words in MOVED_WORDS}


def proposal_row(identifier, state):
    return {"id": identifier, "kind": "rename", "title": f"Proposal {identifier}", "summary": None, "body": "Rename the topic.", "targets": json.dumps([{"type": "concept", "id": "agents"}]),
            "evidence": None, "proposer": "ed@example.test", "state": state, "history": json.dumps([]), "communityResult": None, "pinned": False, "held": False, "override": None,
            "exclusions": json.dumps([]), "needsLook": None, "createdAt": "2026-10-01T00:00:00Z", "updatedAt": "2026-10-01T00:00:00Z"}


class FakeProposalSite:
    """A site that holds proposals and answers the proposal mutations and reads; it records each call so a test sees what was sent."""

    tenant_id = None

    def __init__(self):
        self.rows = {"proposal-1": proposal_row("proposal-1", "editor_review"), "proposal-2": proposal_row("proposal-2", "draft")}
        self.sent = []

    def graphql(self, query, variables):
        self.sent.append((query, dict(variables)))
        if "fileProposal(" in query:
            self.rows["proposal-new"] = {**proposal_row("proposal-new", "draft"), "title": variables["title"], "body": variables["body"], "targets": variables.get("targets")}
            return {"fileProposal": {"status": "ok", "id": "proposal-new"}}
        if "transitionProposal(" in query:
            self.rows[variables["proposalId"]]["state"] = variables["state"]
            return {"transitionProposal": {"status": "ok", "id": variables["proposalId"]}}
        if "editProposal(" in query:
            self.rows[variables["proposalId"]]["pinned"] = variables["action"] == "pin"
            return {"editProposal": {"status": "ok", "id": variables["proposalId"]}}
        if "listProposals(" in query:
            return {"listProposals": {"items": [dict(row) for row in self.rows.values()], "nextToken": None}}
        if "getProposal(" in query:
            return {"getProposal": self.rows.get(variables["id"])}
        raise AssertionError(f"Unexpected query {query}")


def staff_for(*, admin, through=None):
    staff = StaffReads(client=FakeProposalSite())
    staff.site_admin = admin
    if through:
        staff.through = through
    return staff


def run(principal, words, staff, **arguments):
    return run_command(principal, BY_PATH[tuple(words.split())], arguments, staff=staff)


def test_the_module_moves_all_eight_verbs_onto_registered_commands_with_the_stated_roles():
    assert "A11" in command_registry.PARITY.module_names
    assert set(A11.MOVED) == set(MOVED_WORDS)
    for words in MOVED_WORDS:
        verb = BY_PATH[tuple(words.split())]
        assert not verb.cli_function and verb.lane == "editorial"
        assert command_registry.PARITY.declarations[words].least_role == ROLE_OF_WORDS[words]


def test_an_editor_files_lists_shows_moves_approves_declines_and_pins_with_no_aws_call():
    staff = staff_for(admin=False)
    recorder = Recorder()
    with poisoned_world(recorder):
        filed = run(EDITOR_PERSON, "readers file-proposal", staff, kind="rename", title="Rename it", body="Because.", target=["concept:agents"])
        listed = run(EDITOR_PERSON, "readers list-proposals", staff, state="draft")
        shown = run(EDITOR_PERSON, "readers show-proposal", staff, proposal="proposal-1")
        moved = run(EDITOR_PERSON, "readers move-proposal", staff, proposal="proposal-2", to="in_steering")
        approved = run(EDITOR_PERSON, "readers approve-proposal", staff, proposal="proposal-1", reason="Good")
        declined = run(EDITOR_PERSON, "readers decline-proposal", staff, proposal="proposal-2")
        pinned = run(EDITOR_PERSON, "readers pin-proposal", staff, proposal="proposal-1")
    assert recorder.aws_calls == []
    assert "proposals\tcreate\tproposal-new\tdraft" in filed["text"] and staff.client.rows["proposal-new"]["body"] == "Because."
    assert "proposal-2\tdraft" in listed["text"] and "proposal-1" not in listed["text"]
    assert "proposal-1\teditor_review\trename\tProposal proposal-1" in shown["text"] and "Rename the topic." in shown["text"]
    assert "proposals\ttransition\tproposal-2\tin_steering" in moved["text"]
    assert "proposals\tapprove\tproposal-1\tapproved" in approved["text"] and staff.client.rows["proposal-1"]["state"] == "approved"
    assert "proposals\tdecline\tproposal-2\tdeclined" in declined["text"] and staff.client.rows["proposal-2"]["state"] == "declined"
    assert "proposals\tpin\tproposal-1" in pinned["text"] and staff.client.rows["proposal-1"]["pinned"] is True


def test_the_command_line_and_the_hosted_tools_give_the_same_answer():
    on_the_command_line = run(EDITOR_PERSON, "readers list-proposals", staff_for(admin=False, through="cli"), json=True)
    hosted = run(EDITOR_PERSON, "readers list-proposals", staff_for(admin=False), json=True)
    assert on_the_command_line == hosted and on_the_command_line["exitCode"] == 0


def test_the_proposal_body_may_come_from_a_file_on_the_command_line_and_as_text_on_the_hosted_tools(tmp_path):
    path = tmp_path / "proposal.md"
    path.write_text("From a file.", encoding="utf-8")
    staff = staff_for(admin=False, through="cli")
    staff.local_inputs = {"bodyFile": str(path)}
    run(EDITOR_PERSON, "readers file-proposal", staff, kind="rename", title="Title")
    assert staff.client.rows["proposal-new"]["body"] == "From a file."
    hosted = staff_for(admin=False)
    run(EDITOR_PERSON, "readers file-proposal", hosted, kind="rename", title="Title", body="As text.")
    assert hosted.client.rows["proposal-new"]["body"] == "As text."


def test_an_editor_is_refused_the_override_with_one_plain_message_and_nothing_is_sent():
    staff = staff_for(admin=False)
    with audit_captured() as records:
        with pytest.raises(ToolForbidden, match="admin group"):
            run(EDITOR_PERSON, "readers override-proposal", staff, proposal="proposal-1", result="declined", reason="Too broad")
    assert staff.client.sent == [] and [record["outcome"] for record in records] == ["refused"]


def test_an_admin_overrides_and_an_agent_must_quote_the_instruction_and_the_audit_names_both():
    staff = staff_for(admin=True)
    answer = run(ADMIN_PERSON, "readers override-proposal", staff, proposal="proposal-1", result="declined", reason="Too broad")
    assert "proposals\toverride\tproposal-1\tdeclined" in answer["text"] and staff.client.rows["proposal-1"]["state"] == "overridden_by_editor"
    with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
        run(ADMIN_AGENT, "readers override-proposal", staff, proposal="proposal-2", result="approved", reason="Fine")
    with audit_captured() as records:
        run(ADMIN_AGENT, "readers override-proposal", staff, proposal="proposal-2", result="approved", reason="Fine", **INSTRUCTION)
    assert records[-1]["person"] == "ada@example.test" and records[-1]["agentSubject"] == "agent-1" and records[-1]["onInstructionOf"] == "Ada" and records[-1]["outcome"] == "done"


def test_an_editor_action_names_the_person_in_the_record_of_who_acted():
    with audit_captured() as records:
        run(EDITOR_PERSON, "readers pin-proposal", staff_for(admin=False), proposal="proposal-1")
    assert records[-1]["person"] == "ed@example.test" and records[-1]["writes"] is True and records[-1]["outcome"] == "done"


def test_a_refusal_by_the_site_reaches_the_caller_as_the_newsrooms_own_message():
    staff = staff_for(admin=False, through="cli")
    staff.client.graphql = lambda query, variables: {"transitionProposal": {"status": "refused", "error": "held", "message": "That proposal is held."}}
    with pytest.raises(ValueError, match="held: That proposal is held."):
        run(EDITOR_PERSON, "readers approve-proposal", staff, proposal="proposal-1")


def test_the_hosted_tools_take_no_flag_that_chooses_a_backend():
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run(EDITOR_PERSON, "readers list-proposals", staff_for(admin=False), backend="other")


def test_the_ledger_file_of_the_item_is_gone():
    assert not (Path(__file__).resolve().parents[1] / "data" / "cli_only" / "A11.json").exists()
