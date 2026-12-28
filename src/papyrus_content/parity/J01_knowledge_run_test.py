import json

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, ToolError, ToolForbidden
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE
from .fixtures_for_tests._knowledge_run_site import KnowledgeRunSite
from .J01_knowledge_run import START_WORDS

PERSON = Principal("staff", "ada@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "run the knowledge run now"}
RUN_ID = "job-knowledge-run-000001"
SURFACES = pytest.mark.parametrize("through", ["cli", None])


@pytest.fixture(autouse=True)
def signed_in_with_no_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)


def test_the_verb_is_an_admins_and_takes_nothing_that_names_a_site_or_a_stage():
    command = BY_ROUTE[BY_PATH[tuple(START_WORDS.split())].route]
    assert set(command.required) == set() and {"dryRun", "json"} <= set(command.optional)
    assert not {"site", "publication", "stage", "failStage", "stateMachineArn", "test"} & set(command.optional)
    assert (PARITY.declarations[START_WORDS].least_role, command.writes) == ("admin", "writes")


@SURFACES
def test_an_admin_starts_a_run_and_is_told_its_id(through):
    site = KnowledgeRunSite("admin")
    answer = site.run(PERSON, through=through)
    assert answer["exitCode"] == 0 and RUN_ID in answer["text"] and f"papyrus procedures runs show {RUN_ID}" in answer["text"]
    assert [json.loads(call["input"]) for call in site.door_operations] == [{"kind": "knowledge-run", "input": "{}"}]
    site.jobs.deliver()
    assert len(site.jobs.step_functions.start_calls) == 1 and site.jobs.world.runs[RUN_ID]["runStatus"] == "running"


def test_the_json_answer_holds_the_run():
    answer = KnowledgeRunSite("admin").run(PERSON, json=True)["json"]
    assert (answer["ok"], answer["command"], answer["dryRun"], answer["started"], answer["runId"], answer["estimateUsd"]) == (True, START_WORDS, False, True, RUN_ID, 0.5)


def test_an_agent_quotes_the_instruction_and_both_are_recorded():
    site = KnowledgeRunSite("admin")
    for given in ({}, {"onInstructionOf": "Ada"}, {"quote": "please"}):
        with pytest.raises(InvalidArgument):
            site.run(AGENT, **given)
    assert site.door_operations == []
    site.run(AGENT, **INSTRUCTION)
    assert site.jobs.world.runs[RUN_ID]["requestedBy"] == "agent: agent-1, for ada@example.test"
    assert (site.door_operations[0]["actorKind"], site.door_operations[0]["quote"]) == ("agent", INSTRUCTION["quote"])


@SURFACES
@pytest.mark.parametrize("groups", [("editor",), ("reader",), ()])
def test_an_editor_a_reader_and_an_account_with_no_group_are_refused(through, groups):
    site = KnowledgeRunSite(*groups)
    for arguments in ({}, {"dryRun": True}):
        with pytest.raises(ToolForbidden):
            site.run(PERSON, through=through, **arguments)
    assert site.jobs.world.runs == {} and site.jobs.messages == []


def test_a_second_start_names_the_run_under_way():
    site = KnowledgeRunSite("admin")
    site.run(PERSON)
    with pytest.raises(ToolError, match=RUN_ID):
        site.run(PERSON)
    assert len(site.jobs.messages) == 1


@SURFACES
@pytest.mark.parametrize("principal", [PERSON, AGENT])
def test_a_dry_run_says_the_estimate_and_the_room_and_writes_nothing(through, principal):
    site = KnowledgeRunSite("admin")
    text = site.run(principal, through=through, dryRun=True)["text"]
    assert "$0.50" in text and "The budget has room: $0.00 of $5.00 a month" in text and text.rstrip().endswith("Nothing was started.")
    assert site.door_operations == [] and site.jobs.world.runs == {} and site.jobs.messages == [] and site.jobs.world.records == {}


def test_a_dry_run_counts_what_the_runs_recorded_this_cycle():
    site = KnowledgeRunSite("admin")
    site.recorded_runs = [{"id": "run-1", "runStatus": "completed", "costUsd": 4.6, "tenantId": "alpha"}]
    answer = site.run(PERSON, dryRun=True, json=True)["json"]
    assert (answer["started"], answer["estimateUsd"], answer["budget"]["recordedUsd"], answer["budget"]["hasRoom"]) == (False, 0.5, 4.6, False)
    site.recorded_runs[0]["costUsd"] = 4.5
    assert site.run(PERSON, dryRun=True, json=True)["json"]["budget"]["hasRoom"] is True


def test_a_dry_run_that_cannot_read_the_budget_says_so_and_does_not_say_there_is_room():
    site = KnowledgeRunSite("admin")
    site.budget_is_readable = False
    answer = site.run(PERSON, dryRun=True)
    assert "not known" in answer["text"] and "has room:" not in answer["text"] and "Nothing was started." in answer["text"]


def test_aws_credentials_on_the_command_line_are_refused(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = KnowledgeRunSite("admin")
    with pytest.raises(ValueError, match="papyrus login"):
        site.run(PERSON, through="cli")
    assert site.door_operations == []
