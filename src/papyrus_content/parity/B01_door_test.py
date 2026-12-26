import json

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, ToolForbidden
from ..door_ops import b01, discovered_operations
from .B01_door import CATCH_UP_WORDS, SKIP_TRIGGER_WORDS
from .fixtures_for_tests._skip_and_catch_up_site import SkipAndCatchUpSite
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

PERSON = Principal("staff", "edie@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="edie@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
WAKE_KEY = "finish|story-1|story-1-v1|stage_entered.review"


@pytest.fixture(autouse=True)
def signed_in_with_no_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PAPYRUS_DOOR_SITE_ID", "example-site")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "alpha")


def caught_up(answer):
    return json.loads(answer["text"])


@pytest.mark.parametrize("words, required, optional", [
    (SKIP_TRIGGER_WORDS, {"monitor", "source", "reason"}, {"procedure", "dryRun", "json"}), (CATCH_UP_WORDS, {"agent", "subject", "monitor", "publication"}, {"send"})])
def test_the_verbs_keep_their_flags_and_are_for_editors(words, required, optional):
    command = BY_ROUTE[BY_PATH[tuple(words.split())].route]
    assert set(command.required) == required and optional <= set(command.optional)
    assert PARITY.declarations[words].least_role == "editor" and not PARITY.declarations[words].offered_on_shared_stack
    assert {operation.least_role for operation in discovered_operations().values() if operation.handler.__module__ == b01.__name__} == {"editor"}


@pytest.mark.parametrize("group", ["editor", "admin"])
@pytest.mark.parametrize("through", ["cli", None])
def test_an_editor_and_an_admin_skip_a_waiting_item_on_both_surfaces(group, through):
    site = SkipAndCatchUpSite(group)
    row = site.table.add("1-A", "deferred")
    assert site.run(SKIP_TRIGGER_WORDS, PERSON, through=through) == {"text": "procedures\tttab\t1-A\tdeferred -> skipped\tDone by hand\n", "exitCode": 0}
    assert (row["status"], row["skippedBy"]) == ("skipped", "person: edie@example.test")


def test_the_json_answer_keeps_the_fields_it_always_had():
    site = SkipAndCatchUpSite("editor")
    site.table.add("1-A", "deferred")
    row = {"monitor": "ttab", "sourceId": "1-A", "sk": "TRIGGER#example-site#ruling-analysis#1-A", "from": "deferred", "to": "skipped", "reason": "Done by hand",
           "skippedBy": "person: edie@example.test"}
    assert site.run(SKIP_TRIGGER_WORDS, PERSON, dryRun=True, json=True)["json"] == {"ok": True, "command": "procedures skip-trigger", "dryRun": True, **row, "applied": False}
    assert site.door_operations == []
    assert site.run(SKIP_TRIGGER_WORDS, PERSON, json=True)["json"] == {"ok": True, "command": "procedures skip-trigger", "dryRun": False, **row, "applied": True}


def test_an_agents_skip_names_the_agent_and_the_person():
    site = SkipAndCatchUpSite("editor")
    row = site.table.add("1-A", "startFailed")
    site.run(SKIP_TRIGGER_WORDS, AGENT)
    assert row["skippedBy"] == "agent: agent-1, for edie@example.test" and row["skippedProvenance"]["actorKind"] == "agent"


@pytest.mark.parametrize("through, refusal", [("cli", ValueError), (None, InvalidArgument)])
def test_an_item_that_does_not_wait_or_is_not_there_is_refused(through, refusal):
    site = SkipAndCatchUpSite("editor")
    site.table.add("1-A", "running")
    site.table.add("2-B", "deferred", publication="another-site")
    with pytest.raises(refusal, match="is running, not waiting"):
        site.run(SKIP_TRIGGER_WORDS, PERSON, through=through)
    with pytest.raises(refusal, match="has no trigger row"):
        site.run(SKIP_TRIGGER_WORDS, PERSON, through=through, source="2-B")
    with pytest.raises(refusal, match="no trigger row"):
        site.run(SKIP_TRIGGER_WORDS, PERSON, through=through, source="2-B", procedure="ruling-analysis")
    assert {row["status"] for row in site.table.rows.values()} == {"running", "deferred"}


def test_an_item_with_two_procedures_is_skipped_by_naming_one():
    site = SkipAndCatchUpSite("editor")
    first, second = site.table.add("1-A", "deferred"), site.table.add("1-A", "deferred", procedure="digest")
    with pytest.raises(InvalidArgument, match="2 trigger rows"):
        site.run(SKIP_TRIGGER_WORDS, PERSON)
    site.run(SKIP_TRIGGER_WORDS, PERSON, procedure="digest")
    assert (first["status"], second["status"]) == ("deferred", "skipped")


def test_an_account_with_no_group_is_refused_by_the_door():
    site = SkipAndCatchUpSite()
    site.table.add("1-A", "deferred")
    with pytest.raises(ToolForbidden, match="editors and admins"):
        site.run(SKIP_TRIGGER_WORDS, PERSON)
    answer = site.run(CATCH_UP_WORDS, PERSON)
    assert answer["exitCode"] == 2 and caught_up(answer)["error"]["code"] == "not_authorized"
    assert site.table.updates == []


@pytest.mark.parametrize("group", ["editor", "admin"])
@pytest.mark.parametrize("through", ["cli", None])
def test_an_editor_and_an_admin_see_what_an_agent_missed(group, through):
    site = SkipAndCatchUpSite(group)
    answer = site.run(CATCH_UP_WORDS, PERSON, through=through)
    result = caught_up(answer)["result"]
    assert answer["exitCode"] == 0 and result["action"] == "dry-run"
    assert [(wake["wakeKey"], wake["sent"], wake["alreadyRan"]) for wake in result["wakes"]] == [(WAKE_KEY, False, False)]
    asked = [json.loads(call["input"]) for call in site.door_operations if call["op"] == "catch_up.listeners"]
    assert asked == [{"publicationId": "example-site", **({"version": "7"} if group == "admin" else {})}]


def test_a_publication_of_another_site_is_refused():
    answer = SkipAndCatchUpSite("editor").run(CATCH_UP_WORDS, PERSON, publication="another-site")
    assert answer["exitCode"] == 2 and "not this site's" in caught_up(answer)["error"]["message"]


def test_a_pending_quiet_window_is_reported_and_nothing_is_started():
    site = SkipAndCatchUpSite("admin")
    site.pending = "2026-12-25T15:36:00Z"
    answer = caught_up(site.run(CATCH_UP_WORDS, PERSON, send=True))["result"]
    assert (answer["wakes"][0]["waitingForQuietWindowUntil"], answer["wakes"][0]["sent"]) == ("2026-12-25T15:36:00Z", False)
    assert "job" not in answer and site.world.runs == {} and site.jobs.messages == []


@pytest.mark.parametrize("through", ["cli", None])
def test_an_admins_send_starts_the_job_and_prints_the_plan_and_the_run_id(through):
    site = SkipAndCatchUpSite("admin")
    answer = site.run(CATCH_UP_WORDS, PERSON, through=through, send=True)
    result = caught_up(answer)["result"]
    assert answer["exitCode"] == 0 and result["action"] == "send" and [wake["wakeKey"] for wake in result["wakes"]] == [WAKE_KEY]
    assert (result["job"]["runId"], result["job"]["status"], result["job"]["startedBy"]) == ("job-catch-up-000001", "queued", "person: edie@example.test")
    assert site.sent == [] and site.jobs.wake()["request"]["job"]["input"] == {"agent": "finish", "storyId": "story-1"}
    site.deliver_the_job()
    assert [wake["wakeKey"] for wake in site.sent] == [WAKE_KEY]


def test_a_second_send_names_the_job_that_is_under_way():
    site = SkipAndCatchUpSite("admin")
    site.run(CATCH_UP_WORDS, PERSON, send=True)
    answer = site.run(CATCH_UP_WORDS, PERSON, send=True)
    assert answer["exitCode"] == 2 and "job-catch-up-000001" in caught_up(answer)["error"]["message"] and len(site.jobs.messages) == 1


def test_an_editors_send_is_refused_and_starts_nothing():
    site = SkipAndCatchUpSite("editor")
    answer = site.run(CATCH_UP_WORDS, PERSON, send=True)
    assert answer["exitCode"] == 2 and caught_up(answer)["error"]["code"] == "not_authorized" and "admin" in caught_up(answer)["error"]["message"]
    assert site.world.runs == {} and site.jobs.messages == []


def test_an_agent_of_an_admin_sends_with_the_instruction_it_followed():
    site = SkipAndCatchUpSite("admin")
    refused = site.run(CATCH_UP_WORDS, AGENT, send=True)
    assert refused["exitCode"] == 2 and "onInstructionOf" in caught_up(refused)["error"]["message"] and site.world.runs == {}
    answer = site.run(CATCH_UP_WORDS, AGENT, send=True, onInstructionOf="Edie", quote="Catch it up")
    assert caught_up(answer)["result"]["job"]["startedBy"] == "agent: agent-1, for edie@example.test"
    assert site.jobs.wake()["request"]["job"]["startedBy"]["quote"] == "Catch it up"


def test_a_site_whose_door_cannot_start_jobs_says_so_and_exits_with_1():
    site = SkipAndCatchUpSite("admin")
    site.jobs.has_a_queue = False
    answer = site.run(CATCH_UP_WORDS, PERSON, send=True)
    assert answer["exitCode"] == 1 and "Nothing was started" in caught_up(answer)["error"]["message"] and site.world.runs == {}


@pytest.mark.parametrize("words, old", [(SKIP_TRIGGER_WORDS, "automations.skip_trigger_command"), (CATCH_UP_WORDS, "agent_catch_up.catch_up_command")])
def test_aws_credentials_on_the_command_line_run_the_old_command_and_never_the_door(words, old, monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    called = []
    monkeypatch.setattr(f"papyrus_content.{old}", lambda flags, *given, **named: called.append((given, named)))
    site = SkipAndCatchUpSite()
    site.run(words, OPERATOR, through="cli")
    assert called == [((), {})] and site.door_operations == []
