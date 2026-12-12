"""The agent runtime (AgentCore) is packaged and described in Git: a zip named by a hash of its inputs, one runtime that runs as the runner's role,
and one switch the runner Lambda reads.

Nothing here calls AWS or installs anything. features_backend/agents/agent-runtime-in-the-pipeline.feature tells the same story in prose.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
PIPELINE = ROOT / "infra" / "pipeline"
RUNTIME_TEMPLATE = ROOT / "infra" / "agent-runtime" / "papyrus-agent-runtime.yaml"
RUNNER_TEMPLATE = ROOT / "infra" / "procedures" / "papyrus-procedure-runner.yaml"
MONITORING_TEMPLATE = ROOT / "infra" / "monitoring" / "papyrus-monitoring.yaml"
PIPELINE_ROLES_TEMPLATE = PIPELINE / "papyrus-stack-pipeline.yaml"
RUNTIME_NAME = "papyrus_agent_runtime"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_package = load("build_agent_runtime_package", ROOT / "infra" / "agent-runtime" / "build_package.py")
stack_deploy = load("stack_deploy_for_agent_runtime", PIPELINE / "stack_deploy.py")
sys.path.insert(0, str(ROOT / "src"))
from papyrus_content import agentcore_host  # noqa: E402


class Tagged(yaml.SafeLoader):
    pass


def keep_the_tag(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return {suffix: loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {suffix: loader.construct_sequence(node, deep=True)}
    return {suffix: loader.construct_mapping(node, deep=True)}


Tagged.add_multi_constructor("!", keep_the_tag)


def template(path: Path) -> dict:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=Tagged)


def statements_of_the_runner_role() -> list[dict]:
    role = template(RUNNER_TEMPLATE)["Resources"]["RunnerRole"]["Properties"]
    return [statement for policy in role["Policies"] for statement in policy["PolicyDocument"]["Statement"]]


def test_the_zip_is_named_by_a_hash_of_what_it_is_built_from(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("one")
    monkeypatch.setattr(build_package, "ROOT", tmp_path)
    first = build_package.code_key(["src/a.py"])
    assert build_package.code_key(["src/a.py"]) == first
    (tmp_path / "src" / "a.py").write_text("two")
    assert build_package.code_key(["src/a.py"]) != first
    assert stack_deploy.CODE_KEY.match(first)


def test_the_package_installs_what_the_runner_image_installs_with_the_agentcore_adapter():
    dockerfile_text = (ROOT / build_package.DOCKERFILE).read_text(encoding="utf-8")
    requirements = build_package.package_requirements(dockerfile_text)
    from_the_image = build_package.dockerfile_requirements(dockerfile_text)
    assert from_the_image, "the runner image's requirements could not be read"
    tactus_in_the_image = [requirement for requirement in from_the_image if re.fullmatch(r"tactus\b.*", requirement)]
    assert len(tactus_in_the_image) == 1
    tactus_range = tactus_in_the_image[0][len("tactus"):].strip()
    assert f"tactus[agentcore] {tactus_range}".strip() in requirements
    assert all(requirement in requirements for requirement in from_the_image if requirement not in tactus_in_the_image)
    assert requirements[0].endswith("[markus]")


def test_a_dockerfile_without_tactus_is_refused():
    try:
        build_package.package_requirements('RUN pip install "boto3" && true')
    except build_package.BuildRefused:
        return
    raise AssertionError("a package without a known Tactus version was not refused")


def test_the_package_is_built_for_arm64_and_the_runtime_is_arm64():
    command = build_package.install_command(Path("/tmp/target"), ["x"])
    assert "--only-binary=:all:" in command and all("aarch64" in tag for tag in build_package.PLATFORM_TAGS)
    assert command[command.index("--python-version") + 1] == "3.13"
    runtime = template(RUNTIME_TEMPLATE)["Resources"]["Runtime"]["Properties"]
    assert runtime["CpuConfigurations"] == [{"Architecture": "ARM64"}]
    assert runtime["AgentRuntimeArtifact"]["CodeConfiguration"]["Runtime"] == "PYTHON_3_13"
    assert runtime["AgentRuntimeArtifact"]["CodeConfiguration"]["EntryPoint"] == ["main.py"]
    assert "papyrus_content.agentcore_runtime import app" in build_package.MAIN_SOURCE


def test_an_upload_from_another_account_is_refused():
    class Answer:
        returncode = 0
        stdout = "111111111111\n"
        stderr = ""

    commands = []
    assert build_package.main(["--upload", "bucket"], run=lambda command, **kw: (commands.append(command), Answer())[1]) == 2
    assert len(commands) == 1 and commands[0][:3] == ["aws", "sts", "get-caller-identity"]


def commands_of_an_upload_that_is_already_there() -> list[list[str]]:
    class Answer:
        returncode = 0
        stdout = build_package.ACCOUNT + "\n"
        stderr = ""

    commands = []
    assert build_package.main(["--upload", "bucket"], run=lambda command, **kw: (commands.append(command), Answer())[1]) == 0
    return commands


def assert_nothing_was_built_and_one_key_was_printed(commands: list[list[str]], printed_text: str) -> None:
    assert [command[:3] for command in commands] == [["aws", "sts", "get-caller-identity"], ["aws", "s3api", "head-object"]]
    printed = [line for line in printed_text.splitlines() if line.startswith("CodeKey ")]
    assert len(printed) == 1 and stack_deploy.CODE_KEY.match(printed[0].split(None, 1)[1])


def test_a_zip_already_uploaded_is_not_built_again(capsys):
    commands = commands_of_an_upload_that_is_already_there()
    assert_nothing_was_built_and_one_key_was_printed(commands, capsys.readouterr().out)


def test_the_runtime_runs_as_the_runner_role_from_the_uploaded_zip():
    resources = template(RUNTIME_TEMPLATE)["Resources"]
    runtime = resources["Runtime"]["Properties"]
    assert runtime["AgentRuntimeName"] == RUNTIME_NAME and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,47}", RUNTIME_NAME)
    assert runtime["RoleArn"] == {"Ref": "RunnerRoleArn"}
    assert runtime["AgentRuntimeArtifact"]["CodeConfiguration"]["Code"]["S3"] == {"Bucket": {"Ref": "CodeBucket"}, "Prefix": {"Ref": "CodeKey"}}
    assert runtime["NetworkConfiguration"] == {"NetworkMode": "PUBLIC"} and runtime["ProtocolConfiguration"] == "HTTP"
    assert runtime["Tags"]["anthus:app"] == "papyrus"
    assert not re.search(r"\b\d{12}\b", RUNTIME_TEMPLATE.read_text(encoding="utf-8"))
    assert "RunnerRoleArn" in template(RUNNER_TEMPLATE)["Outputs"] and "CodeBucketName" in template(MONITORING_TEMPLATE)["Outputs"]


def test_the_switch_the_stack_writes_is_the_switch_the_runner_reads():
    switch = template(RUNTIME_TEMPLATE)["Resources"]["Switch"]["Properties"]
    assert switch["Name"] == agentcore_host.SWITCH_PARAMETER
    pattern, values = switch["Value"]["Sub"]
    assert values == {"SiteList": {"Join": [",", {"Ref": "Sites"}]}}
    arn = "arn:aws:bedrock-agentcore:us-east-1:000000000000:runtime/papyrus_agent_runtime-abcdefghij"
    written = pattern.replace("${Runtime.AgentRuntimeArn}", arn).replace("${SiteList}", "site-one,site-two")
    assert json.loads(written) == {"runtimeArn": arn, "sites": "site-one,site-two"}
    read_switch = agentcore_host.Switch(read=lambda: written, now=lambda: 0.0)
    assert read_switch.current({"AWS_LAMBDA_FUNCTION_NAME": "papyrus-procedure-runner"}) == (arn, frozenset({"site-one", "site-two"}))


def test_the_runner_role_may_be_the_runtime_read_the_switch_and_send_wakes_to_that_runtime_only():
    role = template(RUNNER_TEMPLATE)["Resources"]["RunnerRole"]["Properties"]
    trusted = json.dumps(role["AssumeRolePolicyDocument"])
    assert "bedrock-agentcore.amazonaws.com" in trusted and "aws:SourceAccount" in trusted and f"runtime/{RUNTIME_NAME}-*" in trusted
    by_sid = {statement.get("Sid"): statement for statement in statements_of_the_runner_role()}
    assert by_sid["AgentRuntimeSwitch"]["Action"] == "ssm:GetParameter"
    assert json.dumps(by_sid["AgentRuntimeSwitch"]["Resource"]).count(f"parameter{agentcore_host.SWITCH_PARAMETER}") == 1
    invoke = by_sid["RunWakesOnTheAgentRuntime"]
    assert invoke["Action"] == "bedrock-agentcore:InvokeAgentRuntime"
    assert all(f"runtime/{RUNTIME_NAME}-*" in json.dumps(resource) for resource in invoke["Resource"])


def test_the_pipeline_may_manage_that_one_runtime_and_its_stack():
    resources = template(PIPELINE_ROLES_TEMPLATE)["Resources"]
    assert {"Ref": "AgentRuntimePolicy"} in resources["CloudFormationRole"]["Properties"]["ManagedPolicyArns"]
    for statement in resources["AgentRuntimePolicy"]["Properties"]["PolicyDocument"]["Statement"]:
        named = f"runtime/{RUNTIME_NAME}-*" in json.dumps(statement["Resource"]) or f"workload-identity/{RUNTIME_NAME}-*" in json.dumps(statement["Resource"])
        held_by_tag = statement.get("Condition") == {"StringEquals": {"aws:RequestTag/anthus:app": "papyrus"}}
        assert named or held_by_tag, statement["Sid"]
    roles_text = PIPELINE_ROLES_TEMPLATE.read_text(encoding="utf-8")
    assert roles_text.count("stack/papyrus-agent-runtime/*") == 3


# What CloudFormation's AWS::BedrockAgentCore::Runtime handler calls (describe-type, `handlers`), with the resource AgentCore authorizes each against
# (the service authorization reference). CreateAgentRuntime has no resource of its own, so it and the dependents it authorizes in the same request
# are checked against runtime/* before the runtime has an id: the first create rolled back on CreateAgentRuntimeEndpoint there (2026-12-11).
RUNTIME_ARN = "arn:${AWS::Partition}:bedrock-agentcore:${AWS::Region}:${AWS::AccountId}:runtime/"
DIRECTORY_ARN = "arn:${AWS::Partition}:bedrock-agentcore:${AWS::Region}:${AWS::AccountId}:workload-identity-directory/default"
PAPYRUS_TAG = {"StringEquals": {"aws:RequestTag/anthus:app": "papyrus"}}
HANDLER_CALLS = {
    # action: resources it is authorized against, every one of which must be allowed
    "create": {
        "bedrock-agentcore:CreateAgentRuntime": [f"{RUNTIME_ARN}*"],
        "bedrock-agentcore:CreateAgentRuntimeEndpoint": [f"{RUNTIME_ARN}*"],
        "bedrock-agentcore:TagResource": [f"{RUNTIME_ARN}*"],
        "bedrock-agentcore:CreateWorkloadIdentity": [DIRECTORY_ARN, f"{DIRECTORY_ARN}/workload-identity/*"],
        "bedrock-agentcore:GetAgentRuntime": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij"],
        "bedrock-agentcore:GetAgentRuntimeEndpoint": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij", f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij/runtime-endpoint/DEFAULT"],
        "bedrock-agentcore:ListTagsForResource": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij"],
    },
    "update": {
        "bedrock-agentcore:UpdateAgentRuntime": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij"],
        "bedrock-agentcore:UpdateAgentRuntimeEndpoint": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij", f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij/runtime-endpoint/DEFAULT"],
        "bedrock-agentcore:TagResource": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij"],
        "bedrock-agentcore:UntagResource": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij"],
    },
    "delete": {
        "bedrock-agentcore:DeleteAgentRuntime": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij"],
        "bedrock-agentcore:DeleteAgentRuntimeEndpoint": [f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij", f"{RUNTIME_ARN}{RUNTIME_NAME}-abcdefghij/runtime-endpoint/DEFAULT"],
        "bedrock-agentcore:DeleteWorkloadIdentity": [DIRECTORY_ARN, f"{DIRECTORY_ARN}/workload-identity/{RUNTIME_NAME}-abcdefghij"],
    },
}


def _allows(statement: dict, action: str, resource: str, tagged_request: bool) -> bool:
    import fnmatch

    actions = statement["Action"] if isinstance(statement["Action"], list) else [statement["Action"]]
    resources = statement["Resource"] if isinstance(statement["Resource"], list) else [statement["Resource"]]
    if statement.get("Effect") != "Allow" or action not in actions:
        return False
    if statement.get("Condition") and not (tagged_request and statement["Condition"] == PAPYRUS_TAG):
        return False
    return any(fnmatch.fnmatchcase(resource, pattern["Sub"]) for pattern in resources)


def test_every_call_the_runtime_handler_makes_is_allowed_and_a_create_only_with_the_papyrus_tag():
    statements = template(PIPELINE_ROLES_TEMPLATE)["Resources"]["AgentRuntimePolicy"]["Properties"]["PolicyDocument"]["Statement"]
    for event, calls in HANDLER_CALLS.items():
        for action, resources in calls.items():
            for resource in resources:
                assert any(_allows(statement, action, resource, tagged_request=True) for statement in statements), (event, action, resource)
    for action, resources in HANDLER_CALLS["create"].items():
        for resource in resources:
            if resource.endswith("/*"):   # no name yet: allowed only for a request carrying the Papyrus tag
                assert not any(_allows(statement, action, resource, tagged_request=False) for statement in statements), (action, resource)


ASSET_BUCKET = "arn:${AWS::Partition}:s3:::cdk-*-assets-${AWS::AccountId}-${AWS::Region}"
ZIP_PREFIX = "papyrus-monitoring/"


def role_that_runs_the_builds() -> str:
    """The role the stack-deploy job assumes before it runs stack_deploy.py deploy, which runs each stack's build script with --upload."""
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "stack-deploy.yml").read_text(encoding="utf-8"))
    for job in workflow["jobs"].values():
        steps = job.get("steps", [])
        if any("stack_deploy.py deploy" in step.get("run", "") for step in steps):
            roles = [step["with"]["role-to-assume"] for step in steps if "role-to-assume" in step.get("with", {})]
            assert len(roles) == 1, roles
            return roles[0].rsplit("role/", 1)[1]
    raise AssertionError("no job of stack-deploy.yml runs stack_deploy.py deploy")


def statements_of_the_role_named(name: str) -> list[dict]:
    for resource in template(PIPELINE_ROLES_TEMPLATE)["Resources"].values():
        if resource["Type"] == "AWS::IAM::Role" and resource["Properties"].get("RoleName") == name:
            return [statement for policy in resource["Properties"].get("Policies", []) for statement in policy["PolicyDocument"]["Statement"]]
    raise AssertionError(f"no pipeline role is named {name}")


def test_the_role_that_uploads_the_zips_may_list_their_prefix_and_no_more():
    # Without ListBucket, S3 answers a HeadObject on a key that is not there with 403, not 404, so build_package.already_uploaded() refused the
    # first upload of every new zip (the first create of papyrus-agent-runtime, stack-deploy run 48788500149). It must stay a 403 for anything else.
    statements = statements_of_the_role_named(role_that_runs_the_builds())
    listing = [statement for statement in statements if "s3:ListBucket" in _as_actions(statement)]
    assert len(listing) == 1
    assert listing[0]["Effect"] == "Allow" and _as_actions(listing[0]) == ["s3:ListBucket"]
    assert listing[0]["Resource"] == {"Sub": ASSET_BUCKET}
    assert listing[0]["Condition"] == {"StringLike": {"s3:prefix": f"{ZIP_PREFIX}*"}}
    writes = [statement for statement in statements if "s3:PutObject" in _as_actions(statement)]
    assert [statement["Resource"] for statement in writes] == [{"Sub": f"{ASSET_BUCKET}/{ZIP_PREFIX}*"}]


def test_a_check_that_is_refused_is_never_taken_for_a_missing_zip():
    class Forbidden:
        returncode = 254
        stdout = ""
        stderr = "An error occurred (403) when calling the HeadObject operation: Forbidden"

    try:
        build_package.already_uploaded("bucket", "key", run=lambda command, **kw: Forbidden())
    except build_package.BuildRefused:
        return
    raise AssertionError("a 403 on the upload check was taken for a zip that is not there")


def test_cloudformation_may_read_any_version_of_the_zips():
    policy = template(PIPELINE_ROLES_TEMPLATE)["Resources"]["ComputeAndIdentityPolicy"]["Properties"]["PolicyDocument"]
    by_sid = {statement["Sid"]: statement for statement in policy["Statement"]}
    assert _as_actions(by_sid["ReadTheZipsTheFunctionsRunFrom"]) == ["s3:GetObject", "s3:GetObjectVersion"]
    assert by_sid["ReadTheZipsTheFunctionsRunFrom"]["Resource"] == {"Sub": f"{ASSET_BUCKET}/{ZIP_PREFIX}*"}


def _as_actions(statement: dict) -> list[str]:
    actions = statement["Action"]
    return actions if isinstance(actions, list) else [actions]


def test_the_release_feeds_the_runtime_from_the_runner_and_monitoring_stacks_and_names_the_first_site():
    stacks = {stack["name"]: stack for stack in json.loads((PIPELINE / "stacks.json").read_text(encoding="utf-8"))["stacks"]}
    names = list(stacks)
    runtime = stacks["papyrus-agent-runtime"]
    assert names.index("papyrus-monitoring") < names.index("papyrus-procedure-runner") < names.index("papyrus-agent-runtime")
    assert runtime["template"] == "infra/agent-runtime/papyrus-agent-runtime.yaml"
    assert runtime["builds"] == [{"parameter": "CodeKey", "script": build_package.SCRIPT, "args": []}]
    assert runtime["parameters"]["RunnerRoleArn"] == {"fromStackOutput": {"stack": "papyrus-procedure-runner", "output": "RunnerRoleArn"}}
    assert runtime["parameters"]["CodeBucket"] == {"fromStackOutput": {"stack": "papyrus-monitoring", "output": "CodeBucketName"}}
    assert runtime["parameters"]["Sites"] == "machines-on-machines", "Machines on Machines is the first and only site on AgentCore (PPY-df594e)"
    assert stack_deploy.held_reason(runtime) == "", "Ryan gave the go on 2026-12-11: the release creates the runtime"
    declared = set(template(RUNTIME_TEMPLATE)["Parameters"])
    assert declared == set(runtime["parameters"]) | {"CodeKey"}
    assert all(any(name == path or name.startswith(path) for path in runtime["paths"]) for name in build_package.tracked_inputs())
