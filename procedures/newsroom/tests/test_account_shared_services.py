"""A deployment account gets the shared services a Papyrus site's backend needs, from its own pipeline (PPY-31e4dd,
features/account-shared-services.feature). Nothing here calls AWS: the templates are read and resolved, and the cloud is a fake."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from account_baseline_support import ACCOUNT_DIR, ROOT, parameter_defaults, resolve  # noqa: E402
from test_account_baseline_shared import ZONE, sd  # noqa: E402
from test_account_stacks import ACCOUNT, AccountCloud  # noqa: E402
import test_procedure_runner_pipeline as runner_pipeline  # noqa: E402

discovery = sd.account_discovery()
BEFORE = json.loads((Path(__file__).parent / "fixtures" / "account-baseline-roles-before-shared-services.json").read_text(encoding="utf-8"))
GITHUB_ROLES = ("CloudFormationServiceRole", "GithubDeployRole", "GithubPlanRole", "GithubWatchRole", "GithubRolesApplyRole", "CloudFormationRolesServiceRole")
LOCAL_ROLES = ("CloudFormationServiceRole", "CloudFormationRolesServiceRole")
PREFIX = "demo"


def load(name):
    return sd.parse_template((ACCOUNT_DIR / name).read_text(encoding="utf-8"))


def role(name, logical, **overrides):
    """A role's properties as CloudFormation would resolve them, with the parameter defaults plus the overrides."""
    template = load(name)
    params = {**parameter_defaults(template), "Prefix": PREFIX, "GithubRepository": "owner/repo", "BudgetName": "demo-monthly", **overrides}
    return resolve(template["Resources"][logical]["Properties"], template, params)


def policy(properties, name):
    found = [p for p in properties["Policies"] if p["PolicyName"] == name]
    assert len(found) == 1, f"policy {name}: {len(found)}"
    return {s["Sid"]: s for s in found[0]["PolicyDocument"]["Statement"]}


def actions(statement):
    value = statement["Action"]
    return [value] if isinstance(value, str) else value


def resources(statement):
    value = statement["Resource"]
    return [value] if isinstance(value, str) else value


ON = {"AllowSharedServices": "true"}


# --- Scenario: The baseline gives nothing new unless the deployment asks for shared services --------------------------------------------


@pytest.mark.parametrize(("name", "roles"), [("baseline.yaml", GITHUB_ROLES), ("baseline-local.yaml", LOCAL_ROLES)])
def test_without_the_switch_every_role_resolves_to_what_it_was(name, roles):
    template = load(name)
    assert template["Parameters"]["AllowSharedServices"]["Default"] == "false"
    for logical in roles:
        assert role(name, logical) == BEFORE[name][logical], logical


def test_the_local_service_role_stays_identical_to_the_github_one():
    github, local = load("baseline.yaml"), load("baseline-local.yaml")
    assert local["Resources"]["CloudFormationServiceRole"] == github["Resources"]["CloudFormationServiceRole"]
    assert local["Parameters"]["AllowSharedServices"] == github["Parameters"]["AllowSharedServices"]
    assert local["Rules"] == github["Rules"]
    assert role("baseline-local.yaml", "CloudFormationServiceRole", **ON) == role("baseline.yaml", "CloudFormationServiceRole", **ON)


# --- Scenario: With shared services the service role may create exactly the runner, its repository and the monitoring table --------------


def arn(service, rest, region="us-east-1"):
    return f"arn:aws:{service}:{region}:ACCOUNT:{rest}"


def test_the_service_role_names_every_shared_resource():
    properties = role("baseline.yaml", "CloudFormationServiceRole", **ON)
    statements = policy(properties, "shared-services")
    assert resources(statements["MonitoringTable"]) == [arn("dynamodb", f"table/papyrus-monitoring-MonitoringTable-{PREFIX}"),
                                                        arn("dynamodb", f"table/papyrus-monitoring-MonitoringTable-{PREFIX}/index/*")]
    assert resources(statements["MonitoringTableNameParameter"]) == [arn("ssm", "parameter/papyrus/monitoring/table-name")]
    assert resources(statements["RunnerRepository"]) == [arn("ecr", "repository/papyrus-procedure-runner")]
    assert resources(statements["RunnerFunction"]) == [arn("lambda", "function:papyrus-procedure-runner"), arn("lambda", "function:papyrus-procedure-runner:*")]
    assert resources(statements["RunnerLogGroup"]) == [arn("logs", "log-group:/aws/lambda/papyrus-procedure-runner"),
                                                       arn("logs", "log-group:/aws/lambda/papyrus-procedure-runner:*")]
    assert resources(statements["RunnerDeadLetterQueue"]) == [arn("sqs", f"{PREFIX}-procedure-runner-*")]
    assert not [s for s in statements.values() if "*" in resources(s)]
    assert "No IAM" not in properties["Description"] and "IAM only on the runner's role" in properties["Description"]


def test_the_only_iam_is_on_the_runner_role_inline_and_passed_to_lambda_alone():
    statements = policy(role("baseline.yaml", "CloudFormationServiceRole", **ON), "shared-services")
    iam = {sid: s for sid, s in statements.items() if any(a.startswith("iam:") for a in actions(s))}
    assert set(iam) == {"RunnerRole", "HandTheRunnerRoleToLambda"}
    runner_role = f"arn:aws:iam::ACCOUNT:role/{PREFIX}-procedure-runner-*"
    assert all(resources(s) == [runner_role] for s in iam.values())
    granted = set(actions(iam["RunnerRole"]))
    assert {"iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy"} <= granted
    assert not granted & {"iam:AttachRolePolicy", "iam:PutRolePermissionsBoundary", "iam:DeleteRolePermissionsBoundary", "iam:CreatePolicy", "iam:PassRole"}
    assert actions(iam["HandTheRunnerRoleToLambda"]) == ["iam:PassRole"]
    assert iam["HandTheRunnerRoleToLambda"]["Condition"] == {"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}}


def test_no_pipeline_role_matches_the_runner_role_names():
    import fnmatch
    template = load("baseline.yaml")
    params = {**parameter_defaults(template), "Prefix": PREFIX}
    pipeline_roles = [resolve(r["Properties"]["RoleName"], template, params) for r in template["Resources"].values() if r["Type"] == "AWS::IAM::Role"]
    assert len(pipeline_roles) == 6
    assert not [name for name in pipeline_roles if fnmatch.fnmatch(name, f"{PREFIX}-procedure-runner-*")]


# --- Scenario: The deploy role may push only the runner image and the plan role only reads -----------------------------------------------


def test_the_deploy_role_pushes_only_the_runner_image_and_lists_the_apis():
    statements = policy(role("baseline.yaml", "GithubDeployRole", **ON), "build-shared-services")
    assert set(statements) == {"SignInToTheRegistry", "PushTheRunnerImage", "FindTheSitesApis"}
    assert actions(statements["SignInToTheRegistry"]) == ["ecr:GetAuthorizationToken"]
    assert resources(statements["PushTheRunnerImage"]) == [arn("ecr", "repository/papyrus-procedure-runner")]
    assert "ecr:PutImage" in actions(statements["PushTheRunnerImage"])
    assert actions(statements["FindTheSitesApis"]) == ["appsync:ListGraphqlApis"]


def test_the_plan_role_only_lists_the_apis():
    statements = policy(role("baseline.yaml", "GithubPlanRole", **ON), "read-only-shared-services")
    assert [a for s in statements.values() for a in actions(s)] == ["appsync:ListGraphqlApis"]


def test_the_other_roles_do_not_change_with_the_switch():
    for logical in ("GithubWatchRole", "GithubRolesApplyRole", "CloudFormationRolesServiceRole"):
        assert role("baseline.yaml", logical, **ON) == BEFORE["baseline.yaml"][logical], logical


# --- Scenario: An account shared with a product is refused until the runner role carries the boundary ------------------------------------


@pytest.mark.parametrize("name", ["baseline.yaml", "baseline-local.yaml"])
def test_a_rule_refuses_shared_services_with_a_zone_id(name):
    rule = load(name)["Rules"]["SharedServicesOnlyInAnAccountTheDeploymentOwns"]
    assert rule["RuleCondition"] == {"Fn::Equals": [{"Ref": "AllowSharedServices"}, "true"]}
    assertion = rule["Assertions"][0]
    assert assertion["Assert"] == {"Fn::Equals": [{"Ref": "ZoneId"}, "*"]}
    assert "PPY-f09f5d" in assertion["AssertDescription"]
    # the rule holds for the owned-account case and fails for the shared one
    template = load(name)
    for zone, holds in (("*", True), (ZONE, False)):
        params = {**parameter_defaults(template), "Prefix": PREFIX, **ON, "ZoneId": zone}
        assert (resolve(assertion["Assert"]["Fn::Equals"][0], template, params) == "*") is holds


# --- Scenario: The runner's API ids are discovered, never written in Git -----------------------------------------------------------------


class ApiCloud:
    def __init__(self, apis, stacks):
        self.apis, self.stacks = apis, stacks

    def appsync_apis(self):
        return self.apis

    def describe_stack(self, name):
        return self.stacks.get(name)


def app_shell(app_id):
    return {"Outputs": [{"OutputKey": "CmsAppId", "OutputValue": app_id}]}


def api(api_id, app_id, branch="main"):
    return {"apiId": api_id, "name": "PapyrusCmsApi", "tags": {"amplify:app-id": app_id, "amplify:branch-name": branch}}


SPEC = {"discover": "appsync.amplifyBranchApis", "appShellStacks": ["demo-app-shell"], "branch": "main"}


def test_the_discovery_finds_the_one_api_of_the_app_and_branch():
    cloud = ApiCloud([api("other", "dother"), api("staging", "dapp", "staging"), api("theone", "dapp")], {"demo-app-shell": app_shell("dapp")})
    assert discovery.discover(cloud, SPEC) == ["theone"]


def test_two_sites_give_two_ids_in_the_order_of_their_stacks():
    cloud = ApiCloud([api("b-api", "dbbb"), api("a-api", "daaa")], {"a-shell": app_shell("daaa"), "b-shell": app_shell("dbbb")})
    assert discovery.discover(cloud, {**SPEC, "appShellStacks": ["a-shell", "b-shell"]}) == ["a-api", "b-api"]


@pytest.mark.parametrize(("apis", "stacks", "says"), [
    ([], {"demo-app-shell": app_shell("dapp")}, "first build"),
    ([api("one", "dapp"), api("two", "dapp")], {"demo-app-shell": app_shell("dapp")}, "more than one"),
    ([api("one", "dapp")], {}, "does not exist"),
    ([api("one", "dapp")], {"demo-app-shell": {"Outputs": []}}, "has no CmsAppId output"),
])
def test_a_site_without_exactly_one_api_stops_with_the_reason(apis, stacks, says):
    with pytest.raises(discovery.DiscoveryError, match=says):
        discovery.discover(ApiCloud(apis, stacks), SPEC)


def test_the_discovery_takes_exactly_its_arguments():
    with pytest.raises(discovery.DiscoveryError, match="takes exactly"):
        discovery.discover(ApiCloud([], {}), {"discover": "appsync.amplifyBranchApis", "appShellStacks": ["x"]})
    with pytest.raises(discovery.DiscoveryError, match="non-empty list"):
        discovery.discover(ApiCloud([], {}), {**SPEC, "appShellStacks": []})


def test_the_cli_lists_the_apis_with_their_tags():
    calls = []

    def run(args, **_):
        calls.append(args)
        return type("Done", (), {"returncode": 0, "stdout": json.dumps({"graphqlApis": [api("x", "dapp")]}), "stderr": ""})()
    assert sd.AwsCli("us-east-1", run=run).appsync_apis() == [api("x", "dapp")]
    assert calls[0][:3] == ["aws", "appsync", "list-graphql-apis"]


# --- Scenario: A deployment repository deploys the three stacks from its pinned Papyrus ---------------------------------------------------


IMAGE = f"{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/papyrus-procedure-runner@sha256:" + "a" * 64
TABLE = "papyrus-monitoring-MonitoringTable-demo"
CONFIG_STACKS = [
    {"name": "demo-monitoring-table", "template": "papyrus:infra/account/stacks/monitoring-table.yaml", "parameters": {"Prefix": PREFIX}},
    {"name": "demo-procedure-runner-repository", "template": "papyrus:infra/procedures/papyrus-procedure-runner-repository.yaml"},
    {"name": "demo-procedure-runner", "template": "papyrus:infra/procedures/papyrus-procedure-runner.yaml", "capabilities": ["CAPABILITY_IAM"],
     "parameters": {"MonitoringTableName": {"fromStackOutput": {"stack": "demo-monitoring-table", "output": "TableName"}},
                    "NewsroomApiIds": {"fromDiscovery": SPEC}},
     "builds": [{"parameter": "ImageUri", "script": "papyrus:infra/procedures/build_image.py", "kind": "image", "args": []}]},
]


class SharedServicesCloud(AccountCloud):
    """The account fake of test_account_stacks, with the app shell and its API, and stack outputs once a stack exists."""
    OUTPUTS = {"demo-monitoring-table": [{"OutputKey": "TableName", "OutputValue": TABLE}]}

    def __init__(self):
        super().__init__(stacks={"demo-app-shell": {"StackStatus": "UPDATE_COMPLETE", **app_shell("dapp")}})

    def appsync_apis(self):
        return [api("siteapi", "dapp")]

    def execute_change_set(self, stack, name):
        super().execute_change_set(stack, name)
        self.stacks[stack]["Outputs"] = self.OUTPUTS.get(stack, [])


def test_the_three_stacks_deploy_in_order_with_the_image_and_the_discovered_api(tmp_path):
    builds = []

    def runner(args, **kw):
        builds.append((args, kw["cwd"]))
        return type("Done", (), {"returncode": 0, "stdout": f"building\nCodeKey {IMAGE}\n", "stderr": ""})()
    cloud = SharedServicesCloud()
    config = {"region": "us-east-1", "serviceRoleName": "demo-cloudformation", "root": ".", "pipelineCheck": False, "stacks": CONFIG_STACKS}
    sd.validate_config(config)
    ctx = sd.Context(cloud, config, [], "sha-1-1", root=tmp_path, runner=runner, out=lambda *_: None, poll=1, start_grace=60, execute_timeout=600, env={})
    for cfg in config["stacks"]:
        assert sd.deploy_stack(ctx, cfg) == "deployed"
    assert [c["stack"] for c in cloud.created] == ["demo-monitoring-table", "demo-procedure-runner-repository", "demo-procedure-runner"]
    assert {c["role"] for c in cloud.created} == {f"arn:aws:iam::{ACCOUNT}:role/demo-cloudformation"}
    assert all(c["url"] is None and str(c["template_path"]).startswith(str(ROOT / "infra")) for c in cloud.created)   # inline, from the Papyrus checkout
    assert not cloud.uploaded   # no template bucket, nothing in S3
    (args, cwd), = builds
    assert args[1] == str(ROOT / "infra" / "procedures" / "build_image.py") and cwd == ROOT and "--upload" not in args
    runner_parameters = {p["ParameterKey"]: p.get("ParameterValue") for p in cloud.created[-1]["parameters"]}
    assert runner_parameters == {"ImageUri": IMAGE, "MonitoringTableName": TABLE, "NewsroomApiIds": "siteapi"}   # ReservedConcurrency keeps its default
    assert cloud.created[-1]["capabilities"] == ["CAPABILITY_IAM"]


def test_a_zip_build_still_needs_a_template_bucket(tmp_path):
    ctx = sd.Context(SharedServicesCloud(), {"region": "us-east-1", "serviceRoleName": "svc", "stacks": []}, [], "t", root=tmp_path, out=lambda *_: None)
    with pytest.raises(sd.Stop, match="zip build"):
        sd.build_keys(ctx, {"name": "x", "builds": [{"parameter": "CodeKey", "script": "build.py"}]}, None)


def test_a_join_takes_only_sources_that_cannot_be_typed_in():
    for bad in ({"join": []}, {"join": [{"fromEnv": "X"}]}, {"join": [{"join": ["a"]}]}, {"join": ["a"], "extra": 1}):
        with pytest.raises(sd.Stop, match="join"):
            sd.validate_config({"stacks": [{"name": "s", "template": "t.yaml", "parameters": {"P": bad}}]})


def test_a_join_reading_a_later_stack_is_refused_like_any_stack_output():
    stacks = [{"name": "a", "template": "t.yaml", "parameters": {"P": {"join": [{"fromStackOutput": {"stack": "b", "output": "O"}}]}}},
              {"name": "b", "template": "t.yaml"}]
    with pytest.raises(sd.Stop, match="must come earlier"):
        sd.validate_config({"stacks": stacks})


# --- Scenario: The account's monitoring table is the table the runner and the site functions already expect ------------------------------


def tagged(path):
    class Loader(yaml.SafeLoader):
        pass
    Loader.add_multi_constructor("!", lambda loader, suffix, node: (
        suffix, loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else loader.construct_sequence(node)))
    return yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)


def test_the_table_has_the_monitoring_tables_shape_and_is_retained():
    ours = tagged(ACCOUNT_DIR / "stacks" / "monitoring-table.yaml")["Resources"]
    theirs = tagged(ROOT / "infra" / "monitoring" / "papyrus-monitoring.yaml")["Resources"]["MonitoringTable"]
    table = ours["MonitoringTable"]
    for key in ("AttributeDefinitions", "KeySchema", "GlobalSecondaryIndexes", "SSESpecification", "PointInTimeRecoverySpecification", "TimeToLiveSpecification", "BillingMode"):
        assert table["Properties"][key] == theirs["Properties"][key], key
    assert table["DeletionPolicy"] == table["UpdateReplacePolicy"] == "Retain"


def test_the_table_name_matches_the_site_grant_and_the_parameter_is_the_one_they_read():
    import fnmatch
    import re
    resources_ = tagged(ACCOUNT_DIR / "stacks" / "monitoring-table.yaml")["Resources"]
    assert resources_["MonitoringTable"]["Properties"]["TableName"] == ("Sub", "papyrus-monitoring-MonitoringTable-${Prefix}")
    wire = (ROOT / "amplify" / "functions" / "monitoring-view" / "wire.ts").read_text(encoding="utf-8")
    granted = re.search(r"table/(papyrus-monitoring-MonitoringTable-\*)", wire).group(1)
    assert fnmatch.fnmatch(f"papyrus-monitoring-MonitoringTable-{PREFIX}", granted)
    parameter = re.search(r'MONITORING_TABLE_PARAMETER = "([^"]+)"', wire).group(1)
    assert resources_["TableNameParameter"]["Properties"]["Name"] == parameter == "/papyrus/monitoring/table-name"
    assert resources_["TableNameParameter"]["Properties"]["Value"] == ("Ref", "MonitoringTable")


def test_the_table_template_passes_cfn_lint_and_carries_no_id():
    import re
    import shutil
    import subprocess
    path = ACCOUNT_DIR / "stacks" / "monitoring-table.yaml"
    assert not re.search(r"\b\d{12}\b", path.read_text(encoding="utf-8"))
    if shutil.which("cfn-lint"):
        done = subprocess.run(["cfn-lint", str(path)], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr


# --- Scenario: Papyrus's own runner keeps the same grant ----------------------------------------------------------------------------------


def test_papyrus_release_passes_the_seven_ids_and_the_role_grants_each_of_them():
    joined = runner_pipeline.stacks()["papyrus-procedure-runner"]["parameters"]["NewsroomApiIds"]["join"]
    assert [item["fromStackOutput"]["output"] for item in joined] == [f"ApiId{site}" for site in runner_pipeline.SITES]
    ids = [f"id{n}" for n in range(7)]
    assert runner_pipeline.granted_api_resources(ids) == runner_pipeline.expected_api_resources(ids)


# --- Scenario: The account pipeline can build an arm64 image ------------------------------------------------------------------------------


def test_the_account_deploy_job_sets_up_qemu_and_buildx_before_deploying():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "account-stacks.yml").read_text(encoding="utf-8"))
    steps = [s.get("uses", "") or s.get("name", "") for s in workflow["jobs"]["deploy"]["steps"]]
    qemu = next(i for i, s in enumerate(steps) if s.startswith("docker/setup-qemu-action@"))
    buildx = next(i for i, s in enumerate(steps) if s.startswith("docker/setup-buildx-action@"))
    sign_in = next(i for i, s in enumerate(steps) if s.startswith("aws-actions/configure-aws-credentials@"))
    assert qemu < buildx < sign_in < steps.index("Deploy the stacks")
    production = yaml.safe_load((ROOT / ".github" / "workflows" / "stack-deploy.yml").read_text(encoding="utf-8"))
    pinned = {s["uses"] for s in production["jobs"]["deploy"]["steps"] if s.get("uses", "").startswith("docker/")}
    assert {steps[qemu], steps[buildx]} == pinned   # the same pinned actions as Papyrus's own release
