"""The narrowed CDK execution policy (infra/account/execution-policy.yaml, features/execution-policy.feature; PPY-5d24eb, gap G6).

The release test: the template's allow statements must cover every CloudFormation resource type in the committed inventory of the
synthesized reference newsroom (infra/account/execution-policy-coverage.json, made by infra/account/execution_policy_coverage.py), and the
template must hold its limits (the permissions boundary on roles, no IAM wildcard, Route 53 only in the named zone and the listed records, an
explicit deny on the product's names, no account id). Editing the statements without bumping PolicyVersion fails here too. Nothing calls AWS.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cov = load("execution_policy_coverage", ROOT / "infra" / "account" / "execution_policy_coverage.py")
ver = load("execution_policy_version", ROOT / "infra" / "pipeline" / "execution_policy_version.py")

TEMPLATE_TEXT = cov.TEMPLATE.read_text(encoding="utf-8")
TEMPLATE = cov.load_template()
PARAMS = cov.sample_parameters()
ALLOW_POLICIES = ["AllowDataAndCompute", "AllowEdgeIdentityAndIam"]
DENY_POLICY = "DenyNotTheNewsroom"
DENY_POLICIES = [DENY_POLICY, "DenyProductNamesCompute", "DenyProductNamesControl"]
ACCOUNT = cov.PSEUDO["AWS::AccountId"]
OTHER_ACCOUNT = "1" * 12  # another account, built so no account id is written down


def as_list(value):
    return value if isinstance(value, list) else [value]


def statements(*names: str, effect: str | None = None, template: dict | None = None) -> list[dict]:
    """Resolved statements of the named policies (every policy when none is named)."""
    template = template or TEMPLATE
    documents = cov.policy_documents(template)
    out = []
    for name in names or sorted(documents):
        for statement in cov.resolve(documents[name]["Statement"], template, PARAMS):
            if effect is None or statement["Effect"] == effect:
                out.append(statement)
    return out


def glob(pattern: str, text: str) -> bool:
    """IAM matching: `*` is any run of characters (slashes and colons included), `?` is one character, case-sensitive."""
    return re.fullmatch("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern), text) is not None


def action_matches(patterns, action: str) -> bool:
    return any(glob(p.lower(), action.lower()) for p in as_list(patterns))


def applies(statement: dict, action: str, arn: str) -> bool:
    if "Action" in statement and not action_matches(statement["Action"], action):
        return False
    if "Resource" in statement:
        return any(glob(p, arn) for p in as_list(statement["Resource"]))
    return not any(glob(p, arn) for p in as_list(statement["NotResource"]))


def allowed(action: str, arn: str, template: dict | None = None) -> bool:
    """Conditions are ignored (a conditional allow counts as allowed); an explicit deny without a condition wins."""
    allows = statements(*ALLOW_POLICIES, effect="Allow", template=template)
    denies = [s for s in statements(*DENY_POLICIES, effect="Deny", template=template) if "Condition" not in s]
    return any(applies(s, action, arn) for s in allows) and not any(applies(s, action, arn) for s in denies)


def explicitly_denied(action: str, arn: str) -> bool:
    return any(applies(s, action, arn) for s in statements(*DENY_POLICIES, effect="Deny") if "Condition" not in s)


def uncovered(inventory: dict, template: dict) -> dict[str, list[str]]:
    """Resource type -> the actions of it that no allow statement of the execution policies covers."""
    patterns = [a for s in statements(*ALLOW_POLICIES, effect="Allow", template=template) for a in as_list(s["Action"])]
    missing: dict[str, list[str]] = {}
    for resource_type, entry in inventory["resourceTypes"].items():
        for action in entry["actions"]:
            if action.endswith(":*"):
                covered = action in patterns  # a service wildcard needs the service wildcard
            else:
                covered = action_matches(patterns, action)
            if not covered:
                missing.setdefault(resource_type, []).append(action)
    return missing


def boundary_uncovered(inventory: dict, template: dict) -> dict[str, list[str]]:
    """Action of a role policy of the dedicated reference newsroom -> where it was found, for each one the boundary has no Allow statement for."""
    patterns = [a for s in statements("Boundary", effect="Allow", template=template) for a in as_list(s["Action"])]
    missing = {}
    for action, sources in inventory["roleActions"].items():
        covered = action in patterns if action.endswith(":*") else action_matches(patterns, action)  # a service wildcard needs the service wildcard
        if not covered:
            missing[action] = sources
    return missing


def boundary_allows(action: str, arn_text: str, template: dict | None = None) -> bool:
    """The boundary alone, as IAM reads it for a role: some Allow matches and no unconditional Deny does (conditions are ignored, as in `allowed`)."""
    allows = statements("Boundary", effect="Allow", template=template)
    denies = [s for s in statements("Boundary", effect="Deny", template=template) if "Condition" not in s]
    return any(applies(s, action, arn_text) for s in allows) and not any(applies(s, action, arn_text) for s in denies)


def arn(service: str, resource: str, region: str = "us-east-1", account: str = ACCOUNT) -> str:
    return f"arn:aws:{service}:{region}:{account}:{resource}"


# ---- the template ----


def test_the_template_makes_three_exec_policies_and_a_boundary_and_names_only_the_three_in_the_output():
    assert set(cov.policy_documents(TEMPLATE)) == {"Boundary", *ALLOW_POLICIES, *DENY_POLICIES}
    outputs = TEMPLATE["Outputs"]
    listed = outputs["ExecutionPolicyArns"]["Value"]["Fn::Join"][1]
    assert sorted(item["Ref"] for item in listed) == sorted([*ALLOW_POLICIES, *DENY_POLICIES])
    assert outputs["BoundaryPolicyArn"]["Value"] == {"Ref": "Boundary"}
    assert re.fullmatch(r"\d+", outputs["PolicyVersion"]["Value"])


def test_each_policy_fits_the_iam_size_limit_with_the_documented_number_of_product_name_patterns():
    # IAM counts the document without white space and caps a managed policy at 6144 characters. The product's name patterns are repeated once
    # per service shape (a literal service is required in every ARN), so the number of patterns is limited: at most 12 of at most 30 characters and
    # 260 in all, with the longest Prefix (40), BrandId (30) and AmplifyAppId (20) the parameters allow (the ProductNamePrefixes description says so).
    # The boundary is the largest policy: besides the product denies it holds the role actions of the newsroom's own roles (PPY-1f63e8).
    lengths = [21] * 8 + [23] * 4
    assert len(lengths) == 12 and sum(lengths) == 260 and max(lengths) <= 30
    patterns = [("p" * (length - 1)) + "*" for length in lengths]
    params = dict(PARAMS, ProductNamePrefixes=patterns, Prefix="a" * 5 + "-" + "b" * 34, BrandId="c" * 30, AmplifyAppId="d" * 20)
    for name, document in cov.policy_documents(TEMPLATE).items():
        size = len(re.sub(r"\s", "", json.dumps(cov.resolve(document, TEMPLATE, params))))
        assert size <= 6144, f"{name} resolves to {size} characters; IAM allows 6144"


def test_a_longer_list_of_product_names_fits_when_the_other_parameters_are_short():
    # The account this was found in has 12 patterns of 273 characters in all and a 15-character prefix; the boundary fits (6082 of 6144 when written).
    lengths = [23] * 9 + [22] * 3
    assert sum(lengths) == 273
    params = dict(PARAMS, ProductNamePrefixes=[("p" * (length - 1)) + "*" for length in lengths], Prefix="acme-news-room-1", BrandId="acme-brand", AmplifyAppId="d" * 14)
    size = len(re.sub(r"\s", "", json.dumps(cov.resolve(cov.policy_documents(TEMPLATE)["Boundary"], TEMPLATE, params))))
    assert size <= 6144, size


def test_no_account_id_is_written_in_the_template():
    assert not re.search(r"(?<!\d)\d{12}(?!\d)", TEMPLATE_TEXT)
    assert "${AWS::AccountId}" in TEMPLATE_TEXT


def test_the_prefix_is_required_has_two_parts_and_is_never_a_bare_product_prefix():
    prefix = TEMPLATE["Parameters"]["Prefix"]
    assert "Default" not in prefix
    pattern = prefix["AllowedPattern"]
    for bad in ["dataparade", "acme", "acme-", "-acme", "Acme-news", "acme_news"]:
        assert not re.fullmatch(pattern, bad), bad
    for good in ["acme-news", "dataparade-news", "a1-b2-c3"]:
        assert re.fullmatch(pattern, good), good
    for name in ["ProductNamePrefixes", "ProductDistributionIds", "ProductUserPoolIds", "ZoneId", "RecordNamePatterns", "SesIdentityDomain", "BrandId"]:
        assert "Default" not in TEMPLATE["Parameters"][name], f"{name} must be given, not defaulted"
    assert TEMPLATE["Parameters"]["AmplifyAppId"]["Default"] == "*"


def test_every_allowed_name_is_one_of_the_three_stems_never_a_bare_product_prefix():
    stems = ("acme-news-", "papyrus-acme-", "amplify-exampleapp1-")
    for statement in statements(*ALLOW_POLICIES, effect="Allow"):
        for resource in as_list(statement.get("Resource", [])):
            name = re.split(r"[:/]", resource)
            tail = resource.split(":")[-1] if ":" in resource else resource
            if "dynamodb" in resource and resource.endswith("-NONE"):
                continue  # Amplify's own table names, <Model>-<api id>-NONE; the explicit deny names the product's tables
            if statement.get("Sid") == "CdkAssetsRead":
                continue  # CDK's own bootstrap assets bucket, read-only (s3:GetObject on its objects; its own test checks the action and the name)
            named = [part for part in re.split(r"[:/]", tail) if part]
            for part in named:
                if part.endswith("*") and part != "*" and "-" in part:
                    assert part.startswith(stems), f"{resource} allows a name that is not the newsroom's: {part}"


@pytest.mark.parametrize(
    "service,resource",
    [
        ("lambda", "function:acme-backend-sam-send"), ("lambda", "function:acme-lambda-role"),
        ("dynamodb", "table/acme-prod-magic-link"), ("dynamodb", "table/acme-landing-things"),
        ("s3", None), ("sns", "acme-prod-events"), ("sqs", "acme-backend-dev-queue"), ("iam", None),
    ],
)
def test_the_products_names_are_explicitly_denied_and_so_never_allowed(service, resource):
    # Bare names a product might use: not allowed by any allow statement, and an explicit deny stops a wider future allow.
    if service == "s3":
        target = "arn:aws:s3:::acme-code-uploads-1"
        actions = ["s3:DeleteBucket", "s3:PutObject", "s3:PutBucketPolicy"]
    elif service == "iam":
        target = arn("iam", "role/rds-monitoring-role", region="")
        actions = ["iam:DeleteRole", "iam:PutRolePolicy"]
    else:
        target = arn(service, resource)
        actions = {"lambda": ["lambda:UpdateFunctionCode", "lambda:DeleteFunction"], "dynamodb": ["dynamodb:DeleteTable", "dynamodb:UpdateTable"],
                   "sns": ["sns:DeleteTopic"], "sqs": ["sqs:DeleteQueue"]}[service]
    for action in actions:
        assert explicitly_denied(action, target), f"{action} on {target} is not explicitly denied"
        assert not allowed(action, target)


def test_a_product_cloudfront_distribution_user_pool_function_and_ses_identity_are_denied():
    assert explicitly_denied("cloudfront:UpdateDistribution", "arn:aws:cloudfront::" + ACCOUNT + ":distribution/E1PRODUCTDIST1")
    assert explicitly_denied("cloudfront:DeleteDistribution", "arn:aws:cloudfront::" + ACCOUNT + ":distribution/E2PRODUCTDIST2")
    assert explicitly_denied("cloudfront:UpdateFunction", "arn:aws:cloudfront::" + ACCOUNT + ":function/acme-landing-rewrite")
    assert explicitly_denied("cognito-idp:UpdateUserPool", arn("cognito-idp", "userpool/product-pool-one"))
    assert explicitly_denied("ses:DeleteEmailIdentity", arn("ses", "identity/product.example.com"))
    assert explicitly_denied("ses:PutConfigurationSetDeliveryOptions", arn("ses", "configuration-set/acme-auth-prod"))
    assert not explicitly_denied("ses:CreateEmailIdentity", arn("ses", "identity/news.example.com"))


def test_a_normal_newsroom_deploy_is_allowed_on_the_newsroom_names():
    zone = "arn:aws:route53:::hostedzone/" + PARAMS["ZoneId"]
    cases = [
        ("lambda:CreateFunction", arn("lambda", "function:acme-news-publisher")),
        ("lambda:CreateFunction", arn("lambda", "function:papyrus-acme-agent-wake")),
        ("lambda:UpdateFunctionCode", arn("lambda", "function:amplify-exampleapp1-main-branch-1a2b3c4d5e-fn")),
        ("dynamodb:CreateTable", arn("dynamodb", "table/Story-abcdefghijklmnopqrstuvwxyz-NONE")),
        ("dynamodb:CreateTable", arn("dynamodb", "table/acme-news-cache")),
        ("s3:CreateBucket", "arn:aws:s3:::acme-news-media"),
        ("s3:PutBucketPolicy", "arn:aws:s3:::amplify-exampleapp1-main-storage"),
        ("sqs:CreateQueue", arn("sqs", "papyrus-acme-agent-wakes.fifo")),
        ("sns:CreateTopic", arn("sns", "acme-news-mail-events")),
        ("scheduler:CreateScheduleGroup", arn("scheduler", "schedule-group/papyrus-acme-agent-schedules")),
        ("events:PutRule", arn("events", "rule/acme-news-nightly")),
        ("ses:CreateEmailIdentity", arn("ses", "identity/news.example.com")),
        ("ses:CreateConfigurationSet", arn("ses", "configuration-set/acme-news-mail")),
        ("iam:CreateRole", arn("iam", "role/acme-news-app-shell-AmplifyServiceRole-ABC", region="")),
        ("iam:CreateRole", arn("iam", "role/amplify-exampleapp1-main-branch-1a2b3c4d5e-Role", region="")),
        ("route53:ChangeResourceRecordSets", zone),
        ("cloudformation:CreateStack", arn("cloudformation", "stack/amplify-exampleapp1-main-branch-1a2b3c4d5e/uuid")),
        ("amplify:CreateBranch", arn("amplify", "apps/exampleapp1/branches/main")),
        ("appsync:CreateGraphqlApi", arn("appsync", "apis/abcdefghijklmnopqrstuvwxyz")),
        ("cognito-idp:CreateUserPool", arn("cognito-idp", "userpool/new-pool-one")),
        ("cloudfront:CreateDistribution", "arn:aws:cloudfront::" + ACCOUNT + ":distribution/ENEWDIST"),
    ]
    for action, target in cases:
        assert allowed(action, target), f"{action} on {target} is not allowed"


def test_what_is_not_the_newsroom_is_not_allowed():
    other_zone = "arn:aws:route53:::hostedzone/Z9999999999OTHERZONE"
    cases = [
        ("lambda:UpdateFunctionCode", arn("lambda", "function:some-other-function")),
        ("lambda:UpdateFunctionCode", arn("lambda", "function:acme-send")),          # a bare product-style prefix
        ("dynamodb:DeleteTable", arn("dynamodb", "table/acme-users")),
        ("s3:DeleteBucket", "arn:aws:s3:::acme-logs"),
        ("sns:Publish", arn("sns", "acme-alerts")),
        ("iam:CreateRole", arn("iam", "role/acme-admin", region="")),
        ("iam:CreateUser", arn("iam", "user/anyone", region="")),
        ("iam:AttachRolePolicy", arn("iam", "role/OrganizationAccountAccessRole", region="")),
        ("route53:ChangeResourceRecordSets", other_zone),
        ("route53:DeleteHostedZone", "arn:aws:route53:::hostedzone/" + PARAMS["ZoneId"]),
        ("route53:CreateHostedZone", "*"),
        ("rds:DeleteDBCluster", arn("rds", "cluster:database-1")),
        ("ec2:TerminateInstances", arn("ec2", "instance/i-0123456789abcdef0")),
        ("ecr:DeleteRepository", arn("ecr", "repository/acme-frontend")),
        ("ses:DeleteEmailIdentity", arn("ses", "identity/acme.example.com")),
    ]
    for action, target in cases:
        assert not allowed(action, target), f"{action} on {target} is allowed"


# ---- the limits ----


def test_no_allow_statement_gives_iam_on_every_resource_or_an_iam_wildcard():
    for statement in statements(*ALLOW_POLICIES, effect="Allow"):
        actions = as_list(statement["Action"])
        assert "*" not in actions, statement.get("Sid")
        iam = [a for a in actions if a.lower().startswith("iam:")]
        assert "iam:*" not in iam, statement.get("Sid")
        if iam:
            assert "*" not in as_list(statement["Resource"]), f"{statement.get('Sid')} allows IAM on every resource"


def test_roles_are_created_and_given_policy_only_with_the_permissions_boundary():
    boundary = cov.resolve({"Ref": "Boundary"}, TEMPLATE, PARAMS)
    guarded = [s for s in statements(*ALLOW_POLICIES, effect="Allow") if {"iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy"} & set(as_list(s["Action"]))]
    assert guarded
    for statement in guarded:
        assert statement["Condition"] == {"StringEquals": {"iam:PermissionsBoundary": boundary}}, statement.get("Sid")
        assert not {"iam:DeleteRole", "iam:PassRole"} & set(as_list(statement["Action"]))  # the actions with no boundary key are in their own statement
        for resource in as_list(statement["Resource"]):
            # the three stems, and Amplify Data's per-model roles (<Model>IAMRole<hash>-<apiId>-NONE), still created only with the boundary
            assert re.search(r":role/((acme-news-|papyrus-acme-|amplify-exampleapp1-)\*|\*-NONE)$", resource), resource
    deny = [s for s in statements(*DENY_POLICIES, effect="Deny") if s.get("Action") == "iam:CreateRole"]
    assert deny and deny[0]["Condition"] == {"StringNotEquals": {"iam:PermissionsBoundary": boundary}}
    # a role cannot lose its boundary, and the boundary and the execution policies cannot be edited by the deploy
    blocked = {a for s in statements(*DENY_POLICIES, effect="Deny") for a in as_list(s.get("Action", []))}
    assert {"iam:DeleteRolePermissionsBoundary", "iam:PutRolePermissionsBoundary", "iam:CreatePolicyVersion", "iam:DeletePolicy"} <= blocked
    assert not allowed("iam:CreatePolicyVersion", boundary)
    assert not allowed("iam:DeleteRolePermissionsBoundary", arn("iam", "role/acme-news-x", region=""))


def test_route_53_is_only_the_named_zone_and_the_listed_records_and_never_zone_administration():
    zone = "arn:aws:route53:::hostedzone/" + PARAMS["ZoneId"]
    for statement in statements(*ALLOW_POLICIES, effect="Allow"):
        route53 = [a for a in as_list(statement["Action"]) if a.lower().startswith("route53:")]
        if not route53:
            continue
        assert "route53:*" not in route53
        if statement.get("Sid") == "HostedZoneLookup":   # listing zones reads no records and changes nothing (Amplify's domain finds its zone this way)
            assert sorted(route53) == ["route53:ListHostedZones", "route53:ListHostedZonesByName"] and statement["Resource"] == "*"
            continue
        assert as_list(statement["Resource"]) in ([zone], ["arn:aws:route53:::change/*"]), statement.get("Sid")
        assert not {a for a in route53 if re.search(r"Create|Delete|Associate|Disassociate|Update|DNSSEC|KeySigning|Tags", a)} - {"route53:ChangeResourceRecordSets"}
    denies = {s["Sid"]: s for s in statements(*DENY_POLICIES, effect="Deny")}
    assert denies["DenyRoute53OutsideTheZone"]["NotResource"] == [zone, "arn:aws:route53:::change/*"]
    records = denies["DenyRecordNamesThatAreNotTheNewsrooms"]
    assert records["Resource"] == zone
    assert records["Condition"] == {"ForAnyValue:StringNotLike": {"route53:ChangeResourceRecordSetsNormalizedRecordNames": PARAMS["RecordNamePatterns"]}}
    assert {"route53:CreateHostedZone", "route53:DeleteHostedZone"} <= set(denies["DenyZoneAdministration"]["Action"])


def test_rds_ec2_ecr_vpc_and_the_account_are_granted_nowhere_and_are_denied():
    prefixes = {a.split(":")[0].lower() for s in statements(*ALLOW_POLICIES, effect="Allow") for a in as_list(s["Action"])}
    assert not prefixes & {"rds", "ec2", "ecr", "ecr-public", "vpc", "elasticloadbalancing", "organizations", "account", "route53domains"}, prefixes
    denied = {a for s in statements(*DENY_POLICIES, effect="Deny") for a in as_list(s.get("Action", []))}
    assert {"rds:*", "ec2:*", "ecr:*"} <= denied


def test_the_deny_block_names_every_shared_service_the_allow_list_opens():
    denied = {a.split(":")[0] for s in statements(*DENY_POLICIES, effect="Deny") for a in as_list(s.get("Action", []))}
    assert {"lambda", "s3", "dynamodb", "cloudfront", "ses", "iam", "sns", "route53"} <= denied
    for statement in statements(*DENY_POLICIES, effect="Deny"):
        assert statement["Effect"] == "Deny" and ("Resource" in statement) != ("NotResource" in statement)


def test_the_boundary_has_no_iam_ec2_rds_or_route_53_and_denies_the_product():
    boundary = statements("Boundary")
    allowed_actions = {a for s in boundary if s["Effect"] == "Allow" for a in as_list(s["Action"])}
    assert not {a for a in allowed_actions if re.match(r"(?i)(iam:(?!PassRole)|ec2:|rds:|ecr|organizations|account)", a)}, allowed_actions
    # Route 53: the records of the one zone and the status of a change, nothing else (no zone administration, no other zone)
    zone = "arn:aws:route53:::hostedzone/" + PARAMS["ZoneId"]
    for statement in boundary:
        route53 = [a for a in as_list(statement["Action"]) if a.lower().startswith("route53:")]
        if statement["Effect"] == "Allow" and route53:
            assert set(route53) <= {"route53:ChangeResourceRecordSets", "route53:ListResourceRecordSets", "route53:GetHostedZone", "route53:GetChange"}, route53
            assert set(as_list(statement["Resource"])) <= {zone, "arn:aws:route53:::change/*"}, statement.get("Sid")
    assert any(s["Effect"] == "Deny" and glob(s["Resource"][0], arn("lambda", "function:acme-backend-sam-send")) for s in boundary)
    pass_role = next(s for s in boundary if s.get("Action") == "iam:PassRole")
    assert all(re.search(r":role/(acme-news-|papyrus-acme-|amplify-)", r) for r in pass_role["Resource"])


# ---- the release test: a type the policy does not allow is named ----


def inventory() -> dict:
    return json.loads(cov.INVENTORY.read_text(encoding="utf-8"))


def test_every_resource_type_of_the_synthesized_newsroom_is_covered_by_an_allow_statement():
    missing = uncovered(inventory(), TEMPLATE)
    assert not missing, "execution-policy.yaml does not allow: " + "; ".join(f"{t} needs {a}" for t, a in sorted(missing.items()))


def test_the_inventory_is_made_from_both_the_app_shell_and_the_backend_and_every_action_is_mapped():
    data = inventory()
    assert any(s.startswith("app-shell:") for s in data["sources"]) and any(s.startswith("backend:") for s in data["sources"])
    assert {"AWS::Amplify::App", "AWS::AppSync::GraphQLApi", "AWS::DynamoDB::Table", "AWS::Lambda::Function", "AWS::Cognito::UserPool"} <= set(data["resourceTypes"])
    for resource_type in data["resourceTypes"]:
        assert data["resourceTypes"][resource_type]["actions"] == cov.actions_for(resource_type), resource_type


def test_a_resource_type_the_policy_does_not_allow_is_reported_and_named():
    fixture = {"resourceTypes": {"AWS::RDS::DBInstance": {"actions": ["rds:*"]}, "AWS::Lambda::Function": {"actions": ["lambda:*", "iam:PassRole"]}}}
    assert uncovered(fixture, TEMPLATE) == {"AWS::RDS::DBInstance": ["rds:*"]}


def test_removing_a_service_from_the_template_makes_its_types_uncovered():
    broken = copy.deepcopy(TEMPLATE)
    document = broken["Resources"]["AllowDataAndCompute"]["Properties"]["PolicyDocument"]
    document["Statement"] = [s for s in document["Statement"] if s["Sid"] != "DynamoDb"]
    missing = uncovered(inventory(), broken)
    assert "AWS::DynamoDB::Table" in missing and missing["AWS::DynamoDB::Table"] == ["dynamodb:*"]


def test_a_service_wildcard_is_not_covered_by_a_narrower_action_of_the_same_service():
    broken = copy.deepcopy(TEMPLATE)
    for statement in broken["Resources"]["AllowDataAndCompute"]["Properties"]["PolicyDocument"]["Statement"]:
        if statement["Sid"] == "DynamoDb":
            statement["Action"] = "dynamodb:CreateTable"
    assert "AWS::DynamoDB::Table" in uncovered(inventory(), broken)


def test_an_unmapped_resource_type_stops_the_inventory_and_names_it():
    with pytest.raises(cov.UnmappedType, match=r"AWS::Brand::NewThing"):
        cov.build_inventory({"backend:defaults": {"AWS::Brand::NewThing"}})
    assert cov.build_inventory({"backend:defaults": {"Custom::Whatever", "AWS::CDK::Metadata"}})["resourceTypes"]["Custom::Whatever"]["actions"] == []


def test_resource_types_are_read_from_every_template_of_an_assembly_including_nested(tmp_path):
    (tmp_path / "nested").mkdir()
    (tmp_path / "A.template.json").write_text(json.dumps({"Resources": {"X": {"Type": "AWS::SQS::Queue"}}}))
    (tmp_path / "nested" / "B.nested.template.json").write_text(json.dumps({"Resources": {"Y": {"Type": "AWS::SNS::Topic"}}}))
    assert cov.resource_types(tmp_path) == {"AWS::SQS::Queue", "AWS::SNS::Topic"}


# ---- the boundary is held to what the newsroom's own roles do (PPY-1f63e8, gap G7) ----


def test_the_boundary_allows_every_action_of_every_role_policy_of_the_dedicated_reference_newsroom():
    data = inventory()
    assert data["roleActions"], "the inventory lists the actions of the roles of the synthesized dedicated newsroom"
    missing = boundary_uncovered(data, TEMPLATE)
    assert not missing, "the boundary in execution-policy.yaml does not allow, so a role would be denied at run time: " + "; ".join(
        f"{action} (found in {', '.join(sources)})" for action, sources in sorted(missing.items())
    )


def test_the_role_actions_come_from_the_app_shell_and_from_both_backend_passes_and_hold_what_the_first_deploy_needed():
    data = inventory()
    sources = {source.split(" (")[0] for found in data["roleActions"].values() for source in found}
    assert any(source.startswith("app-shell:") for source in sources), sources
    assert {"backend:defaults", "backend:features"} <= sources, sources
    # what a first build of a dedicated newsroom found denied (IAM action names are not case-sensitive, and the CDK writes one with a lower-case c)
    needed = {
        "sts:AssumeRole",
        "cloudformation:*",
        "acm:RequestCertificate",
        "acm:DescribeCertificate",
        "acm:DeleteCertificate",
        "route53:ChangeResourceRecordSets",
        "route53:GetChange",
        "s3vectors:QueryVectors",
        "ssm:DeleteParameter",
        "amplify:UpdateBranch",
    }
    assert {a.lower() for a in needed} <= {a.lower() for a in data["roleActions"]}, sorted(data["roleActions"])


def test_a_role_action_the_boundary_does_not_allow_is_reported_and_named():
    data = inventory()
    for sid, action in [
        ("CdkRoles", "sts:AssumeRole"),
        ("OneZone", "route53:ChangeResourceRecordSets"),
        ("VectorIndexes", "s3vectors:QueryVectors"),
        ("Stacks", "cloudformation:*"),
    ]:
        edited = copy.deepcopy(TEMPLATE)
        document = edited["Resources"]["Boundary"]["Properties"]["PolicyDocument"]
        before = len(document["Statement"])
        document["Statement"] = [s for s in document["Statement"] if s.get("Sid") != sid]
        assert len(document["Statement"]) == before - 1, sid
        assert action.lower() in {a.lower() for a in boundary_uncovered(data, edited)}, f"removing {sid} must make {action} uncovered"
    # the certificate and parameter actions are in the runtime services statement
    for action in ["acm:RequestCertificate", "acm:DeleteCertificate", "ssm:DeleteParameter"]:
        edited = copy.deepcopy(TEMPLATE)
        runtime = next(s for s in edited["Resources"]["Boundary"]["Properties"]["PolicyDocument"]["Statement"] if s["Sid"] == "NewsroomRuntimeServices")
        runtime["Action"].remove(action)
        assert action.lower() in {a.lower() for a in boundary_uncovered(data, edited)}, f"removing {action} must make it uncovered"
    assert not boundary_uncovered(data, TEMPLATE)


def test_assuming_a_role_is_allowed_only_for_the_cdk_bootstrap_roles_of_the_account():
    assert boundary_allows("sts:AssumeRole", arn("iam", f"role/cdk-hnb659fds-deploy-role-{ACCOUNT}-us-east-1", region=""))
    assert boundary_allows("sts:AssumeRole", arn("iam", f"role/cdk-hnb659fds-file-publishing-role-{ACCOUNT}-us-east-1", region=""))
    assert not boundary_allows("sts:AssumeRole", arn("iam", "role/acme-news-github-ci", region=""))
    assert not boundary_allows("sts:AssumeRole", arn("iam", "role/OrganizationAccountAccessRole", region=""))
    assert not boundary_allows("sts:AssumeRole", arn("iam", f"role/cdk-hnb659fds-deploy-role-{OTHER_ACCOUNT}-us-east-1", region="", account=OTHER_ACCOUNT))


def test_cloudformation_is_allowed_only_on_the_newsrooms_stacks_and_read_on_the_rest():
    for stack in ["acme-news-app-shell", "amplify-exampleapp1-main-branch-0123456789"]:
        assert boundary_allows("cloudformation:DeleteStack", arn("cloudformation", f"stack/{stack}/abc"))
    for stack in ["acme-prod-network", "amplify-otherapp99-main-branch-0123456789", "CDKToolkit"]:
        assert not boundary_allows("cloudformation:DeleteStack", arn("cloudformation", f"stack/{stack}/abc")), stack
    assert not boundary_allows("cloudformation:CreateStack", arn("cloudformation", "stack/acme-prod-network/abc"))
    assert boundary_allows("cloudformation:DescribeStacks", arn("cloudformation", "stack/CDKToolkit/abc"))
    assert boundary_allows("cloudformation:ListStacks", "*")


def test_dns_is_only_the_one_zone_and_certificates_are_requested_validated_and_removed_without_zone_administration():
    for action in ["acm:RequestCertificate", "acm:DescribeCertificate", "acm:DeleteCertificate", "acm:AddTagsToCertificate"]:
        assert boundary_allows(action, arn("acm", "certificate/abc-123", region="us-east-1")), action
    assert not boundary_allows("acm:ImportCertificate", arn("acm", "certificate/abc-123", region="us-east-1"))
    assert not boundary_allows("acm:ExportCertificate", arn("acm", "certificate/abc-123", region="us-east-1"))
    zone = "arn:aws:route53:::hostedzone/" + PARAMS["ZoneId"]
    assert boundary_allows("route53:ChangeResourceRecordSets", zone)
    assert boundary_allows("route53:GetChange", "arn:aws:route53:::change/C123")
    assert not boundary_allows("route53:ChangeResourceRecordSets", "arn:aws:route53:::hostedzone/Z9999999999OTHERZONE")
    assert not boundary_allows("route53:CreateHostedZone", "*")
    assert not boundary_allows("route53:DeleteHostedZone", zone)
    assert not boundary_allows("route53:ChangeTagsForResource", zone)


def test_the_key_value_stores_and_vector_indexes_are_the_accounts_and_the_products_names_stay_denied():   # the key-value store statement stays until the retired redirect stores are deleted from the account (PPY-461dbb)
    assert boundary_allows("cloudfront-keyvaluestore:PutKey", arn("cloudfront", "key-value-store/abc", region=""))
    assert not boundary_allows("cloudfront-keyvaluestore:PutKey", arn("cloudfront", "key-value-store/abc", region="", account=OTHER_ACCOUNT))
    for action in ["s3vectors:GetIndex", "s3vectors:GetVectors", "s3vectors:QueryVectors", "s3vectors:PutVectors", "s3vectors:DeleteVectors", "s3vectors:ListVectors"]:
        assert boundary_allows(action, arn("s3vectors", "bucket/acme-news-knowledge/index/knowledge")), action
    assert not boundary_allows("s3vectors:QueryVectors", arn("s3vectors", "bucket/acme-news-knowledge/index/knowledge", account=OTHER_ACCOUNT))
    assert not boundary_allows("s3vectors:CreateVectorBucket", arn("s3vectors", "bucket/acme-news-knowledge"))
    assert not boundary_allows("s3vectors:DeleteIndex", arn("s3vectors", "bucket/acme-news-knowledge/index/knowledge"))
    assert boundary_allows("ssm:DeleteParameter", arn("ssm", "parameter/papyrus/acme-news/x"))
    # the product's names stay denied by the one deny statement, in every service it names
    for action, resource in [
        ("ssm:DeleteParameter", arn("ssm", "parameter/acme-prod-secret")),
        ("s3:GetObject", "arn:aws:s3:::acme-prod-code-uploads-1/x"),
        ("dynamodb:Scan", arn("dynamodb", "table/acme-backend-sam-users")),
        ("lambda:InvokeFunction", arn("lambda", "function:acme-backend-sam-send")),
        ("sqs:SendMessage", arn("sqs", "acme-prod-queue")),
        ("sns:Publish", arn("sns", "acme-prod-topic")),
        ("logs:PutLogEvents", arn("logs", "log-group:/aws/lambda/acme-backend-sam-send:*")),
    ]:
        assert not boundary_allows(action, resource), (action, resource)
    for action, resource in [
        ("s3:GetObject", "arn:aws:s3:::acme-news-media/x"),
        ("dynamodb:Scan", arn("dynamodb", "table/acme-news-items")),
        ("lambda:InvokeFunction", arn("lambda", "function:acme-news-send")),
    ]:
        assert boundary_allows(action, resource), (action, resource)


# ---- kept current: the version moves with the statements ----


def test_policy_version_changes_whenever_the_statements_change():
    history = cov.read_seal()
    versions = [v for v, _ in history]
    digests = [d for _, d in history]
    assert versions == sorted(set(versions)) and len(set(digests)) == len(digests), "execution-policy.sha256 lists each version once, each with its own digest"
    assert history[-1][1] == cov.statements_digest(TEMPLATE), (
        "the statements of execution-policy.yaml changed: run `python infra/account/execution_policy_coverage.py seal`, "
        "then set the PolicyVersion output to the version it prints"
    )
    assert history[-1][0] == ver.required_version(), "PolicyVersion in execution-policy.yaml must equal the last version in execution-policy.sha256"


def test_editing_a_statement_changes_the_digest_and_editing_a_description_does_not():
    edited = copy.deepcopy(TEMPLATE)
    edited["Resources"]["AllowDataAndCompute"]["Properties"]["PolicyDocument"]["Statement"][0]["Action"] = "lambda:Invoke*"
    assert cov.statements_digest(edited) != cov.statements_digest(TEMPLATE)
    described = copy.deepcopy(TEMPLATE)
    described["Description"] = "words only"
    described["Resources"]["AllowDataAndCompute"]["Properties"]["Description"] = "other words"
    assert cov.statements_digest(described) == cov.statements_digest(TEMPLATE)


def test_the_required_version_is_read_from_the_template():
    assert ver.required_version() == int(TEMPLATE["Outputs"]["PolicyVersion"]["Value"])


def test_an_older_deployed_policy_blocks_the_build_with_a_message_to_apply_it_first(tmp_path):
    template = tmp_path / "t.yaml"
    template.write_text('Outputs:\n  PolicyVersion:\n    Description: x\n    Value: "5"\n  Other:\n    Value: "9"\n')
    assert ver.required_version(template) == 5
    assert ver.check_deployed(5, template) is None and ver.check_deployed(6, template) is None
    message = ver.check_deployed(4, template)
    assert "version 4" in message and "needs 5" in message and "Apply infra/account/execution-policy.yaml first" in message


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "infra" / "pipeline" / "execution_policy_version.py"), *args], capture_output=True, text=True)


def test_the_check_command_exits_2_when_older_and_0_when_current():
    needed = ver.required_version()
    current = run_cli("check", "--deployed", str(needed))
    assert current.returncode == 0 and "current enough" in current.stdout
    older = run_cli("check", "--deployed", str(needed - 1))
    assert older.returncode == 2 and "Apply infra/account/execution-policy.yaml first" in older.stderr
    garbage = run_cli("check", "--deployed", "None")
    assert garbage.returncode == 2 and "whole number" in garbage.stderr
    assert run_cli("required").stdout.strip() == str(needed)


def test_a_template_without_one_policy_version_output_is_refused(tmp_path):
    bad = tmp_path / "t.yaml"
    bad.write_text("Outputs: {}\n")
    with pytest.raises(ver.PolicyVersionError, match="exactly one PolicyVersion"):
        ver.required_version(bad)


# ---- IAM refuses an ARN whose service is not a literal (found by the first real apply, 2026-11-30) ----

ARN_SERVICE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def resource_strings(node):
    """Every string under a Resource or NotResource key, at any depth."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("Resource", "NotResource"):
                found += [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, str)]
            else:
                found += resource_strings(value)
    elif isinstance(node, list):
        for item in node:
            found += resource_strings(item)
    return found


def check_arn(arn_text: str) -> str | None:
    """None when IAM will take this resource, else why not: `*` or an ARN with a literal partition and a literal service."""
    if arn_text == "*":
        return None
    parts = arn_text.split(":", 5)
    if len(parts) < 6 or parts[0] != "arn":
        return "not an ARN with six fields"
    if not re.fullmatch(r"aws[a-z-]*", parts[1]):
        return f"the partition `{parts[1]}` is not literal"
    if not ARN_SERVICE.match(parts[2]):
        return f"the service `{parts[2]}` is not a literal service name (IAM: \"Resource vendor must be fully qualified and cannot contain regexes\")"
    return None


def account_policy_documents():
    """Every IAM policy document, resolved, of every template under infra/account: managed policies and the roles' inline policies."""
    import account_baseline_support as base

    for path in sorted((ROOT / "infra" / "account").rglob("*.yaml")):
        if "cdk-bootstrap" in path.parts:
            continue   # the CDK's own template, vendored byte for byte (PPY-29a172): not ours to hold to the narrowed-policy rules
        template = cov.load_template(path)
        params = {name: spec.get("Default", ["x-*"] if spec.get("Type") == "CommaDelimitedList" else "x-x") for name, spec in template.get("Parameters", {}).items()}
        params = {**params, **(PARAMS if path.name == "execution-policy.yaml" else {})}
        for logical, resource in template.get("Resources", {}).items():
            props = resource.get("Properties", {})
            documents = []   # each a policy entry: {"PolicyDocument": ...}, or a role's inline policy, which may sit under Fn::If (AllowSharedServices)
            if resource["Type"] == "AWS::IAM::ManagedPolicy":
                documents.append({"PolicyDocument": props["PolicyDocument"]})
            for inline in props.get("Policies", []) if resource["Type"] == "AWS::IAM::Role" else []:
                documents.append(inline)
            for document in documents:
                for variant in ({}, {"AllowSharedServices": "true"},
                                {"ZoneId": "Z0123456789ABCDEFGHIJ", "RecordNamePatterns": ["news.example.com"], "SesIdentityDomains": "news.example.com", "AllowPlaceholderSite": "false"}):
                    p = {**params, **variant} if path.name != "execution-policy.yaml" else params
                    if path.name != "execution-policy.yaml":
                        p = {k: ",".join(v) if isinstance(v, list) else v for k, v in p.items()}
                    resolved = cov.resolve(document, template, p) if path.name == "execution-policy.yaml" else base.resolve(document, template, p)
                    if isinstance(resolved, dict) and "PolicyDocument" in resolved:   # a policy whose condition is false resolves to nothing
                        yield f"{path.name}:{logical}", resolved["PolicyDocument"]


def test_every_resource_in_every_policy_template_has_a_literal_service_and_partition():
    seen = 0
    for where, document in account_policy_documents():
        for arn_text in resource_strings(document):
            seen += 1
            assert check_arn(arn_text) is None, f"{where}: {arn_text!r}: {check_arn(arn_text)}"
    assert seen > 100


@pytest.mark.parametrize("bad", ["arn:*:*:*:*:*acme-prod-*", "arn:aws:*:*:*:function:x", "arn:*:lambda:*:*:function:x", "arn:aws::us-east-1:1:x", "acme-prod-*", "arn:aws:s3"])
def test_an_arn_with_a_wildcard_service_or_partition_is_refused_by_the_rule(bad):
    assert check_arn(bad) is not None


@pytest.mark.parametrize("good", ["*", "arn:aws:s3:::acme-prod-*", "arn:aws:lambda:*:*:function:acme-*", "arn:aws:iam::*:role/acme-*", "arn:aws:cloudfront::*:distribution/E1"])
def test_the_arn_shapes_the_template_uses_pass_the_rule(good):
    assert check_arn(good) is None


def test_the_products_log_groups_and_parameters_are_denied_wherever_the_name_sits_in_the_path():
    assert explicitly_denied("logs:DeleteLogGroup", arn("logs", "log-group:/aws/lambda/acme-backend-sam-send"))
    assert explicitly_denied("ssm:PutParameter", arn("ssm", "parameter/acme-prod-token"))
    assert not explicitly_denied("logs:CreateLogGroup", arn("logs", "log-group:/aws/lambda/acme-news-send"))


def test_a_product_role_policy_and_event_rule_are_denied_and_the_newsrooms_are_not():
    assert explicitly_denied("iam:DeleteRole", arn("iam", "role/acme-prod-deploy", region=""))
    assert explicitly_denied("iam:CreatePolicyVersion", arn("iam", "policy/acme-backend-sam-x", region=""))
    assert explicitly_denied("events:DeleteRule", arn("events", "rule/acme-landing-nightly"))
    assert explicitly_denied("cloudwatch:DeleteAlarms", arn("cloudwatch", "alarm:acme-prod-errors"))
    assert not explicitly_denied("iam:CreateRole", arn("iam", "role/acme-news-app", region=""))


# Each managed policy has a fixed ManagedPolicyName, and CloudFormation replaces an AWS::IAM::ManagedPolicy whose Description changes.
# A replacement of a named policy fails (the new one cannot take the name the old one still holds) and the stack rolls back, so the
# deployed version never moves. Keep these exactly as deployed; say what changed in the statements, PolicyVersion and the seal instead.
DEPLOYED_DESCRIPTIONS = {
    'Boundary': 'Ceiling for every role the newsroom deploy creates; no IAM, EC2, RDS, ECR or Route 53 administration, and no product resource.',
    'AllowDataAndCompute': 'CloudFormation execution, part 1 of 5 - Lambda, DynamoDB, S3, S3 Vectors, Logs, SQS, SNS, EventBridge, Scheduler, Step Functions, SSM, SES, CloudWatch on newsroom names.',
    'AllowEdgeIdentityAndIam': 'CloudFormation execution, part 2 of 5 - AppSync, Cognito, Amplify, CloudFront, ACM, Route 53 records in one zone, nested stacks, and IAM roles only with the boundary.',
    'DenyNotTheNewsroom': "CloudFormation execution, part 5 of 5 - explicit deny on the product's IAM role and policy names, its CloudFront distributions and user pools, on SES, Route 53 and role creation outside the newsroom, and on every service the newsroom never uses.",
    'DenyProductNamesCompute': "CloudFormation execution, part 3 of 5 - explicit deny on the product's Lambda, S3, DynamoDB, SNS, SQS and log group names.",
    'DenyProductNamesControl': "CloudFormation execution, part 4 of 5 - explicit deny on the product's CloudFront function, EventBridge, SSM, Step Functions and CloudWatch names,",
}


def test_no_named_policy_changes_its_description_because_that_replaces_it():
    named = {k: r["Properties"] for k, r in TEMPLATE["Resources"].items() if "ManagedPolicyName" in r.get("Properties", {})}
    assert set(named) == set(DEPLOYED_DESCRIPTIONS), "a named policy was added or removed: record its Description here"
    changed = [k for k, p in named.items() if p.get("Description") != DEPLOYED_DESCRIPTIONS[k]]
    assert not changed, f"changing the Description of {changed} replaces a named policy, which fails on deploy; keep the deployed text"


def test_cloudformation_can_read_the_cdk_bootstrap_version_and_nothing_else_of_the_bootstrap():
    # A CDK template (the app shell) carries a rule that reads /cdk-bootstrap/<qualifier>/version; without this read the change set is
    # refused with "not authorized to perform: ssm:GetParameters" (DataParade M2, 2026-12-04).
    bootstrap = []
    for resource in TEMPLATE["Resources"].values():
        document = resource.get("Properties", {}).get("PolicyDocument") or {}
        for statement in document.get("Statement", []):
            if statement.get("Effect") == "Allow" and "cdk-bootstrap" in json.dumps(statement.get("Resource")):
                bootstrap.append(statement)
    assert len(bootstrap) == 1, bootstrap
    assert bootstrap[0]["Action"] == "ssm:GetParameters"
    assert "parameter/cdk-bootstrap/*/version" in json.dumps(bootstrap[0]["Resource"])


def test_amplify_can_list_hosted_zones_and_route53_writes_stay_in_the_one_zone():
    # The app shell's AWS::Amplify::Domain calls route53:ListHostedZones as the cfn-exec role; the old deny on route53:* outside the zone refused it
    # ("did not stabilize", DataParade M2, 2026-12-04).
    statements = [st for resource in TEMPLATE["Resources"].values() for st in (resource.get("Properties", {}).get("PolicyDocument") or {}).get("Statement", [])]
    lookup = [st for st in statements if st.get("Sid") == "HostedZoneLookup"]
    assert len(lookup) == 1 and lookup[0]["Effect"] == "Allow" and lookup[0]["Resource"] == "*"
    assert sorted(lookup[0]["Action"]) == ["route53:ListHostedZones", "route53:ListHostedZonesByName"]
    deny = next(st for st in statements if st.get("Sid") == "DenyRoute53OutsideTheZone")
    actions = deny["Action"]
    assert "route53:ListHostedZones" not in actions and "route53:ListHostedZonesByName" not in actions and "route53:*" not in actions
    for needed in ("route53:Change*", "route53:Create*", "route53:Delete*", "route53:Get*", "route53:ListResourceRecordSets"):
        assert needed in actions, needed


def test_cloudformation_can_read_cdk_asset_objects_and_nothing_else_of_the_bootstrap_bucket():
    # Lambda reads a CDK stack's code zip from the bootstrap assets bucket as the cfn-exec role; without this the app shell's custom-resource
    # function failed with "not authorized to perform: s3:GetObject" (DataParade M2, 2026-12-04).
    statements = [st for resource in TEMPLATE["Resources"].values() for st in (resource.get("Properties", {}).get("PolicyDocument") or {}).get("Statement", [])]
    assets = [st for st in statements if st.get("Effect") == "Allow" and "cdk-" in json.dumps(st.get("Resource")) and "assets" in json.dumps(st.get("Resource"))]
    assert len(assets) == 1, assets
    assert assets[0]["Action"] == "s3:GetObject"
    assert "s3:::cdk-*-assets-${AWS::AccountId}-*/*" in json.dumps(assets[0]["Resource"])


def test_cloudformation_can_pass_its_own_role_to_nested_stacks_and_every_pass_is_conditioned():
    # CloudFormation passes the role it runs as to every AWS::CloudFormation::Stack it creates. Without this the first Amplify backend build failed
    # at auth, reference-word-table and knowledge-vectors with "not authorized to perform: iam:PassRole on ... cdk-<qualifier>-cfn-exec-role-..."
    # (a dedicated newsroom, 2026-12-07). The newsroom's own role stems do not match the bootstrap role, so it needs its own statement.
    passes = [st for name in ALLOW_POLICIES for st in statements(name) if st["Effect"] == "Allow" and "iam:PassRole" in as_list(st["Action"])]
    own = [st for st in passes if st["Sid"] == "IamPassCdkExecRoleToCloudFormation"]
    assert len(own) == 1
    resolved = cov.resolve(own[0], TEMPLATE, PARAMS)
    assert glob(resolved["Resource"], f"arn:aws:iam::{ACCOUNT}:role/cdk-hnb659fds-cfn-exec-role-{ACCOUNT}-us-east-1")
    for other in (f"arn:aws:iam::{ACCOUNT}:role/cdk-hnb659fds-deploy-role-{ACCOUNT}-us-east-1", f"arn:aws:iam::{ACCOUNT}:role/cdk-hnb659fds-file-publishing-role-{ACCOUNT}-us-east-1",
                  f"arn:aws:iam::{ACCOUNT}:role/cdk-hnb659fds-lookup-role-{ACCOUNT}-us-east-1", f"arn:aws:iam::{OTHER_ACCOUNT}:role/cdk-hnb659fds-cfn-exec-role-{OTHER_ACCOUNT}-us-east-1",
                  f"arn:aws:iam::{ACCOUNT}:role/cdk-hnb659fds-cfn-exec-role-{ACCOUNT}-eu-west-1"):
        assert not glob(resolved["Resource"], other), other
    assert resolved["Condition"] == {"StringEquals": {"iam:PassedToService": "cloudformation.amazonaws.com"}}
    # every other pass is conditioned too, and names only the newsroom's stems
    for st in passes:
        assert "Condition" in st, st["Sid"]
    # the boundary caps the roles a deploy creates, not the bootstrap role, so it does not carry this statement
    assert not any(st.get("Sid") == "IamPassCdkExecRoleToCloudFormation" for st in statements("Boundary"))


# The service each resource type of the synthesized newsroom hands a role to, when it names one (Lambda's execution role, a group's role, ...).
# The first dedicated build (2026-12-07) failed at auth/amplifyAuth adminGroup, editorGroup, curatorGroup and IdentityPoolRoleAttachment with
# "not authorized to perform: iam:PassRole on ... amplify-<app>-...Role" because cognito-idp and cognito-identity were not in the condition.
ROLE_TAKING_TYPES = {
    "AWS::Lambda::Function": "lambda.amazonaws.com",
    "AWS::AppSync::GraphQLApi": "appsync.amazonaws.com",
    "AWS::AppSync::DataSource": "appsync.amazonaws.com",
    "AWS::Amplify::App": "amplify.amazonaws.com",
    "AWS::Scheduler::Schedule": "scheduler.amazonaws.com",
    "AWS::Events::Rule": "events.amazonaws.com",
    "AWS::StepFunctions::StateMachine": "states.amazonaws.com",
    "AWS::Backup::BackupSelection": "backup.amazonaws.com",
    "AWS::CloudFormation::Stack": "cloudformation.amazonaws.com",
    "AWS::Cognito::UserPool": "cognito-idp.amazonaws.com",
    "AWS::Cognito::UserPoolGroup": "cognito-idp.amazonaws.com",
    "AWS::Cognito::IdentityPoolRoleAttachment": "cognito-identity.amazonaws.com",
}


def test_the_newsrooms_roles_can_be_passed_to_every_service_a_newsroom_resource_gives_a_role():
    (passes,) = [st for st in statements("AllowEdgeIdentityAndIam") if st.get("Sid") == "IamPassNewsroomRolesToServices"]
    services = set(as_list(passes["Condition"]["StringEquals"]["iam:PassedToService"]))
    inventory = set(json.loads(cov.INVENTORY.read_text(encoding="utf-8"))["resourceTypes"])
    needed = {service for kind, service in ROLE_TAKING_TYPES.items() if kind in inventory}
    assert {"cognito-idp.amazonaws.com", "cognito-identity.amazonaws.com"} <= needed
    assert needed <= services, sorted(needed - services)
    # still a closed list: no wildcard service and nothing a newsroom does not create
    assert all("*" not in service for service in services)
    assert services <= set(ROLE_TAKING_TYPES.values()), sorted(services - set(ROLE_TAKING_TYPES.values()))


def test_the_cognito_group_roles_can_be_passed_without_a_service_key_and_no_other_role_can():
    # Cognito user pools do not send iam:PassedToService for a group's RoleArn (the first dedicated build, 2026-12-08, failed at the three groups
    # with cognito-idp already in IamPassNewsroomRolesToServices).
    (group,) = [st for st in statements("AllowEdgeIdentityAndIam") if st.get("Sid") == "IamPassGroupRolesToCognito"]
    resolved = cov.resolve(group, TEMPLATE, PARAMS)
    app = PARAMS["AmplifyAppId"]
    for name in ("adminGroupRole-AbC123", "editorGroupRol-AbC123", "curatorGroupRo-AbC123"):
        assert glob(resolved["Resource"], f"arn:aws:iam::{ACCOUNT}:role/amplify-{app}-ma-amplifyAuth{name}"), name
    for other in (f"amplify-{app}-ma-amplifyAuthauthenticatedU-AbC123", f"amplify-{app}-ma-papyrusAgentLambdaRole-AbC123", "amplify-otherapp-ma-amplifyAuthadminGroupRole-AbC123"):
        assert not glob(resolved["Resource"], f"arn:aws:iam::{ACCOUNT}:role/{other}"), other
    assert resolved["Condition"] == {"StringEqualsIfExists": {"iam:PassedToService": ["cognito-idp.amazonaws.com", "cognito-identity.amazonaws.com"]}}


def test_names_cdk_and_amplify_generate_without_a_newsroom_stem_are_allowed():
    # The first dedicated build (2026-12-08), under policy 10, failed creating BucketDeployment's AwsCliLayer layers and Amplify's table waiter state
    # machine; a check of every resource of its real templates then found Amplify Data's per-model roles and two unnamed log groups.
    app = PARAMS["AmplifyAppId"]
    resolved = [cov.resolve(st, TEMPLATE, PARAMS) for name in ALLOW_POLICIES for st in statements(name) if st["Effect"] == "Allow"]

    def allowed(action: str, arn: str) -> bool:
        return any(any(glob(a, action) for a in as_list(st["Action"])) and any(glob(r, arn) for r in as_list(st["Resource"])) for st in resolved)

    cases = [
        ("lambda:PublishLayerVersion", f"arn:aws:lambda:us-east-1:{ACCOUNT}:layer:modelIntrospectionSchemaBucketDeploymentAwsCliLayer13C432F7"),
        ("states:CreateStateMachine", f"arn:aws:states:us-east-1:{ACCOUNT}:stateMachine:AmplifyTableWaiterStateMachine060600BC-AbCdEf123456"),
        ("iam:CreateRole", f"arn:aws:iam::{ACCOUNT}:role/MessageThreadIAMRolee92005-abcdefghijklmnopqrstuvwxyz-NONE"),
        ("iam:DeleteRole", f"arn:aws:iam::{ACCOUNT}:role/CurationDelegationRe624aea-abcdefghijklmnopqrstuvwxyz-NONE"),
        ("iam:PassRole", f"arn:aws:iam::{ACCOUNT}:role/TagIAMRoleeb3ad5-abcdefghijklmnopqrstuvwxyz-NONE"),
        ("logs:CreateLogGroup", f"arn:aws:logs:us-east-1:{ACCOUNT}:log-group:amplify-{app}-main-branch-235e9-BrokerLogs003CD6FC-AbCdEf"),
    ]
    for action, arn in cases:
        assert allowed(action, arn), (action, arn)
    # the per-model roles are still created only with the boundary, and passed only to a listed service
    (create,) = [st for st in resolved if st.get("Sid") == "IamRolesWithTheBoundaryOnly"]
    assert any(r.endswith(":role/*-NONE") for r in as_list(create["Resource"])) and "iam:PermissionsBoundary" in json.dumps(create["Condition"])
    (passes,) = [st for st in resolved if st.get("Sid") == "IamPassNewsroomRolesToServices"]
    assert any(r.endswith(":role/*-NONE") for r in as_list(passes["Resource"])) and "iam:PassedToService" in json.dumps(passes["Condition"])


def test_event_source_mappings_are_tagged_by_the_amplify_app_tag_not_by_function_arn():
    # lambda:TagResource, UntagResource and ListTags on an event source mapping carry no lambda:FunctionArn, so a statement conditioned on it never
    # allows them; the first dedicated build (2026-12-08) failed creating the reference word stream's tagged mapping.
    by_sid = {st.get("Sid"): st for st in statements("AllowDataAndCompute", "AllowEdgeIdentityAndIam")}
    function_keyed = by_sid["LambdaEventSourceMappingsOfNewsroomFunctions"]
    assert not {"lambda:TagResource", "lambda:UntagResource", "lambda:ListTags"} & set(as_list(function_keyed["Action"]))
    on_create, upkeep = by_sid["LambdaEventSourceMappingTagsOnCreate"], by_sid["LambdaEventSourceMappingTagUpkeep"]
    assert as_list(on_create["Action"]) == ["lambda:TagResource"]
    assert on_create["Condition"] == {"StringLike": {"aws:RequestTag/amplify:app-id": PARAMS["AmplifyAppId"]}}
    assert set(as_list(upkeep["Action"])) == {"lambda:TagResource", "lambda:UntagResource", "lambda:ListTags"}
    assert upkeep["Condition"] == {"StringLike": {"aws:ResourceTag/amplify:app-id": PARAMS["AmplifyAppId"]}}
    for st in (on_create, upkeep):
        assert st["Resource"] == f"arn:aws:lambda:*:{ACCOUNT}:event-source-mapping:*"


# ---- The policy synths run in parallel, each into its own output directory (PPY-a429d2) ----

def synth_job(out: Path, *, fail: bool = False, delay: float = 0.0):
    code = f"import sys,time,pathlib; time.sleep({delay}); p=pathlib.Path(sys.argv[1]); p.mkdir(parents=True); (p/'x').write_text('x'); sys.exit({3 if fail else 0})"
    return ([sys.executable, "-c", code, str(out)], ROOT, dict(__import__("os").environ))


def test_parallel_synths_each_write_their_own_directory(tmp_path):
    jobs = {f"job-{n}": synth_job(tmp_path / f"out-{n}") for n in range(6)}
    cov.run_synths(jobs, workers=3)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"out-{n}" for n in range(6)]


def test_parallel_synths_run_at_once_not_in_sequence(tmp_path):
    import time
    jobs = {f"job-{n}": synth_job(tmp_path / f"out-{n}", delay=1.0) for n in range(4)}
    started = time.monotonic()
    cov.run_synths(jobs, workers=4)
    assert time.monotonic() - started < 3.5  # four one-second jobs in sequence would take four seconds plus startup


def test_a_failed_synth_fails_the_run_and_names_it(tmp_path):
    jobs = {"ok-1": synth_job(tmp_path / "a"), "backend:features": synth_job(tmp_path / "b", fail=True), "ok-2": synth_job(tmp_path / "c")}
    with pytest.raises(SystemExit) as raised:
        cov.run_synths(jobs, workers=2)
    message = str(raised.value)
    assert "synth backend:features" in message and "exit 3" in message
    assert "ok-1" not in message and "ok-2" not in message
    assert (tmp_path / "a").exists() and (tmp_path / "c").exists()  # the others still ran to the end


def test_synth_workers_from_the_environment_or_the_machine(monkeypatch):
    monkeypatch.setenv(cov.WORKERS_ENVIRONMENT, "5")
    assert cov.synth_workers() == 5
    monkeypatch.setenv(cov.WORKERS_ENVIRONMENT, "0")
    with pytest.raises(SystemExit):
        cov.synth_workers()
    monkeypatch.delenv(cov.WORKERS_ENVIRONMENT)
    assert 1 <= cov.synth_workers() <= 16
