"""`procedures register` on the hosted tools: the file goes to the procedure runner's check alias, and only a checked file is registered."""
import io
import json
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest

from .. import procedure_runner, procedure_source_check, site_procedures
from ..command_registry import PARITY
from ..command_runner import InvalidArgument, ToolForbidden, Unavailable
from . import B02
from .audit import audit_captured
from .B02_test import (ADMIN_AGENT, ADMIN_PERSON, EDITOR_PERSON, INSTRUCTION, SiteThatLetsOnlyAdminsTouchProcedures, run,
                       signed_in_with_poisoned_aws)  # noqa: F401 - the fixture applies to every test here

REPOSITORY = Path(__file__).resolve().parents[3]
CHECKER = "papyrus-procedure-runner:check"
SOURCE = "Procedure {}\n"
CHECK_ARN = "arn:aws:lambda:us-east-1:123456789012:function:papyrus-procedure-runner:check"
FILE = {"key": "digest", "fileText": SOURCE}


class FakeChecker:
    def __init__(self, answer=None, *, error=None, function_error=None):
        self.answer = {"ok": True, "declaredInputs": {"topic": {"type": "string", "required": True}}, "description": "Daily digest", "skillDirectories": []} | (answer or {})
        self.error, self.function_error, self.calls = error, function_error, []

    def invoke(self, **call):
        self.calls.append(call)
        if self.error:
            raise self.error
        return {"Payload": io.BytesIO(json.dumps(self.answer).encode()), **({"FunctionError": self.function_error} if self.function_error else {})}


@pytest.fixture
def connect(monkeypatch):
    def connected(checker):
        monkeypatch.setenv(procedure_source_check.CHECKER_FUNCTION_VARIABLE, CHECKER)
        monkeypatch.setattr(boto3, "client", lambda service, **_: checker if service == "lambda" else pytest.fail(service))
        return checker

    return connected


def register(principal, site, **arguments):
    return run(B02.REGISTER_WORDS, principal, site, **{**FILE, **arguments})


def test_the_verb_is_offered_on_the_hosted_tools_for_admins():
    declaration = PARITY.declarations[B02.REGISTER_WORDS]
    assert declaration.offered_on_hosted_tools and declaration.least_role == "admin" and not declaration.offered_on_shared_stack


def test_the_file_is_checked_by_the_runner_and_registered_once(connect):
    checker, site = connect(FakeChecker()), SiteThatLetsOnlyAdminsTouchProcedures()
    dry, first, second = (register(ADMIN_PERSON, site, json=True, **extra)["json"] for extra in ({"dryRun": True}, {}, {}))
    assert [answer["status"] for answer in (dry, first, second)] == ["dry-run", "registered", "unchanged"]
    assert dry["parameterSchema"]["required"] == ["topic"]
    assert {call["FunctionName"] for call in checker.calls} == {CHECKER}
    assert json.loads(checker.calls[0]["Payload"]) == {"checkProcedureSource": {"source": SOURCE}}
    version = site.published("digest")[0]
    assert version["createdBy"] == "ada@example.test" and version["changelog"] == "Registered from digest.tac with 0 skill file(s)."
    assert site.uploads == [(version["id"], "code", SOURCE.encode())]


def test_a_dry_run_writes_nothing(connect):
    connect(FakeChecker())
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    register(ADMIN_PERSON, site, dryRun=True)
    assert site.writes == 0 and site.uploads == []


def test_both_surfaces_give_one_file_the_same_version(connect, monkeypatch):
    checker = connect(FakeChecker())
    sites = [SiteThatLetsOnlyAdminsTouchProcedures(), SiteThatLetsOnlyAdminsTouchProcedures()]
    register(ADMIN_PERSON, sites[0])
    monkeypatch.setattr(site_procedures, "tactus_registry", lambda source: SimpleNamespace(input_schema={}, agents={}, description="Daily digest"))
    run(B02.REGISTER_WORDS, ADMIN_PERSON, sites[1], through="cli", **FILE)
    assert sites[0].published("digest")[0]["id"] == sites[1].published("digest")[0]["id"] and len(checker.calls) == 1


def test_an_agent_names_and_quotes_its_person_before_anything_is_checked(connect):
    checker, site = connect(FakeChecker()), SiteThatLetsOnlyAdminsTouchProcedures()
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        register(ADMIN_AGENT, site)
    assert checker.calls == [] and site.writes == 0
    with audit_captured() as records:
        register(ADMIN_AGENT, site, **INSTRUCTION)
    assert site.published("digest")[0]["createdBy"] == "ada@example.test (through the agent agent-1)"
    assert (records[0]["onInstructionOf"], records[0]["outcome"]) == ("Ada", "done")


def test_an_editor_is_refused_before_anything_is_checked(connect):
    checker, site = connect(FakeChecker()), SiteThatLetsOnlyAdminsTouchProcedures(admin=False)
    with pytest.raises(ToolForbidden, match="admin group"):
        register(EDITOR_PERSON, site)
    assert checker.calls == []


@pytest.mark.parametrize("answer,arguments,message", [
    ({"ok": False, "problem": "Tactus could not validate the procedure: unexpected symbol"}, {}, "unexpected symbol"),
    ({"skillDirectories": ["skills/digest"]}, {}, "skills/digest.*command line"),
    ({}, {"root": "somewhere"}, "leave out --root"),
    ({}, {"key": "Not A Key"}, "procedure key must be lowercase"),
])
def test_what_cannot_be_registered_is_refused_plainly_and_writes_nothing(connect, answer, arguments, message):
    connect(FakeChecker(answer))
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    with pytest.raises(InvalidArgument, match=message):
        register(ADMIN_PERSON, site, **arguments)
    assert site.writes == 0


@pytest.mark.parametrize("checker", [FakeChecker(error=RuntimeError("AccessDeniedException")), FakeChecker(function_error="Unhandled")])
def test_a_check_that_could_not_run_registers_nothing_and_hides_the_cause(connect, checker):
    connect(checker)
    site = SiteThatLetsOnlyAdminsTouchProcedures()
    with pytest.raises(Unavailable, match="nothing was registered") as refused:
        register(ADMIN_PERSON, site)
    assert "AccessDenied" not in str(refused.value) and site.writes == 0


def test_a_site_that_names_no_checker_says_so(monkeypatch):
    monkeypatch.delenv(procedure_source_check.CHECKER_FUNCTION_VARIABLE, raising=False)
    with pytest.raises(Unavailable, match="no procedure checker"):
        register(ADMIN_PERSON, SiteThatLetsOnlyAdminsTouchProcedures())


def test_the_runner_under_its_check_alias_checks_and_runs_no_wake(monkeypatch):
    monkeypatch.setattr(procedure_runner, "run_wake", lambda event, context: pytest.fail("a wake ran"))
    monkeypatch.setattr(procedure_source_check, "answer_check_request", lambda event, answer=procedure_source_check.answer_check_request: answer(event) if "Records" in event else {"ok": True})
    context = SimpleNamespace(invoked_function_arn=CHECK_ARN)
    assert procedure_runner.handler({"checkProcedureSource": {"source": SOURCE}}, context) == {"ok": True}
    with pytest.raises(ValueError, match="only a request to check"):
        procedure_runner.handler({"Records": [{"body": "{}"}]}, context)


@pytest.mark.parametrize("arn", [CHECK_ARN.removesuffix(":check"), CHECK_ARN + "er", CHECK_ARN.replace(":check", ":7"), None])
def test_the_runner_elsewhere_answers_no_check(monkeypatch, arn):
    assert not procedure_source_check.is_check_invocation(SimpleNamespace(invoked_function_arn=arn))
    assert not procedure_source_check.is_check_invocation(None)


def test_the_checking_process_answers_and_holds_no_credentials(monkeypatch, tmp_path):
    package = tmp_path / "tactus"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "validation.py").write_text(
        "import os\nfrom types import SimpleNamespace as N\nclass ValidationMode: FULL = 1\nclass TactusValidator:\n"
        "    def validate(self, source, mode):\n        if 'broken' in source: return N(valid=False, registry=None, errors=['line 1'])\n"
        "        return N(valid=True, registry=N(input_schema={}, description=os.environ.get('AWS_SECRET_ACCESS_KEY', 'none'), agents={'a': N(skills=['s/one'])}))\n")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    answer = procedure_source_check.answer_check_request({"checkProcedureSource": {"source": SOURCE}})
    assert answer == {"ok": True, "declaredInputs": {}, "description": "none", "skillDirectories": ["s/one"]}
    assert procedure_source_check.answer_check_request({"checkProcedureSource": {"source": "broken"}}) == {
        "ok": False, "problem": "Tactus could not validate the procedure: line 1"}


def test_the_site_names_the_alias_the_runner_answers():
    wiring = (REPOSITORY / "amplify/mcp-tools/procedure-check.ts").read_text()
    assert f'"{procedure_source_check.CHECKER_FUNCTION_VARIABLE}"' in wiring
    assert f'PROCEDURE_CHECK_ALIAS = "{procedure_source_check.CHECK_ALIAS}"' in wiring
