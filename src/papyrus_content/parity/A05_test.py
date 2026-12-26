import copy

import pytest

from .. import command_registry
from ..command_registry import BY_PATH
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..reference_citation_stubs import RETIRED_BY, STUB_CHANGE_REASON, STUB_CREATED_BY, STUB_STATUS_REASON
from .audit import audit_captured
from .probe import Recorder, poisoned_world

CORPUS_KEY = "example"
CORPUS_ID = "knowledge-corpus-example"
VERB = BY_PATH[("references", "retire-citation-stubs")]
EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "retire the stubs"}
MOVED_WORDS_OF_THE_ITEM = ("references retire-citation-stubs",)
LEFT_WORDS_OF_THE_ITEM = ("references extract-text-now", "references attach-extracted-text", "references filter-extracted-text",
                          "references generate-metadata-from-text", "references show-process-status", "references resolve-citation-stubs",
                          "references recount-citations")


def stub(name):
    return {"id": f"{name}-v1", "lineageId": name, "versionNumber": 1, "versionState": "current", "corpusId": CORPUS_ID, "changeReason": STUB_CHANGE_REASON,
            "curationStatus": "pending", "curationStatusKey": f"{CORPUS_ID}#pending", "curationStatusUpdatedBy": STUB_CREATED_BY,
            "curationStatusReason": STUB_STATUS_REASON, "curationStatusUpdatedAt": "2026-10-01T00:00:00Z", "createdAt": "2026-10-01T00:00:00Z",
            "sourceUri": f"https://example.org/{name}", "inboundCitationCount": 0, "newsroomFeedKey": "references", "reviewedFeedKey": None}


class FakeSiteClient:
    """A site that holds two citation stubs; the calls the verb makes are the only ones it answers."""

    tenant_id = None

    def __init__(self, rows):
        self.rows = {row["id"]: copy.deepcopy(row) for row in rows}
        self.writes = []

    def list_by_index(self, index, key):
        assert index == "referencesByCurationStatusKey"
        return [copy.deepcopy(row) for row in self.rows.values() if f"{row['corpusId']}#{row['curationStatus']}" == key]

    def update_record(self, model, payload):
        assert model == "Reference"
        self.writes.append(copy.deepcopy(payload))
        self.rows[payload["id"]].update(payload)


def site_staff(*, admin, through=None):
    staff = StaffReads(client=FakeSiteClient([stub("a"), stub("b")]))
    staff.site_admin = admin
    if through:
        staff.through = through
    return staff


def test_the_verb_is_registered_and_runs_on_the_caller_token_in_the_editorial_lane():
    assert "A05" in command_registry.PARITY.module_names
    words = "references retire-citation-stubs"
    assert not VERB.cli_function and VERB.route == "references:retire-citation-stubs" and VERB.lane == "editorial"
    assert command_registry.PARITY.declarations[words].least_role == "admin"
    assert hasattr(StaffReads, "parity_wrapped_references_retire_citation_stubs")


def test_an_admin_retires_the_stubs_and_the_answer_counts_them_with_no_aws_call():
    staff = site_staff(admin=True)
    recorder = Recorder()
    with poisoned_world(recorder):
        answer = run_command(ADMIN_PERSON, VERB, {"corpusKey": CORPUS_KEY}, staff=staff)
    assert recorder.aws_calls == [] and answer["exitCode"] == 0
    assert f"references\tretire-citation-stubs\tcorpusId\t{CORPUS_ID}" in answer["text"] and "references\tretire-citation-stubs\twritten\t2" in answer["text"]
    assert all(row["curationStatusUpdatedBy"] == RETIRED_BY and row["curationStatus"] == "archived" for row in staff.client.rows.values())


def test_a_dry_run_counts_and_writes_nothing():
    staff = site_staff(admin=True)
    answer = run_command(ADMIN_PERSON, VERB, {"corpusKey": CORPUS_KEY, "dryRun": True}, staff=staff)
    assert "references\tretire-citation-stubs\teligible\t2" in answer["text"] and "written\t0" in answer["text"] and staff.client.writes == []


def test_the_command_line_and_the_hosted_tools_give_the_same_answer():
    on_the_command_line = run_command(ADMIN_PERSON, VERB, {"corpusKey": CORPUS_KEY}, staff=site_staff(admin=True, through="cli"))
    hosted = run_command(ADMIN_PERSON, VERB, {"corpusKey": CORPUS_KEY}, staff=site_staff(admin=True))
    assert on_the_command_line == hosted


def test_an_editor_is_refused_with_one_plain_message_and_nothing_is_written():
    staff = site_staff(admin=False)
    with audit_captured() as records:
        with pytest.raises(ToolForbidden, match="admin group"):
            run_command(EDITOR_PERSON, VERB, {"corpusKey": CORPUS_KEY}, staff=staff)
    assert staff.client.writes == [] and [record["outcome"] for record in records] == ["refused"]


def test_an_agent_quotes_whose_instruction_it_followed_and_the_audit_names_both():
    staff = site_staff(admin=True)
    with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
        run_command(ADMIN_AGENT, VERB, {"corpusKey": CORPUS_KEY}, staff=staff)
    with audit_captured() as records:
        answer = run_command(ADMIN_AGENT, VERB, {"corpusKey": CORPUS_KEY, **INSTRUCTION}, staff=staff)
    assert answer["exitCode"] == 0
    assert records[-1]["person"] == "ada@example.test" and records[-1]["agentSubject"] == "agent-1"
    assert records[-1]["onInstructionOf"] == "Ada" and records[-1]["outcome"] == "done" and records[-1]["writes"] is True


def test_the_hosted_tools_take_no_flag_that_chooses_a_backend():
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run_command(ADMIN_PERSON, VERB, {"corpusKey": CORPUS_KEY, "backend": "other"}, staff=site_staff(admin=True))


def test_a_missing_corpus_key_is_refused_plainly():
    with pytest.raises(InvalidArgument):
        run_command(ADMIN_PERSON, VERB, {}, staff=site_staff(admin=True))


def test_the_seven_verbs_that_stay_are_still_in_the_ledger_and_the_moved_one_is_not():
    import json
    from pathlib import Path

    ledger = json.loads((Path(__file__).resolve().parents[1] / "data" / "cli_only" / "A05.json").read_text(encoding="utf-8"))
    assert set(ledger["verbs"]) == set(LEFT_WORDS_OF_THE_ITEM)
    assert not set(ledger["verbs"]) & set(MOVED_WORDS_OF_THE_ITEM)
