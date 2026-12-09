"""An account as one checked-in definition (story PPY-29a172, features/account-as-code.feature).

Nothing here calls AWS. The cloud is a fake that has only the READ methods of stack_deploy.AwsCli (no create_change_set, no execute): a plan that
tried to change anything would fail with an AttributeError. It holds the stacks M1 created for DataParade, with the parameters the M1 runbook
applied (written out below, with made-up ids built so no literal id is written down) and the templates of this repository.
"""
from __future__ import annotations

import copy
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
PIPELINE = ROOT / "infra" / "pipeline"
sys.path.insert(0, str(PIPELINE))
sys.path.insert(0, str(ROOT / "src"))
import account_definition as ad  # noqa: E402
import account_discovery as disc  # noqa: E402
sd = ad.stack_deploy   # the engine's own copy: other tests load stack_deploy again under the same name, and an exception class must be the engine's
from papyrus.account import cli as account_cli  # noqa: E402
from papyrus_content.operator_errors import OperatorError  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "account" / "dataparade-account.yaml"
ACCOUNT = "5" * 12
ZONE = "Z" + "1" * 12
DISTRIBUTIONS = ["E" + "A" * 12, "E" + "B" * 12, "E" + "C" * 12]
POOL = "us-east-1_" + "P" * 9
LIVE_ORDER = f"{DISTRIBUTIONS[1]},{DISTRIBUTIONS[2]},{DISTRIBUTIONS[0]}"   # the live stack lists them in the order M1 read them, not sorted


def arns():
    return ",".join(f"arn:aws:iam::{ACCOUNT}:policy/dataparade-news-cfn-exec-{kind}" for kind in ("data-compute", "edge-iam", "deny-product-compute", "deny-product-control", "services"))


PRODUCT = ("dataparade-backend-sam-*,dataparade-backend-dev-*,dataparade-landing-*,dataparade-frontend-*,dataparade-docs-edge-sam-*,dataparade-realtime*,"
           "dataparade-prod-*,dataparade-lambda-role*,dataparade-code-uploads-*,dataparade-scan-results-*,aws-sam-cli-managed-default*,rds-monitoring-role*")

# What the M1 runbook applied, stack by stack (the parameters CloudFormation reports, defaults the template filled in included).
M1_PARAMETERS = {
    "dataparade-news-execution-policy": {
        "Prefix": "dataparade-news", "BrandId": "data-parade", "AmplifyAppId": "*", "ZoneId": ZONE,
        "RecordNamePatterns": "articles.dataparade.io,*.articles.dataparade.io,newsroom.dataparade.io,*.newsroom.dataparade.io,news.dataparade.io,*.news.dataparade.io",
        "SesIdentityDomain": "news.dataparade.io", "ProductNamePrefixes": PRODUCT, "ProductDistributionIds": LIVE_ORDER, "ProductUserPoolIds": POOL,
    },
    "dataparade-news-account-roles": {
        "Prefix": "dataparade-news", "ZoneId": ZONE, "RecordNamePatterns": "news.dataparade.io,*.news.dataparade.io", "AllowPlaceholderSite": "false",
        "SesIdentityDomains": "news.dataparade.io",
    },
    "CDKToolkit": {
        "TrustedAccounts": "", "TrustedAccountsForLookup": "", "CloudFormationExecutionPolicies": arns(), "FileAssetsBucketKmsKeyId": "AWS_MANAGED_KEY",
        "FileAssetsBucketName": "", "ContainerAssetsRepositoryName": "", "Qualifier": "hnb659fds", "PublicAccessBlockConfiguration": "true",
        "InputPermissionsBoundary": "", "UseExamplePermissionsBoundary": "false", "BootstrapVariant": "AWS CDK: Default Resources", "DenyExternalId": "true",
    },
    "dataparade-news-budget": {"BudgetName": "dataparade-news-monthly", "MonthlyLimitUsd": "200", "AlertEmail": "****"},
    "dataparade-news-cloudtrail": {"TrailName": "dataparade-news-trail", "RetentionDays": "400"},
    "dataparade-news-ses": {
        "DomainName": "news.dataparade.io", "HostedZoneId": ZONE, "MailFromSubdomain": "mail", "DmarcPolicy": "none", "ConfigurationSetName": "dataparade-news-mail",
        "EventTopicName": "dataparade-news-mail-events",
    },
}
TEMPLATES = {
    "dataparade-news-execution-policy": "infra/account/execution-policy.yaml",
    "dataparade-news-account-roles": "infra/account/baseline-local.yaml",
    "CDKToolkit": "infra/account/cdk-bootstrap/2.1146.0.yaml",
    "dataparade-news-budget": "infra/account/stacks/budget.yaml",
    "dataparade-news-cloudtrail": "infra/account/stacks/cloudtrail.yaml",
    "dataparade-news-ses": "infra/account/stacks/ses.yaml",
}
READS = {"account", "describe_stack", "get_template", "hosted_zones", "cloudfront_distributions", "cloudfront_tags", "cognito_user_pools", "cognito_user_pool_tags"}


class FakeAccount:
    """The DataParade account after M1: the six stacks, the product's three distributions and pool, the zone. Read methods only."""

    def __init__(self, papyrus_root: Path = ROOT, extra_distributions=(), tags=None, expired=False):
        self.papyrus_root = papyrus_root
        self.params = copy.deepcopy(M1_PARAMETERS)
        self.templates = dict(TEMPLATES)
        self.distributions = list(DISTRIBUTIONS) + list(extra_distributions)
        self.tags = dict(tags or {})
        self.expired = expired
        self.calls: list[str] = []
        self.status = {}

    def _call(self, name):
        self.calls.append(name)
        if self.expired:
            raise sd.AwsError("Error loading SSO Token: Token for sso has expired")

    def account(self):
        self._call("account")
        return ACCOUNT

    def describe_stack(self, name):
        self._call("describe_stack")
        if name not in self.params:
            return None
        stack = {"StackName": name, "StackStatus": self.status.get(name, "CREATE_COMPLETE"), "Parameters": [{"ParameterKey": k, "ParameterValue": v} for k, v in self.params[name].items()]}
        if name == "dataparade-news-execution-policy":
            stack["Outputs"] = [{"OutputKey": "ExecutionPolicyArns", "OutputValue": arns()}, {"OutputKey": "PolicyVersion", "OutputValue": "3"}]
        return stack

    def get_template(self, name):
        self._call("get_template")
        return (self.papyrus_root / self.templates[name]).read_text(encoding="utf-8")

    def hosted_zones(self, dns_name):
        self._call("hosted_zones")
        return [{"Id": f"/hostedzone/{ZONE}", "Name": "dataparade.io."}] if dns_name == "dataparade.io." else []

    def cloudfront_distributions(self):
        self._call("cloudfront_distributions")
        return [{"Id": i, "ARN": f"arn:aws:cloudfront::{ACCOUNT}:distribution/{i}"} for i in self.distributions]

    def cloudfront_tags(self, arn):
        self._call("cloudfront_tags")
        return self.tags.get(arn.rsplit("/", 1)[1], {})

    def cognito_user_pools(self):
        self._call("cognito_user_pools")
        return [{"Id": POOL, "Name": "product-users"}]

    def cognito_user_pool_tags(self, pool_id):
        self._call("cognito_user_pool_tags")
        return self.tags.get(pool_id, {"aws:cloudformation:stack-name": "dataparade-prod-auth"})


@pytest.fixture
def definition():
    return ad.load(FIXTURE)


def changed(plans):
    return {p.id: [(f.kind, f.field) for f in p.findings] for p in plans if p.changed}


# ---------------------------------------------------------------------------------------------------- the definition reproduces M1


def test_the_definition_reproduces_the_parameters_the_m1_runbook_applied(definition):
    desired = {d.name: d for d in ad.resolve(definition, FakeAccount())}
    assert set(desired) == set(M1_PARAMETERS)
    for name, applied in M1_PARAMETERS.items():
        resolved = {k: p.value for k, p in desired[name].params.items() if p.origin != "secret"}
        expected = {k: v for k, v in applied.items() if v != "****"}
        assert set(resolved) == set(expected), name
        for key, value in expected.items():
            same = set(resolved[key].split(",")) == set(value.split(",")) if "," in value or "," in resolved[key] else resolved[key] == value
            assert same, f"{name}.{key}: {resolved[key]!r} != {value!r}"


def test_each_stack_uses_the_template_the_definition_names(definition):
    for desired in ad.resolve(definition, FakeAccount()):
        assert desired.template_text == (ROOT / TEMPLATES[desired.name]).read_text(encoding="utf-8")


def test_the_cdk_bootstrap_parameters_are_written_not_inherited(definition):
    cdk = {d.name: d for d in ad.resolve(definition, FakeAccount())}["CDKToolkit"]
    assert cdk.params["FileAssetsBucketKmsKeyId"].origin == "written" and cdk.params["FileAssetsBucketKmsKeyId"].value == "AWS_MANAGED_KEY"
    assert cdk.params["CloudFormationExecutionPolicies"].origin == "output"
    assert cdk.params["BootstrapVariant"].origin == "default"   # the rest are the template's own defaults, and plan compares them too


def test_the_vendored_bootstrap_template_is_the_one_the_runbook_applied():
    text = (ROOT / TEMPLATES["CDKToolkit"]).read_text(encoding="utf-8")
    parsed = sd.parse_template(text)
    assert parsed["Parameters"]["Qualifier"]["Default"] == "hnb659fds"
    assert set(parsed["Parameters"]) == set(M1_PARAMETERS["CDKToolkit"])
    assert parsed["Resources"] and not re.search(r"(?<!\d)\d{12}(?!\d)", text)   # a template of a release carries no account id


def test_order_is_declared_by_needs_and_a_cycle_is_an_error(definition):
    assert ad.stages(definition) == {"execution-policy": 1, "account-roles": 2, "cdk-bootstrap": 2, "budget": 3, "cloudtrail": 3, "ses": 3}
    assert [s["id"] for s in ad.ordered_stacks(definition)][0] == "execution-policy"
    cyclic = copy.deepcopy(definition)
    cyclic["stacks"][0]["needs"] = ["ses"]
    with pytest.raises(ad.DefinitionError, match="cycle"):
        ad.validate(cyclic)


def test_a_stack_that_reads_another_stacks_output_must_need_it(definition):
    broken = copy.deepcopy(definition)
    next(s for s in broken["stacks"] if s["id"] == "cdk-bootstrap")["needs"] = []
    with pytest.raises(ad.DefinitionError, match="must be in needs"):
        ad.validate(broken)


# ---------------------------------------------------------------------------------------------------------- a re-run reports no changes


def test_a_rerun_on_the_set_up_account_reports_no_changes_and_only_reads(definition):
    cloud = FakeAccount()
    plans = ad.plan(definition, cloud)
    assert changed(plans) == {}
    assert len(plans) == 6 and set(cloud.calls) <= READS
    assert "6 stacks: no changes." in ad.format_plan(definition, plans)


def test_the_secret_is_held_by_the_stack_and_never_compared_or_asked(definition):
    plans = {p.id: p for p in ad.plan(definition, FakeAccount())}
    assert any("a secret, kept by the stack (held)" in note for note in plans["budget"].notes)
    cloud = FakeAccount()
    cloud.params["dataparade-news-budget"].pop("AlertEmail")
    assert changed(ad.plan(definition, cloud)) == {"budget": [("parameter", "AlertEmail")]}


def test_a_cdk_bootstrap_made_by_the_cdk_cli_is_compared_and_never_replaced(definition):
    cloud = FakeAccount()
    assert changed(ad.plan(definition, cloud)) == {}                       # equal parameters: no changes
    cloud.params["CDKToolkit"]["FileAssetsBucketKmsKeyId"] = "alias/something-else"   # the CLI's choice differs from the written one
    cloud.params["CDKToolkit"]["BootstrapVariant"] = "a different variant"            # and so does a parameter the CLI defaulted
    found = changed(ad.plan(definition, cloud))
    assert found == {"cdk-bootstrap": [("parameter", "FileAssetsBucketKmsKeyId"), ("parameter", "BootstrapVariant")]}
    assert not hasattr(cloud, "create_change_set") and set(cloud.calls) <= READS   # a difference is reported, not replaced


def test_an_execution_policy_list_in_a_different_order_is_no_drift(definition):
    cloud = FakeAccount()
    cloud.params["dataparade-news-execution-policy"]["ProductDistributionIds"] = ",".join(reversed(LIVE_ORDER.split(",")))
    assert changed(ad.plan(definition, cloud)) == {}


# ------------------------------------------------------------------------------------------------------------------- drift is named


def test_a_changed_record_pattern_is_parameter_drift_naming_the_stack_and_field(definition):
    edited = copy.deepcopy(definition)
    next(s for s in edited["stacks"] if s["id"] == "account-roles")["parameters"]["RecordNamePatterns"].append("extra.dataparade.io")
    plans = ad.plan(edited, FakeAccount())
    assert changed(plans) == {"account-roles": [("parameter", "RecordNamePatterns")]}
    assert "extra.dataparade.io" in ad.format_plan(edited, plans)   # a written value is shown: it is not a secret and not an id


def test_a_product_distribution_the_policy_does_not_name_is_discovery_drift():
    definition = ad.load(FIXTURE)
    cloud = FakeAccount(extra_distributions=["E" + "D" * 12])
    plans = ad.plan(definition, cloud)
    assert changed(plans) == {"execution-policy": [("discovery", "ProductDistributionIds")]}
    text = ad.format_plan(definition, plans)
    assert "4 value(s)" in text and "1 not in the stack" in text and "discovery drift" in text
    assert "D" * 12 not in text and "A" * 12 not in text   # the report carries counts, never an id


def test_a_distribution_the_newsroom_owns_is_not_the_products():
    definition = ad.load(FIXTURE)
    owned = {"E" + "D" * 12: {"aws:cloudformation:stack-name": "dataparade-news-edge"}}
    cloud = FakeAccount(extra_distributions=["E" + "D" * 12], tags=owned)
    assert changed(ad.plan(definition, cloud)) == {}


def test_a_different_pinned_cdk_version_is_template_drift(tmp_path, definition):
    root = tmp_path / "papyrus"
    (root / "infra" / "account" / "cdk-bootstrap").mkdir(parents=True)
    text = (ROOT / TEMPLATES["CDKToolkit"]).read_text(encoding="utf-8").replace("Description: This stack includes", "Description: A newer stack includes", 1)
    (root / "infra/account/cdk-bootstrap/2.1147.0.yaml").write_text(text, encoding="utf-8")
    for stack in definition["stacks"]:
        if stack.get("template"):
            target = root / stack["template"].removeprefix("papyrus:")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text((ROOT / stack["template"].removeprefix("papyrus:")).read_text(encoding="utf-8"), encoding="utf-8")
    edited = copy.deepcopy(definition)
    edited["versions"]["cdk"] = "2.1147.0"
    found = changed(ad.plan(edited, FakeAccount(), papyrus_root=root))
    assert found == {"cdk-bootstrap": [("template", "template")]}


def test_a_stack_that_does_not_exist_is_a_pending_change_not_an_error(definition):
    cloud = FakeAccount()
    del cloud.params["dataparade-news-ses"]
    assert changed(ad.plan(definition, cloud)) == {"ses": [("missing", "stack")]}


def test_a_stack_in_a_failed_state_is_blocked_not_planned(definition):
    cloud = FakeAccount()
    cloud.status["dataparade-news-budget"] = "ROLLBACK_COMPLETE"
    assert changed(ad.plan(definition, cloud)) == {"budget": [("blocked", "stack")]}


def test_the_live_template_text_differing_is_template_drift(tmp_path, definition):
    cloud = FakeAccount()
    original = cloud.get_template

    def older(name):
        text = original(name)
        return text.replace("RetentionDays", "RetentionDaysOld") if name == "dataparade-news-cloudtrail" else text

    cloud.get_template = older
    assert [k for k, _ in changed(ad.plan(definition, cloud))["cloudtrail"]] == ["template"]


# ----------------------------------------------------------------------------------------------- the definition holds no secret, email or id


@pytest.mark.parametrize("value,shape", [
    ("someone@example.com", "an email address"),
    ("5" * 12, "a 12-digit account id"),
    ("arn:aws:iam::" + "1" * 3 + ":role/x", "an ARN"),
    ("AKIA" + "A1" * 10, "a key"),
    ("A1" * 25, "a key"),
])
def test_a_value_shaped_like_a_secret_is_refused_and_never_echoed(definition, value, shape):
    broken = copy.deepcopy(definition)
    next(s for s in broken["stacks"] if s["id"] == "cloudtrail")["parameters"]["TrailName"] = value
    with pytest.raises(ad.DefinitionError) as error:
        ad.validate(broken)
    assert shape in str(error.value) and value not in str(error.value)


def test_unknown_keys_and_missing_pins_are_errors(definition):
    broken = copy.deepcopy(definition)
    broken["approval"] = {}
    broken["stacks"][0]["colour"] = "red"
    del broken["versions"]
    with pytest.raises(ad.DefinitionError) as error:
        ad.validate(broken)
    assert "unknown key 'approval'" in str(error.value) and "unknown key 'colour'" in str(error.value) and "versions" in str(error.value)


def test_the_fixture_definition_holds_no_secret_shape():
    assert ad.secret_shape_problems(yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))) == []


def test_a_parameter_the_template_does_not_have_is_an_error(definition):
    broken = copy.deepcopy(definition)
    next(s for s in broken["stacks"] if s["id"] == "cloudtrail")["parameters"]["Nope"] = "x"
    with pytest.raises(ad.DefinitionError, match="not in the template: Nope"):
        ad.resolve(broken, FakeAccount())


def test_the_profile_names_the_account_and_a_profile_without_one_is_refused(tmp_path):
    config = tmp_path / "config"
    config.write_text(f"[profile demo]\nsso_session = s\nsso_account_id = {ACCOUNT}\n[profile bare]\nregion = us-east-1\n", encoding="utf-8")
    assert ad.profile_account_id("demo", {"AWS_CONFIG_FILE": str(config)}) == ACCOUNT
    with pytest.raises(sd.Stop, match="names no account"):
        ad.profile_account_id("bare", {"AWS_CONFIG_FILE": str(config)})


# --------------------------------------------------------------------------------------------------------------------------- discovery


def test_discovery_finds_the_zone_the_products_distributions_and_pools():
    cloud = FakeAccount()
    assert disc.discover(cloud, {"discover": "route53.hostedZoneByName", "name": "dataparade.io"}) == ZONE
    assert disc.discover(cloud, {"discover": "cloudfront.distributionsNotOwnedBy", "prefix": "dataparade-news"}) == sorted(DISTRIBUTIONS)
    assert disc.discover(cloud, {"discover": "cognito.userPoolsNotOwnedBy", "prefix": "dataparade-news"}) == [POOL]


def test_an_account_with_none_of_the_products_resources_says_none():
    cloud = FakeAccount()
    cloud.distributions = []
    cloud.cognito_user_pools = lambda: []
    assert disc.discover(cloud, {"discover": "cloudfront.distributionsNotOwnedBy", "prefix": "x-y"}) == ["none"]
    assert disc.discover(cloud, {"discover": "cognito.userPoolsNotOwnedBy", "prefix": "x-y"}) == ["none"]


def test_a_zone_that_is_not_exactly_one_is_an_error_and_an_unknown_discovery_is_refused():
    with pytest.raises(disc.DiscoveryError, match="exactly one"):
        disc.discover(FakeAccount(), {"discover": "route53.hostedZoneByName", "name": "other.example"})
    with pytest.raises(disc.DiscoveryError, match="unknown discovery"):
        disc.validate_spec({"discover": "ec2.everything"})


# ------------------------------------------------------------------------------------------------------------------------------ render


EXPECTED_STACKS_JSON = {
    "region": "us-east-1", "serviceRoleName": "dataparade-news-cloudformation", "pipelineCheck": False, "root": ".",
    "stacks": [
        {"name": "dataparade-news-budget", "template": "papyrus:infra/account/stacks/budget.yaml", "enabled": True,
         "parameters": {"BudgetName": "dataparade-news-monthly", "MonthlyLimitUsd": "200", "AlertEmail": {"fromEnv": "DATAPARADE_BUDGET_ALERT_EMAIL", "keepPrevious": True}}},
        {"name": "dataparade-news-cloudtrail", "template": "papyrus:infra/account/stacks/cloudtrail.yaml", "enabled": True,
         "parameters": {"TrailName": "dataparade-news-trail", "RetentionDays": "400"}},
        {"name": "dataparade-news-ses", "template": "papyrus:infra/account/stacks/ses.yaml", "enabled": True,
         "parameters": {"DomainName": "news.dataparade.io", "HostedZoneId": {"fromDiscovery": {"discover": "route53.hostedZoneByName", "name": "dataparade.io"}},
                        "MailFromSubdomain": "mail", "DmarcPolicy": "none", "ConfigurationSetName": "dataparade-news-mail", "EventTopicName": "dataparade-news-mail-events"}},
    ],
}


def test_render_writes_the_engines_config_for_the_service_role_stacks(definition):
    assert ad.render(definition) == EXPECTED_STACKS_JSON
    assert json.loads(ad.render_text(definition)) == EXPECTED_STACKS_JSON
    sd.validate_config(ad.render(definition))


def test_the_engine_reads_the_same_values_from_the_rendered_config_as_plan_does(definition):
    """One source: the deployer's config, rendered, resolves (discovery included) to the parameters the plan compares."""
    cloud = FakeAccount()
    config = ad.render(definition)
    ctx = sd.Context(cloud, config, [], "t", root=ROOT, env={})
    wanted = {d.name: d for d in ad.resolve(definition, cloud)}
    for cfg in config["stacks"]:
        values, _ = sd.resolve_parameters(ctx, cfg, strict=False)
        for key, value in values.items():
            assert wanted[cfg["name"]].params[key].value == value
        assert set(values) == {k for k, p in wanted[cfg["name"]].params.items() if p.origin == "written" or p.origin == "discovery"} - {"AlertEmail"}


# ----------------------------------------------------------------------------------------------------------------------- the command


@pytest.fixture
def site(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "infra").mkdir()
    (tmp_path / "infra" / "account.yaml").write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    config = tmp_path / "aws-config"
    config.write_text(f"[profile dataparade-prod]\nsso_session = dataparade\nsso_account_id = {ACCOUNT}\n", encoding="utf-8")
    return tmp_path, {"AWS_CONFIG_FILE": str(config)}


def run(site, *argv, cloud=None):
    root, environ = site
    out = io.StringIO()
    code = account_cli.command([*argv, "--definition", str(root / "infra" / "account.yaml")], stdout=out, cloud=cloud or FakeAccount(), checkout=lambda _root: None, environ=environ)
    return code, out.getvalue()


def test_plan_on_the_set_up_account_says_no_changes_exits_zero_and_prints_no_id(site):
    code, text = run(site, "plan")
    assert code == 0 and "6 stacks: no changes." in text
    for secret in (ACCOUNT, ZONE, POOL, *DISTRIBUTIONS):
        assert secret not in text


def test_plan_exits_zero_on_drift_and_check_exits_four(site):
    cloud = FakeAccount(extra_distributions=["E" + "D" * 12])
    code, text = run(site, "plan", cloud=cloud)
    assert code == 0 and "discovery drift: ProductDistributionIds" in text and "execution-policy" in text
    code, _ = run(site, "plan", "--check", cloud=FakeAccount(extra_distributions=["E" + "D" * 12]))
    assert code == 4


def test_up_reads_only_says_nothing_to_do_and_with_changes_lists_them_and_exits_four(site):
    cloud = FakeAccount()
    code, text = run(site, "up", cloud=cloud)
    assert code == 0 and "Nothing to do." in text and set(cloud.calls) <= READS
    code, text = run(site, "up", cloud=FakeAccount(extra_distributions=["E" + "D" * 12]))
    assert code == 4 and "applies nothing in this version" in text


def test_an_expired_sign_in_stops_with_the_login_command_and_exit_three(site):
    code, text = run(site, "plan", cloud=FakeAccount(expired=True))
    assert code == 3 and "aws sso login --sso-session dataparade" in text and "Nothing was changed" in text


def test_a_profile_signed_in_to_another_account_is_refused_before_any_read(site):
    root, environ = site
    cloud = FakeAccount()
    cloud.account = lambda: "4" * 12
    with pytest.raises(OperatorError, match="different account"):
        run(site, "plan", cloud=cloud)
    assert cloud.calls == []   # not one stack was read


def test_an_invalid_definition_is_refused_before_anything_is_read(site):
    root, _ = site
    path = root / "infra" / "account.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("MonthlyLimitUsd: 200", "MonthlyLimitUsd: person@example.com"), encoding="utf-8")
    cloud = FakeAccount()
    code, text = run(site, "plan", cloud=cloud)
    assert code == 2 and "email address" in text and "person@example.com" not in text and cloud.calls == []


def test_render_writes_stacks_json_and_check_says_when_it_is_stale(site):
    root, _ = site
    code, _ = run(site, "render", "--check")
    assert code == 4                                              # nothing written yet
    code, text = run(site, "render")
    assert code == 0 and json.loads((root / "infra" / "stacks.json").read_text(encoding="utf-8")) == EXPECTED_STACKS_JSON
    assert run(site, "render", "--check")[0] == 0
    (root / "infra" / "stacks.json").write_text("{}\n", encoding="utf-8")
    assert run(site, "render", "--check")[0] == 4


def test_the_command_takes_only_its_flags(site):
    with pytest.raises(ValueError, match="does not take"):
        run(site, "up", "--check")
    with pytest.raises(ValueError, match="requires <command>"):
        account_cli.command([])


def test_the_group_is_routed_and_documented():
    from papyrus.operator.command_usage import GROUP_ORDER
    from papyrus.operator.help_dispatch import route_tree

    from papyrus_content.command_registry import BY_PATH

    assert "account" not in route_tree()   # it is the grammar's, under system
    assert set(GROUP_ORDER["system account"]) == {"plan", "apply", "write-stacks-file"}
    assert all(("system", "account", name) in BY_PATH for name in GROUP_ORDER["system account"])
