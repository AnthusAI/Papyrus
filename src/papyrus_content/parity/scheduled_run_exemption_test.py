"""The scheduled knowledge run makes its one admin write without quoting a person; nobody else and no other verb does."""
import json
from pathlib import Path

import pytest

from ..command_registry import PARITY
from ..command_runner import InvalidArgument, Principal
from .roles import ADMIN, ParityDeclaration, declares_a_scheduled_knowledge_run, enforce_role_gate

COMMAND_LINE_ENVIRONMENT = json.loads((Path(__file__).resolve().parents[3] / "infra" / "knowledge-run" / "command-line-environment.json").read_text())
SCHEDULED_RUN_DECLARATION = json.loads(COMMAND_LINE_ENVIRONMENT["PAPYRUS_PROVENANCE"])
EXEMPT = ParityDeclaration(least_role=ADMIN, scheduled_knowledge_run_needs_no_instruction=True)
NOT_EXEMPT = ParityDeclaration(least_role=ADMIN)
SCHEDULED_RUN = Principal("staff", "operator", is_agent=True, is_operator=True, is_scheduled_knowledge_run=True)
OPERATORS_OTHER_AGENT = Principal("staff", "operator", is_agent=True, is_operator=True)
PEOPLES_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test", is_scheduled_knowledge_run=False)


class AdminStaff:
    site_admin = True
    client = object()


def gate(principal, declaration, arguments=None):
    return enforce_role_gate(principal, AdminStaff(), declaration, arguments or {}, words="knowledge runs publish", writes=True)


def test_the_task_environment_declares_exactly_what_the_exemption_recognises():
    assert declares_a_scheduled_knowledge_run(SCHEDULED_RUN_DECLARATION)


@pytest.mark.parametrize("change", [{"executionMode": "interactive"}, {"agentVendor": "Someone"}, {"agentProduct": "another-run"}, {"actorKind": "person"}])
def test_any_other_declaration_is_not_the_scheduled_run(change):
    assert not declares_a_scheduled_knowledge_run({**SCHEDULED_RUN_DECLARATION, **change})


def test_the_scheduled_run_writes_without_quoting_when_the_verb_allows_it():
    assert gate(SCHEDULED_RUN, EXEMPT) == ADMIN


def test_the_scheduled_run_still_quotes_on_every_other_admin_verb():
    with pytest.raises(InvalidArgument):
        gate(SCHEDULED_RUN, NOT_EXEMPT)


def test_an_agent_that_is_not_the_scheduled_run_still_quotes_on_the_exempt_verb():
    for principal in (OPERATORS_OTHER_AGENT, PEOPLES_AGENT):
        with pytest.raises(InvalidArgument):
            gate(principal, EXEMPT)


def test_only_the_publish_verb_is_exempt():
    assert {words for words, declaration in PARITY.declarations.items() if declaration.scheduled_knowledge_run_needs_no_instruction} == {"knowledge runs publish"}


def principal_the_command_line_hands_over(monkeypatch, environment):
    from unittest import mock

    from .. import grammar_cli

    handed_over = []
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    with mock.patch("papyrus_content.command_runner.run_command", lambda principal, verb, arguments, *, staff: handed_over.append(principal) or {}), \
            mock.patch("papyrus_content.graphql_authoring.create_authoring_client", lambda *args, **kwargs: (mock.MagicMock(), {})):
        grammar_cli.run(["knowledge", "runs", "publish", "--corpus-key", "shipped", "--apply"])
    return handed_over[0]


def test_the_command_line_marks_the_task_environments_call_as_the_scheduled_run(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert principal_the_command_line_hands_over(monkeypatch, COMMAND_LINE_ENVIRONMENT).is_scheduled_knowledge_run


def test_the_same_declaration_without_the_aws_lane_is_not_the_scheduled_run(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    environment = {"PAPYRUS_PROVENANCE": COMMAND_LINE_ENVIRONMENT["PAPYRUS_PROVENANCE"]}
    try:
        principal = principal_the_command_line_hands_over(monkeypatch, environment)
    except IndexError:
        return
    assert not principal.is_scheduled_knowledge_run
