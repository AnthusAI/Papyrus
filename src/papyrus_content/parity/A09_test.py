import io
import json
import types

import pytest

from .. import command_registry, grammar_cli, parity_ledger
from ..command_registry import PARITY
from ..command_runner import InvalidArgument, Principal, ToolForbidden
from .audit import audit_captured

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "purge it"}
MOVED_WORDS = ("editions plan", "editions dispatch-research", "editions dispatch-reporting", "editions purge", "ideas export-decisions")
ADMIN_WORDS = ("editions dispatch-research", "editions dispatch-reporting", "editions purge")
LEFT_IN_THE_LEDGER = ("ideas write-digest", "ideas choose-for-sections")
SECTION_ROW = {"id": "general", "displayName": "General", "title": "General", "assignmentGuidance": "Cover the general news.", "enabled": True}


class SiteClient:
    def __init__(self, name, *, graphql_rows=None, records=None):
        self.name, self.tenant_id = name, None
        self.graphql_rows = {"listNewsroomSections": [SECTION_ROW], **(graphql_rows or {})}
        self.records = records or {}
        self.queries, self.upserts, self.deleted = [], [], []

    def graphql(self, query, variables=None):
        self.queries.append(query)
        for field, rows in self.graphql_rows.items():
            if field in query:
                return {field: {"items": rows, "nextToken": None}}
        return {}

    def safe_list_records(self, model):
        return list(self.records.get(model, []))

    list_records = safe_list_records

    def upsert(self, model, record):
        self.upserts.append((model, record))
        return record

    def delete_record(self, model, record_id):
        self.deleted.append((model, record_id))


def staff_of(*, admin, through="hosted", client=None):
    return types.SimpleNamespace(client=client or SiteClient("alice"), site_admin=admin, through=through, local_inputs={})


def handler_of(words):
    verb = next(verb for verb in command_registry.GRAMMAR if verb.words == words)
    return PARITY.handlers[verb.command.handler], verb


@pytest.fixture(autouse=True)
def boto3_is_poisoned_and_editions_are_on(monkeypatch):
    import boto3

    def refuse(*args, **kwargs):
        raise AssertionError("a moved edition tool reached AWS")

    monkeypatch.setattr(boto3, "client", refuse)
    monkeypatch.setattr(boto3, "resource", refuse)
    monkeypatch.setattr(boto3.session, "Session", refuse)
    monkeypatch.setenv("PAPYRUS_EDITIONS_ENABLED", "true")


def test_each_moved_verb_is_a_registered_editorial_command_and_the_two_left_behind_are_not_declared():
    for words in MOVED_WORDS:
        verb = next(verb for verb in command_registry.GRAMMAR if verb.words == words)
        assert not verb.cli_function and verb.route and verb.lane == "editorial", words
        assert words in PARITY.declarations
    for words in LEFT_IN_THE_LEDGER:
        assert words not in PARITY.declarations


def test_only_the_two_reading_verbs_are_for_editors_and_dispatch_and_purge_are_for_admins():
    roles = {words: PARITY.declarations[words].least_role for words in MOVED_WORDS}
    assert {words for words, role in roles.items() if role == "admin"} == set(ADMIN_WORDS)
    assert {words for words, role in roles.items() if role == "editor"} == {"editions plan", "ideas export-decisions"}


@pytest.mark.parametrize("words", ADMIN_WORDS)
def test_an_editor_below_the_admin_verbs_is_refused_with_one_plain_message_and_it_is_recorded(words):
    handler, _ = handler_of(words)
    arguments = {"mode": "edition-only", "all": True} if words.endswith("purge") else {"date": "2026-12-08"}
    with audit_captured() as records, pytest.raises(ToolForbidden, match="is for the site's admin group"):
        handler(staff_of(admin=False), PERSON, **arguments)
    assert records[-1]["outcome"] == "refused" and records[-1]["person"] == "ed@example.test" and records[-1]["role"] == "editor"


def test_an_editor_plans_an_edition_on_their_own_client_and_the_report_goes_to_a_scratch_folder():
    handler, _ = handler_of("editions plan")
    client = SiteClient("alice")
    with audit_captured() as records:
        answer = handler(staff_of(admin=False, client=client), PERSON, date="2026-12-08", sectionBudgets="general:1")
    assert answer["exitCode"] == 0 and "edition-planning\tmode\tdry-run" in answer["text"]
    assert client.queries and client.upserts == []
    assert records[-1]["outcome"] == "done" and records[-1]["role"] == "editor"


def test_the_hosted_tools_refuse_an_output_folder_for_the_report():
    handler, _ = handler_of("editions plan")
    with pytest.raises(InvalidArgument, match="--output is not available on the hosted tools"):
        handler(staff_of(admin=False), PERSON, date="2026-12-08", output="/tmp/anywhere")


def test_the_hosted_tools_refuse_a_flag_that_chooses_a_sign_in():
    handler, _ = handler_of("editions plan")
    with pytest.raises(InvalidArgument, match="is not available on the hosted tools"):
        handler(staff_of(admin=False), PERSON, date="2026-12-08", auth="iam")


def test_a_dry_run_dispatch_writes_nothing_and_a_dispatch_creates_assignments_on_the_callers_client():
    handler, _ = handler_of("editions dispatch-research")
    dry_client, client = SiteClient("alice"), SiteClient("bob")
    handler(staff_of(admin=True, client=dry_client), PERSON, date="2026-12-08", sectionBudgets="general:1", dryRun=True)
    assert dry_client.upserts == []
    with audit_captured() as records:
        answer = handler(staff_of(admin=True, client=client), AGENT, date="2026-12-08", sectionBudgets="general:1", **INSTRUCTION)
    assert answer["exitCode"] == 0 and "edition-planning\tapplied" in answer["text"]
    assert "Assignment" in {model for model, _ in client.upserts}
    assert records[-1]["person"] == "ed@example.test" and records[-1]["agentSubject"] == "agent-1" and records[-1]["onInstructionOf"] == "Ada"


def test_an_agent_dispatching_without_quoting_an_instruction_is_refused_and_recorded():
    handler, _ = handler_of("editions dispatch-reporting")
    with audit_captured() as records, pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
        handler(staff_of(admin=True), AGENT, date="2026-12-08")
    assert records[-1]["outcome"] == "refused" and records[-1]["actorKind"] == "agent"


def test_purge_is_a_dry_run_unless_confirmed_and_only_a_confirmed_run_deletes():
    handler, verb = handler_of("editions purge")
    edition = {"id": "e1", "lineageId": "ed-1", "slug": "2026-12-08", "editionDate": "2026-12-08"}
    client = SiteClient("alice", records={"Edition": [edition]})
    assert "confirm" in verb.flags
    dry = handler(staff_of(admin=True, client=client), PERSON, mode="edition-only", all=True)
    assert "apply\tskipped" in dry["text"] and client.deleted == []
    contradicted = handler(staff_of(admin=True, client=client), PERSON, mode="edition-only", all=True, confirm=True, dryRun=True)
    assert "apply\tskipped" in contradicted["text"] and client.deleted == []
    done = handler(staff_of(admin=True, client=client), PERSON, mode="edition-only", all=True, confirm=True)
    assert "deleted\tEdition\t1" in done["text"] and client.deleted == [("Edition", "e1")]


def test_an_agent_purging_without_an_instruction_is_refused_even_for_the_dry_run():
    handler, _ = handler_of("editions purge")
    with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
        handler(staff_of(admin=True), AGENT, mode="edition-only", all=True)


def test_export_decisions_answers_the_rows_as_the_out_file_on_the_callers_client(monkeypatch):
    from ..ideas import labels

    seen = []
    monkeypatch.setattr(labels, "export_rows", lambda client: seen.append(client.name) or [])
    handler, verb = handler_of("ideas export-decisions")
    answer = handler(staff_of(admin=False, client=SiteClient("carol")), PERSON)
    assert seen == ["carol"] and answer["exitCode"] == 0 and answer["out"] == "" and verb.local_outputs == {"out": "out"}


def test_on_the_command_line_the_purge_reads_its_flags_and_writes_the_report_where_it_always_did(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(grammar_cli, "cli_runnable", lambda verb: True)
    monkeypatch.setattr(grammar_cli, "_site_for", lambda verb, site: None)
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: True)
    out = io.StringIO()
    assert grammar_cli.run(["editions", "purge", "--mode", "edition-only", "--all"], client=SiteClient("alice"), out=out) == 0
    assert "editions-purge\tapply\tskipped" in out.getvalue()


def test_the_ledger_file_keeps_only_the_two_verbs_that_could_not_move():
    entries = json.loads((parity_ledger.LEDGER_DIRECTORY / "A09.json").read_text(encoding="utf-8"))["verbs"]
    assert set(entries) == set(LEFT_IN_THE_LEDGER)
