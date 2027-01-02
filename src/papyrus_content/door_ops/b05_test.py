from __future__ import annotations

import json

import pytest
from botocore.exceptions import ClientError

from papyrus_content.door_ops import b05
from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import RUNNER_IDENTITY, DoorWorld, door_event, person, set_shared_stack
from papyrus_content.tenant_context import build_event_tenant_context

EDITOR_PERSON, ADMIN_PERSON = person("edie", "editor"), person("ada", "admin")
NO_GROUP = person("noah")
LEDGER_PARAMETER = "/papyrus/example/knowledge-run/ledger-table-name"


def ledger_name(publication):
    return f"papyrus-scheduled-job-knowledge-run-{publication}-JobLedgerTable0A1B2C3D-1ABCDEF2GHIJ"


class QueryOnlyLedger:
    """A table that can be queried by its partition key and asked for nothing else."""

    def __init__(self, rows):
        self.rows, self.queries = rows, 0

    def query(self, *, KeyConditionExpression):
        self.queries += 1
        key, publication = KeyConditionExpression.get_expression()["values"]
        assert key.name == "publication"
        return {"Items": [row for row in self.rows if row["publication"] == publication]}


def stage_row(publication, execution, day, stage="snapshot", **fields):
    return {"publication": publication, "runKey": f"2026-W44#{execution}#{stage}", "stage": stage, "status": "succeeded", "startedAt": f"2026-10-{day}T05:00:00Z",
            "finishedAt": f"2026-10-{day}T05:01:00Z", "details": {"cost": {"computeSeconds": 60, "computeUsd": 0.01, "totalUsd": 0.03, "priceBasis": "list",
                                                                          "llm": {"calls": 2, "usd": 0.02, "byModel": {"m": {}}}}, "output": "s3://private"}, **fields}


@pytest.fixture()
def world(monkeypatch):
    for name in ("PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    set_shared_stack(monkeypatch, False)
    made = DoorWorld()
    made.ledger = QueryOnlyLedger([stage_row("example", f"weekly-{day}", day) for day in (24, 25, 26)] + [stage_row("another", "theirs", 27)])
    made.tables = []
    monkeypatch.setenv(b05.LEDGER_PARAMETER_ENVIRONMENT_VARIABLE, LEDGER_PARAMETER)
    monkeypatch.setenv(b05.LEDGER_PUBLICATION_ENVIRONMENT_VARIABLE, "example")
    made.published_names = {LEDGER_PARAMETER: ledger_name("example")}
    monkeypatch.setattr(b05, "published_ledger_table_name", lambda name: made.published_names[name])
    monkeypatch.setattr(b05, "run_ledger_table", lambda name: made.tables.append(name) or made.ledger)
    return made


def ask(world, identity=EDITOR_PERSON, **fields):
    event = door_event(STAFF_DOOR, b05.OPERATION, {"site": "example", "last": "5", **fields}, identity=identity, actorKind="person")
    return run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=world.services, log=world.logged.append)


@pytest.mark.parametrize("identity", [EDITOR_PERSON, ADMIN_PERSON])
def test_an_editor_and_an_admin_read_only_their_own_publications_runs(world, identity):
    answer = ask(world, identity)
    assert [row["runKey"] for row in answer["result"]["rows"]] == ["2026-W44#weekly-24#snapshot", "2026-W44#weekly-25#snapshot", "2026-W44#weekly-26#snapshot"]
    assert world.tables == [ledger_name("example")] and world.ledger.queries == 1 and "theirs" not in json.dumps(answer)


def test_the_newest_runs_are_kept(world):
    assert [row["runKey"] for row in ask(world, last="1")["result"]["rows"]] == ["2026-W44#weekly-26#snapshot"]


def test_a_row_holds_the_listed_figures_and_no_error_text_or_other_details(world):
    world.ledger.rows = [stage_row("example", "weekly-1", 24, status="failed", error="a private trace")]
    assert ask(world)["result"]["rows"] == [{"runKey": "2026-W44#weekly-1#snapshot", "status": "failed", "startedAt": "2026-10-24T05:00:00Z", "finishedAt": "2026-10-24T05:01:00Z",
                                            "details": {"cost": {"computeSeconds": 60, "computeUsd": 0.01, "totalUsd": 0.03, "llm": {"calls": 2, "usd": 0.02}}}}]


@pytest.mark.parametrize("identity, words", [(NO_GROUP, "Only a site's editors and admins"), (person("rita", "reader"), "Only a site's editors and admins"),
                                             (RUNNER_IDENTITY, "an AWS role does not")])
def test_an_account_with_no_staff_group_and_an_aws_role_are_refused_and_told_why(world, identity, words):
    answer = ask(world, identity)
    assert (answer["ok"], answer["error"]) == (False, "not_authorized") and words in answer["message"]
    assert world.ledger.queries == 0


def test_another_publication_is_refused_before_the_ledger_is_read(world):
    answer = ask(world, site="another")
    assert answer["error"] == "not_authorized" and "only its own publication's knowledge runs" in answer["message"] and "another" not in answer["message"]
    assert world.ledger.queries == 0


@pytest.mark.parametrize("last", ["0", "-1", "many", "²"])
def test_a_number_of_runs_that_is_not_one_is_refused(world, last):
    answer = ask(world, last=last)
    assert answer["error"] == "invalid_input" and "whole number" in answer["message"] and world.ledger.queries == 0


@pytest.mark.parametrize("missing", [b05.LEDGER_PARAMETER_ENVIRONMENT_VARIABLE, b05.LEDGER_PUBLICATION_ENVIRONMENT_VARIABLE])
def test_a_site_whose_backend_knows_no_publication_says_so(world, monkeypatch, missing):
    monkeypatch.delenv(missing)
    answer = ask(world)
    assert answer["error"] == "not_available" and "not available on this site" in answer["message"] and world.tables == []


def parameter_store_refuses(monkeypatch, code):
    def refuse(name):
        raise ClientError({"Error": {"Code": code, "Message": "arn:private"}}, "GetParameter")

    monkeypatch.setattr(b05, "published_ledger_table_name", refuse)


@pytest.mark.parametrize("identity", [EDITOR_PERSON, ADMIN_PERSON])
def test_a_site_without_the_knowledge_run_stack_says_so(world, monkeypatch, identity):
    parameter_store_refuses(monkeypatch, "ParameterNotFound")
    answer = ask(world, identity)
    assert answer["error"] == "not_available" and "not available on this site" in answer["message"] and world.tables == []


def test_a_published_name_that_cannot_be_read_is_not_taken_for_a_site_without_the_stack(world, monkeypatch):
    parameter_store_refuses(monkeypatch, "AccessDeniedException")
    answer = ask(world)
    assert answer["error"] == "not_reachable" and "could not be read" in answer["message"] and "arn:private" not in json.dumps(answer) and world.tables == []


@pytest.mark.parametrize("published", [ledger_name("another"), ledger_name("example-two"), ledger_name("exampl"), "Item-api123-NONE", f"{ledger_name('example')}/index/any",
                                       f"{ledger_name('example')}\n", ""])
def test_a_published_name_that_is_not_the_publications_own_ledger_is_refused_unread(world, published):
    world.published_names[LEDGER_PARAMETER] = published
    answer = ask(world)
    assert answer["error"] == "not_authorized" and "not this publication's own knowledge run ledger" in answer["message"]
    assert world.tables == [] and world.ledger.queries == 0


def test_the_door_reads_only_the_parameter_it_was_given(monkeypatch):
    import boto3

    asked = []

    class ParameterStore:
        def get_parameter(self, **request):
            asked.append(request)
            return {"Parameter": {"Value": ledger_name("example")}}

    monkeypatch.setattr(boto3, "client", lambda service: {"ssm": ParameterStore()}[service])
    assert b05.published_ledger_table_name(LEDGER_PARAMETER) == ledger_name("example") and asked == [{"Name": LEDGER_PARAMETER}]


def test_a_ledger_that_cannot_be_read_is_not_taken_for_an_empty_one(world):
    def refuse(**condition):
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "arn:private"}}, "Query")

    world.ledger.query = refuse
    answer = ask(world)
    assert answer["error"] == "not_reachable" and "could not be read" in answer["message"] and "arn:private" not in json.dumps(answer)


def test_the_operation_is_not_available_on_a_shared_stack(world, monkeypatch):
    set_shared_stack(monkeypatch, True)
    answer = ask(world, person("edie", "editor", papyrus_tenant_editor="alpha"))
    assert (answer["error"], answer["message"]) == ("not_available", "This operation is not available on a shared stack.")
    assert world.ledger.queries == 0
