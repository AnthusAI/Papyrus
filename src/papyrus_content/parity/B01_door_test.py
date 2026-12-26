import json
from types import SimpleNamespace

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, ToolForbidden
from ..door_ops import b01, discovered_operations
from ..spend_ledger_test import FakeLedgerTable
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


def starter_with(site, budget):
    decision = SimpleNamespace(paid=True, responsibility="finish", state=SimpleNamespace(document={"site": {"budget": {"amountUsd": budget, "period": "month"}}}))
    return b01.CatchUpStarter(lambda agent, story: [{"wakeKey": WAKE_KEY, "tenantId": "alpha"}], lambda wake: decision, FakeLedgerTable(), site.sent.append)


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
    site = SkipAndCatchUpSite("editor")
    site.pending, site.starter = "2026-12-25T15:36:00Z", starter_with(site, "5")
    wake = caught_up(site.run(CATCH_UP_WORDS, PERSON, send=True))["result"]["wakes"][0]
    assert (wake["waitingForQuietWindowUntil"], wake["sent"], site.sent) == ("2026-12-25T15:36:00Z", False, [])


@pytest.mark.parametrize("group", ["editor", "admin"])
@pytest.mark.parametrize("through", ["cli", None])
def test_a_send_on_a_sign_in_says_it_is_not_available_yet_and_exits_with_1(group, through):
    site = SkipAndCatchUpSite(group)
    answer = site.run(CATCH_UP_WORDS, PERSON, through=through, send=True)
    assert answer["exitCode"] == 1 and site.sent == []
    assert caught_up(answer)["error"]["message"] == (
        "Sending is not available on your sign-in yet; use the dry run to see the plan, then ask an operator or an admin with AWS access to send it with "
        "`papyrus --auth iam procedures catch-up ... --send`. Nothing was started.")


def test_a_paid_send_is_refused_when_the_budget_is_spent_and_sent_when_it_is_not():
    spent = SkipAndCatchUpSite("editor")
    spent.starter = starter_with(spent, "0")
    answer = spent.run(CATCH_UP_WORDS, PERSON, send=True)
    assert answer["exitCode"] == 2 and "budget" in caught_up(answer)["error"]["message"] and spent.sent == []
    site = SkipAndCatchUpSite("editor")
    site.starter = starter_with(site, "5")
    assert caught_up(site.run(CATCH_UP_WORDS, PERSON, send=True))["result"]["wakes"][0]["sent"] is True and len(site.sent) == 1


@pytest.mark.parametrize("words, old", [(SKIP_TRIGGER_WORDS, "automations.skip_trigger_command"), (CATCH_UP_WORDS, "agent_catch_up.catch_up_command")])
def test_aws_credentials_on_the_command_line_run_the_old_command_and_never_the_door(words, old, monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    called = []
    monkeypatch.setattr(f"papyrus_content.{old}", lambda flags, *given, **named: called.append((given, named)))
    site = SkipAndCatchUpSite()
    site.run(words, OPERATOR, through="cli")
    assert called == [((), {})] and site.door_operations == []
