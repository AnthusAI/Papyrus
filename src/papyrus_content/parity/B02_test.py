import io
import json
from contextlib import redirect_stderr
from types import SimpleNamespace

import boto3
import pytest

from .. import grammar_cli, model_attachments, parity_ledger, site_procedures, steering
from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..operator_errors import GraphQLRequestError
from ..procedure_deploy import ProcedureDriftError, core_plan
from . import B02
from .audit import audit_captured
from .roles import ADMIN

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "register the core procedures"}
REPLACED_KIND = "newsroom.editor"
KIND_WITH_THE_SITES_CORPUS = "submissions.email.process"
CORE_KIND_COUNT = 21


class SiteThatLetsOnlyAdminsTouchProcedures:
    """A fake site: the procedure tables admit the admin group alone, as the schema says."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, *, admin=True):
        self.admin, self.records, self.uploads, self.writes = admin, {}, [], 0

    def _allow(self):
        if not self.admin:
            raise GraphQLRequestError("Not Authorized to access ProcedureDefinition")

    def get_record(self, model, record_id):
        self._allow()
        return self.records.get((model, record_id))

    def create_record(self, model, payload):
        self._allow()
        self.writes += 1
        self.records[(model, payload["id"])] = dict(payload)

    def update_record(self, model, payload):
        self._allow()
        self.writes += 1
        self.records[(model, payload["id"])].update(payload)

    def list_by_index(self, index, key, **_):
        self._allow()
        return [row for (model, _), row in self.records.items() if model == "ProcedureVersion" and row["procedureId"] == key]

    def published(self, key):
        return [row for (model, _), row in self.records.items() if model == "ProcedureVersion" and row["procedureKey"] == key and row["status"] == "published"]


@pytest.fixture(autouse=True)
def signed_in_with_poisoned_aws(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(steering, "steering_config_chosen_by_site", lambda config_path=None: True)
    monkeypatch.setattr(steering, "default_corpus_key", lambda config_path=None: "example")
    monkeypatch.setattr(model_attachments, "upload_attachment_body", lambda client, attachment, body: client.uploads.append((attachment["ownerId"], attachment["sortKey"], bytes(body))))


@pytest.fixture
def tactus_accepts_everything(monkeypatch):
    monkeypatch.setattr(site_procedures, "tactus_registry", lambda source: SimpleNamespace(input_schema={}, agents={}, description="Daily digest"))


def staff_for(site, *, through=None):
    staff = StaffReads(site)
    staff.site_admin = site.admin
    staff.available_commands = frozenset({B02.SEED_REQUIRED_WORDS, B02.REGISTER_WORDS})
    if through:
        staff.through = through
    return staff


def run(words, principal, site, *, through=None, **arguments):
    return run_command(principal, words, arguments, staff=staff_for(site, through=through))


def seeded_site():
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, site)
    return site


def replace_a_core_procedure_with_the_sites_own_file(site, monkeypatch, tmp_path):
    monkeypatch.setattr(site_procedures, "tactus_registry", lambda source: SimpleNamespace(input_schema={}, agents={}, description="Ours"))
    source = tmp_path / "our_editor.tac"
    source.write_text(f"-- papyrus-procedure-kind: {REPLACED_KIND}\nProcedure {{}}\n")
    core = core_plan(REPLACED_KIND)
    plan = {**site_procedures.registration_plan(source, root=tmp_path, procedure_key=REPLACED_KIND), "procedureId": core["procedureId"]}
    site_procedures.register_site_procedure(site, plan)
    return plan["versionId"]


def test_two_verbs_move_for_admins_and_registering_code_is_on_the_command_line_only():
    assert set(B02.MOVED) == {B02.SEED_REQUIRED_WORDS, B02.REGISTER_WORDS}
    assert {declaration.least_role for declaration in B02.MOVED.values()} == {ADMIN}
    assert all(BY_ROUTE[BY_PATH[tuple(words.split())].route].writes == "writes" for words in B02.MOVED)
    withheld = PARITY.withheld_words(shared_stack=False, tenant=None, single_publication=True)
    assert B02.REGISTER_WORDS in withheld and B02.SEED_REQUIRED_WORDS not in withheld
    assert not any(declaration.person_only for declaration in B02.MOVED.values())


def test_the_two_verbs_that_stay_say_why_and_the_build_still_names_the_listeners():
    entries = parity_ledger.load_ledger_files()["B02"]["verbs"]
    assert {words: entry["category"] for words, entry in entries.items()} == {"procedures sync-schedules": "move", "procedures write-listeners": "machine"}
    assert '"write-listeners"' in (parity_ledger.REPOSITORY_ROOT / entries["procedures write-listeners"]["defined_in"]).read_text()


@pytest.mark.parametrize("arguments,status", [({"dryRun": True}, "new"), ({}, "registered")])
def test_both_surfaces_register_the_core_procedures_and_answer_the_same(arguments, status):
    sites = [SiteThatLetsOnlyAdminsTouchProcedures(), SiteThatLetsOnlyAdminsTouchProcedures()]
    on_the_line, on_the_connector = (run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, site, through=through, json=True, **arguments) for site, through in zip(sites, ("cli", None)))
    assert on_the_line == on_the_connector and on_the_line["exitCode"] == 0
    assert [row["status"] for row in on_the_connector["json"]["procedures"]] == [status] * CORE_KIND_COUNT
    assert (sites[0].writes == 0) is bool(arguments.get("dryRun"))
    assert run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, sites[1], json=True, dryRun=True)["json"]["procedures"][0]["status"] == ("new" if arguments else "unchanged")


def test_the_rows_and_the_audit_record_name_the_person_and_the_agent():
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run(B02.SEED_REQUIRED_WORDS, ADMIN_AGENT, site)
    with audit_captured() as records:
        run(B02.SEED_REQUIRED_WORDS, ADMIN_AGENT, site, **INSTRUCTION)
    assert {row["createdBy"] for row in site.records.values()} == {"ada@example.test (through the agent agent-1)"}
    assert (records[0]["person"], records[0]["agentSubject"], records[0]["onInstructionOf"], records[0]["outcome"]) == ("ada@example.test", "agent-1", "Ada", "done")
    assert {row["createdBy"] for row in seeded_site().records.values()} == {"ada@example.test"}


@pytest.mark.parametrize("words,arguments", [(B02.SEED_REQUIRED_WORDS, {}), (B02.REGISTER_WORDS, {"key": "digest", "fileText": "Procedure {}"})])
def test_an_editor_is_refused_with_one_plain_message(words, arguments):
    site = SiteThatLetsOnlyAdminsTouchProcedures(admin=False)
    with pytest.raises(ToolForbidden, match="admin group"):
        run(words, EDITOR_PERSON, site, through="cli", **arguments)
    assert site.writes == 0


@pytest.mark.parametrize("argument", ["root", "siteRegistry"])
def test_the_hosted_tools_take_no_checkout_from_the_caller(argument):
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    with pytest.raises(InvalidArgument, match="core procedures only"):
        run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, site, **{argument: "somewhere"})
    assert site.writes == 0


def test_a_core_procedure_the_site_replaced_is_left_alone_and_named(monkeypatch, tmp_path):
    site = seeded_site()
    our_version = replace_a_core_procedure_with_the_sites_own_file(site, monkeypatch, tmp_path)
    answer = run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, site)
    assert [row["id"] for row in site.published(REPLACED_KIND)] == [our_version]
    assert REPLACED_KIND in answer["errorText"] and "a procedure file of its own" in answer["errorText"] and REPLACED_KIND not in answer["text"]


def test_a_core_procedure_with_the_sites_corpus_is_left_alone_when_the_steering_file_is_not_at_hand(monkeypatch):
    monkeypatch.setattr(steering, "steering_config_chosen_by_site", lambda config_path=None: False)
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    answer = run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, site)
    assert not site.published(KIND_WITH_THE_SITES_CORPUS) and "steering file" in answer["errorText"] and site.published(REPLACED_KIND)


def test_an_older_core_version_is_brought_up_to_date():
    site = seeded_site()
    current = site.published(REPLACED_KIND)[0]
    definition = next(row for (model, _), row in site.records.items() if model == "ProcedureDefinition" and row["procedureKey"] == REPLACED_KIND)
    site.records[("ProcedureVersion", "older")] = {**current, "id": "older"}
    del site.records[("ProcedureVersion", current["id"])]
    definition["currentVersionId"] = "older"
    run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, site)
    assert [row["id"] for row in site.published(REPLACED_KIND)] == [current["id"]] and site.records[("ProcedureVersion", "older")]["status"] == "archived"


def test_a_run_with_aws_credentials_registers_everything_and_records_the_command_line_as_before(monkeypatch, tmp_path):
    site = seeded_site()
    replace_a_core_procedure_with_the_sites_own_file(site, monkeypatch, tmp_path)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    with redirect_stderr(io.StringIO()) as error:
        answer = run(B02.SEED_REQUIRED_WORDS, OPERATOR, site, through="cli")
    assert answer["exitCode"] == 0 and error.getvalue() == "" and REPLACED_KIND in answer["text"]
    assert site.published(REPLACED_KIND)[0]["updatedBy"] == "papyrus-cli"


def test_a_failed_check_is_an_error_on_both_surfaces(monkeypatch):
    with pytest.raises(ProcedureDriftError, match="is missing"):
        run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, SiteThatLetsOnlyAdminsTouchProcedures(), through="cli", check=True)
    with pytest.raises(InvalidArgument, match="is missing"):
        run(B02.SEED_REQUIRED_WORDS, ADMIN_PERSON, SiteThatLetsOnlyAdminsTouchProcedures(), check=True)


def test_the_command_line_registers_a_file_once_and_names_the_person(monkeypatch, tmp_path, tactus_accepts_everything):
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: ADMIN_PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: True)
    monkeypatch.setattr("papyrus_content.story_provenance.cli_declaration", lambda: None)
    source = tmp_path / "digest.tac"
    source.write_text("Procedure {}\n")
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    line = ["procedures", "register", "--file", str(source), "--key", "digest"]
    outputs = []
    for extra in (["--dry-run"], [], []):
        output = io.StringIO()
        assert grammar_cli.run([*line, *extra], client=site, out=output) == 0
        outputs.append(output.getvalue().split("\t")[2])
    assert outputs == ["dry-run", "registered", "unchanged"]
    version = site.published("digest")[0]
    assert version["createdBy"] == "ada@example.test" and version["changelog"].startswith("Registered from digest.tac")
    assert site.uploads == [(version["id"], "code", b"Procedure {}\n")]


def test_an_agent_registers_code_only_on_the_quoted_instruction_of_a_named_person(monkeypatch):
    monkeypatch.setattr(site_procedures, "tactus_registry", lambda source: SimpleNamespace(input_schema={}, agents={}, description="Daily digest"))
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run(B02.REGISTER_WORDS, ADMIN_AGENT, site, through="cli", key="digest", fileText="Procedure {}")
    assert site.writes == 0
    run(B02.REGISTER_WORDS, ADMIN_AGENT, site, through="cli", key="digest", fileText="Procedure {}", **INSTRUCTION)
    assert site.writes > 0
    assert site.published("digest")[0]["createdBy"] == "ada@example.test (through the agent agent-1)"


def test_the_site_build_still_registers_the_core_procedures(monkeypatch):
    from papyrus import site_build
    from .. import newsroom_commands

    site = SiteThatLetsOnlyAdminsTouchProcedures()
    monkeypatch.setattr(newsroom_commands, "create_authoring_client", lambda *args, **kwargs: (site, {}))
    monkeypatch.setattr("papyrus.cli._enforce_root_guard", lambda words: None)
    monkeypatch.setattr("papyrus_content.story_provenance.cli_declaration", lambda: None)
    assert site_build.main(["seed-required"]) == 0 and site.published(REPLACED_KIND)
