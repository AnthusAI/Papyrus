"""The account baseline for a deployment account shared with a product (features/account-baseline-shared-account.feature). No AWS call."""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from account_baseline_support import ACCOUNT_DIR, ROOT, service_role_statements  # noqa: E402

spec = importlib.util.spec_from_file_location("stack_deploy_shared", ROOT / "infra" / "pipeline" / "stack_deploy.py")
sd = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(ROOT / "infra" / "pipeline"))
spec.loader.exec_module(sd)

BASELINES = ("baseline.yaml", "baseline-local.yaml")
ZONE = "Z0123456789ABCDEFGHIJ"
NAMES = "news.example.com,*.news.example.com"
BEFORE = json.loads((Path(__file__).parent / "fixtures" / "account-baseline-service-role-before-shared-account.json").read_text(encoding="utf-8"))


def load(name):
    return sd.parse_template((ACCOUNT_DIR / name).read_text(encoding="utf-8"))


def by_sid(statements):
    return {s["Sid"]: s for s in statements}


def actions(statement):
    value = statement["Action"]
    return [value] if isinstance(value, str) else value


def all_actions(statements):
    return {a for s in statements for a in actions(s)}


def shared(template, **extra):
    return service_role_statements(template, ZoneId=ZONE, RecordNamePatterns=NAMES, **extra)


@pytest.mark.parametrize("name", BASELINES)
def test_a_hyphenated_prefix_is_accepted_and_the_old_ones_still_are(name):
    prefix = load(name)["Parameters"]["Prefix"]
    pattern = re.compile(prefix["AllowedPattern"])
    for ok in ("dataparade-news", "humorus", "acme-news-eu", "ab", "a1"):
        assert pattern.fullmatch(ok), ok
    for bad in ("-news", "news-", "a--b", "News", "a", "1abc", "data_parade", ""):
        assert not (pattern.fullmatch(bad) and len(bad) >= prefix["MinLength"]), bad


@pytest.mark.parametrize("name", BASELINES)
def test_a_prefix_of_41_characters_is_refused_and_40_still_fits_the_longest_role_name(name):
    prefix = load(name)["Parameters"]["Prefix"]
    assert prefix["MaxLength"] == 40
    longest = "a" * 40
    assert re.fullmatch(prefix["AllowedPattern"], longest) and len(longest) <= prefix["MaxLength"]
    assert len("a" * 41) > prefix["MaxLength"]
    assert len(f"{longest}-cloudformation-roles") <= 64
    assert len(f"{longest}-github-roles-apply") <= 64


def test_the_execution_policy_prefix_rule_still_agrees_on_the_maximum():
    assert load("execution-policy.yaml")["Parameters"]["Prefix"]["MaxLength"] == load("baseline.yaml")["Parameters"]["Prefix"]["MaxLength"]


@pytest.mark.parametrize("name", BASELINES)
def test_with_a_zone_id_every_route53_resource_is_that_zone_and_records_are_limited_to_the_names(name):
    statements = shared(load(name))
    route53 = [s for s in statements if any(a.startswith("route53:") for a in actions(s))]
    zone_arn = f"arn:aws:route53:::hostedzone/{ZONE}"
    scoped = [s for s in route53 if s["Resource"] != "*"]
    assert scoped and all(s["Resource"] == zone_arn for s in scoped)
    records = [s for s in route53 if "route53:ChangeResourceRecordSets" in actions(s)]
    assert len(records) == 1 and actions(records[0]) == ["route53:ChangeResourceRecordSets"] and records[0]["Resource"] == zone_arn
    assert records[0]["Condition"] == {"ForAllValues:StringLike": {"route53:ChangeResourceRecordSetsNormalizedRecordNames": ["news.example.com", "*.news.example.com"]}}
    granted = all_actions(route53)
    assert "route53:CreateHostedZone" not in granted and "route53:UpdateHostedZoneComment" not in granted
    on_everything = [s for s in route53 if s["Resource"] == "*"]
    assert all_actions(on_everything) == {"route53:ListHostedZones", "route53:ListHostedZonesByName", "route53:GetChange"}
    assert all("Condition" not in s for s in on_everything)


@pytest.mark.parametrize("name", BASELINES)
def test_a_single_record_name_pattern_is_one_condition_value(name):
    records = by_sid(service_role_statements(load(name), ZoneId=ZONE, RecordNamePatterns="news.example.com"))["Route53RecordsOfTheNames"]
    assert records["Condition"]["ForAllValues:StringLike"]["route53:ChangeResourceRecordSetsNormalizedRecordNames"] == ["news.example.com"]


@pytest.mark.parametrize("name", BASELINES)
def test_the_defaults_leave_every_statement_identical_to_the_one_before_this_change(name):
    """This is the Humorus-style deployment: its stack sets none of the new parameters, keeps Route 53 on every zone (it creates its own),
    the CloudFront placeholder, every SES identity and every budget, and the resolved policy is the same document as before."""
    template = load(name)
    for parameter in ("ZoneId", "RecordNamePatterns", "AllowPlaceholderSite", "SesIdentityDomains"):
        assert parameter in template["Parameters"] and "Default" in template["Parameters"][parameter]
    assert service_role_statements(template) == BEFORE
    assert json.dumps(service_role_statements(template)) == json.dumps(BEFORE)   # same order and same bytes
    assert "route53:CreateHostedZone" in all_actions(service_role_statements(template))


@pytest.mark.parametrize("name", BASELINES)
def test_a_default_zone_ignores_the_record_patterns(name):
    assert service_role_statements(load(name), RecordNamePatterns="only.example.com") == BEFORE


@pytest.mark.parametrize("name", BASELINES)
def test_the_placeholder_site_rights_go_away_when_not_allowed(name):
    template = load(name)
    assert "CloudFrontPlaceholderSite" in by_sid(service_role_statements(template))
    without = service_role_statements(template, AllowPlaceholderSite="false")
    assert not [a for a in all_actions(without) if a.startswith("cloudfront:")]
    assert [s["Sid"] for s in without] == [s["Sid"] for s in BEFORE if s["Sid"] != "CloudFrontPlaceholderSite"]


@pytest.mark.parametrize("name", BASELINES)
def test_ses_identities_follow_the_domain_and_budgets_the_prefix_in_a_shared_account(name):
    template = load(name)
    assert by_sid(service_role_statements(template))["SesIdentities"]["Resource"].endswith(":identity/*")
    statements = by_sid(shared(template, SesIdentityDomains="news.example.com"))
    assert statements["SesIdentities"]["Resource"] == "arn:aws:ses:us-east-1:ACCOUNT:identity/news.example.com"
    assert statements["Budget"]["Resource"] == "arn:aws:budgets::ACCOUNT:budget/demo-*"
    assert by_sid(service_role_statements(template))["Budget"]["Resource"].endswith(":budget/*")


@pytest.mark.parametrize("name", BASELINES)
def test_nothing_in_a_shared_account_is_wider_than_the_default(name):
    """Every shared-mode statement is a statement the default has, or a narrower slice of one (same actions, resource or condition added)."""
    template = load(name)
    default_actions = all_actions(BEFORE)
    shared_statements = shared(template, AllowPlaceholderSite="false", SesIdentityDomains="news.example.com")
    assert all_actions(shared_statements) < default_actions
    star = [s["Sid"] for s in shared_statements if s["Resource"] == "*"]
    assert sorted(star) == ["Certificates", "Route53ReadOnAnyZone"]   # ACM cannot be named-scoped in IAM; the zone listings cannot be resource-scoped


@pytest.mark.parametrize("name", BASELINES)
def test_a_zone_id_is_validated(name):
    pattern = re.compile(load(name)["Parameters"]["ZoneId"]["AllowedPattern"])
    assert pattern.fullmatch("*") and pattern.fullmatch(ZONE)
    for bad in ("", "z0123", "Z123/../*", "Z0123456789*", "arn:aws:route53:::hostedzone/Z0123456789"):
        assert not pattern.fullmatch(bad), bad
    names = re.compile(load(name)["Parameters"]["RecordNamePatterns"]["AllowedPattern"])
    assert names.fullmatch(NAMES) and not names.fullmatch("a.example.com, b.example.com") and not names.fullmatch("")


def test_the_two_baselines_create_the_same_service_roles():
    github, local = load("baseline.yaml"), load("baseline-local.yaml")
    assert local["Resources"]["CloudFormationServiceRole"] == github["Resources"]["CloudFormationServiceRole"]
    for key in ("AllowedPattern", "MinLength", "MaxLength"):
        assert local["Parameters"]["Prefix"][key] == github["Parameters"]["Prefix"][key]
    for parameter in ("ZoneId", "RecordNamePatterns", "AllowPlaceholderSite", "SesIdentityDomains"):
        assert local["Parameters"][parameter] == github["Parameters"][parameter], parameter
    for condition in local["Conditions"]:
        assert local["Conditions"][condition] == github["Conditions"][condition], condition


def test_the_unscoped_statements_are_commented_in_the_template():
    text = (ACCOUNT_DIR / "baseline.yaml").read_text(encoding="utf-8")
    assert "IAM cannot limit ACM" in text and "no name in its ARN" in text and "cannot be limited to a resource in IAM" in text


@pytest.mark.skipif(shutil.which("cfn-lint") is None, reason="cfn-lint is not installed")
@pytest.mark.parametrize("name", BASELINES)
def test_cfn_lint_passes_on_both_baselines(name):
    result = subprocess.run(["cfn-lint", str(ACCOUNT_DIR / name)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
