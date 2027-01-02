"""The procedure runner's `check` alias: what it refuses, what a check may reach, and who may change the alias. Nothing here calls AWS or the network.

That the hosted tools' role may invoke the alias and nothing else of the runner is checked on the synthesized stack in scripts/test-mcp-tools-infra.ts."""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest

from papyrus_content import agentcore_host, procedure_runner, procedure_source_check

sys.path.insert(0, str(Path(__file__).resolve().parent))
from account_baseline_support import ACCOUNT_DIR, ROOT, parameter_defaults, resolve  # noqa: E402
from test_account_baseline_shared import sd  # noqa: E402

RUNNER_ARN = "arn:aws:lambda:us-east-1:123456789012:function:papyrus-procedure-runner"
CHECK_ARN = f"{RUNNER_ARN}:check"
SOURCE = "Procedure {}\n"
CHECK_REQUEST = {"checkProcedureSource": {"source": SOURCE}}
WAKE = {"Records": [{"eventSource": "aws:sqs", "body": json.dumps({"procedureKey": "digest", "publicationId": "news"})}]}
ALIAS_ACTIONS = {"lambda:CreateAlias", "lambda:GetAlias", "lambda:UpdateAlias", "lambda:DeleteAlias"}
FIELDS_THAT_CLAIM_AN_ALIAS = {"invoked_function_arn": CHECK_ARN, "invokedFunctionArn": CHECK_ARN, "qualifier": "check", "alias": "check", "mode": "check"}
STUBBED_TACTUS = '''
import os, socket, subprocess, sys
from types import SimpleNamespace as Answer

class ValidationMode:
    FULL = 1

def attempt(action):
    try:
        action()
        return "allowed"
    except PermissionError:
        return "refused"

class TactusValidator:
    def validate(self, source, mode):
        report = {
            "connect": attempt(lambda: socket.create_connection(("127.0.0.1", 9), timeout=1)),
            "look up a name": attempt(lambda: socket.getaddrinfo("example.test", 443)),
            "start a program": attempt(lambda: subprocess.run([sys.executable, "-c", "pass"])),
            "environment": sorted(os.environ),
            "aws or http modules": sorted({"boto3", "botocore", "requests"} & set(sys.modules)),
        }
        return Answer(valid=True, errors=[], registry=Answer(input_schema=report, description="", agents={}))
'''
POISONED_LIBRARY = "raise SystemExit('the check loaded a library that reaches AWS or the network')\n"


def invoked_as(arn):
    return SimpleNamespace(invoked_function_arn=arn, get_remaining_time_in_millis=lambda: 60_000)


@pytest.fixture
def nothing_may_run_a_procedure(monkeypatch):
    for owner, name in ((procedure_runner, "run_wake"), (procedure_runner, "execute_in_child"), (agentcore_host, "runtime_for"), (agentcore_host, "forward")):
        monkeypatch.setattr(owner, name, lambda *_, reached=name, **__: pytest.fail(f"the check reached {reached}"))


@pytest.fixture
def nothing_may_leave_the_process(monkeypatch):
    def poisoned(reached):
        return lambda *_, **__: pytest.fail(f"the check reached {reached}")

    for owner, name in ((boto3, "client"), (boto3, "resource"), (boto3, "Session"), (urllib.request, "urlopen"), (socket.socket, "connect"), (socket, "getaddrinfo")):
        monkeypatch.setattr(owner, name, poisoned(name))
    requests = pytest.importorskip("requests")
    monkeypatch.setattr(requests.Session, "request", poisoned("requests"))


@pytest.mark.parametrize("message", [
    WAKE,
    {**WAKE, **CHECK_REQUEST},
    {**CHECK_REQUEST, "procedureKey": "digest"},
    {**WAKE, "invoked_function_arn": RUNNER_ARN, "qualifier": "$LATEST", "mode": "run"},
    {"procedureKey": "digest", "publicationId": "news", "input": {}},
    {"task": "run"},
    {"checkProcedureSource": {"source": None}},
    {},
    None,
])
def test_under_the_alias_everything_but_a_check_is_refused(nothing_may_run_a_procedure, monkeypatch, message):
    monkeypatch.setattr(procedure_source_check.subprocess, "run", lambda *_, **__: pytest.fail("a process was started"))
    with pytest.raises(ValueError, match="only a request to check"):
        procedure_runner.handler(message, invoked_as(CHECK_ARN))


@pytest.mark.parametrize("arn", [RUNNER_ARN, f"{RUNNER_ARN}:$LATEST", f"{RUNNER_ARN}:7", f"{RUNNER_ARN}:checker", f"{RUNNER_ARN}:check:check", f"{RUNNER_ARN}-check", ":check", "", None])
@pytest.mark.parametrize("message", [CHECK_REQUEST, {**CHECK_REQUEST, **FIELDS_THAT_CLAIM_AN_ALIAS}, {**WAKE, **FIELDS_THAT_CLAIM_AN_ALIAS}])
def test_only_the_invoked_arn_makes_a_call_a_check(monkeypatch, arn, message):
    monkeypatch.setattr(agentcore_host, "runtime_for", lambda *_: None)
    monkeypatch.setattr(procedure_runner, "run_wake", lambda event, context: {"handled as a wake": event})
    monkeypatch.setattr(procedure_source_check, "answer_check_request", lambda *_, **__: pytest.fail("the message switched the runner to checking"))
    assert procedure_runner.handler(message, invoked_as(arn)) == {"handled as a wake": message}


def test_the_runner_on_agentcore_is_never_invoked_as_the_check():
    context = agentcore_host.RuntimeContext(0.0, {agentcore_host.REGION_VARIABLE: "us-east-1", agentcore_host.ACCOUNT_VARIABLE: "123456789012"})
    assert context.invoked_function_arn == RUNNER_ARN and not procedure_source_check.is_check_invocation(context)


@pytest.fixture
def check_with_a_stubbed_tactus(monkeypatch, tmp_path):
    (tmp_path / "tactus").mkdir()
    (tmp_path / "tactus" / "__init__.py").write_text("")
    (tmp_path / "tactus" / "validation.py").write_text(STUBBED_TACTUS)
    for library in ("boto3", "botocore", "requests"):
        (tmp_path / f"{library}.py").write_text(POISONED_LIBRARY)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    for secret in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_CONTAINER_CREDENTIALS_FULL_URI", "AWS_PROFILE", "OPENAI_API_KEY", "TRIGGER_TABLE_NAME"):
        monkeypatch.setenv(secret, "not for the check")
    answer = procedure_runner.handler(CHECK_REQUEST, invoked_as(CHECK_ARN))
    assert answer["ok"], answer
    return answer["declaredInputs"]


def test_a_check_runs_no_procedure_and_reaches_no_network_aws_or_secret(nothing_may_run_a_procedure, nothing_may_leave_the_process, check_with_a_stubbed_tactus):
    report = check_with_a_stubbed_tactus
    assert {name: report[name] for name in ("connect", "look up a name", "start a program")} == dict.fromkeys(("connect", "look up a name", "start a program"), "refused")
    assert report["aws or http modules"] == []
    allowed = set(procedure_source_check.ENVIRONMENT_OF_THE_CHECKING_PROCESS) | {"LC_CTYPE", "__CF_USER_TEXT_ENCODING"}
    assert set(report["environment"]) <= allowed and not [name for name in allowed if re.search("AWS|KEY|SECRET|TOKEN", name)]


def test_a_real_procedure_is_validated_and_its_body_is_not_run(nothing_may_run_a_procedure, nothing_may_leave_the_process, monkeypatch):
    pytest.importorskip("tactus")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(entry for entry in sys.path if entry))
    source = 'Procedure {\n  input = { topic = field.string{required = true} },\n  function(input)\n    error("the procedure ran")\n  end\n}\n'
    answer = procedure_runner.handler({"checkProcedureSource": {"source": source}}, invoked_as(CHECK_ARN))
    assert answer["ok"] and answer["declaredInputs"]["topic"]["required"] is True, answer


def template(path):
    return sd.parse_template(path.read_text(encoding="utf-8"))


def every_statement(document, path=()):
    """Each policy statement of a template with the resource that holds it, wherever it is nested."""
    if isinstance(document, dict):
        if "Effect" in document and ("Action" in document or "NotAction" in document):
            yield path, document
        for name, value in document.items():
            yield from every_statement(value, (*path, name))
    elif isinstance(document, list):
        for value in document:
            yield from every_statement(value, path)


def actions_of(statement):
    actions = statement.get("Action", [])
    return {actions} if isinstance(actions, str) else set(actions)


@pytest.mark.parametrize("path, holder", [
    (ROOT / "infra" / "pipeline" / "papyrus-stack-pipeline.yaml", "ComputeAndIdentityPolicy"),
    (ACCOUNT_DIR / "baseline.yaml", "CloudFormationServiceRole"),
    (ACCOUNT_DIR / "baseline-local.yaml", "CloudFormationServiceRole"),
])
def test_only_the_role_that_deploys_the_runner_may_change_its_alias_and_no_other_functions(path, holder):
    document = template(path)
    parameters = {**parameter_defaults(document), "Prefix": "demo"}
    granting = [(where[0], statement) for where, statement in every_statement(document["Resources"]) if any("Alias" in action and action.startswith("lambda:") for action in actions_of(statement))]
    assert [where for where, _ in granting] == [holder]
    statement = granting[0][1]
    assert actions_of(statement) == ALIAS_ACTIONS and statement["Effect"] == "Allow"
    assert resolve(statement["Resource"], document, parameters) == RUNNER_ARN.replace("123456789012", "ACCOUNT")
    assert not [where for where, other in every_statement(document["Resources"]) if other["Effect"] == "Allow" and actions_of(other) & {"*", "lambda:*"}]


def test_the_pipelines_alias_rights_are_held_by_cloudformations_service_role_alone():
    resources = template(ROOT / "infra" / "pipeline" / "papyrus-stack-pipeline.yaml")["Resources"]
    holders = [name for name, resource in resources.items() if {"Ref": "ComputeAndIdentityPolicy"} in resource["Properties"].get("ManagedPolicyArns", [])]
    assert holders == ["CloudFormationRole"]
    trust = resources["CloudFormationRole"]["Properties"]["AssumeRolePolicyDocument"]["Statement"]
    assert [statement["Principal"] for statement in trust] == [{"Service": "cloudformation.amazonaws.com"}]


def test_no_template_lets_anyone_change_an_alias_beyond_those_three():
    granting = [path.name for path in sorted((ROOT / "infra").rglob("*.yaml")) if "node_modules" not in path.parts and re.search(r"lambda:\w*Alias", path.read_text(encoding="utf-8"))]
    assert granting == ["baseline-local.yaml", "baseline.yaml", "papyrus-stack-pipeline.yaml"]


def test_the_runner_stack_makes_the_alias_the_runner_answers_checks_under():
    alias = template(ROOT / "infra" / "procedures" / "papyrus-procedure-runner.yaml")["Resources"]["RunnerCheckAlias"]
    assert alias["Type"] == "AWS::Lambda::Alias"
    assert {name: alias["Properties"][name] for name in ("Name", "FunctionName", "FunctionVersion")} == {
        "Name": procedure_source_check.CHECK_ALIAS, "FunctionName": {"Ref": "RunnerFunction"}, "FunctionVersion": "$LATEST"}
