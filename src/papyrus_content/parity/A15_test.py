import json
import socket
import sys
import types

import boto3
import pytest

from .. import command_registry, console_links, content_commands, policy_checks, wake_guard_check
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import A15, PARITY_PACKAGE, discover
from .roles import ADMIN, EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
VERB_WORDS = ["links", "whoami", "system config check-access", "system config check-schema", "system content list-published", "system pages verify-addresses",
              "procedures check-wake-guard", "procedures check-reference-action-contract"]


class SignedInClient:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.queries = []
        self.record_writes = []

    def graphql(self, query, variables):
        self.queries.append(query)
        if "__type(name: \"Query\")" in query:
            return {"queryType": {"fields": [{"name": "getReferenceCurationStatus"}]}, "mutationType": {"fields": [{"name": name} for name in (
                "reviewReferenceCuration", "setReferenceQualityRating", "createReferenceNote", "moveReferenceCorpus", "startReferenceCuration")]}}
        if "__type" in query:
            return {"__type": {"fields": [{"name": "id"}, {"name": "title"}]}}
        if "listPublishedItemsByTypeStatusAndPublishedAt" in query:
            return {"listPublishedItemsByTypeStatusAndPublishedAt": {"items": [{"id": "a1", "slug": "first", "headline": "First"}], "nextToken": None}}
        return {"listEditions": {"items": []}}

    def inspect_reachability(self):
        return {}

    def list_published_articles(self):
        return [{"id": "a1", "slug": "first", "headline": "First"}]

    def graphql_type_field_names(self, type_name):
        return ["id", "title"]


@pytest.fixture(autouse=True)
def poisoned_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)


def staff_for(*, admin, through=None, client=None):
    staff = StaffReads(client or SignedInClient())
    staff.site_admin = admin
    if through:
        staff.through = through
    staff.available_commands = frozenset(VERB_WORDS)
    return staff


def run(words, principal, staff, **arguments):
    return run_command(principal, words, arguments, staff=staff)


def test_the_module_declares_all_eight_verbs_on_registered_commands():
    module = next(item for item in discover() if item.name == "A15")
    assert sorted(module.moved) == sorted(VERB_WORDS)
    for words in VERB_WORDS:
        verb = BY_PATH[tuple(words.split())]
        assert not verb.cli_function and verb.route in BY_ROUTE


def test_the_least_roles_are_editor_for_reads_and_admin_for_the_address_fetch_and_the_wake_guard_write():
    roles = {words: declaration.least_role for words, declaration in A15.MOVED.items()}
    assert roles["system pages verify-addresses"] == roles["procedures check-wake-guard"] == ADMIN
    assert {role for words, role in roles.items() if words not in ("system pages verify-addresses", "procedures check-wake-guard")} == {EDITOR}
    assert BY_PATH[("procedures", "check-wake-guard")].command.writes == "writes"
    assert BY_PATH[("system", "config", "check-schema")].command.writes == "reads"


def test_check_schema_and_list_published_run_the_old_functions_on_the_callers_client():
    staff = staff_for(admin=False)
    schema = run("system config check-schema", EDITOR_PERSON, staff, type="Item", fields="id")
    assert schema["text"] == "schema-check\ttype\tItem\nschema-check\tfields\t2\nschema-check\trequired\tid\nschema-check\tok\ttrue\n" and schema["exitCode"] == 0
    assert run("system content list-published", EDITOR_PERSON, staff)["text"] == "first\tFirst\n"
    missing = run("system config check-schema", EDITOR_PERSON, staff, type="Item", fields="nope")
    assert missing["exitCode"] == 1 and missing["ok"] is False and "schema-check\tmissing\tnope" in missing["text"]


def test_the_reference_action_contract_passes_on_a_site_that_has_every_operation():
    answer = run("procedures check-reference-action-contract", EDITOR_PERSON, staff_for(admin=False))
    assert answer["exitCode"] == 0


def test_links_builds_the_console_address_without_a_site_read(monkeypatch):
    monkeypatch.setenv(console_links.CONSOLE_URL_VARIABLE, "https://newsroom.example.test/newsroom")
    answer = run("links", EDITOR_PERSON, staff_for(admin=False), review="r-1", json=True)
    assert answer["json"]["links"][0]["url"].endswith("/newsroom/review/r-1") or "r-1" in answer["text"]


def test_whoami_on_the_connector_names_the_person_their_role_and_the_agent_behind_the_call():
    editor = run("whoami", EDITOR_PERSON, staff_for(admin=False))
    assert editor["json"]["role"] == "editor" and editor["json"]["groups"] == ["editor"] and editor["json"]["subject"] == "ed@example.test" and editor["json"]["kind"] == "person"
    agent = run("whoami", ADMIN_AGENT, staff_for(admin=True))
    assert agent["json"]["role"] == "admin" and agent["json"]["kind"] == "agent" and agent["json"]["onBehalfOf"] == "ada@example.test"
    with pytest.raises(InvalidArgument, match="--all"):
        run("whoami", EDITOR_PERSON, staff_for(admin=False), all=True)


def test_whoami_on_the_command_line_still_runs_the_function_that_reads_the_stored_sign_ins(monkeypatch):
    from .. import cli_user_auth

    seen = []
    monkeypatch.setattr(cli_user_auth, "whoami_command", lambda argv: print(json.dumps({"seen": argv})) or 0)
    answer = run("whoami", EDITOR_PERSON, staff_for(admin=False, through="cli"), noRenew=True)
    assert seen == [] and json.loads(answer["text"]) == {"seen": ["--no-renew"]}


def test_check_access_checks_the_callers_client_and_never_names_an_aws_identity():
    answer = run("system config check-access", EDITOR_PERSON, staff_for(admin=False))
    assert "GraphQL reachability: ok" in answer["text"] and "AWS caller" not in answer["text"] and "no AWS credentials are used" in answer["text"]
    on_the_command_line = run("system config check-access", EDITOR_PERSON, staff_for(admin=False, through="cli"))
    assert on_the_command_line["text"] == answer["text"]


def test_check_access_keeps_the_aws_identity_line_for_an_operator_on_the_command_line(monkeypatch):
    from .. import cli

    monkeypatch.setattr(cli, "content_inspect", lambda flags: print("AWS caller: arn:test"))
    monkeypatch.setattr(A15, "iam_requested", lambda: True)
    answer = run("system config check-access", OPERATOR, staff_for(admin=True, through="cli"))
    assert answer["text"] == "AWS caller: arn:test\n"
    on_the_connector = run("system config check-access", OPERATOR, staff_for(admin=True))
    assert "AWS caller" not in on_the_connector["text"]


def test_the_wake_guard_is_an_admin_write_and_an_agent_must_quote_the_instruction(monkeypatch):
    calls = []
    monkeypatch.setattr(wake_guard_check, "check_wake_guard", lambda client, **fields: calls.append(fields) or {"status": "proved", "wakeKey": "k", "runId": "r"})
    with pytest.raises(ToolForbidden, match="admin"):
        run("procedures check-wake-guard", EDITOR_PERSON, staff_for(admin=False), procedureKey="p")
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run("procedures check-wake-guard", ADMIN_AGENT, staff_for(admin=True), procedureKey="p")
    answer = run("procedures check-wake-guard", ADMIN_AGENT, staff_for(admin=True), procedureKey="p", onInstructionOf="Ada", quote="check it", dryRun=True)
    assert answer["text"] == "procedures\tcheck-wake-guard\tproved\tk\tr\n" and calls[0]["apply"] is False and calls[0]["procedure_key"] == "p"
    run("procedures check-wake-guard", ADMIN_PERSON, staff_for(admin=True), procedureKey="p")
    assert calls[1]["apply"] is True


def test_verify_addresses_is_for_admins_and_the_connector_refuses_local_and_plain_http_addresses(monkeypatch):
    from .. import verify_addresses

    monkeypatch.setattr(verify_addresses, "verify_addresses", lambda origin, **fields: {"ok": True, "checked": 0, "failed": 0, "stories": [], "preSwitch": [], "reason": "none"})
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **fields: [(2, 1, 6, "", ({"intranet.example.test": "10.0.0.5", "localhost": "127.0.0.1"}.get(host, "93.184.216.34"), port))])
    with pytest.raises(ToolForbidden, match="admin"):
        run("system pages verify-addresses", EDITOR_PERSON, staff_for(admin=False), siteUrl="https://example.com", preSwitchFileText="{}")
    for refused in ("http://example.com", "https://localhost", "https://intranet.example.test", "https://user:pw@example.com"):
        with pytest.raises(InvalidArgument):
            run("system pages verify-addresses", ADMIN_PERSON, staff_for(admin=True), siteUrl=refused, preSwitchFileText="{}")
    allowed = run("system pages verify-addresses", ADMIN_PERSON, staff_for(admin=True), siteUrl="https://example.com", preSwitchFileText="{}")
    assert allowed["exitCode"] == 0 and "0 Stories checked" in allowed["text"]
    local = run("system pages verify-addresses", ADMIN_PERSON, staff_for(admin=True, through="cli"), siteUrl="http://localhost:5492", preSwitchFileText="{}")
    assert local["exitCode"] == 0


def test_the_connector_refuses_the_flags_that_choose_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run("system config check-schema", EDITOR_PERSON, staff_for(admin=False), site="other")
