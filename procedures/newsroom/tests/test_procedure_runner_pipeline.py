"""The procedure runner is deployed by the release: its image is built from this commit and its role may call every site's API.

Nothing here calls AWS. features_backend/agents/procedure-runner-in-the-pipeline.feature tells the same story in prose.
"""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
PIPELINE = ROOT / "infra" / "pipeline"
TEMPLATE = ROOT / "infra" / "procedures" / "papyrus-procedure-runner.yaml"
SITES = ("Distinctive", "AnthUs", "MachinesOnMachines", "ThreatIntel", "DataParade", "Pilobolus", "Shipped")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_image = load("build_image", ROOT / "infra" / "procedures" / "build_image.py")
sd = load("stack_deploy", PIPELINE / "stack_deploy.py")


def template_text():
    return TEMPLATE.read_text()


def stacks():
    return {s["name"]: s for s in json.loads((PIPELINE / "stacks.json").read_text())["stacks"]}


def tagged_template():
    """The runner template with each intrinsic function kept as a (name, argument) pair."""
    class Loader(yaml.SafeLoader):
        pass
    Loader.add_multi_constructor("!", lambda loader, suffix, node: (
        suffix, loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else loader.construct_sequence(node)))
    return yaml.load(template_text(), Loader=Loader)


def evaluate(node, parameters):
    """Fn::Split, Fn::Join and Ref the way CloudFormation resolves them; enough for the runner's API statement."""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return [evaluate(item, parameters) for item in node]
    name, argument = node
    if name == "Ref":
        return parameters[argument]
    if name == "Join":
        delimiter, items = argument
        values = evaluate(items, parameters)
        assert isinstance(delimiter, str), "a Join delimiter must be a literal string"
        assert all(isinstance(value, str) for value in values)
        return delimiter.join(values)
    if name == "Split":
        delimiter, value = argument
        return evaluate(value, parameters).split(delimiter)
    raise AssertionError(f"unexpected function {name}")


def granted_api_resources(api_ids):
    """The resources of the runner's PublicationNewsrooms statement once CloudFormation has resolved NewsroomApiIds to api_ids."""
    statements = tagged_template()["Resources"]["RunnerRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    statement = next(s for s in statements if s["Sid"] == "PublicationNewsrooms")
    assert statement["Action"] == "appsync:GraphQL"
    return evaluate(statement["Resource"], {"NewsroomApiIds": list(api_ids)})


def expected_api_resources(api_ids):
    return [f"arn:aws:appsync:*:*:apis/{api}/types/Query/fields/*" for api in api_ids] + [f"arn:aws:appsync:*:*:apis/{api}/types/Mutation/fields/*" for api in api_ids]


def test_the_image_tag_comes_from_the_inputs_so_it_cannot_go_stale(monkeypatch, tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("one")
    monkeypatch.setattr(build_image, "ROOT", tmp_path)
    first = build_image.image_tag(["src/a.py"])
    assert build_image.image_tag(["src/a.py"]) == first and first.startswith("src-")
    (tmp_path / "src" / "a.py").write_text("two")
    assert build_image.image_tag(["src/a.py"]) != first


def test_the_tag_covers_everything_the_dockerfile_copies():
    dockerfile = (ROOT / "infra" / "procedures" / "Dockerfile").read_text()
    copied = set(re.findall(r"^COPY (.+?) \$\{LAMBDA_TASK_ROOT\}", dockerfile, re.M))
    covered = {name for part in copied for name in part.split()}
    assert {"pyproject.toml", "README.md", "src", "corpora"} <= covered
    assert set(build_image.INPUTS) >= {"pyproject.toml", "README.md", "src", "corpora", "infra/procedures/Dockerfile"}


def test_the_role_may_call_every_site_api_and_the_template_names_no_api_id():
    """One list parameter, NewsroomApiIds: the Query and Mutation fields of each API it names, and nothing else (PPY-31e4dd)."""
    for api_ids in (["one"], [f"api{n}" for n in range(7)]):
        assert granted_api_resources(api_ids) == expected_api_resources(api_ids)
    parameters = tagged_template()["Parameters"]
    assert parameters["NewsroomApiIds"]["Type"] == "CommaDelimitedList" and "Default" not in parameters["NewsroomApiIds"]
    assert not [name for name in parameters if name.endswith("ApiId")]   # no site is named in the template
    text = template_text()
    assert not re.search(r"[a-z0-9]{26}", text)   # no API id literal: the release passes them from the monitoring stack's outputs
    assert "Default:" not in text.split("Resources:")[0].replace("Default: 0", "")


def test_an_empty_api_list_is_refused_by_a_rule():
    rule = tagged_template()["Rules"]["EveryNewsroomApiIdIsNamed"]["Assertions"][0]["Assert"]
    assert rule == ("Not", [("Contains", [("Ref", "NewsroomApiIds"), ""])])


def test_the_release_feeds_the_runner_from_the_monitoring_stack_and_builds_its_image():
    runner = stacks()["papyrus-procedure-runner"]
    names = list(stacks())
    assert names.index("papyrus-monitoring") < names.index("papyrus-procedure-runner-repository") < names.index("papyrus-procedure-runner")
    assert runner["builds"] == [{"parameter": "ImageUri", "script": "infra/procedures/build_image.py", "kind": "image", "args": []}]
    assert runner["parameters"]["NewsroomApiIds"] == {"join": [{"fromStackOutput": {"stack": "papyrus-monitoring", "output": f"ApiId{site}"}} for site in SITES]}
    outputs = yaml.safe_load(re.sub(r"!\w+", "", (ROOT / "infra" / "monitoring" / "papyrus-monitoring.yaml").read_text()))["Outputs"]
    assert all(f"ApiId{site}" in outputs for site in SITES)


def test_the_release_resolves_the_seven_ids_into_one_value_in_order():
    class Cloud:
        def describe_stack(self, name):
            assert name == "papyrus-monitoring"
            return {"Outputs": [{"OutputKey": "TableName", "OutputValue": "table"},
                                *({"OutputKey": f"ApiId{site}", "OutputValue": f"id-{site.lower()}"} for site in reversed(SITES))]}
    ctx = sd.Context(Cloud(), {"stacks": []}, [], "t", out=lambda *_: None)
    values, notes = sd.resolve_parameters(ctx, stacks()["papyrus-procedure-runner"], strict=True)
    assert values["NewsroomApiIds"] == ",".join(f"id-{site.lower()}" for site in SITES) and notes == []


def test_the_repository_is_imported_not_recreated():
    repository = stacks()["papyrus-procedure-runner-repository"]
    assert repository["import"]["lookup"] == {"kind": "ecrRepositoryByName", "name": "papyrus-procedure-runner"}
    assert "DeletionPolicy: Retain" in (ROOT / repository["template"]).read_text()


def test_an_image_build_is_run_without_an_upload_and_its_uri_is_the_parameter():
    calls = []

    class Done:
        returncode = 0
        stdout = "CodeKey 1.dkr.example/papyrus-procedure-runner@sha256:abc\n"
        stderr = ""

    ctx = type("Ctx", (), {"runner": lambda self, command, **kw: (calls.append(command), Done())[1], "root": ROOT})()
    keys = sd.build_keys(ctx, stacks()["papyrus-procedure-runner"], "bucket")
    assert keys == {"ImageUri": "1.dkr.example/papyrus-procedure-runner@sha256:abc"} and "--upload" not in calls[0]


def test_the_release_can_build_an_arm64_image():
    workflow = (ROOT / ".github" / "workflows" / "stack-deploy.yml").read_text()
    assert "docker/setup-qemu-action@" in workflow and "docker/setup-buildx-action@" in workflow


def test_the_hand_build_script_is_gone():
    assert not (ROOT / "infra" / "procedures" / "build_image.sh").exists()


def test_a_pull_request_that_touches_the_runner_plans_the_runner_stack_and_a_code_change_rebuilds_it():
    config = json.loads((PIPELINE / "stacks.json").read_text())
    assert sd.changed_stacks(config, ["infra/procedures/papyrus-procedure-runner.yaml"]) == ["papyrus-procedure-runner"]
    assert "papyrus-procedure-runner" in sd.changed_stacks(config, ["src/papyrus_content/procedure_runner.py"])


def test_a_remove_or_replace_in_the_runner_stack_that_is_not_on_the_allowed_list_stops_the_run():
    def change(logical, action, replacement="False"):
        return {"Type": "Resource", "ResourceChange": {"Action": action, "LogicalResourceId": logical, "ResourceType": "AWS::Lambda::Function", "Replacement": replacement}}

    changes = [change("RunnerFunction", "Remove"), change("RunnerRole", "Modify", "True")]
    violations, _ = sd.review_changes("papyrus-procedure-runner", changes, [])
    assert [v.split()[0] for v in violations] == ["RunnerFunction", "RunnerRole"]
    allowed = [{"stack": "papyrus-procedure-runner", "logicalId": "RunnerFunction", "change": "Remove", "reason": "test"}]
    assert [v.split()[0] for v in sd.review_changes("papyrus-procedure-runner", changes, allowed)[0]] == ["RunnerRole"]
