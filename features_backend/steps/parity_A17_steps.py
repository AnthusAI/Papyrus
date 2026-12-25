"""Steps for features_backend/knowledge/parity-A17.feature: the three moved verbs with fake clients. No network, login or AWS."""
import io
import json

from behave import given, then, when

from papyrus_content import command_registry, grammar_cli, parity_ledger
from papyrus_content.command_runner import Principal, StaffReads, run_command
from papyrus_content.parity.audit import audit_captured

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
LIST_WORDS = "system analysis list-graph-artifacts"
CHECK_WORDS = "system analysis check-entity-graph"
EXPORT_WORDS = "system cyclotron export-examples"
LEFT_IN_THE_LEDGER = {"system analysis list-profiles", "system analysis validate-profiles", "system analysis preview-reindex", "system analysis check-entity-graph-run",
                      "system analysis create-reindex-assignment", "system cyclotron evaluate-promotion"}
RUNS = [{"id": "run-1", "corpusId": "corpus-news", "importedAt": "2026-12-01", "status": "done"}]
DECISION = {"id": "rel-1", "objectKind": "reference", "relationState": "current", "score": 0.8, "subjectLineageId": "ref-a", "objectLineageId": "ref-b", "updatedAt": "2026-12-02",
            "metadata": json.dumps({"provenance": "suggested", "decision": "accepted", "decidedBy": "ed@example.test", "decidedAt": "2026-12-02"})}


class FakeSiteClient:
    def __init__(self):
        self.name, self.tenant_id, self.asked_for_corpus = "alice", None, []

    def list_records(self, model, *args, **kwargs):
        if model == "Reference":
            return [{"lineageId": name, "corpusId": "corpus-news", "versionState": "current", "curationStatus": "accepted"} for name in ("ref-a", "ref-b")]
        return []

    def list_by_index(self, index, key, *args, **kwargs):
        return [DECISION]

    def get_record(self, model, record_id):
        return None

    def list_knowledge_import_runs_by_corpus_kind_and_imported_at(self, key):
        self.asked_for_corpus.append(key)
        return RUNS

    def list_knowledge_import_runs_by_kind_and_imported_at(self, key):
        self.asked_for_corpus.append(key)
        return RUNS

    def list_knowledge_artifacts_by_import_run_and_kind(self, run_id):
        return [{"artifactKind": "graph-export", "artifactId": f"artifact-{run_id}"}]

    def list_semantic_nodes_by_import_run_and_node_key(self, run_id):
        return []

    def list_semantic_relations_by_import_run_and_imported_at(self, run_id):
        return []


def verb_of(words):
    return next(verb for verb in command_registry.GRAMMAR if verb.words == words)


@given("an A17 site with one imported graph artifact and one decided link suggestion")
def step_site(context):
    context.client = FakeSiteClient()


@when("the A17 list graph artifacts verb runs from the command line and from the tool")
def step_both_surfaces(context):
    context.tool_answer = run_command(PERSON, verb_of(LIST_WORDS), {}, staff=StaffReads(client=context.client))["text"]
    patches = {"cli_runnable": lambda found: True, "_site_for": lambda found, site: None, "_principal": lambda found, choice, arguments: PERSON,
               "_signed_in_admin": lambda client: False}
    originals = {name: getattr(grammar_cli, name) for name in patches}
    for name, patch in patches.items():
        setattr(grammar_cli, name, patch)
    out = io.StringIO()
    try:
        context.cli_code = grammar_cli.run(["system", "analysis", "list-graph-artifacts"], client=context.client, out=out)
    finally:
        for name, original in originals.items():
            setattr(grammar_cli, name, original)
    context.cli_answer = out.getvalue()


@then("both A17 answers name the same one graph artifact")
def step_same_answers(context):
    assert context.cli_code == 0
    assert context.tool_answer == context.cli_answer
    assert context.tool_answer.startswith("graph-artifacts\tcount\t1\n") and "run-1" in context.tool_answer


@when('an A17 editor asks the tool to list graph artifacts for the corpus "{corpus}"')
def step_list_for_corpus(context, corpus):
    run_command(PERSON, verb_of(LIST_WORDS), {"corpusId": corpus, "json": True}, staff=StaffReads(client=context.client))


@then('the A17 site was asked for the graph artifacts of "{corpus}"')
def step_site_asked(context, corpus):
    assert context.client.asked_for_corpus == [f"{corpus}#graph-export"]


@when('an A17 editor asks the tool to export the link examples for the corpus "{corpus}"')
def step_export(context, corpus):
    context.answer = run_command(PERSON, verb_of(EXPORT_WORDS), {"classifier": "reference-link-fit", "corpusId": corpus, "split": "all"}, staff=StaffReads(client=context.client))


@then("the A17 answer holds one example line")
def step_one_line(context):
    assert len(context.answer["out"].splitlines()) == 1 and context.answer["exitCode"] == 0


@when("an agent working for a person runs the A17 check entity graph verb")
def step_agent_runs(context):
    with audit_captured() as records:
        run_command(AGENT, verb_of(CHECK_WORDS), {"json": True}, staff=StaffReads(client=context.client))
    context.records = records


@then("the A17 audit record names the person and the agent")
def step_audit(context):
    (record,) = context.records
    assert record["person"] == "ed@example.test" and record["agentSubject"] == "agent-1" and record["actorKind"] == "agent" and record["outcome"] == "done"


@then("the A17 ledger holds exactly the six verbs that were not moved")
def step_ledger(context):
    assert set(parity_ledger.load_ledger_files()["A17"]["verbs"]) == LEFT_IN_THE_LEDGER
