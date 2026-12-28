import json

import boto3
import pytest

from .. import grammar_cli
from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..knowledge_snapshot.commands_test import FakeClient, published_row
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE
from . import B09
from .audit import audit_captured

WORDS = B09.PUBLISH_WORDS
ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_PERSON = Principal("staff", "edie@example.test")
NO_GROUP_PERSON = Principal("staff", "noah@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "Import the run"}
ENTITIES = json.dumps({"schema_version": 1, "items": [{"item_id": "item-alpha", "entities": [
    {"id": "e0", "kind": "model", "text": "Tern 3", "state": "proposed", "entity_key": None, "span": None, "score": 0.9}], "relations": []}]})


@pytest.fixture(autouse=True)
def no_aws_and_no_other_site(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)


def site():
    return FakeClient([published_row("alpha", "2026-10-13T08:00:00Z")])


def nodes(client) -> list[str]:
    return sorted(row["displayName"] for row in client.rows.get("SemanticNode", {}).values())


def run(principal, client, *, through=None, site_admin=True, local_inputs=None, **arguments):
    staff = StaffReads(client)
    staff.site_admin = site_admin
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    if local_inputs:
        staff.local_inputs = local_inputs
    return run_command(principal, WORDS, arguments, staff=staff)


def test_the_verb_is_an_admin_write_that_takes_the_runs_files_and_no_sign_in_choice():
    command = BY_ROUTE[BY_PATH[tuple(WORDS.split())].route]
    declaration = PARITY.declarations[WORDS]
    assert command.writes == "writes" and declaration.least_role == "admin" and declaration.offered_on_shared_stack is False
    assert dict(declaration.file_inputs) == B09.FILES_OF_THE_RUN
    assert "amplifyOutputs" not in command.optional and {"entitiesText", "apply", "corpusKey", "monitorLedger"} <= set(command.optional)


@pytest.mark.parametrize("through", ["cli", None])
def test_a_dry_run_writes_nothing_and_apply_imports_the_run(tmp_path, through):
    client = site()
    given = {"local_inputs": {"entities": str(tmp_path / "entities.json")}} if through == "cli" else {"entitiesText": ENTITIES}
    (tmp_path / "entities.json").write_text(ENTITIES)
    preview = run(ADMIN_PERSON, client, through=through, skipFrontMatter=True, **given)
    assert "dry-run" in preview["text"] and client.writes == []
    done = run(ADMIN_PERSON, client, through=through, skipFrontMatter=True, apply=True, **given)
    assert done["exitCode"] == 0 and nodes(client) == ["Tern 3"]
    writes = len(client.writes)
    run(ADMIN_PERSON, client, through=through, skipFrontMatter=True, apply=True, **given)
    assert len(client.writes) == writes


def test_the_command_line_and_the_hosted_tools_answer_the_same(tmp_path):
    (tmp_path / "entities.json").write_text(ENTITIES)
    on_the_line = run(ADMIN_PERSON, site(), through="cli", skipFrontMatter=True, local_inputs={"entities": str(tmp_path / "entities.json")})
    hosted = run(ADMIN_PERSON, site(), skipFrontMatter=True, entitiesText=ENTITIES)
    assert on_the_line["text"] == hosted["text"] and on_the_line["exitCode"] == hosted["exitCode"] == 0


@pytest.mark.parametrize("through", ["cli", None])
@pytest.mark.parametrize("principal", [EDITOR_PERSON, NO_GROUP_PERSON])
def test_an_editor_and_an_account_with_no_group_are_refused_and_nothing_is_written(principal, through):
    client = site()
    with pytest.raises(ToolForbidden, match="admin group"):
        run(principal, client, through=through, site_admin=False, entitiesText=ENTITIES, apply=True)
    assert client.writes == []


def test_an_agent_quotes_whose_instruction_it_followed_and_the_audit_names_the_person_and_the_agent():
    client = site()
    with pytest.raises(InvalidArgument, match="quotes whose instruction"):
        run(ADMIN_AGENT, client, entitiesText=ENTITIES, apply=True)
    assert client.writes == []
    with audit_captured() as records:
        run(ADMIN_AGENT, client, entitiesText=ENTITIES, skipFrontMatter=True, apply=True, **INSTRUCTION)
    [record] = records
    assert (record["person"], record["actorKind"], record["agentSubject"], record["onInstructionOf"], record["quote"], record["outcome"]) == (
        "ada@example.test", "agent", "agent-1", "Ada", "Import the run", "done")
    assert nodes(client) == ["Tern 3"]


@pytest.mark.parametrize("flag, value", [("tenant", "another"), ("site", "another"), ("auth", "iam"), ("endpoint", "https://elsewhere.test"), ("profile", "other")])
def test_a_hosted_call_cannot_name_another_site_tenant_or_credential(flag, value):
    client = site()
    with pytest.raises(InvalidArgument, match=f"Unknown argument: '{flag}'"):
        run(ADMIN_PERSON, client, entitiesText=ENTITIES, apply=True, **{flag: value})
    assert client.writes == []


def test_a_hosted_call_refuses_the_ledger_file_extra_workers_and_a_file_too_long(tmp_path):
    client = site()
    with pytest.raises(InvalidArgument, match="--monitor-ledger"):
        run(ADMIN_PERSON, client, entitiesText=ENTITIES, monitorLedger="/tmp/ledger.json", apply=True)
    with pytest.raises(InvalidArgument, match="--parallel may be 1"):
        run(ADMIN_PERSON, client, entitiesText=ENTITIES, parallel=4, apply=True)
    with pytest.raises(InvalidArgument, match="longer than"):
        run(ADMIN_PERSON, client, entitiesText="x" * (B09.MAX_FILE_BYTES + 1), apply=True)
    assert client.writes == []


def test_the_typed_command_line_reads_its_files_from_disk_and_is_a_dry_run_by_default(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: True)
    (tmp_path / "entities.json").write_text(ENTITIES)
    client = site()
    code = grammar_cli.run([*WORDS.split(), "--entities", str(tmp_path / "entities.json"), "--skip-front-matter"], client=client)
    assert code == 0 and client.writes == [] and "dry-run" in capsys.readouterr().out
