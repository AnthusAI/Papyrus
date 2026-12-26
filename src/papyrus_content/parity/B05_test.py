import io
import json

import boto3
import pytest
from botocore.exceptions import ClientError

from procedures.newsroom.tests.fake_client import FakeAuthoringClient

from .. import grammar_cli
from ..command_grammar import parse_command
from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolError, ToolForbidden, run_command
from ..content_item_lifecycle import head_stage_fields
from ..door_ops import b05 as door_operation
from ..door_ops import discovered_operations
from ..door_ops.b05_test import LEDGER_PARAMETER, QueryOnlyLedger, ledger_name, stage_row
from ..door_ops.door import STAFF_DOOR, run_door
from ..door_ops.door_fakes import DoorWorld, door_event, person
from ..knowledge_cloud import runs as direct_listing
from ..knowledge_cloud.config import STAGES
from ..machine_writes import machine_write_of
from ..publishing import published_item_id_for
from ..tenant_context import build_event_tenant_context
from . import B05
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

EDITOR_PERSON, ADMIN_PERSON = Principal("staff", "edie@example.test"), Principal("staff", "ada@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="edie@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
RUN_ID = "knowledge-example-weekly-1"
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "Take that run back"}


def two_runs():
    whole = [stage_row("example", "weekly-1", 24, stage) for stage in STAGES]
    partly = [stage_row("example", "weekly-2", 25, STAGES[0]), stage_row("example", "weekly-2", 25, STAGES[1], status="failed", details={}),
              stage_row("example", "weekly-2", 25, "monitor-stories")]
    return whole + partly + [stage_row("another", "theirs", 26)]


class SiteWithTheRealStaffDoor:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, identity):
        self.world, self.identity, self.door_calls = DoorWorld(), identity, []

    def graphql(self, query, variables=None):
        assert "staffOperation(" in query, query
        self.door_calls.append(variables)
        given = dict(variables)
        event = door_event(STAFF_DOOR, given.pop("op"), given.pop("input"), identity=self.identity, request_id=given.pop("requestId"), **given)
        return {"staffOperation": json.dumps(run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.world.services, log=self.world.logged.append))}


@pytest.fixture(autouse=True)
def ledger(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(door_operation.LEDGER_PARAMETER_ENVIRONMENT_VARIABLE, LEDGER_PARAMETER)
    monkeypatch.setenv(door_operation.LEDGER_PUBLICATION_ENVIRONMENT_VARIABLE, "example")
    table = QueryOnlyLedger(two_runs())
    monkeypatch.setattr(door_operation, "published_ledger_table_name", lambda name: ledger_name("example"))
    monkeypatch.setattr(door_operation, "run_ledger_table", lambda name: table)
    return table


def run(principal, client, words=B05.LIST_WORDS, *, through=None, site_admin=False, **arguments):
    staff = StaffReads(client)
    staff.site_admin = site_admin
    staff.available_commands = frozenset({words})
    if through:
        staff.through = through
    return run_command(principal, words, arguments, staff=staff)


def printed_by_the_direct_command(table, *flags):
    printed = []
    direct_listing.knowledge_runs(["--site", "example", *flags], table=table, out=printed.append)
    return "\n".join(printed) + "\n"


def test_the_listing_keeps_its_flags_and_is_open_to_the_role_the_door_admits():
    command = BY_ROUTE[BY_PATH[tuple(B05.LIST_WORDS.split())].route]
    assert set(command.required) == {"site"} and {"last", "json", "table", "region"} <= set(command.optional) and command.writes == "reads"
    assert PARITY.declarations[B05.LIST_WORDS].least_role == discovered_operations()[B05.RUNS_OPERATION].least_role == "editor"


@pytest.mark.parametrize("through", ["cli", None])
@pytest.mark.parametrize("principal, identity, site_admin", [(EDITOR_PERSON, person("edie", "editor"), False), (ADMIN_PERSON, person("ada", "admin"), True)])
def test_an_editor_and_an_admin_see_the_costs_exactly_as_the_direct_command_prints_them(ledger, through, principal, identity, site_admin):
    for flags, arguments in (((), {}), (("--last", "1"), {"last": 1}), (("--json",), {"json": True})):
        site = SiteWithTheRealStaffDoor(identity)
        answer = run(principal, site, through=through, site_admin=site_admin, site="example", **arguments)
        assert (answer["text"], answer["exitCode"]) == (printed_by_the_direct_command(ledger, *flags), 0)
        assert len(site.door_calls) == 1 and "theirs" not in answer["text"]
    assert "weekly-2  failed" in printed_by_the_direct_command(ledger) and "$0.0300" in printed_by_the_direct_command(ledger)


def test_an_empty_ledger_says_so(ledger):
    ledger.rows = []
    assert run(EDITOR_PERSON, SiteWithTheRealStaffDoor(person("edie", "editor")), site="example")["text"] == "No runs in the ledger.\n"


@pytest.mark.parametrize("through", ["cli", None])
def test_an_account_with_no_group_is_refused_and_told_why(ledger, through):
    with pytest.raises(ToolForbidden, match="Only a site's editors and admins may use this door"):
        run(Principal("staff", "noah@example.test"), SiteWithTheRealStaffDoor(person("noah")), through=through, site="example")
    assert ledger.queries == 0


@pytest.mark.parametrize("through", ["cli", None])
def test_another_publications_runs_are_refused_and_the_own_one_is_named(ledger, through):
    with pytest.raises(ToolForbidden, match="only its own publication's knowledge runs. Its publication is example"):
        run(EDITOR_PERSON, SiteWithTheRealStaffDoor(person("edie", "editor")), through=through, site="another")
    assert ledger.queries == 0


@pytest.mark.parametrize("through, refusal", [("cli", ValueError), (None, InvalidArgument)])
@pytest.mark.parametrize("flag", ["table", "region"])
def test_the_flags_that_choose_a_table_need_aws_credentials(through, refusal, flag):
    site = SiteWithTheRealStaffDoor(person("edie", "editor"))
    with pytest.raises(refusal, match=f"--{flag} needs AWS credentials"):
        run(EDITOR_PERSON, site, through=through, site="example", **{flag: "elsewhere"})
    assert site.door_calls == []


def test_the_site_is_still_required():
    with pytest.raises(InvalidArgument, match="site"):
        run(EDITOR_PERSON, SiteWithTheRealStaffDoor(person("edie", "editor")))


@pytest.mark.parametrize("site_words", [["--site", "example"], ["--site=example"]])
def test_the_typed_command_line_prints_what_it_always_printed_and_exits_0(ledger, site_words):
    printed = io.StringIO()
    code = grammar_cli.run([*B05.LIST_WORDS.split(), *site_words, "--last", "2"], client=SiteWithTheRealStaffDoor(person("edie", "editor")), out=printed, err=io.StringIO())
    assert (code, printed.getvalue()) == (0, printed_by_the_direct_command(ledger, "--last", "2"))


def test_the_typed_command_line_keeps_its_json_and_its_usage_errors(ledger):
    printed, client = io.StringIO(), SiteWithTheRealStaffDoor(person("edie", "editor"))
    assert grammar_cli.run([*B05.LIST_WORDS.split(), "--site", "example", "--json"], client=client, out=printed, err=io.StringIO()) == 0
    assert printed.getvalue() == printed_by_the_direct_command(ledger, "--json")
    assert grammar_cli.run(B05.LIST_WORDS.split(), client=client, out=printed, err=io.StringIO()) == 2
    assert grammar_cli.run([*B05.LIST_WORDS.split(), "--site", "example", "--last", "0"], client=client, out=printed, err=io.StringIO()) == 2


def test_the_same_line_runs_on_the_hosted_tools_with_its_own_site_flag():
    parsed = parse_command(["knowledge", "runs", "list", "--site", "example"])
    assert parsed.site is None and parsed.arguments == {"site": "example"}


def test_a_site_without_the_knowledge_run_stack_says_so(monkeypatch):
    def no_such_parameter(name):
        raise ClientError({"Error": {"Code": "ParameterNotFound", "Message": name}}, "GetParameter")

    monkeypatch.setattr(door_operation, "published_ledger_table_name", no_such_parameter)
    with pytest.raises(ToolError, match="not available on this site"):
        run(EDITOR_PERSON, SiteWithTheRealStaffDoor(person("edie", "editor")), site="example")


def test_an_agent_reads_the_costs_for_its_editor_and_the_door_records_it():
    site = SiteWithTheRealStaffDoor(person("edie", "editor"))
    run(EDITOR_AGENT, site, site="example")
    assert {(record["actorKind"], record["callerLabel"], record["effect"]) for record in site.world.records.values()} == {("agent", "edie@example.test", "read")}


def test_aws_credentials_on_the_command_line_read_the_named_table_directly(monkeypatch, ledger):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    asked = []
    monkeypatch.setattr(direct_listing, "ledger_table", lambda site, region, table: asked.append((site, region, table)) or ledger)
    client = SiteWithTheRealStaffDoor(person("ada", "admin"))
    answer = run(OPERATOR, client, through="cli", site="example", table="named", region="eu-west-1")
    assert answer["text"] == printed_by_the_direct_command(ledger) and asked == [("example", "eu-west-1", "named")] and client.door_calls == []


def test_a_hosted_call_uses_the_door_whatever_lane_the_function_itself_runs_on(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = SiteWithTheRealStaffDoor(person("edie", "editor"))
    run(EDITOR_PERSON, site, site="example")
    assert len(site.door_calls) == 1


def site_with_a_run():
    client = FakeAuthoringClient()
    for name, created_by, live in (("one", RUN_ID, True), ("two", RUN_ID, False), ("person", None, True)):
        metadata = {"machineWrite": {"runId": created_by, "createdByRunId": created_by}} if created_by else {}
        client.create_record("Item", {"id": f"item-{name}", "lineageId": f"lineage-{name}", "versionNumber": 1, "versionState": "current", "type": "concept", "section": "wiki", "slug": name,
                                      **head_stage_fields({"stage": "published" if live else "review"}),
                                      "status": "published" if live else "draft", "stage": "published" if live else "review", "metadata": json.dumps(metadata)})
        if live:
            client.create_record("PublishedItem", {"id": published_item_id_for(f"lineage-{name}"), "sourceItemId": f"item-{name}", "versionNumber": 1})
    return client


def stages(client):
    return {row["slug"]: row["stage"] for row in client.list_records("Item")}


@pytest.mark.parametrize("through", ["cli", None])
def test_an_admin_undoes_a_run_and_restores_it_on_their_own_token(through):
    client = site_with_a_run()
    before = stages(client)
    preview = run(ADMIN_PERSON, client, B05.UNDO_WORDS, through=through, site_admin=True, runId=RUN_ID)
    assert "plan\tto retire\t2\tlive\t1" in preview["text"] and "pass --apply to write" in preview["text"] and stages(client) == before
    done = run(ADMIN_PERSON, client, B05.UNDO_WORDS, through=through, site_admin=True, runId=RUN_ID, apply=True)
    assert "done\tretired 2\tunpublished 1" in done["text"]
    assert stages(client) == {"one": "retired", "two": "retired", "person": "published"}
    assert [row["sourceItemId"] for row in client.list_records("PublishedItem")] == ["item-person"]
    assert machine_write_of(client.get_record("Item", "item-one"))["undone"]["runId"] == RUN_ID
    restored = run(ADMIN_PERSON, client, B05.RESTORE_WORDS, through=through, site_admin=True, runId=RUN_ID, apply=True)
    assert "done\trestored 2" in restored["text"] and stages(client) == {"one": "review", "two": "review", "person": "published"}


def test_a_hosted_undo_answers_with_the_list_of_pages_that_were_live():
    answer = run(ADMIN_PERSON, site_with_a_run(), B05.UNDO_WORDS, site_admin=True, runId=RUN_ID, apply=True)
    assert json.loads(answer["live-out"]) == ["item-one"]


@pytest.mark.parametrize("words", [B05.UNDO_WORDS, B05.RESTORE_WORDS])
def test_undo_and_restore_refuse_an_editor_and_an_agent_that_quotes_nobody(words):
    client = site_with_a_run()
    before = stages(client)
    with pytest.raises(ToolForbidden, match="admin group"):
        run(EDITOR_PERSON, client, words, runId=RUN_ID, apply=True)
    agent = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
    with pytest.raises(InvalidArgument, match="quotes whose instruction"):
        run(agent, client, words, site_admin=True, runId=RUN_ID, apply=True)
    assert stages(client) == before
    assert run(agent, client, words, site_admin=True, runId=RUN_ID, **INSTRUCTION)["exitCode"] == 0
