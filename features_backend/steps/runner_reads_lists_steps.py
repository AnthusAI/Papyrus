from pathlib import Path

import yaml
from behave import given, then, when

TEMPLATE = Path(__file__).resolve().parents[2] / "infra" / "procedures" / "papyrus-procedure-runner.yaml"


def cloudformation(path):
    class Loader(yaml.SafeLoader):
        pass
    Loader.add_multi_constructor("!", lambda loader, suffix, node: (
        suffix, loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else loader.construct_sequence(node)))
    return yaml.load(path.read_text(), Loader=Loader)


def _actions(statement):
    action = statement["Action"]
    return [action] if isinstance(action, str) else list(action)


def _resources(statement):
    """Every ARN text of a statement; a !Sub is a (tag, text) pair once loaded."""
    found = []

    def walk(node):
        if isinstance(node, str):
            found.append(node)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(statement["Resource"])
    return [text for text in found if text != "Sub"]


@given("the procedure runner's stack template")
def step_template(context):
    context.runner_statements = cloudformation(TEMPLATE)["Resources"]["RunnerRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]


@when('I read the statement named "{sid}"')
def step_statement(context, sid):
    [context.statement] = [s for s in context.runner_statements if s["Sid"] == sid]


@then('the statement allows only "{action}"')
def step_only_action(context, action):
    assert _actions(context.statement) == [action]


@then('the statement\'s resource ends with "{tail}"')
def step_resource_tail(context, tail):
    assert any(resource.endswith(tail) for resource in _resources(context.statement)), _resources(context.statement)


@when("I read every statement of the runner's role that touches a site's bucket")
def step_bucket_statements(context):
    context.bucket_statements = [s for s in context.runner_statements if any(":::" in r for r in _resources(s))]
    assert context.bucket_statements


@then('no statement that allows "{action}" names "{tail}"')
def step_no_write(context, action, tail):
    offenders = [s["Sid"] for s in context.bucket_statements if action in _actions(s) and any(r.endswith(tail) for r in _resources(s))]
    assert not offenders, offenders


@then("no statement names the whole of a site's bucket")
def step_no_whole_bucket(context):
    whole = [s["Sid"] for s in context.bucket_statements if "s3:GetObject" in _actions(s) and any(r.endswith(":::*") or r.endswith("/*") and "/tenants/" not in r for r in _resources(s))]
    assert not whole, whole
