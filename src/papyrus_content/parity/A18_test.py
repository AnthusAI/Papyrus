import json

import pytest

from .. import command_registry, newsroom_context_pack
from ..command_registry import BY_PATH
from ..command_runner import InvalidArgument, Principal, StaffReads, run_command
from .audit import audit_captured
from .roles import EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")

ORPHAN_VERB = BY_PATH[("assignments", "orphan-research-packets")]
CONTEXT_PACK_VERB = BY_PATH[("assignments", "context-pack")]
LEFT_IN_THE_LEDGER = ("assignments story-cycle-output", "assignments build-assignment-agent-context", "assignments build-context", "assignments fact-check")


class FakeSiteClient:
    def __init__(self, name, messages=(), relations=()):
        self.name, self.tenant_id = name, None
        self.messages, self.relations = list(messages), list(relations)

    def list_records(self, model, *args, **kwargs):
        return {"Message": self.messages, "SemanticRelation": self.relations}.get(model, [])

    def get_record(self, model, record_id):
        return None


PACKETS = [
    {"id": "packet-owned", "messageKind": "research_packet", "createdAt": "2026-12-01", "status": "done", "summary": "Owned"},
    {"id": "packet-orphan", "messageKind": "research_packet", "createdAt": "2026-12-02", "status": "done", "summary": "Orphan"},
    {"id": "note-1", "messageKind": "note", "createdAt": "2026-12-03"},
]
RELATIONS = [{"objectId": "packet-owned", "objectKind": "message", "subjectId": "assignment-1", "relationState": "current", "relationTypeKey": "produces"}]


def test_both_verbs_are_moved_onto_registered_commands_and_the_other_four_stay_wrapped_and_in_the_ledger():
    from .. import parity_ledger as ledger

    left = ledger.load_ledger_files()["A18"]["verbs"]
    for verb in (ORPHAN_VERB, CONTEXT_PACK_VERB):
        assert not verb.cli_function and verb.route == f"assignments:{verb.verb}"
    for words in LEFT_IN_THE_LEDGER:
        assert next(verb for verb in command_registry.GRAMMAR if verb.words == words).cli_function
    assert set(left) == set(LEFT_IN_THE_LEDGER)
    assert "A18" in command_registry.PARITY.module_names


def test_both_verbs_are_declared_for_an_editor_and_offered_on_the_hosted_tools():
    from . import A18

    assert {words: declaration.least_role for words, declaration in A18.MOVED.items()} == {"assignments context-pack": EDITOR, "assignments orphan-research-packets": EDITOR}
    withheld = command_registry.PARITY.withheld_words(shared_stack=False, tenant=None, single_publication=False)
    assert not withheld & set(A18.MOVED)


def test_orphan_research_packets_runs_on_the_callers_client_with_the_same_lines_the_function_printed():
    answer = run_command(EDITOR_PERSON, ORPHAN_VERB, {}, staff=StaffReads(client=FakeSiteClient("alice", PACKETS, RELATIONS)))
    assert answer["exitCode"] == 0 and answer["text"] == "2026-12-02\tpacket-orphan\tdone\tOrphan\n"
    as_json = run_command(EDITOR_PERSON, ORPHAN_VERB, {"json": True}, staff=StaffReads(client=FakeSiteClient("bob", PACKETS, RELATIONS)))
    assert as_json["json"]["count"] == 1 and as_json["json"]["orphans"][0]["id"] == "packet-orphan"


def test_two_callers_see_their_own_site_and_never_each_others():
    answers = {name: run_command(EDITOR_PERSON, ORPHAN_VERB, {}, staff=StaffReads(client=FakeSiteClient(name, messages))) for name, messages in
               (("alice", PACKETS), ("bob", []))}
    assert "packet-orphan" in answers["alice"]["text"] and answers["bob"]["text"] == "assignment-research-packet-orphans\t0\n"


def test_the_tools_accept_no_flag_that_chooses_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument: .site."):
        run_command(EDITOR_PERSON, ORPHAN_VERB, {"site": "other"}, staff=StaffReads(client=FakeSiteClient("alice")))


def test_context_pack_builds_the_pack_with_the_callers_client_and_takes_the_profile_as_context_profile(monkeypatch):
    seen = {}

    def fake_pack(store, **fields):
        seen.update(client=store.name, **fields)
        return {"system": "role", "user": "story", "layers": [], "warnings": [], "contextHash": "h1", "editorialContextHash": "h2"}

    monkeypatch.setattr(newsroom_context_pack, "build_context_pack", fake_pack)
    answer = run_command(EDITOR_PERSON, CONTEXT_PACK_VERB, {"story": "story-1", "contextProfile": "copywriter", "format": "json"}, staff=StaffReads(client=FakeSiteClient("alice")))
    assert seen["client"] == "alice" and seen["profile"] == "copywriter" and seen["story_lineage_id"] == "story-1"
    assert json.loads(answer["text"])["contextHash"] == "h1"
    with pytest.raises(InvalidArgument, match="--profile is not available"):
        run_command(EDITOR_PERSON, CONTEXT_PACK_VERB, {"story": "story-1", "profile": "copywriter"}, staff=StaffReads(client=FakeSiteClient("alice")))


def test_the_audit_record_names_the_person_and_the_agent_and_never_the_values():
    with audit_captured() as records:
        run_command(EDITOR_AGENT, ORPHAN_VERB, {}, staff=StaffReads(client=FakeSiteClient("alice")))
    (record,) = records
    assert record["words"] == "assignments orphan-research-packets" and record["outcome"] == "done" and not record["writes"] and record["role"] == EDITOR
    assert record["person"] == "ed@example.test" and record["actorKind"] == "agent" and record["agentSubject"] == "agent-1"
    assert record["onInstructionOf"] is None and record["argumentNames"] == []
