import io
from contextlib import redirect_stdout

import pytest

from .. import grammar_cli, user_auth_mode
from ..command_registry import GRAMMAR, PARITY
from ..command_runner import Principal, StaffReads
from . import adapter
from .roles import ADMIN, EDITOR, role_of_caller

MOVED_VERBS = sorted(PARITY.declarations)
VERB_OF = {verb.words: verb for verb in GRAMMAR}
WRAPPED_HANDLERS = {command.handler: PARITY.handlers[command.handler] for command in PARITY.new_commands if hasattr(PARITY.handlers.get(command.handler), "plan")}
EXIT_CODES_A_FUNCTION_MAY_ANSWER = (0, 1, 2, 5)


class StubbedFunctionClient:
    endpoint = "https://site.example.test/graphql"
    tenant_id = None


def value_for(kind):
    return {"integer": 1, "number": 1, "boolean": True, "array": ["x"]}.get(kind, "x")


def arguments_for(plan):
    arguments = {name: value_for(plan.kinds[name]) for name in plan.required if name in plan.kinds}
    for name in plan.positional_names:
        arguments[name] = ["x"] if plan.variadic.get(name) else "x"
    arguments.update({f"{name}Text": "{}" for name in plan.file_inputs})
    return arguments


@pytest.mark.parametrize("words", MOVED_VERBS)
def test_every_moved_verb_run_with_aws_credentials_is_run_by_an_operator_who_counts_as_admin(words, monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert user_auth_mode.iam_requested()
    principal = grammar_cli._principal(VERB_OF[words], None, {})
    assert principal.is_operator is True
    assert role_of_caller(principal, StaffReads(StubbedFunctionClient())) == ADMIN


@pytest.mark.parametrize("words", MOVED_VERBS)
def test_every_moved_verb_run_signed_in_without_the_admin_group_is_an_editor(words, monkeypatch):
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    principal = grammar_cli._principal(VERB_OF[words], None, {})
    assert principal.is_operator is False
    assert role_of_caller(principal, StaffReads(StubbedFunctionClient())) == EDITOR


@pytest.mark.parametrize("handler_name", sorted(WRAPPED_HANDLERS))
@pytest.mark.parametrize("exit_code", EXIT_CODES_A_FUNCTION_MAY_ANSWER)
def test_a_moved_wrapped_verb_answers_the_exit_code_its_function_returned(handler_name, exit_code, monkeypatch):
    plan = WRAPPED_HANDLERS[handler_name].plan
    monkeypatch.setattr(adapter, "_function_of", lambda _plan: (lambda argv: exit_code))
    monkeypatch.setattr(adapter, "_make_text_renderer_available", lambda words: None)
    staff = StaffReads(StubbedFunctionClient())
    staff.through = "cli"
    with redirect_stdout(io.StringIO()):
        answer = adapter.run_wrapped(plan, staff, arguments_for(plan))
    assert answer["exitCode"] == exit_code


@pytest.mark.parametrize("exit_code", EXIT_CODES_A_FUNCTION_MAY_ANSWER)
def test_the_command_line_exits_with_the_exit_code_a_moved_verb_answered(exit_code, monkeypatch):
    from .. import command_runner

    words = "guidelines list-policies"
    monkeypatch.setattr(command_runner, "run_command", lambda *args, **kwargs: {"text": "", "exitCode": exit_code, **({"ok": False} if exit_code else {})})
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: True)
    output, error = io.StringIO(), io.StringIO()
    code = grammar_cli.run(words.split(), client=StubbedFunctionClient(), out=output, err=error)
    assert code == exit_code
