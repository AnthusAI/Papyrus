import json
import sys

import pytest

from .. import analysis_commands, command_registry
from ..command_registry import BY_PATH
from ..command_runner import InvalidArgument, Principal, StaffReads, run_command
from .audit import audit_captured
from .roles import EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")

MOVED_WORDS = ("system analysis list-graph-artifacts", "system analysis check-entity-graph", "system cyclotron export-examples")
LEFT_IN_THE_LEDGER = ("system analysis list-profiles", "system analysis validate-profiles", "system analysis preview-reindex", "system analysis check-entity-graph-run",
                      "system analysis create-reindex-assignment", "system cyclotron evaluate-promotion")


def verb_of(words):
    return next(verb for verb in command_registry.GRAMMAR if verb.words == words)


class FakeSiteClient:
    def __init__(self, name, import_runs=(), decisions=()):
        self.name, self.tenant_id = name, None
        self.import_runs, self.decisions = list(import_runs), list(decisions)
        self.asked_for_corpus = []

    def list_records(self, model, *args, **kwargs):
        if model == "Reference":
            return [{"lineageId": "ref-a", "corpusId": "corpus-news", "versionState": "current", "curationStatus": "accepted"},
                    {"lineageId": "ref-b", "corpusId": "corpus-news", "versionState": "current", "curationStatus": "accepted"}]
        return []

    def list_by_index(self, index, key, *args, **kwargs):
        return self.decisions

    def get_record(self, model, record_id):
        return None

    def list_knowledge_import_runs_by_corpus_kind_and_imported_at(self, key):
        self.asked_for_corpus.append(key)
        return self.import_runs

    def list_knowledge_import_runs_by_kind_and_imported_at(self, key):
        self.asked_for_corpus.append(key)
        return self.import_runs

    def list_knowledge_artifacts_by_import_run_and_kind(self, run_id):
        return [{"artifactKind": "graph-export", "artifactId": f"artifact-{run_id}"}]

    def list_semantic_nodes_by_import_run_and_node_key(self, run_id):
        return []

    def list_semantic_relations_by_import_run_and_imported_at(self, run_id):
        return []


RUNS = [{"id": "run-1", "corpusId": "corpus-news", "importedAt": "2026-12-01", "status": "done"}]
DECISION = {"id": "rel-1", "objectKind": "reference", "relationState": "current", "score": 0.8, "subjectLineageId": "ref-a", "objectLineageId": "ref-b",
            "updatedAt": "2026-12-02", "metadata": json.dumps({"provenance": "suggested", "decision": "accepted", "decidedBy": "ed@example.test", "decidedAt": "2026-12-02"})}


def test_three_verbs_are_moved_onto_registered_commands_and_the_other_six_stay_wrapped_and_in_the_ledger():
    from .. import parity_ledger as ledger

    for words in MOVED_WORDS:
        assert not verb_of(words).cli_function and verb_of(words).route
    for words in LEFT_IN_THE_LEDGER:
        assert verb_of(words).cli_function
    assert set(ledger.load_ledger_files()["A17"]["verbs"]) == set(LEFT_IN_THE_LEDGER)
    assert "A17" in command_registry.PARITY.module_names


def test_each_moved_verb_is_declared_for_an_editor_and_offered_on_the_hosted_tools():
    from . import A17

    assert {words: declaration.least_role for words, declaration in A17.MOVED.items()} == {words: EDITOR for words in MOVED_WORDS}
    withheld = command_registry.PARITY.withheld_words(shared_stack=False, tenant=None, single_publication=False)
    assert not withheld & set(MOVED_WORDS)


def test_list_graph_artifacts_runs_on_the_callers_client_with_no_aws_and_takes_the_corpus_as_an_id(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)
    client = FakeSiteClient("alice", RUNS)
    answer = run_command(EDITOR_PERSON, verb_of("system analysis list-graph-artifacts"), {"corpusId": "corpus-news", "json": True}, staff=StaffReads(client=client))
    assert answer["exitCode"] == 0 and answer["json"]["count"] == 1 and answer["json"]["corpusId"] == "corpus-news"
    assert client.asked_for_corpus == ["corpus-news#graph-export"]
    assert answer["json"]["artifacts"][0]["importRunId"] == "run-1"


def test_the_original_corpus_lookup_is_put_back_after_every_run():
    original = analysis_commands._graph_artifact_corpus_id_from_options
    run_command(EDITOR_PERSON, verb_of("system analysis list-graph-artifacts"), {"json": True}, staff=StaffReads(client=FakeSiteClient("alice")))
    assert analysis_commands._graph_artifact_corpus_id_from_options is original


def test_check_entity_graph_counts_the_accepted_references_and_blocks_when_nothing_was_imported():
    answer = run_command(EDITOR_PERSON, verb_of("system analysis check-entity-graph"), {"corpusId": "corpus-news", "json": True}, staff=StaffReads(client=FakeSiteClient("alice", RUNS)))
    assert answer["json"]["counts"]["acceptedReferences"] == 2 and answer["json"]["counts"]["graphArtifacts"] == 1
    assert "graph_artifact_without_semantic_nodes" in answer["json"]["blockers"] and answer["json"]["ok"] is False


def test_two_callers_see_their_own_site_and_never_each_others():
    answers = {name: run_command(EDITOR_PERSON, verb_of("system analysis list-graph-artifacts"), {"json": True}, staff=StaffReads(client=FakeSiteClient(name, runs)))
               for name, runs in (("alice", RUNS), ("bob", []))}
    assert answers["alice"]["json"]["count"] == 1 and answers["bob"]["json"]["count"] == 0


def test_export_examples_answers_the_decisions_as_lines_in_the_file_argument():
    answer = run_command(EDITOR_PERSON, verb_of("system cyclotron export-examples"),
                         {"classifier": "reference-link-fit", "corpusId": "corpus-news", "split": "all"}, staff=StaffReads(client=FakeSiteClient("alice", decisions=[DECISION])))
    rows = [json.loads(line) for line in answer["out"].splitlines()]
    assert len(rows) == 1 and answer["exitCode"] == 0


def test_the_tools_accept_no_flag_that_chooses_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument: .site."):
        run_command(EDITOR_PERSON, verb_of("system analysis list-graph-artifacts"), {"site": "other"}, staff=StaffReads(client=FakeSiteClient("alice")))


def test_the_audit_record_names_the_person_and_the_agent_and_never_the_values():
    with audit_captured() as records:
        run_command(EDITOR_AGENT, verb_of("system analysis list-graph-artifacts"), {"json": True}, staff=StaffReads(client=FakeSiteClient("alice")))
    (record,) = records
    assert record["words"] == "system analysis list-graph-artifacts" and record["outcome"] == "done" and not record["writes"] and record["role"] == EDITOR
    assert record["person"] == "ed@example.test" and record["actorKind"] == "agent" and record["agentSubject"] == "agent-1"
