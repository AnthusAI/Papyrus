#!/usr/bin/env python3
"""The list of what a Papyrus newsroom needs from its CDK execution policy, made from a synthesized reference newsroom, not written by hand.

    execution_policy_coverage.py generate   synthesize the reference newsroom and write infra/account/execution-policy-coverage.json
    execution_policy_coverage.py check      synthesize it again and exit 2, naming the difference, when the committed file is out of date
    execution_policy_coverage.py seal       after changing a statement: append the next PolicyVersion and the statements' digest to execution-policy.sha256
    execution_policy_coverage.py list DIR   print the resource types of the CloudFormation templates under DIR (no synth)

The reference newsroom is what a deployment builds:

  * the app shell (infra/amplify-app-shell) synthesized for every example site in infra/amplify-app-shell/examples, which together turn on
    the optional parts (staging branch, domains, GitHub CI role, authoring role), and
  * the Amplify backend (`defineSiteBackend`, amplify/site-backend.ts) synthesized the way scripts/synth-site-backend.mts does, once with the
    defaults and once with every optional backend feature on, so a resource type that only a feature adds is in the list.

Every CloudFormation resource type found (`AWS::Service::Type`, and `Custom::*`) is mapped to the IAM actions the execution policy must allow
for it. The map below is the one hand-kept part: when a synth finds a type that is not in it, this script stops and names the type, so a new
service cannot reach a release unmapped. The release test (procedures/newsroom/tests/test_execution_policy.py) then fails, naming the type,
when the policy template does not allow the actions of any type in the committed inventory.

An action `service:*` is covered only by an allow statement that lists `service:*`; any other action is covered by a pattern that matches it.
Nothing here calls AWS. Needs Node with the repository's dependencies installed (`npm ci`, and in infra/amplify-app-shell for the app shell).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHELL = ROOT / "infra" / "amplify-app-shell"
INVENTORY = ROOT / "infra" / "account" / "execution-policy-coverage.json"

# CloudFormation namespace -> the IAM service prefixes the execution role needs for it. An empty list means CloudFormation needs nothing from
# the execution role for the type (it is metadata, or it is served by a Lambda function that is itself in the stack).
NAMESPACE_ACTIONS: dict[str, list[str]] = {
    "AWS::AppSync": ["appsync:*"],
    "AWS::Amplify": ["amplify:*"],
    "AWS::Backup": ["backup:*"],
    "AWS::CertificateManager": ["acm:RequestCertificate", "acm:DescribeCertificate", "acm:DeleteCertificate"],
    "AWS::CloudFormation": ["cloudformation:*"],
    "AWS::CloudFront": ["cloudfront:*"],
    "AWS::CloudWatch": ["cloudwatch:*"],
    "AWS::Cognito": ["cognito-idp:*", "cognito-identity:*"],
    "AWS::DynamoDB": ["dynamodb:*"],
    "AWS::Events": ["events:*"],
    "AWS::IAM": ["iam:*"],  # refined per type below: IAM is never allowed as a service wildcard
    "AWS::Lambda": ["lambda:*"],
    "AWS::Logs": ["logs:*"],
    "AWS::Route53": ["route53:ChangeResourceRecordSets"],
    "AWS::S3": ["s3:*"],
    "AWS::S3Vectors": ["s3vectors:*"],
    "AWS::SES": ["ses:*"],
    "AWS::SNS": ["sns:*"],
    "AWS::SQS": ["sqs:*"],
    "AWS::SSM": ["ssm:*"],
    "AWS::Scheduler": ["scheduler:*"],
    "AWS::StepFunctions": ["states:*"],
    "AWS::CDK": [],
}

# Types whose actions are not the namespace's: IAM by what the type does, and the few types that need a second service.
TYPE_ACTIONS: dict[str, list[str]] = {
    "AWS::IAM::Role": ["iam:CreateRole", "iam:DeleteRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:AttachRolePolicy", "iam:DetachRolePolicy", "iam:PassRole"],
    "AWS::IAM::Policy": ["iam:PutRolePolicy", "iam:DeleteRolePolicy"],
    "AWS::IAM::ManagedPolicy": ["iam:CreatePolicy", "iam:DeletePolicy", "iam:CreatePolicyVersion", "iam:AttachRolePolicy"],
    "AWS::IAM::ServiceLinkedRole": ["iam:CreateServiceLinkedRole"],
    "AWS::Lambda::Function": ["lambda:*", "iam:PassRole"],
    "AWS::AppSync::GraphQLApi": ["appsync:*", "iam:PassRole"],
    "AWS::AppSync::DataSource": ["appsync:*", "iam:PassRole"],
    "AWS::Scheduler::Schedule": ["scheduler:*", "iam:PassRole"],
    "AWS::StepFunctions::StateMachine": ["states:*", "iam:PassRole"],
    "AWS::Amplify::App": ["amplify:*", "iam:PassRole"],
    "AWS::Route53::RecordSet": ["route53:ChangeResourceRecordSets", "route53:GetChange"],
    "AWS::Route53::RecordSetGroup": ["route53:ChangeResourceRecordSets", "route53:GetChange"],
    "AWS::CertificateManager::Certificate": ["acm:RequestCertificate", "acm:DescribeCertificate", "acm:DeleteCertificate", "route53:GetChange"],
    "AWS::CloudFormation::Stack": ["cloudformation:*"],
    "AWS::CloudFormation::CustomResource": [],
    "AWS::CloudFormation::WaitConditionHandle": [],
}

# Reference sites for the app shell: every example site config, which together turn on staging, domains, the GitHub CI role and the authoring role.
# They are numbered in the inventory (app-shell:example-1 ...) so that no site's name is written here.
def app_shell_sites() -> list[str]:
    return sorted(str(path.relative_to(SHELL)) for path in (SHELL / "examples").glob("*.site.json"))


# Backend passes: the defaults, then the optional features that need nothing outside the repository to synthesize. Remote CLI login, the CLI on the
# federation client, Slack, storage backups and inbound email are on in the second pass; MCP is not (its build runs `pip install`, which a synth
# for an inventory must not), and the console responder is not (it needs a container image). Their resources are in the services already mapped.
FEATURE_ENVIRONMENT = {
    "PAPYRUS_ENABLE_SLACK": "1",
    "PAPYRUS_ENABLE_STORAGE_BACKUPS": "1",
    "PAPYRUS_ENABLE_INBOUND_EMAIL": "1",
    "PAPYRUS_INBOUND_EMAIL_DOMAIN": "mail.example.com",
    "PAPYRUS_INBOUND_EMAIL_CORPUS_KEY": "inbox",
    "PAPYRUS_PUBLIC_SITE_BASE_URL": "https://newsroom.example.com",
    "PAPYRUS_ENABLE_CLI_REMOTE_LOGIN": "1",
    "PAPYRUS_ENABLE_CLI_ON_FEDERATION_CLIENT": "1",
    "PAPYRUS_SITE_ORIGIN": "https://newsroom.example.com",
    "PAPYRUS_CLI_INVOKER_ROLE_ARN": "arn:aws:iam::" + "9" * 12 + ":role/synth-compute",  # built so no account id is written down
}
BACKEND_PASSES = [("defaults", {}), ("features", FEATURE_ENVIRONMENT)]


class UnmappedType(Exception):
    """Synthesized CloudFormation resource types that NAMESPACE_ACTIONS and TYPE_ACTIONS do not cover (`inventory` holds the draft)."""

    inventory: dict


def actions_for(resource_type: str) -> list[str]:
    if resource_type in TYPE_ACTIONS:
        return TYPE_ACTIONS[resource_type]
    if resource_type.startswith("Custom::"):
        return []
    namespace = "::".join(resource_type.split("::")[:2])
    if namespace not in NAMESPACE_ACTIONS:
        raise UnmappedType(
            f"{resource_type} is in the synthesized newsroom but infra/account/execution_policy_coverage.py does not map it to IAM actions. "
            f"Add it to NAMESPACE_ACTIONS or TYPE_ACTIONS, and allow those actions in infra/account/execution-policy.yaml (and bump PolicyVersion)."
        )
    return NAMESPACE_ACTIONS[namespace]


def resource_types(directory: Path) -> set[str]:
    """Every resource type in every CloudFormation template (`*.template.json`) under a cloud assembly, nested stacks included."""
    found: set[str] = set()
    for path in sorted(directory.rglob("*.template.json")):
        template = json.loads(path.read_text(encoding="utf-8"))
        for resource in (template.get("Resources") or {}).values():
            found.add(resource["Type"])
    return found


def build_inventory(by_source: dict[str, set[str]]) -> dict:
    """The inventory of every type found. A type the maps do not cover raises UnmappedType naming all of them (the draft is on the exception)."""
    types: dict[str, dict] = {}
    unmapped: dict[str, str] = {}
    for source, found in sorted(by_source.items()):
        for resource_type in found:
            try:
                actions = actions_for(resource_type)
            except UnmappedType as exc:
                unmapped[resource_type] = str(exc)
                actions = ["UNMAPPED"]
            entry = types.setdefault(resource_type, {"actions": actions, "foundIn": []})
            entry["foundIn"].append(source)
    inventory = {
        "note": "Generated by infra/account/execution_policy_coverage.py from the synthesized reference newsroom. Do not edit by hand; run `generate`.",
        "sources": sorted(by_source),
        "resourceTypes": {name: types[name] for name in sorted(types)},
    }
    if unmapped:
        error = UnmappedType("\n".join(unmapped[name] for name in sorted(unmapped)))
        error.inventory = inventory
        raise error
    return inventory


def run(command: list[str], cwd: Path, env: dict[str, str]) -> None:
    result = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode != 0:
        raise SystemExit(f"{' '.join(command)} failed in {cwd} (exit {result.returncode}):\n{result.stdout[-4000:]}")


def synthesize_app_shell(work: Path) -> dict[str, set[str]]:
    if not (SHELL / "node_modules" / ".bin" / "cdk").exists():
        raise SystemExit("infra/amplify-app-shell has no node_modules; run `npm ci` there first (the app shell is synthesized for the inventory)")
    env = {**os.environ, "CDK_DEFAULT_ACCOUNT": "123456789012", "CDK_DEFAULT_REGION": "us-east-1"}
    found: dict[str, set[str]] = {}
    for number, site in enumerate(app_shell_sites(), start=1):
        out = work / "shell" / f"example-{number}"
        run([str(SHELL / "node_modules" / ".bin" / "cdk"), "synth", "-c", f"site={site}", "-o", str(out)], SHELL, env)
        found[f"app-shell:example-{number}"] = resource_types(out)
    return found


def synthesize_backend(work: Path) -> dict[str, set[str]]:
    if not (ROOT / "node_modules" / ".bin" / "tsx").exists():
        raise SystemExit("the repository has no node_modules; run `npm ci` first (the Amplify backend is synthesized for the inventory)")
    found: dict[str, set[str]] = {}
    for label, environment in BACKEND_PASSES:
        out = work / "backend" / label
        run([str(ROOT / "node_modules" / ".bin" / "tsx"), "scripts/synth-site-backend.mts", str(out)], ROOT, {**os.environ, **environment})
        found[f"backend:{label}"] = resource_types(out)
    return found


def synthesize_reference_newsroom() -> dict:
    work = Path(tempfile.mkdtemp(prefix="papyrus-execution-policy-"))
    try:
        return build_inventory({**synthesize_app_shell(work), **synthesize_backend(work)})
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---- The template read as data: used by the release test and by `seal`. These need PyYAML (the synth and `check` do not). ----

TEMPLATE = ROOT / "infra" / "account" / "execution-policy.yaml"
SEAL = ROOT / "infra" / "account" / "execution-policy.sha256"


def load_template(path: Path = TEMPLATE) -> dict:
    """The CloudFormation template as a dict, short-form tags (`!Sub`, `!Ref`, ...) turned into their long form."""
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    def tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node):
        if isinstance(node, yaml.ScalarNode):
            value = loader.construct_scalar(node)
        elif isinstance(node, yaml.SequenceNode):
            value = loader.construct_sequence(node, deep=True)
        else:
            value = loader.construct_mapping(node, deep=True)
        return {("Ref" if suffix == "Ref" else f"Fn::{suffix}"): value}

    Loader.add_multi_constructor("!", tag)
    return yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)


def policy_documents(template: dict) -> dict[str, dict]:
    """Logical id -> PolicyDocument (unresolved) of every AWS::IAM::ManagedPolicy in the template."""
    return {
        name: resource["Properties"]["PolicyDocument"]
        for name, resource in template["Resources"].items()
        if resource["Type"] == "AWS::IAM::ManagedPolicy"
    }


def statements_digest(template: dict) -> str:
    """SHA-256 of the statements of every policy, in canonical JSON: it changes when, and only when, a statement of the template does."""
    import hashlib

    documents = policy_documents(template)
    canonical = json.dumps({name: documents[name]["Statement"] for name in sorted(documents)}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def read_seal(path: Path = SEAL) -> list[tuple[int, str]]:
    """The committed history, one `<PolicyVersion> <digest>` line per version, oldest first."""
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            version, digest = line.split()
            entries.append((int(version), digest))
    return entries


def sample_parameters() -> dict:
    """Values that stand in for a deployment's parameters when the policy is resolved for a test: generic names, no account."""
    return {
        "Prefix": "acme-news",
        "BrandId": "acme",
        "AmplifyAppId": "exampleapp1",
        "ZoneId": "Z0123456789ABCDEFGHIJ",
        "RecordNamePatterns": ["newsroom.example.com", "*.newsroom.example.com", "news.example.com", "*.news.example.com"],
        "SesIdentityDomain": "news.example.com",
        "ProductNamePrefixes": ["acme-backend-sam-*", "acme-backend-dev-*", "acme-landing-*", "acme-prod-*", "acme-code-uploads-*", "acme-lambda-role*", "rds-monitoring-role*"],
        "ProductDistributionIds": ["E1PRODUCTDIST1", "E2PRODUCTDIST2"],
        "ProductUserPoolIds": ["product-pool-one"],
    }


PSEUDO = {"AWS::Partition": "aws", "AWS::AccountId": "9" * 12, "AWS::Region": "us-east-1"}


def resolve(node, template: dict, parameters: dict):
    """Resolve the intrinsic functions the template uses (Ref, Sub, Join, Split) with `parameters`; a Ref to a managed policy is its ARN."""
    if isinstance(node, list):
        return [resolve(item, template, parameters) for item in node]
    if not isinstance(node, dict):
        return node
    if len(node) == 1:
        (key, value), = node.items()
        if key == "Ref":
            if value in PSEUDO:
                return PSEUDO[value]
            if value in parameters:
                return parameters[value]
            resource = template["Resources"][value]
            assert resource["Type"] == "AWS::IAM::ManagedPolicy", f"Ref to {value}: only managed policies are resolved"
            name = resolve(resource["Properties"]["ManagedPolicyName"], template, parameters)
            return f"arn:{PSEUDO['AWS::Partition']}:iam::{PSEUDO['AWS::AccountId']}:policy/{name}"
        if key == "Fn::Sub":
            text, local = (value, {}) if isinstance(value, str) else (value[0], resolve(value[1], template, parameters))
            import re

            def substitute(match):
                name = match.group(1)
                found = local[name] if name in local else resolve({"Ref": name}, template, parameters)
                assert isinstance(found, str), f"Sub of {name} must be a string"
                return found

            return re.sub(r"\$\{([A-Za-z0-9:]+)\}", substitute, text)
        if key == "Fn::Join":
            delimiter, items = value
            return delimiter.join(resolve(items, template, parameters))
        if key == "Fn::Split":
            delimiter, text = value
            return resolve(text, template, parameters).split(delimiter)
    return {name: resolve(item, template, parameters) for name, item in node.items()}


def seal() -> int:
    """Append `<next version> <digest>` to the seal when the statements changed, and say which PolicyVersion to set in the template."""
    digest = statements_digest(load_template())
    entries = read_seal() if SEAL.exists() else []
    if entries and entries[-1][1] == digest:
        print(f"the statements are unchanged since PolicyVersion {entries[-1][0]}; nothing to seal")
        return 0
    version = entries[-1][0] + 1 if entries else 1
    with SEAL.open("a", encoding="utf-8") as handle:
        handle.write(f"{version} {digest}\n")
    print(f"sealed PolicyVersion {version}: set the PolicyVersion output of {TEMPLATE.relative_to(ROOT)} to \"{version}\"")
    return 0


def render(inventory: dict) -> str:
    return json.dumps(inventory, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate")
    sub.add_parser("check")
    sub.add_parser("seal", help="record the template's statements as the next PolicyVersion in execution-policy.sha256")
    listing = sub.add_parser("list")
    listing.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "seal":
            return seal()
        if args.command == "list":
            print("\n".join(sorted(resource_types(args.directory))))
            return 0
        fresh = render(synthesize_reference_newsroom())
    except UnmappedType as exc:
        print(str(exc), file=sys.stderr)
        print("--- every type found, with UNMAPPED where the maps are missing one ---")
        print(render(exc.inventory))
        return 2
    if args.command == "generate":
        INVENTORY.write_text(fresh, encoding="utf-8")
        print(f"wrote {INVENTORY.relative_to(ROOT)}")
        return 0
    committed = INVENTORY.read_text(encoding="utf-8") if INVENTORY.exists() else ""
    if committed != fresh:
        old = set(json.loads(committed)["resourceTypes"]) if committed else set()
        new = set(json.loads(fresh)["resourceTypes"])
        print(
            "infra/account/execution-policy-coverage.json is out of date. "
            f"New in the synthesized newsroom: {sorted(new - old) or 'none'}; no longer synthesized: {sorted(old - new) or 'none'}. "
            "Run `python infra/account/execution_policy_coverage.py generate`, allow the new actions in execution-policy.yaml, and bump PolicyVersion.",
            file=sys.stderr,
        )
        print("--- the synthesized inventory, to commit as infra/account/execution-policy-coverage.json ---")
        print(fresh)
        return 2
    print("the committed inventory matches the synthesized reference newsroom")
    return 0


if __name__ == "__main__":
    sys.exit(main())
