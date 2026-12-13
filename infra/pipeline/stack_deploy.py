#!/usr/bin/env python3
"""Deploy shared CloudFormation stacks from the release pipeline (PPY-b8cc79).

Subcommands (all read `infra/pipeline/stacks.json`):

  scope --base SHA --head SHA     which stacks have inputs in the diff (writes `stacks=`, `shared_stacks=` and `deploy=` to $GITHUB_OUTPUT; `--plan` also lists held stacks)
  requirements                    pip requirements for the vendored packages at the poetry.lock versions (a reproducible zip)
  plan [--stack NAME ...]         READ-ONLY dry run: what a release would change, as a job summary (pull requests)
  deploy [--stack NAME ...]       build, upload, create a change set, read it, execute it, watch it (push to main)
  delegation [--config PATH]      are the public name servers of each zone in the config the expected ones? Needs NO AWS credentials and no
                                  AWS_ACCOUNT_ID; writes `delegated=` and `zones=` to $GITHUB_OUTPUT; always exits 0
  pipeline-check                  does the deployed papyrus-stack-pipeline match infra/pipeline/papyrus-stack-pipeline.yaml (exit 1 if not)
  local-apply [--stack NAME ...] [--group G] [--profile P] [--role-arn ARN]
                                  LOCAL OPERATOR MODE (no GitHub Actions): `deploy` for a person at a terminal. Every change set goes through the same
                                  safety checks, is printed as a table and is printed as a table and executes with no prompt (allowed-changes.json still applies); see local_operator.py
  app-shell-local --site infra/site.json --stack-name NAME [--profile P] [--region R]
                                  LOCAL OPERATOR MODE for the app-shell CDK stack: synth, one-stack manifest check, the CDK creates the change set
                                  (`--method prepare-change-set`, not executed), the same table and Remove/Replace review, executes with no prompt
  first-build check|run ...       the Amplify first build by hand (amplify_first_build.py) under an AWS profile; see docs/account-pipeline.md
  plan --local [--profile P]      the read-only plan from a developer machine: the same checkout and account checks as local-apply

Safety, in this file and nowhere else:
  * parameter values and code keys are single-line and well formed before any call;
  * a stack in a failed or in-progress state stops the run;
  * a change set that would Remove or Replace anything not on `allowed-changes.json` is deleted unexecuted and the run stops;
  * progress is polled (never `aws cloudformation wait`), and a failed update fails the run with the first failure's cause;
  * nothing is retried. The workflow's concurrency group allows one run at a time.

A deployment repository (another organisation, a client account) uses the same file with its own config: `--config PATH`, optional
`--allowed PATH`. The config may set `root` (where templates and paths resolve; a template `papyrus:<path>` resolves in this repository),
`pipelineCheck`, `changeSetPrefix`; omit `templateBucketFrom` to pass templates inline; and per stack `enabled`/`reason`, `callerCredentials` (local-apply
only: no service role, CloudFormation acts with the operator's credentials, for a stack another deployer runs without one; see service_role()), parameters from the
environment (`fromEnv`; with `"keepPrevious": true` a later apply without the variable keeps the stack's stored value), another stack's output (`fromStackOutput`), a value read from the account (`fromDiscovery`, account_discovery.py)
or several of those joined with commas (`join`, for a CommaDelimitedList), `import` (adopt a hand-made resource by CloudFormation IMPORT, then
update, never replace) and `checks` (name servers of a zone against an expected file) and `when` (see below). A build script `papyrus:<path>` runs from
this repository (the procedure runner's image in a deployment account, PPY-31e4dd); an image build needs no `templateBucketFrom`. Nothing here changes for a config without them.

A stack may be held: `"hold": "<reason>"`. A held stack is planned (a pull request still prints its dry run, headed "HELD") but never created or changed:
`scope`, `changed` and `deploy` leave it out. Taking the line out of Git, in a reviewed pull request, is the go. The shared-tier stacks wait this way (PPY-daf673).

A stack may wait for DNS delegation: `"when": {"delegated": {"zone": "<domain>", "expectedFile": "<path relative to the config dir>"}}`. A
DNS-validated certificate cannot validate while the registrar still points at old name servers, and CloudFormation would wait for hours and
roll back. The stack is in scope only when the PUBLIC name-server answers for the zone (`dig +short NS`, through 1.1.1.1 then 8.8.8.8) equal,
as a lowercase set without trailing dots, the list in expectedFile[zone] (the file the nameservers check uses). Until then `scope`, `changed`,
`plan` and `deploy` skip the stack with a notice and a summary row ("waiting for delegation: ..."); that is not an error and does not change
the exit code. A stack that reads a `fromStackOutput` from a skipped stack that does not exist is skipped too ("needs <stack>").

Local operator mode (`local-apply`, `first-build`, `plan --local`) adds, before anything else: an account check (the caller identity must be the account in
PAPYRUS_AWS_ACCOUNT_ID or AWS_ACCOUNT_ID, and is the first AWS call), a fresh checkout (not behind or diverged from its upstream, no uncommitted infra
files; apply also refuses unpushed commits). The GitHub Actions mode does none of this and is unchanged.

Exit codes: 0 done or nothing to do, 1 an update failed, 2 a safety check refused.
Needs the AWS CLI. `plan` and `scope` need PyYAML only for templates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = Path(__file__).resolve().parent / "stacks.json"
ALLOWED_PATH = Path(__file__).resolve().parent / "allowed-changes.json"
PIPELINE_STACK = "papyrus-stack-pipeline"
PIPELINE_TEMPLATE = Path(__file__).resolve().parent / "papyrus-stack-pipeline.yaml"
ROLES_WORKFLOW = "role-stack-deploy"
ROLES_WORKFLOW_URL = "https://github.com/AnthusAI/Papyrus/actions/workflows/role-stack-deploy.yml"

CHANGE_SET_PREFIX = "papyrus-release-"
CODE_KEY = re.compile(r"^papyrus-monitoring/(router-|operator-|email-|agent-runtime-)?[0-9a-f]{64}\.zip$")
BUCKET = re.compile(r"^[a-z0-9][a-z0-9.-]{2,62}$")

# Stack states: where a change may start, and where it must not.
UPDATABLE = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE", "IMPORT_COMPLETE", "IMPORT_ROLLBACK_COMPLETE"}
FIRST_CREATE = {"REVIEW_IN_PROGRESS"}
SUCCESS = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "IMPORT_COMPLETE"}
INLINE_TEMPLATE_LIMIT = 51200  # bytes: the most `--template-body` accepts
NOT_STARTED = {"AVAILABLE", "UNAVAILABLE", "OBSOLETE"}


class Stop(Exception):
    """A safety check refused to go on. Nothing was executed."""


class Failed(Exception):
    """An update ran and failed, or could not be confirmed."""


class AwsError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------- pure checks


def validate_parameters(values: dict[str, str]) -> None:
    """Every value is one line of printable text; every code key has the exact shape build.py prints.

    A two-line key (a trailing newline from a pasted build log) broke a deploy on 2026-11-04.
    """
    for name, value in values.items():
        if not isinstance(value, str):
            raise Stop(f"parameter {name} is not a string")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise Stop(f"parameter {name} holds a newline or control character; every value must be one line")
        if value != value.strip():
            raise Stop(f"parameter {name} has leading or trailing whitespace")
        if name.endswith("CodeKey") and not CODE_KEY.match(value):
            raise Stop(f"parameter {name} is not a papyrus-monitoring/<kind>-<sha256>.zip key")


def classify_stack(stack: dict | None) -> tuple[str, str]:
    """('create' | 'update', status), or raise Stop for a failed, busy or unknown state."""
    if stack is None:
        return "create", "DOES_NOT_EXIST"
    status = stack["StackStatus"]
    if status in FIRST_CREATE:
        return "create", status
    if status in UPDATABLE:
        return "update", status
    if status.endswith("_IN_PROGRESS"):
        raise Stop(f"stack is {status}: another change is running; not starting a second")
    raise Stop(f"stack is {status} ({stack.get('StackStatusReason') or 'no reason given'}); a person must repair it before any deploy")


def kept_parameters(cfg: dict) -> frozenset[str]:
    """Names whose spec is {"fromEnv": NAME, "keepPrevious": true}: a value typed once (a NoEcho address) that a later apply need not retype."""
    return frozenset(n for n, spec in cfg.get("parameters", {}).items() if isinstance(spec, dict) and spec.get("keepPrevious"))


def parameter_plan(template_parameters: dict, current: dict[str, str] | None, overrides: dict[str, str], keep_previous: bool,
                   keep: frozenset[str] = frozenset()) -> list[dict]:
    """Parameters for CreateChangeSet. Overrides win; with `keep_previous` (or the name in `keep`), a parameter the stack already has stays at its value;
    anything else takes the template default. A required parameter with no value is an error, not a guess."""
    result = []
    for name, spec in template_parameters.items():
        if name in overrides:
            result.append({"ParameterKey": name, "ParameterValue": overrides[name]})
        elif (keep_previous or name in keep) and current is not None and name in current:
            result.append({"ParameterKey": name, "UsePreviousValue": True})
        elif "Default" in spec:
            continue
        else:
            raise Stop(f"parameter {name} has no default, no previous value and no configured value")
    unknown = sorted(set(overrides) - set(template_parameters))
    if unknown:
        raise Stop(f"configured parameters not in the template: {', '.join(unknown)}")
    return result


def _recreating_details(change: dict) -> list[dict]:
    """The details whose RequiresRecreation is anything but "Never" (a detail with no RequiresRecreation counts: unknown is not safe)."""
    return [d for d in change.get("Details", []) if d.get("Target", {}).get("RequiresRecreation") != "Never"]


def _describe_detail(detail: dict) -> str:
    target = detail.get("Target", {})
    cause = f" caused by {detail['CausingEntity']}" if detail.get("CausingEntity") else ""
    return f"{str(detail.get('Evaluation', 'unknown evaluation')).lower()} {target.get('Name', target.get('Attribute', '?'))} ({detail.get('ChangeSource', 'unknown source')}){cause}"


def benign_conditional(change: dict, resource_changes: dict[str, dict]) -> str | None:
    """For a Replacement "Conditional" change: the reason it is NOT a replacement, or None when it must be treated as one.

    CloudFormation reports a dependent property (Branch.AppId = GetAtt App.AppId) as Conditional/Dynamic whenever the resource it reads is modified,
    even when that attribute cannot change. It is benign only when EVERY detail that could recreate the resource is a Dynamic ResourceAttribute
    read of a resource that this change set modifies without replacing it, or does not touch at all. Anything else (a Static detail, a direct or
    parameter change, a replaced, removed, added or conditional causing resource, no details) stays a replacement."""
    triggering = _recreating_details(change)
    if not triggering:
        return None
    causes = []
    for detail in triggering:
        entity = str(detail.get("CausingEntity") or "")
        logical = entity.split(".", 1)[0]
        if detail.get("Evaluation") != "Dynamic" or detail.get("ChangeSource") != "ResourceAttribute" or not logical:
            return None
        other = resource_changes.get(logical)
        if other is not None and not (other.get("Replacement") == "False" and other.get("Action") == "Modify"):
            return None
        causes.append((entity, logical, other is not None))
    return "; ".join(f"dynamic {entity}; {logical} is not {'replaced' if modified else 'changed'}" for entity, logical, modified in causes)


def is_replacement(change: dict, resource_changes: dict[str, dict] | None = None) -> bool:
    """`resource_changes` maps logical id to ResourceChange for the whole change set; without it a Conditional is always a replacement."""
    if change.get("Replacement") == "True":
        return True
    if change.get("Replacement") == "Conditional":
        return benign_conditional(change, resource_changes or {}) is None
    if change.get("Action") == "Dynamic":
        return True
    return any(detail.get("Target", {}).get("RequiresRecreation") == "Always" for detail in change.get("Details", []))


def review_changes(stack: str, changes: list[dict], allowed: list[dict], importing: bool = False) -> tuple[list[str], list[str]]:
    """(violations, report lines). A violation is a Remove or a Replace not listed for this stack and logical id.
    For an IMPORT change set, anything whose Action is not Import is a violation (unless allowed-changes.json lists that Action)."""
    permitted = {(entry["stack"], entry["logicalId"], entry["change"]) for entry in allowed}
    resource_changes = {i["ResourceChange"]["LogicalResourceId"]: i["ResourceChange"] for i in changes if i.get("Type") == "Resource"}
    violations, lines = [], []
    for item in changes:
        if item.get("Type") != "Resource":
            continue
        change = item["ResourceChange"]
        logical, action = change["LogicalResourceId"], change["Action"]
        if importing:
            flag = ""
            if action != "Import":
                if (stack, logical, action) in permitted:
                    flag = f" ({action} allowed by allowed-changes.json)"
                else:
                    violations.append(f"{logical} ({change.get('ResourceType', '?')}) would be {action} by an IMPORT change set, which may only import")
                    flag = " (NOT ALLOWED)"
            lines.append(f"| {action} | `{logical}` | {change.get('ResourceType', '')} | {change.get('Replacement', '')}{flag} |")
            continue
        kinds = (["Remove"] if action == "Remove" else []) + (["Replace"] if is_replacement(change, resource_changes) else [])
        flag = ""
        if change.get("Replacement") == "Conditional" and "Replace" not in kinds:
            flag = f" ({benign_conditional(change, resource_changes)})"
        for kind in kinds:
            refusal = local_operator().protected_refusal(logical, change.get("ResourceType", ""), kind)
            if refusal:   # hard stop: no entry in allowed-changes.json lifts it
                violations.append(refusal)
                flag = " (NOT ALLOWED: protected resource)"
            elif (stack, logical, kind) in permitted:
                flag = f" ({kind} allowed by allowed-changes.json)"
            else:
                why = ""
                if kind == "Replace" and change.get("Replacement") == "Conditional":
                    triggers = _recreating_details(change)
                    why = f"; {', '.join(_describe_detail(d) for d in triggers)}" if triggers else "; no change details explain it"
                violations.append(f"{logical} ({change.get('ResourceType', '?')}) would be {'Removed' if kind == 'Remove' else 'Replaced'}{why}")
                flag = f" (NOT ALLOWED{why.replace('|', '/')})"
        lines.append(f"| {action} | `{logical}` | {change.get('ResourceType', '')} | {change.get('Replacement', '')}{flag} |")
    return violations, lines


def failure_cause(events: list[dict], known: set[str], stack: dict | None) -> str:
    """The earliest failed resource event not in `known` (the events before this execution) is the cause; later ones are usually the rollback."""
    failed = sorted((e for e in events if e["EventId"] not in known and e["ResourceStatus"].endswith("_FAILED") and e.get("ResourceStatusReason")),
                    key=lambda e: str(e["Timestamp"]))
    lines = [f"{e['LogicalResourceId']} {e['ResourceStatus']}: {e['ResourceStatusReason']}" for e in failed]
    if stack and stack.get("StackStatusReason"):
        lines.append(f"stack: {stack['StackStatusReason']}")
    return "\n".join(lines) or "no failure event found"


def validation_failures(events: list[dict]) -> list[str]:
    """Lines for the failed early validations in a change set's events (`describe-events --change-set-name`): which resource, which check, why.
    The change set's own status reason says only that a validation failed."""
    lines = []
    for event in events:
        failed = str(event.get("ValidationStatus", "")).upper() == "FAILED" or (event.get("ValidationName") and str(event.get("ValidationStatus", "")).upper() not in ("", "PASSED", "SUCCEEDED"))
        if not failed:
            continue
        where = event.get("LogicalResourceId") or event.get("ValidationPath") or "(no resource named)"
        lines.append(f"{where} ({event.get('ResourceType', 'unknown type')}): {event.get('ValidationName', 'validation')} failed: {event.get('ValidationStatusReason') or 'no reason given'}")
    return lines


EXISTENCE_HINT = ("A resource this template creates with a fixed name already exists outside the stack (usually a Retain resource left behind by a create that rolled back). "
                  "Look at it: if it is empty and nobody uses it, a person deletes it (this pipeline never deletes data), then re-run the release; if it holds data, import it into the stack instead.")


def changed_stacks(config: dict, files: list[str]) -> list[str]:
    names = []
    for stack in config["stacks"]:
        if not stack.get("enabled", True):
            continue
        if any(file == path or (path.endswith("/") and file.startswith(path)) for file in files for path in stack["paths"]):
            names.append(stack["name"])
    return names


def vendored_requirements(lock_text: str, vendored: tuple[str, ...]) -> list[str]:
    import tomllib

    dist_names = {"yaml": "pyyaml", "youtube_transcript_api": "youtube-transcript-api", "charset_normalizer": "charset-normalizer"}
    versions = {re.sub(r"[-_.]+", "-", p["name"]).lower(): p["version"] for p in tomllib.loads(lock_text)["package"]}
    lines = []
    for module in vendored:
        name = dist_names.get(module, module)
        if name not in versions:
            raise Stop(f"{name} is not in poetry.lock")
        lines.append(f"{name}=={versions[name]}")
    return lines


def _yaml_loader():
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    def tag(loader, suffix, node):
        name = suffix if suffix in ("Ref", "Condition") else f"Fn::{suffix}"
        if isinstance(node, yaml.ScalarNode):
            value = loader.construct_scalar(node)
            if suffix == "GetAtt":
                value = value.split(".", 1)
        elif isinstance(node, yaml.SequenceNode):
            value = loader.construct_sequence(node, deep=True)
        else:
            value = loader.construct_mapping(node, deep=True)
        return {name: value}

    Loader.add_multi_constructor("!", tag)
    return Loader


def parse_template(text: str) -> dict:
    import yaml

    return yaml.load(text, Loader=_yaml_loader())  # noqa: S506 - a SafeLoader subclass


def diff_templates(live: dict, new: dict) -> dict:
    """Resource and parameter differences between the live template and the one in the commit (read-only; replacement needs a real change set)."""
    old_r, new_r = live.get("Resources", {}), new.get("Resources", {})
    modified = {}
    for key in sorted(set(old_r) & set(new_r)):
        if json.dumps(old_r[key], sort_keys=True, default=str) != json.dumps(new_r[key], sort_keys=True, default=str):
            a, b = old_r[key].get("Properties", {}), new_r[key].get("Properties", {})
            modified[key] = sorted(k for k in set(a) | set(b) if json.dumps(a.get(k), sort_keys=True, default=str) != json.dumps(b.get(k), sort_keys=True, default=str)) or ["(non-property)"]
    old_p, new_p = live.get("Parameters", {}), new.get("Parameters", {})
    return {"added": sorted(set(new_r) - set(old_r)), "removed": sorted(set(old_r) - set(new_r)), "modified": modified,
            "parameters_added": sorted(set(new_p) - set(old_p)), "parameters_removed": sorted(set(old_p) - set(new_p))}


# What a parameter is, as CloudFormation checks a value against it. Description is left out: it is text for people, not part of the definition.
PARAMETER_DEFINITION = ("Type", "Default", "AllowedPattern", "AllowedValues", "MinLength", "MaxLength", "MinValue", "MaxValue", "NoEcho")
NO_ECHO_MASK = "****"   # what DescribeStacks shows for a NoEcho value; the stored value itself cannot be read


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _shown(value) -> str:
    return "(none)" if value is None else json.dumps(value, default=str)


def stored_changes(live_text: str, new_text: str, live_values: dict[str, str] | None, plan: list[dict]) -> tuple[list[str], list[str], list[str]]:
    """What executing a change set with no resource changes would still change in what the stack stores: (parameter changes, other template
    changes, parameter values that cannot be compared). Never prints a parameter value: a value that changes is named, not shown.

    PPY-9d5663: a change set can change no resource yet replace the stored template and parameters (a parameter's type migrated from an SSM name
    to the value itself). Deleting that change set as "nothing to deploy" left the old definition and value stored, and the next apply that kept the
    previous value failed the new definition."""
    live, new = parse_template(live_text) or {}, parse_template(new_text) or {}
    old_p, new_p = live.get("Parameters") or {}, new.get("Parameters") or {}
    parameters, template, unknown = [], [], []
    for name in sorted(set(old_p) | set(new_p)):
        if name not in old_p:
            parameters.append(f"parameter {name} is added")
        elif name not in new_p:
            parameters.append(f"parameter {name} is removed")
        else:
            parameters += [f"parameter {name}: {field} {_shown(old_p[name].get(field))} -> {_shown(new_p[name].get(field))}"
                           for field in PARAMETER_DEFINITION if not _same(old_p[name].get(field), new_p[name].get(field))]
    given = {p["ParameterKey"]: p for p in plan}
    for name in sorted(new_p):
        current = (live_values or {}).get(name)
        entry = given.get(name, {})
        if current is None or entry.get("UsePreviousValue"):
            continue
        value = entry.get("ParameterValue", new_p[name].get("Default"))
        if value is None:
            continue
        value = ",".join(map(str, value)) if isinstance(value, list) else str(value)
        if current == NO_ECHO_MASK:
            unknown.append(f"parameter {name}: NoEcho, so CloudFormation does not show the stored value to compare")
        elif value != current:
            parameters.append(f"parameter {name}: the stored value changes")
    template += [f"{key} changes" for key in sorted((set(live) | set(new)) - {"Parameters"}) if not _same(live.get(key), new.get(key))]
    if live_text != new_text and not template and not parameters:
        template.append("the template's text changes (comments, layout or parameter descriptions)")
    return parameters, template, unknown


# ------------------------------------------------------------------------------------------------------------------ AWS access


def bootstrap_hint(message: str) -> str:
    """A permission refusal on the service role or deploy role is fixed by changing the pipeline roles, which only the automatically checked workflow does."""
    if re.search(r"not authorized|AccessDenied|is not allowed to perform|UnauthorizedOperation", message, re.IGNORECASE):
        return (f"This looks like a permission the pipeline roles do not have. Roles are changed only by the {ROLES_WORKFLOW} workflow, after its automatic check "
                f"passes: {ROLES_WORKFLOW_URL}. Open its latest run on develop or main: if the check refused the change, fix the template or list the statements "
                f"it names in infra/pipeline/allowed-role-changes.json (an agent never works around a refusal). If it applied, re-run this workflow. If there is no run, the "
                f"template change has not been merged.")
    return ""


def pipeline_state(cloud, template_text: str) -> tuple[str, str]:
    """('same' | 'differs' | 'missing' | 'unreadable', detail). Compares the template in this checkout with the one deployed as papyrus-stack-pipeline."""
    try:
        deployed = cloud.get_template(PIPELINE_STACK)
    except AwsError as error:
        text = str(error)
        if "does not exist" in text:
            return "missing", "the papyrus-stack-pipeline stack does not exist in this account"
        if re.search(r"not authorized|AccessDenied", text, re.IGNORECASE):
            return "unreadable", "the role in use cannot read the papyrus-stack-pipeline stack (the role predates that permission)"
        raise
    if parse_template(deployed) == parse_template(template_text):
        return "same", "the deployed roles match infra/pipeline/papyrus-stack-pipeline.yaml"
    return "differs", "the deployed roles differ from infra/pipeline/papyrus-stack-pipeline.yaml in this checkout"


def pipeline_notice(ctx: "Context") -> str:
    """Say plainly, in the job summary, when the roles in the account are not the roles in the repository. Never fails the run for it."""
    if not ctx.check_pipeline or ctx.pipeline_said:
        return ctx.pipeline_said or "same"
    state, detail = pipeline_state(ctx.cloud, PIPELINE_TEMPLATE.read_text(encoding="utf-8"))
    ctx.pipeline_said = state
    if state != "same":
        ctx.write_summary(f"### The pipeline roles are out of date\n{detail[0].upper() + detail[1:]}. A permission added to the template since the last apply is not in the account, "
                          f"so a deploy can be refused for it. The {ROLES_WORKFLOW} workflow updates them once its automatic check passes: "
                          f"{ROLES_WORKFLOW_URL} (see infra/pipeline/README.md). Nothing is stopped for this.")
        ctx.out(f"::warning::The pipeline roles are out of date ({detail}). Read the {ROLES_WORKFLOW} run: {ROLES_WORKFLOW_URL}")
    return state


class AwsCli:
    """The only code that talks to AWS. Tests replace it with a fake that has the same methods."""

    def __init__(self, region: str, run=subprocess.run, sleeper=time.sleep, clock=time.monotonic):
        self.region, self._run, self.sleep, self.now = region, run, sleeper, clock

    def _aws(self, *args: str, parse: bool = True):
        done = self._run(["aws", *args, "--region", self.region, "--output", "json"], capture_output=True, text=True)
        if done.returncode != 0:
            raise AwsError((done.stderr or done.stdout).strip())
        return json.loads(done.stdout) if parse and done.stdout.strip() else done.stdout

    def account(self) -> str:
        return self._aws("sts", "get-caller-identity")["Account"]

    def describe_stack(self, name: str) -> dict | None:
        try:
            return self._aws("cloudformation", "describe-stacks", "--stack-name", name)["Stacks"][0]
        except AwsError as error:
            if "does not exist" in str(error):
                return None
            raise

    def get_template(self, name: str) -> str:
        body = self._aws("cloudformation", "get-template", "--stack-name", name, "--template-stage", "Original")["TemplateBody"]
        return body if isinstance(body, str) else json.dumps(body)

    def list_change_sets(self, name: str) -> list[dict]:
        return self._aws("cloudformation", "list-change-sets", "--stack-name", name)["Summaries"]

    def create_change_set(self, stack: str, name: str, kind: str, template_url: str | None, parameters: list[dict], capabilities: list[str], tags: dict, role_arn: str | None,
                          template_path: Path | None = None, resources: list[dict] | None = None) -> None:
        """`template_url` for a template uploaded to S3; `template_path` (and no URL) passes the file as `--template-body`. `resources` is for kind 'import'.
        `role_arn` None (a `callerCredentials` stack, local mode only) passes no service role: CloudFormation acts with the caller's credentials."""
        source = ["--template-body", f"file://{template_path}"] if template_path is not None else ["--template-url", template_url]
        args = ["cloudformation", "create-change-set", "--stack-name", stack, "--change-set-name", name, "--change-set-type", kind.upper(),
                *source, "--parameters", json.dumps(parameters), *(["--role-arn", role_arn] if role_arn else [])]
        if resources:
            args += ["--resources-to-import", json.dumps(resources)]
        if capabilities:
            args += ["--capabilities", *capabilities]
        if kind == "create" and tags:
            args += ["--tags", *(f"Key={k},Value={v}" for k, v in tags.items())]
        self._aws(*args)

    def describe_change_set(self, stack: str, name: str) -> dict:
        return self._aws("cloudformation", "describe-change-set", "--stack-name", stack, "--change-set-name", name)

    def change_set_events(self, stack: str, change_set_id: str) -> list[dict]:
        """The events of a change set, which is where a failed early validation says which resource it failed on. Must be read before the change set is deleted."""
        return self._aws("cloudformation", "describe-events", "--stack-name", stack, "--change-set-name", change_set_id)["OperationEvents"]

    def delete_change_set(self, stack: str, name: str) -> None:
        self._aws("cloudformation", "delete-change-set", "--stack-name", stack, "--change-set-name", name, parse=False)

    def execute_change_set(self, stack: str, name: str) -> None:
        self._aws("cloudformation", "execute-change-set", "--stack-name", stack, "--change-set-name", name, parse=False)

    def stack_events(self, name: str) -> list[dict]:
        return self._aws("cloudformation", "describe-stack-events", "--stack-name", name)["StackEvents"]

    def upload(self, path: Path, bucket: str, key: str) -> None:
        self._aws("s3", "cp", str(path), f"s3://{bucket}/{key}", "--only-show-errors", parse=False)

    def hosted_zones(self, dns_name: str) -> list[dict]:
        zones = self._aws("route53", "list-hosted-zones-by-name", "--dns-name", dns_name, "--max-items", "5")["HostedZones"]
        return [z for z in zones if z["Name"] == dns_name and not z.get("Config", {}).get("PrivateZone")]

    def zone_name_servers(self, zone_id: str) -> list[str]:
        return self._aws("route53", "get-hosted-zone", "--id", zone_id)["DelegationSet"]["NameServers"]

    def cloudfront_distributions(self) -> list[dict]:
        """Every CloudFront distribution in the account (read-only; CloudFront is global, so the region flag changes nothing)."""
        return self._aws("cloudfront", "list-distributions")["DistributionList"].get("Items") or []

    def cloudfront_tags(self, arn: str) -> dict[str, str]:
        return {t["Key"]: t["Value"] for t in self._aws("cloudfront", "list-tags-for-resource", "--resource", arn)["Tags"].get("Items") or []}

    def cognito_user_pools(self) -> list[dict]:
        return self._aws("cognito-idp", "list-user-pools", "--max-results", "60")["UserPools"]

    def cognito_user_pool_tags(self, pool_id: str) -> dict[str, str]:
        return self._aws("cognito-idp", "describe-user-pool", "--user-pool-id", pool_id)["UserPool"].get("UserPoolTags") or {}

    def appsync_apis(self) -> list[dict]:
        """Every AppSync API in the account and region, with its tags (read-only; the CLI follows the pages)."""
        return self._aws("appsync", "list-graphql-apis")["graphqlApis"]

    def ecr_repository(self, name: str) -> dict | None:
        """The ECR repository called `name`, or None when there is none (read-only)."""
        try:
            return self._aws("ecr", "describe-repositories", "--repository-names", name)["repositories"][0]
        except AwsError as error:
            if "RepositoryNotFoundException" in str(error):
                return None
            raise

    def budget(self, name: str) -> dict | None:
        """The budget called `name` in this account, or None when there is none (read-only)."""
        try:
            return self._aws("budgets", "describe-budget", "--account-id", self.account(), "--budget-name", name)["Budget"]
        except AwsError as error:
            if "NotFound" in str(error):
                return None
            raise


# ------------------------------------------------------------------------------------------------------------------ the deploy


class Context:
    def __init__(self, cloud, config: dict, allowed: list[dict], run_tag: str, root: Path = ROOT, runner=subprocess.run, out=print,
                 summary: Path | None = None, check_pipeline: bool = False, change_set_timeout: float = 600, execute_timeout: float = 3000, poll: float = 10, start_grace: float = 180,
                 config_dir: Path | None = None, env=None, resolver=None, show=None, role_arn: str | None = None):
        self.cloud, self.config, self.allowed, self.run_tag, self.root, self.runner, self.out = cloud, config, allowed, run_tag, root, runner, out
        self.config_dir = config_dir if config_dir is not None else root
        self.env = os.environ if env is None else env
        # resolver(zone) -> list of public name servers; late-bound so a test can replace public_name_servers or pass its own.
        self.resolver = resolver if resolver is not None else (lambda zone: public_name_servers(zone))
        self.dns_answers: dict[str, list[str]] = {}
        self.failed_checks: list[str] = []
        self.summary, self.check_pipeline, self.pipeline_said = summary, check_pipeline, None
        self.change_set_timeout, self.execute_timeout, self.poll, self.start_grace = change_set_timeout, execute_timeout, poll, start_grace
        # Local-operator mode (local_operator.py): `show(stack, change_set, changes)` prints the change set after every safety check and before
        # every execute (nothing is asked); `role_arn` replaces the service role the config names. Both None (the GitHub Actions mode) changes nothing.
        self.show, self.role_arn = show, role_arn

    @property
    def prefix(self) -> str:
        return self.config.get("changeSetPrefix", CHANGE_SET_PREFIX)

    @property
    def inline(self) -> bool:
        """No `templateBucketFrom`: templates are passed with --template-body and nothing goes to S3."""
        return "templateBucketFrom" not in self.config

    def write_summary(self, text: str) -> None:
        self.out(text)
        if self.summary:
            with open(self.summary, "a", encoding="utf-8") as handle:
                handle.write(text + "\n")


def param_map(stack: dict | None) -> dict[str, str] | None:
    return None if stack is None else {p["ParameterKey"]: p.get("ParameterValue", "") for p in stack.get("Parameters", [])}


def template_bucket(ctx: Context) -> str:
    source = ctx.config["templateBucketFrom"]
    stack = ctx.cloud.describe_stack(source["stack"])
    value = (param_map(stack) or {}).get(source["parameter"], "")
    if stack is None:
        # A new account has no papyrus-monitoring yet. The CDK bootstrap bucket has a fixed name, so the first stack can still be created.
        value = f"cdk-hnb659fds-assets-{ctx.cloud.account()}-{ctx.cloud.region}"
    if not BUCKET.match(value):
        raise Stop(f"cannot read a bucket name from {source['stack']} parameter {source['parameter']}")
    return value


def lookup_parameters(ctx: Context, cfg: dict) -> dict[str, str]:
    values = {}
    for name, spec in cfg.get("lookups", {}).items():
        zones = ctx.cloud.hosted_zones(spec["hostedZone"].rstrip(".") + ".")
        if len(zones) != 1:
            raise Stop(f"expected exactly one public hosted zone for {spec['hostedZone']}, found {len(zones)}")
        values[name] = zones[0]["Id"].removeprefix("/hostedzone/")
    return values


def build_script(ctx: Context, script: str) -> tuple[Path, Path]:
    """(script, working directory). `papyrus:<path>` is a build script of this (the Papyrus) repository, run from it, as a deployment repository's
    config names the procedure runner's image build; any other path resolves under the config's root."""
    if script.startswith("papyrus:"):
        return ROOT / script.removeprefix("papyrus:"), ROOT
    return ctx.root / script, ctx.root


def build_keys(ctx: Context, cfg: dict, bucket: str | None) -> dict[str, str]:
    """Run build.py for each configured zip (it asserts the account and uploads by content hash) and read back the printed key. An image build
    pushes to ECR itself and prints the image URI as its key, so it needs no bucket; a zip build does."""
    keys = {}
    for build in cfg.get("builds", []):
        if build.get("kind") != "image" and bucket is None:
            raise Stop(f"{cfg['name']} has a zip build ({build['parameter']}), which needs templateBucketFrom in the config")
        upload = [] if build.get("kind") == "image" else ["--upload", bucket]
        script, cwd = build_script(ctx, build["script"])
        done = ctx.runner([sys.executable, str(script), *build.get("args", []), *upload], capture_output=True, text=True, cwd=cwd)
        if done.returncode != 0:
            raise Failed(f"build for {build['parameter']} failed: {(done.stderr or done.stdout).strip()[-1500:]}")
        found = [line.split(None, 1)[1] for line in done.stdout.splitlines() if line.startswith("CodeKey ")]
        if len(found) != 1:
            raise Failed(f"build for {build['parameter']} printed {len(found)} CodeKey lines")
        keys[build["parameter"]] = found[0]
    return keys


def delete_own_stale_change_sets(ctx: Context, stack: str) -> None:
    for item in ctx.cloud.list_change_sets(stack):
        name = item["ChangeSetName"]
        if name.startswith(ctx.prefix):
            if item.get("ExecutionStatus") in NOT_STARTED:
                ctx.cloud.delete_change_set(stack, name)
                ctx.out(f"deleted our own unexecuted change set {name}")
        else:
            ctx.out(f"leaving change set {name} alone: it is not ours ({item.get('Status')}, {item.get('ExecutionStatus')})")


def wait_for_change_set(ctx: Context, stack: str, name: str) -> dict:
    deadline = ctx.cloud.now() + ctx.change_set_timeout
    while True:
        described = ctx.cloud.describe_change_set(stack, name)
        if described["Status"] in ("CREATE_COMPLETE", "FAILED"):
            return described
        if ctx.cloud.now() > deadline:
            raise Failed(f"change set {name} was still {described['Status']} after {ctx.change_set_timeout:.0f}s")
        ctx.cloud.sleep(ctx.poll)


def wait_for_execution(ctx: Context, stack: str, name: str, known: set[str]) -> None:
    """Poll until the stack leaves progress. Success needs a success status AND evidence that this execution ran, so a state left over
    from an earlier deploy can never read as done (the CLI waiter returned at once on 2026-11-04)."""
    begin = ctx.cloud.now()
    deadline = begin + ctx.execute_timeout
    seen_progress = False
    while True:
        current = ctx.cloud.describe_stack(stack)
        try:
            change = ctx.cloud.describe_change_set(stack, name)
        except AwsError as error:
            # CloudFormation removes the change set of a first create once it runs; it existed before the execute, so its absence is proof this execution ran.
            if "ChangeSetNotFound" not in str(error):
                raise
            change, seen_progress = {}, True
        status, execution = (current or {}).get("StackStatus", "GONE"), change.get("ExecutionStatus", "")
        if status.endswith("_IN_PROGRESS") and status != "REVIEW_IN_PROGRESS" or execution == "EXECUTE_IN_PROGRESS":
            seen_progress = True
        finished = execution in ("EXECUTE_COMPLETE", "EXECUTE_FAILED")
        if status.endswith("_IN_PROGRESS") is False and status != "GONE" and (seen_progress or finished):
            if status in SUCCESS and execution != "EXECUTE_FAILED":
                return
            raise Failed(f"stack {stack} ended {status}\n{failure_cause(ctx.cloud.stack_events(stack), known, current)}")
        now = ctx.cloud.now()
        if not seen_progress and now - begin > ctx.start_grace:
            raise Failed(f"stack {stack} never started the change set ({status}, {execution}) after {ctx.start_grace:.0f}s; not retrying")
        if now > deadline:
            raise Failed(f"stack {stack} still {status} after {ctx.execute_timeout:.0f}s; not retrying, a person must look")
        ctx.cloud.sleep(ctx.poll)


def template_file(ctx: Context, cfg: dict) -> Path:
    """`template` resolves under the config's root; `papyrus:<path>` resolves in this (the Papyrus) repository."""
    value = cfg["template"]
    return ROOT / value.removeprefix("papyrus:") if value.startswith("papyrus:") else ctx.root / value


def resolve_parameters(ctx: Context, cfg: dict, strict: bool) -> tuple[dict[str, str], list[str]]:
    """Configured parameter values: a string, {"fromEnv": NAME} (add "keepPrevious": true to keep the stack's stored value when the variable is unset), {"fromStackOutput": {"stack", "output", "default"?}}
    (with a "default" a missing stack or output yields the default instead of a Stop: a fresh account whose source stack is not deployed yet), {"fromDiscovery": {...}},
    or {"join": [<string, fromStackOutput or fromDiscovery>, ...]}, the elements' values joined with commas (a CommaDelimitedList parameter).
    strict (deploy): an unset or empty variable, a missing stack or output is a Stop. Not strict (plan): it becomes a note and the parameter is left out."""
    values, notes = {}, []
    for name, spec in cfg.get("parameters", {}).items():
        if isinstance(spec, dict) and "fromEnv" in spec:
            var = spec["fromEnv"]
            value = ctx.env.get(var, "")
            if not value and spec.get("keepPrevious"):
                # A value typed once and kept: the live stack already holds it, so the change set says UsePreviousValue (see parameter_plan).
                held = param_map(ctx.cloud.describe_stack(cfg["name"]))
                if held is not None and name in held:
                    if not strict:
                        notes.append(f"parameter `{name}`: `{var}` is unset, so the stack keeps its previous value")
                    continue
                reason = f"parameter {name} comes from the environment variable {var}, which is unset or empty, and the stack does not hold a value to keep: type it once"
                if strict:
                    raise Stop(reason)
                notes.append(reason.replace(f"parameter {name} comes", f"parameter `{name}` comes"))
                continue
            if not value:
                if strict:
                    raise Stop(f"parameter {name} comes from the environment variable {var}, which is unset or empty")
                notes.append(f"parameter `{name}`: environment variable `{var}` is unset")
                continue
            values[name] = value
        elif isinstance(spec, dict) and "join" in spec:
            # One comma-separated value from several sources, in order (a CommaDelimitedList parameter): the papyrus-monitoring stack's seven
            # ApiId outputs become the runner's NewsroomApiIds. An element that is not known yet leaves the whole parameter out, with its note.
            parts = [resolve_source(ctx, name, item, strict, notes) for item in join_items(name, spec)]
            if all(part is not None for part in parts):
                values[name] = ",".join(parts)
        else:
            value = resolve_source(ctx, name, spec, strict, notes)
            if value is not None:
                values[name] = value
    return values, notes


def join_items(name: str, spec: dict) -> list:
    """The elements of a {"join": [...]} parameter: a non-empty list of strings, fromStackOutput or fromDiscovery sources (never fromEnv or join)."""
    items = spec["join"]
    if set(spec) != {"join"} or not isinstance(items, list) or not items:
        raise Stop(f"parameter {name}: `join` takes a non-empty list and nothing beside it")
    for item in items:
        if not (isinstance(item, str) or (isinstance(item, dict) and len(item) == 1 and next(iter(item)) in ("fromStackOutput", "fromDiscovery"))):
            raise Stop(f"parameter {name}: each element of `join` is a string, {{\"fromStackOutput\": {{...}}}} or {{\"fromDiscovery\": {{...}}}}")
    return items


def stack_output_sources(spec) -> list[str]:
    """The stacks whose outputs a parameter spec reads: its own fromStackOutput, or those of its `join` elements."""
    specs = spec["join"] if isinstance(spec, dict) and isinstance(spec.get("join"), list) else [spec]
    return [s["fromStackOutput"]["stack"] for s in specs if isinstance(s, dict) and "fromStackOutput" in s]


def resolve_source(ctx: Context, name: str, spec, strict: bool, notes: list[str]) -> str | None:
    """One value from a string, another stack's output or a discovery. None (with a note) when plan cannot know it yet; a Stop when deploy cannot."""
    if isinstance(spec, dict) and "fromStackOutput" in spec:
        source = spec["fromStackOutput"]
        stack = ctx.cloud.describe_stack(source["stack"])
        if stack is None and "default" in source:
            return str(source["default"])   # the source does not exist yet (a fresh account): use the stated default
        if stack is None:
            if strict:
                raise Stop(f"parameter {name} comes from stack {source['stack']}, which does not exist")
            notes.append(f"parameter `{name}`: stack `{source['stack']}` does not exist yet, so output `{source['output']}` is not known")
            return None
        found = [o["OutputValue"] for o in stack.get("Outputs", []) if o.get("OutputKey") == source["output"]]
        if not found and "default" in source:
            return str(source["default"])
        if not found:
            if strict:
                raise Stop(f"parameter {name} comes from output {source['output']} of stack {source['stack']}, which has no such output")
            notes.append(f"parameter `{name}`: stack `{source['stack']}` has no output `{source['output']}`")
            return None
        return found[0]
    if isinstance(spec, dict) and "fromDiscovery" in spec:
        # A value read from the account at run time (account_discovery.py): a zone id, the product's distribution ids, a site's API id. Never written in Git.
        discovery = account_discovery()
        try:
            found = discovery.discover(ctx.cloud, spec["fromDiscovery"])
        except discovery.DiscoveryError as error:
            raise Stop(f"parameter {name}: {error}")
        return ",".join(found) if isinstance(found, list) else found
    if isinstance(spec, str):
        return spec
    raise Stop(f"parameter {name} must be a string, {{\"fromEnv\": NAME}}, {{\"fromStackOutput\": {{...}}}}, {{\"fromDiscovery\": {{...}}}} or {{\"join\": [...]}}")


def find_import(ctx: Context, imp: dict) -> str | None:
    """Read-only lookup of the hand-made resource to adopt: its CloudFormation identifier, or None when there is none."""
    lookup = imp["lookup"]
    kind = lookup["kind"]
    if kind == "hostedZoneByName":
        zones = ctx.cloud.hosted_zones(lookup["name"].rstrip(".") + ".")
        if len(zones) > 1:
            raise Stop(f"expected at most one public hosted zone for {lookup['name']}, found {len(zones)}")
        return zones[0]["Id"].removeprefix("/hostedzone/") if zones else None
    if kind == "ecrRepositoryByName":
        return lookup["name"] if ctx.cloud.ecr_repository(lookup["name"]) else None
    if kind == "budgetByName":
        return lookup["name"] if ctx.cloud.budget(lookup["name"]) else None
    raise Stop(f"unknown import lookup kind {kind}")


def import_resources(imp: dict, identifier: str) -> list[dict]:
    return [{"ResourceType": imp["resourceType"], "LogicalResourceId": imp["logicalId"], "ResourceIdentifier": {imp["identifierKey"]: identifier}}]


def normalise_hosts(hosts) -> set[str]:
    return {str(h).strip().lower().rstrip(".") for h in hosts}


def nameserver_check(ctx: Context, check: dict) -> tuple[bool | None, str]:
    """(True | False | None for the zone not existing, message). Compares the zone's delegation set with expectedFile[zone]."""
    zone = check["zone"]
    zones = ctx.cloud.hosted_zones(zone.rstrip(".") + ".")
    if not zones:
        return None, f"zone {zone} does not exist"
    if len(zones) > 1:
        return False, f"expected exactly one public hosted zone for {zone}, found {len(zones)}"
    live = normalise_hosts(ctx.cloud.zone_name_servers(zones[0]["Id"].removeprefix("/hostedzone/")))
    expected = normalise_hosts(load_json(ctx.config_dir / check["expectedFile"]).get(zone, []))
    if live == expected:
        return True, f"name servers of {zone} match"
    return False, f"name servers of {zone} differ: live {sorted(live)}, expected {sorted(expected)}"


class Answers(list):
    """The public name servers found for a zone (sorted, lowercase, no trailing dot); `note` says why there are none, when that is known."""

    def __init__(self, items=(), note: str = ""):
        super().__init__(items)
        self.note = note


def public_name_servers(zone: str, run=subprocess.run) -> Answers:
    """NS answers for `zone` from public resolvers: 1.1.1.1 first, then 8.8.8.8 when that gives nothing. [] when neither does or dig is missing."""
    for server in ("1.1.1.1", "8.8.8.8"):
        try:
            done = run(["dig", "+short", "NS", zone.rstrip("."), f"@{server}"], capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            return Answers(note="dig is not installed")
        except subprocess.TimeoutExpired:
            continue
        if done.returncode != 0:
            continue
        hosts = normalise_hosts(line for line in (done.stdout or "").splitlines() if line.strip() and not line.lstrip().startswith(";"))
        if hosts:
            return Answers(sorted(hosts))
    return Answers()


def expected_name_servers(ctx: Context, spec: dict) -> list[str]:
    zone = spec["zone"]
    expected = sorted(normalise_hosts(load_json(ctx.config_dir / spec["expectedFile"]).get(zone, [])))
    if not expected:
        raise Stop(f"{spec['expectedFile']} lists no name servers for {zone}")
    return expected


def zone_answers(ctx: Context, zone: str) -> list[str]:
    if zone not in ctx.dns_answers:
        ctx.dns_answers[zone] = ctx.resolver(zone)
    return ctx.dns_answers[zone]


def delegation_state(ctx: Context, spec: dict) -> tuple[bool, str, list[str]]:
    """(delegated, message, public answers). Delegated only when the public answers equal the expected set exactly: a mix of old and new does not count."""
    expected = expected_name_servers(ctx, spec)
    answers = zone_answers(ctx, spec["zone"])
    note = getattr(answers, "note", "")
    if answers and normalise_hosts(answers) == set(expected):
        return True, f"name servers of {spec['zone']} are delegated", list(answers)
    return False, f"waiting for delegation: public NS answers are {sorted(normalise_hosts(answers))} (expected {expected})" + (f"; {note}" if note else ""), list(answers)


def skip_reason(ctx: Context, cfg: dict, dependents: bool = True) -> str | None:
    """Why this stack is out of scope right now (None when it is in): its own delegation gate, or a `fromStackOutput` source that the gate
    skips and that does not exist yet. `dependents` needs ctx.cloud (the source's existence is read from AWS)."""
    when = cfg.get("when")
    if when:
        ok, message, _ = delegation_state(ctx, when["delegated"])
        if not ok:
            return message
    if dependents and ctx.cloud is not None:
        by_name = {s["name"]: s for s in ctx.config["stacks"]}
        for spec in cfg.get("parameters", {}).values():
            for source in stack_output_sources(spec):
                if source in by_name and skip_reason(ctx, by_name[source]) is not None and ctx.cloud.describe_stack(source) is None:
                    return f"needs {source}"
    return None


def in_scope(ctx: Context, stacks: list[dict], dependents: bool = True) -> list[dict]:
    """The stacks that are not waiting for something; each skipped one gets a notice line and a summary row. Never an error."""
    kept = []
    for cfg in stacks:
        reason = skip_reason(ctx, cfg, dependents)
        if reason is None:
            kept.append(cfg)
            continue
        ctx.out(f"::notice::{cfg['name']} skipped: {reason}")
        ctx.write_summary(f"| {cfg['name']} | skipped | {reason} |")
    return kept


def run_checks(ctx: Context, cfg: dict) -> None:
    """After a deploy: a failed check fails the run."""
    for check in cfg.get("checks", []):
        if check["kind"] != "nameservers":
            raise Stop(f"unknown check kind {check['kind']}")
        ok, message = nameserver_check(ctx, check)
        if ok is not True:
            ctx.write_summary(f"### {cfg['name']}: check FAILED\n{message}")
            raise Failed(f"check nameservers failed for {cfg['name']}: {message}")
        ctx.write_summary(f"{cfg['name']}: check passed: {message}")


def import_template_text(text: str) -> str:
    """CloudFormation refuses an IMPORT change set that adds Outputs ("you cannot modify or add [Outputs]"). The import template is the
    template without its top-level Outputs section; the follow-up UPDATE change set carries the whole template (found on 2026-11-11 by
    previewing the Humorus zone import)."""
    return re.sub(r"(?ms)^Outputs:.*?(?=^[A-Za-z]|\Z)", "", text).rstrip() + "\n"


def service_role(ctx: Context, cfg: dict) -> str | None:
    """The CloudFormation service role a change set runs with: `--role-arn`, else the config's `serviceRoleName` in this account.

    None for a stack with `"callerCredentials": true`: no role is passed, so CloudFormation acts with the operator's own credentials. That is for a
    stack another deployer already runs without a service role (a site's edge stack, which its Amplify build updates with `papyrus-infra deploy-edge`):
    a role passed once stays associated with the stack and every later update, that deployer's too, would run as it. Local operator mode only, where a
    person reads and types back every change set; the GitHub Actions mode refuses it, and so does `--role-arn` beside it."""
    if cfg.get("callerCredentials"):
        if ctx.show is None:
            raise Stop(f"stack {cfg['name']} runs with the caller's credentials (callerCredentials), which only local-apply allows")
        if ctx.role_arn:
            raise Stop(f"stack {cfg['name']} runs with the caller's credentials (callerCredentials); --role-arn would associate a service role with it")
        return None
    return ctx.role_arn or f"arn:aws:iam::{ctx.cloud.account()}:role/{cfg.get('serviceRoleName', ctx.config['serviceRoleName'])}"


def run_change_set(ctx: Context, cfg: dict, stack: dict | None, kind: str, text: str, overrides: dict[str, str], bucket: str | None, suffix: str = "",
                   resources: list[dict] | None = None) -> str:
    """One change set, from creating it to watching its execution. kind: 'create' | 'update' | 'import'."""
    cloud, name = ctx.cloud, cfg["name"]
    template_path = template_file(ctx, cfg)
    if kind == "import" and import_template_text(text) != text.rstrip() + "\n":
        scratch = Path(tempfile.mkdtemp(prefix="stack-deploy-import-"))
        template_path = scratch / template_path.name
        template_path.write_text(import_template_text(text), encoding="utf-8")
    plan = parameter_plan(parse_template(text).get("Parameters", {}), param_map(stack), overrides, cfg.get("keepPrevious", False),
                          kept_parameters(cfg))
    validate_parameters({p["ParameterKey"]: p["ParameterValue"] for p in plan if "ParameterValue" in p})

    change_set = (f"{ctx.prefix}{ctx.run_tag}"[:128 - len(suffix)]) + suffix
    role = service_role(ctx, cfg)
    if ctx.inline:
        cloud.create_change_set(name, change_set, kind, None, plan, cfg.get("capabilities", []), cfg.get("tags", {}), role, template_path=template_path,
                                **({"resources": resources} if resources else {}))
    else:
        key = f"papyrus-monitoring/templates/{name}-{hashlib.sha256(text.encode()).hexdigest()[:16]}.yaml"
        cloud.upload(template_path, bucket, key)
        cloud.create_change_set(name, change_set, kind, f"https://{bucket}.s3.{cloud.region}.amazonaws.com/{key}", plan, cfg.get("capabilities", []), cfg.get("tags", {}), role,
                                **({"resources": resources} if resources else {}))
    described = wait_for_change_set(ctx, name, change_set)
    reason = described.get("StatusReason", "")
    nothing = described["Status"] == "FAILED" and ("didn't contain changes" in reason or "No updates are to be performed" in reason)
    if stack is not None and kind == "update" and (nothing or (described["Status"] == "CREATE_COMPLETE" and not described.get("Changes"))):
        # No resource changes. That is "nothing to deploy" only when the stored template and parameters are the same too (PPY-9d5663).
        return no_resource_changes(ctx, name, change_set, described, nothing, stored_changes(cloud.get_template(name), text, param_map(stack), plan))
    if described["Status"] == "FAILED":
        detail = []
        if not nothing:
            # Early validation says only "validation failed" in the reason; the events say which resource. Read them before the change set goes.
            try:
                detail = validation_failures(cloud.change_set_events(name, described.get("ChangeSetId") or change_set))
            except (AwsError, KeyError) as error:
                detail = [f"(the change set's validation events could not be read: {error})"]
        cloud.delete_change_set(name, change_set)
        if nothing:
            ctx.write_summary(f"### {name}\nNothing to deploy: the template and parameters match the live stack.")
            if ctx.show is not None:
                ctx.out(f"{name}: no changes (change set deleted)")
            return "unchanged"
        hints = [EXISTENCE_HINT] if "ResourceExistenceCheck" in reason + " ".join(detail) else []
        message = "\n".join([f"change set failed to create: {reason}", *detail, *hints])
        raise Failed(message)   # main() puts the message in the job summary and the annotation

    return gate_and_execute(ctx, name, change_set, described, importing=kind == "import")


def no_resource_changes(ctx: Context, name: str, change_set: str, described: dict, refused: bool, changes: tuple[list[str], list[str], list[str]]) -> str:
    """An update whose change set changes no resource (PPY-9d5663). CloudFormation either refuses it ("didn't contain changes", `refused`) or
    creates it with an empty Changes list. Which one it does is CloudFormation's choice: the Humorus budget's parameter-type migration was refused
    on 2026-12-11 although its template differed, and a comment-only edit of the pipeline roles was created empty (run 42066386724).

      * Nothing differs from the stored template and parameters: nothing to deploy, the change set is deleted (as before).
      * Created, and the stored template or parameters differ: it is shown for what it is and goes through the same gate as any change set
        (the printed table in local-apply; the normal checks in the pipeline), then executes, so the new template and parameters are stored.
      * Refused, and a parameter's definition or stored value differs: STOP. The stack still holds the old definition and value, and a later apply
        that keeps the previous value would send the old value under the new definition. Never reported as "nothing to deploy".
      * Refused, and only other template text differs (comments, descriptions): nothing to deploy, saying that the stack keeps its older text."""
    cloud = ctx.cloud
    parameters, template, unknown = changes
    if not refused and (parameters or template or unknown):
        listed = "\n".join(f"- {line}" for line in parameters + template + unknown)
        note = f"No resource changes; the stored template and parameters change:\n{listed}"
        return gate_and_execute(ctx, name, change_set, described, note=note)
    cloud.delete_change_set(name, change_set)
    if refused and parameters:
        listed = "\n".join(f"- {line}" for line in parameters + template)
        ctx.write_summary(f"### {name}: STOPPED, nothing executed\nCloudFormation refused the change set (\"{described.get('StatusReason', '')}\") because no resource "
                          f"changes, but the stored template and parameters differ from this template:\n{listed}\n\n"
                          "The stack still holds its old template and parameters, so this is not \"nothing to deploy\".")
        raise Stop(f"{name}: no resource changes, but the stored template and parameters differ and CloudFormation refused to store them "
                   f"({'; '.join(parameters + template)}). The stack keeps its old definition and value; a later apply that keeps the previous value "
                   "would send the old value under the new definition")
    if template and refused:
        ctx.write_summary(f"### {name}\nNothing to deploy: no resource or parameter changes. CloudFormation did not store this template's other differences "
                          f"({'; '.join(template)}), so the stack keeps its older text.")
    else:
        ctx.write_summary(f"### {name}\nNothing to deploy: the template and parameters match the live stack.")
    if ctx.show is not None:
        ctx.out(f"{name}: no changes (change set deleted)")
    return "unchanged"


def gate_and_execute(ctx: Context, name: str, change_set: str, described: dict, importing: bool = False, note: str = "") -> str:
    """What happens to a created change set, in one place for every deploy path (a stack template, the app-shell CDK stack): the Remove/Replace
    review (a violation deletes the change set unexecuted and stops), the printed table in local mode, then execute and watch.
    `note` says what an empty table cannot: what else the change set changes (the stored template and parameters); it is printed with the table."""
    cloud = ctx.cloud
    violations, lines = review_changes(name, described.get("Changes", []), ctx.allowed, importing=importing)
    table = "| Action | Logical id | Type | Replacement |\n| --- | --- | --- | --- |\n" + "\n".join(lines)
    if note:
        table = f"{note}\n\n{table}"
        if ctx.show is not None:
            ctx.out(f"\n{name}: {note}")
    if violations:
        cloud.delete_change_set(name, change_set)
        ctx.write_summary(f"### {name}: STOPPED, nothing executed\n{table}\n\n" + "\n".join(f"- {v}" for v in violations) +
                          "\n\nTo go ahead on purpose, add the entry to `infra/pipeline/allowed-changes.json` in a reviewed pull request, release, and remove it afterwards.")
        raise Stop("; ".join(violations))

    if ctx.show is not None:
        # Every check above has already passed; the table goes to the run log and the change set executes.
        ctx.show(name, change_set, described.get("Changes", []))
    ctx.write_summary(f"### {name}: {'importing' if importing else 'executing'}\n{table}")
    try:
        known = {e["EventId"] for e in cloud.stack_events(name)}
    except AwsError:
        known = set()
    cloud.execute_change_set(name, change_set)
    wait_for_execution(ctx, name, change_set, known)
    ctx.write_summary(f"{name}: {'imported' if importing else 'done'}.")
    return "deployed"


def deploy_stack(ctx: Context, cfg: dict) -> str:
    result = deploy_changes(ctx, cfg)
    run_checks(ctx, cfg)
    return result


def deploy_changes(ctx: Context, cfg: dict) -> str:
    cloud, name = ctx.cloud, cfg["name"]
    pipeline_notice(ctx)
    stack = cloud.describe_stack(name)
    kind, status = classify_stack(stack)
    ctx.out(f"{name}: {status}, will {kind}")
    if stack is not None:
        delete_own_stale_change_sets(ctx, name)
    bucket = None if ctx.inline else template_bucket(ctx)

    overrides, _ = resolve_parameters(ctx, cfg, strict=True)
    overrides.update(lookup_parameters(ctx, cfg))
    if cfg.get("builds"):
        overrides.update(build_keys(ctx, cfg, bucket))
    if not ctx.inline:
        source = ctx.config["templateBucketFrom"]
        if stack is None and cfg["name"] == source["stack"]:
            overrides[source["parameter"]] = bucket  # the first create takes the bucket from the bootstrap name; later runs keep the live value
    validate_parameters(overrides)

    text = template_file(ctx, cfg).read_text(encoding="utf-8")
    if ctx.inline and len(text.encode("utf-8")) >= INLINE_TEMPLATE_LIMIT:
        raise Stop(f"template of {name} is {len(text.encode('utf-8'))} bytes; an inline template must be under {INLINE_TEMPLATE_LIMIT}")

    imp = cfg.get("import")
    # A stack left in REVIEW_IN_PROGRESS by an earlier change set that failed to create is still a stack that does not exist yet: import, never create.
    identifier = find_import(ctx, imp) if imp and (stack is None or status in FIRST_CREATE) else None
    if identifier is not None:
        ctx.out(f"{name}: the existing {imp['resourceType']} {identifier} will be imported, not replaced")
        run_change_set(ctx, cfg, None, "import", text, overrides, bucket, suffix="-import", resources=import_resources(imp, identifier))
        # The import adopts the resource as it is; the normal update now applies the template's properties, with the usual Remove/Replace safety.
        stack = cloud.describe_stack(name)
        kind, status = classify_stack(stack)
        ctx.out(f"{name}: {status}, will {kind}")
        return run_change_set(ctx, cfg, stack, kind, text, overrides, bucket)
    return run_change_set(ctx, cfg, stack, kind, text, overrides, bucket)


# ------------------------------------------------------------------------------------------------------- the app shell, by hand


CDK_VERSION = "2.1146.0"   # the CDK CLI the app-shell workflow and infra/amplify-app-shell pin; a test keeps the three equal


def manifest_checker():
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import check_cdk_manifest  # noqa: PLC0415

    return check_cdk_manifest


def discard_change_set(ctx: Context, stack: str, change_set: str) -> None:
    """Best effort: remove our own unexecuted change set after a CDK run that did not finish. A change set CDK never created is not an error."""
    try:
        ctx.cloud.delete_change_set(stack, change_set)
        ctx.out(f"deleted our unexecuted change set {change_set}")
    except AwsError:
        pass


def app_shell_local(ctx: Context, stack_name: str, site: str, out_dir: Path, cwd: Path | None = None, part: str = "shell") -> str:
    """The app-shell CDK stack, deployed from a local checkout through a CloudFormation change set that is shown and executed.
    `part="chat"` deploys the site's private chat data stack (`papyrus-infra synth --part chat`) through the same gate instead.

    The caller has already done the local preflight (account, fresh checkout). Order: synthesize with `papyrus-infra synth` (no AWS), refuse any
    assembly that is not exactly the one expected stack, let the CDK publish its assets and create the change set WITHOUT executing it
    (`--method prepare-change-set`), then the same gate as every other stack (gate_and_execute: Remove/Replace review, printed table, execute, watch).
    """
    if ctx.show is None:
        raise Stop("the app-shell deploy runs only in local-operator mode (Context.show is not set)")
    cloud, run = ctx.cloud, ctx.runner
    synth = run(["npx", "papyrus-infra", "synth", "--site", site, *(["--part", "chat"] if part == "chat" else []), "--out", str(out_dir)], cwd=cwd)
    if synth.returncode != 0:
        raise Stop(f"papyrus-infra synth failed (exit {synth.returncode}); nothing was deployed")
    problem = manifest_checker().check(out_dir, stack_name)
    if problem:
        raise Stop(problem)
    stack = cloud.describe_stack(stack_name)
    kind, status = classify_stack(stack)
    ctx.out(f"{stack_name}: {status}, will {kind}")
    if stack is not None:
        delete_own_stale_change_sets(ctx, stack_name)
    change_set = f"{ctx.prefix}{ctx.run_tag}"[:128]
    # --method prepare-change-set: publish the assets, create the change set, stop. The CDK never executes it, and `--require-approval never` is safe here
    # only because nothing executes until the Remove/Replace review below has passed.
    created = run(["npx", "--yes", f"aws-cdk@{CDK_VERSION}", "deploy", "--all", "--app", str(out_dir), "--method", "prepare-change-set",
                   "--change-set-name", change_set, "--require-approval", "never", "--no-notices"], cwd=cwd)
    if created.returncode != 0:
        discard_change_set(ctx, stack_name, change_set)
        raise Failed(f"cdk deploy --method prepare-change-set failed (exit {created.returncode}); nothing was executed")
    try:
        described = wait_for_change_set(ctx, stack_name, change_set)
    except AwsError as error:
        if "ChangeSetNotFound" not in str(error):
            raise
        ctx.out(f"{stack_name}: no changes (the CDK created no change set)")
        return "unchanged"
    if described["Status"] == "FAILED":
        reason = described.get("StatusReason", "")
        cloud.delete_change_set(stack_name, change_set)
        if "didn't contain changes" in reason or "No updates are to be performed" in reason:
            ctx.out(f"{stack_name}: no changes (change set deleted)")
            return "unchanged"
        raise Failed(f"change set failed to create: {reason}")
    result = gate_and_execute(ctx, stack_name, change_set, described)
    finished = cloud.describe_stack(stack_name) or {}
    names = sorted(o["OutputKey"] for o in finished.get("Outputs", []))
    ctx.out(f"{stack_name}: outputs (names only, never values): {', '.join(names) or 'none'}")
    return result


# ------------------------------------------------------------------------------------------------------------------- dry run


def plan_stack(ctx: Context, cfg: dict) -> None:
    """Read-only. Never builds, uploads or creates anything; says what it cannot know."""
    cloud, name = ctx.cloud, cfg["name"]
    pipeline_notice(ctx)
    stack = cloud.describe_stack(name)
    lines = [f"### {name}"]
    if held_reason(cfg):
        lines.append(f"**HELD: a release will not create or change this stack.** {held_reason(cfg)} The dry run below is what it would do once the hold is taken out of `infra/pipeline/stacks.json`.")
    try:
        kind, status = classify_stack(stack)
        lines.append(f"Stack state: {status} (a release would {kind})")
    except Stop as stop:
        lines.append(f"**A release would STOP here:** {stop}")
        kind = "blocked"
    text = template_file(ctx, cfg).read_text(encoding="utf-8")
    new = parse_template(text)
    resolved, notes = resolve_parameters(ctx, cfg, strict=False)
    permitted = {(e["stack"], e["logicalId"], e["change"]) for e in ctx.allowed}
    if kind == "blocked":
        pass
    elif stack is not None and kind != "create":
        live_template = parse_template(cloud.get_template(name))
        diff = diff_templates(live_template, new)
        lines.append(f"Resources added: {len(diff['added'])}, removed: {len(diff['removed'])}, modified: {len(diff['modified'])}")
        for logical in diff["added"]:
            lines.append(f"- add `{logical}`")
        for logical in diff["removed"]:
            allowed = (name, logical, "Remove") in permitted
            protected = local_operator().protected_refusal(logical, str(live_template.get("Resources", {}).get(logical, {}).get("Type", "")), "Remove")
            lines.append(f"- remove `{logical}`" + (" **(would STOP the release: a protected resource, which allowed-changes.json cannot allow)**" if protected else
                                                 " (allowed by allowed-changes.json)" if allowed else " **(would STOP the release: not on allowed-changes.json)**"))
        for logical, props in diff["modified"].items():
            lines.append(f"- modify `{logical}`: {', '.join(props)}")
        lines += [f"- new parameter `{p}`" for p in diff["parameters_added"]] + [f"- parameter `{p}` removed from the template" for p in diff["parameters_removed"]]
        if cfg.get("builds"):
            lines.append("Code: the zips are built on the release, not here; a changed zip modifies its function. Which changes replace a resource is only known from the release's change set, which stops on any Replace not on the list.")
        current = param_map(stack) or {}
        literals = {**resolved, **lookup_parameters(ctx, cfg)}
        lines += [f"- parameter `{k}` would change" for k, v in literals.items() if current.get(k) != v]
    else:
        count = len(new.get("Resources", {}))
        lines.append(f"A release would create this stack with {count} resources.")
        imp = cfg.get("import")
        if imp and stack is None:
            found = find_import(ctx, imp)
            lines.append(f"A release would IMPORT the existing {imp['resourceType']} (read-only lookup found it), then update it from the template." if found is not None
                         else "A release would CREATE (no existing resource found).")
    lines += [f"- {note}" for note in notes]
    for check in cfg.get("checks", []):
        if check["kind"] != "nameservers":
            raise Stop(f"unknown check kind {check['kind']}")
        ok, message = nameserver_check(ctx, check)
        if ok is None:
            lines.append(f"Check nameservers {check['zone']}: skipped ({message})")
        else:
            lines.append(f"Check nameservers {check['zone']}: {'PASS' if ok else '**FAIL**'}: {message}")
            if not ok:
                ctx.failed_checks.append(f"{cfg['name']}: {message}")
    ctx.write_summary("\n".join(lines))


# -------------------------------------------------------------------------------------------------------------------- command line


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def held_reason(cfg: dict) -> str:
    """The reason a stack is held ("" when it is not): planned, never deployed."""
    return str(cfg.get("hold", "")).strip()


def selected(config: dict, names: list[str] | None, group: str | None = None, include_held: bool = False) -> list[dict]:
    """Enabled stacks, in config order. `group` (None = every group) limits them to one `group` (a stack's default is "default");
    a stack named explicitly must belong to that group. A held stack is left out unless `include_held` (the dry run)."""
    chosen = [s for s in config["stacks"] if not names or s["name"] in names]
    if names and len(chosen) != len(set(names)):
        raise Stop(f"unknown stack in {names}")
    if group is not None:
        outside = [s["name"] for s in chosen if s.get("group", "default") != group]
        if names and outside:
            raise Stop(f"stack {', '.join(outside)} is not in group {group}")
        chosen = [s for s in chosen if s.get("group", "default") == group]
    return [s for s in chosen if s.get("enabled", True) and (include_held or not held_reason(s))]


def changed_stack(ctx: Context, cfg: dict) -> tuple[bool, str]:
    """Read-only: does the live stack differ from Git and the config? A missing stack counts as changed. NoEcho values (shown as ****)
    cannot be compared and are ignored; a parameter that cannot be resolved here (an unset fromEnv) counts as unchanged."""
    name = cfg["name"]
    stack = ctx.cloud.describe_stack(name)
    if stack is None:
        return True, "stack does not exist"
    reasons = []
    live = ctx.cloud.get_template(name).replace("\r\n", "\n")
    if live != template_file(ctx, cfg).read_text(encoding="utf-8").replace("\r\n", "\n"):
        reasons.append("template differs")
    current = param_map(stack) or {}
    resolved, _ = resolve_parameters(ctx, cfg, strict=False)
    for key, value in resolved.items():
        if current.get(key, "") != "****" and current.get(key) != value:
            reasons.append(f"parameter {key} differs")
    return bool(reasons), ", ".join(reasons) or "same as Git and the config"


def validate_when(name: str, when) -> None:
    if not isinstance(when, dict) or set(when) != {"delegated"}:
        raise Stop(f"stack {name}: `when` must be {{\"delegated\": {{\"zone\": ..., \"expectedFile\": ...}}}}")
    spec = when["delegated"]
    if not isinstance(spec, dict) or set(spec) != {"zone", "expectedFile"}:
        raise Stop(f"stack {name}: `when.delegated` must have exactly the keys zone and expectedFile")
    for key in ("zone", "expectedFile"):
        if not isinstance(spec[key], str) or not spec[key].strip():
            raise Stop(f"stack {name}: `when.delegated.{key}` must be a non-empty string")


def config_zones(config: dict) -> list[tuple[str, str]]:
    """(zone, expectedFile) for each distinct zone named by a `when.delegated` or a nameservers check, in config order (disabled stacks included)."""
    found: dict[str, str] = {}
    for stack in config["stacks"]:
        specs = ([stack["when"]["delegated"]] if "when" in stack else []) + [c for c in stack.get("checks", []) if c.get("kind") == "nameservers"]
        for spec in specs:
            found.setdefault(spec["zone"], spec["expectedFile"])
    return list(found.items())


def delegation_command(ctx: Context) -> int:
    """No AWS: ask the public resolvers about each zone. Always exits 0; the answer is in the output."""
    lines, states = [], {}
    for zone, expected_file in config_zones(ctx.config):
        try:
            ok, _, answers = delegation_state(ctx, {"zone": zone, "expectedFile": expected_file})
        except (Stop, OSError, ValueError):
            ok, answers = False, list(zone_answers(ctx, zone))
        states[zone] = ok
        note = getattr(ctx.dns_answers.get(zone), "note", "")
        lines.append(f"{zone}: {'delegated' if ok else 'waiting'} (public answers {sorted(normalise_hosts(answers))})" + (f" [{note}]" if note else ""))
    print("\n".join(lines) or "no zones in the config")
    github_output("delegated", "true" if all(states.values()) else "false")
    github_output("zones", ",".join(states))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and states:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("**Delegation:** " + "; ".join(f"`{z}` {'delegated' if ok else 'waiting'}" for z, ok in states.items()) + "\n")
    return 0


def validate_config(config: dict) -> None:
    """Config rules that only the optional keys have; a config without them passes untouched."""
    seen = set()
    all_names = {stack["name"] for stack in config["stacks"]}
    for stack in config["stacks"]:
        if not stack.get("enabled", True) and not str(stack.get("reason", "")).strip():
            raise Stop(f"stack {stack['name']} is disabled and needs a non-empty reason")
        if "hold" in stack and not (isinstance(stack["hold"], str) and stack["hold"].strip()):
            raise Stop(f"stack {stack['name']} has a `hold` that is not a non-empty reason")
        if "when" in stack:
            validate_when(stack["name"], stack["when"])
        if "callerCredentials" in stack and (stack["callerCredentials"] is not True or "serviceRoleName" in stack):
            raise Stop(f"stack {stack['name']}: callerCredentials is true or absent, and a stack with it names no serviceRoleName")
        for pname, spec in stack.get("parameters", {}).items():
            # A source stack in this config must come earlier; a stack outside the config (deployed by another workflow, e.g. the app shell)
            # is only read.
            if isinstance(spec, dict) and "join" in spec:
                join_items(pname, spec)
            for source in stack_output_sources(spec):
                if source in all_names and source not in seen:
                    raise Stop(f"parameter {pname} of {stack['name']} reads the output of {source}, which must come earlier in the config")
        seen.add(stack["name"])


def load_config(path: Path) -> tuple[dict, Path]:
    """(config, root). `root` is relative to the config file's directory; absent means the Papyrus repository."""
    config = load_json(path)
    validate_config(config)
    root = (path.parent / config["root"]).resolve() if config.get("root") else ROOT
    return config, root


def github_output(key: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"{key}={value}\n")


def account_discovery():
    """The discovery code (account_discovery.py), imported on first use. It reads the account and writes nothing."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import account_discovery as module  # noqa: PLC0415

    return module


def local_operator():
    """The local-operator interaction layer, imported on first use so the GitHub Actions mode never loads it. It does not import this file."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import local_operator as module  # noqa: PLC0415

    return module


def local_preflight(lo, cloud, config_path: Path, root: Path, command: str, action: str | None = None) -> str | None:
    """Everything a local run checks before it creates anything. Order: the account (the first AWS call), then the
    checkout. Returns the short sha of the deployment checkout (None for a first-build `check`, which reads only)."""
    lo.assert_account(cloud)
    if command == "first-build" and action == "check":
        return None
    infra = ["infra"]
    if config_path.is_relative_to(root):
        infra.append(str(config_path.relative_to(root)))
    if command == "app-shell-local":
        infra += ["package.json", "package-lock.json"]    # they pin the papyrus-infra and CDK versions that synthesize what is deployed
    sha = lo.check_checkout(root, infra, allow_ahead=command == "plan")
    if ROOT.resolve() != root.resolve():
        # `papyrus:` templates come from the Papyrus checkout that holds this script: it must be a clean git checkout too (ideally a release tag).
        if not lo.is_git_checkout(ROOT):
            raise lo.Refused(f"{ROOT} (the Papyrus checkout the templates come from) is not a git checkout")
        dirty = lo.dirty_files(ROOT, ["infra/account", "infra/pipeline", "infra/amplify-app-shell"] if command == "app-shell-local" else ["infra/account", "infra/pipeline"])
        if dirty:
            raise lo.Refused("uncommitted changes in the Papyrus checkout's templates or pipeline: " + ", ".join(dirty))
    return sha


def first_build_command(args, config: dict, root: Path) -> int:
    """`first-build check|run` is amplify_first_build.py under the operator's profile, with no GitHub environment and no watcher."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import amplify_first_build as first_build  # noqa: PLC0415

    forwarded = [args.action, "--stack-name", args.stack_name, "--branch", args.branch, "--region", config["region"]]
    if args.action == "run":
        commit = args.commit_id
        if not commit:
            commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        forwarded += ["--commit-id", commit]
        if args.timeout_minutes is not None:
            forwarded += ["--timeout-minutes", str(args.timeout_minutes)]
        if args.retry_failed:
            forwarded.append("--retry-failed")
    return first_build.main(forwarded)


def app_shell_local_command(args, root: Path) -> int:
    """`app-shell-local`: the preflight of local-apply, then app_shell_local(). `root` is the deployment checkout (the working directory)."""
    site = Path(args.site)
    site_path = site if site.is_absolute() else root / site
    try:
        region = args.region or (json.loads(site_path.read_text(encoding="utf-8")).get("aws") or {}).get("region") or "us-east-1"
    except (OSError, ValueError) as error:
        print(f"::error::STOPPED, nothing executed: cannot read the site file {site_path}: {error}")
        return 2
    if args.profile:
        os.environ["AWS_PROFILE"] = args.profile
    cloud = AwsCli(region)
    lo = local_operator()
    try:
        short_sha = local_preflight(lo, cloud, site_path, root, "app-shell-local")
    except lo.Refused as refused:
        print(f"::error::STOPPED, nothing executed: {refused}")
        return 2
    allowed_path = args.allowed or ALLOWED_PATH
    ctx = Context(cloud, {"region": region, "stacks": []}, load_json(allowed_path)["allowed"], lo.run_tag(short_sha), root=root, show=lo.show_and_record)
    scratch = None if args.out else Path(tempfile.mkdtemp(prefix="app-shell-cdk-out-"))
    out_dir = Path(args.out).resolve() if args.out else scratch
    try:
        app_shell_local(ctx, args.stack_name, str(site), out_dir, cwd=root, part=args.part)
    except Stop as stop:
        print(f"::error::STOPPED, nothing executed: {stop}")
        return 2
    except (Failed, AwsError) as failure:
        print(f"::error::DEPLOY FAILED: {failure}")
        hint = bootstrap_hint(str(failure))
        if hint:
            print(f"::error::{hint}")
        return 1
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", type=Path, default=CONFIG_PATH, help="stacks config (default infra/pipeline/stacks.json)")
    common.add_argument("--allowed", type=Path, default=None, help="allowed-changes.json (default: next to the config file)")
    scope = sub.add_parser("scope", parents=[common])
    scope.add_argument("--base", required=True)
    scope.add_argument("--head", required=True)
    scope.add_argument("--plan", action="store_true", help="the dry run's scope: stacks on hold are included (they are planned, never deployed)")
    sub.add_parser("requirements", parents=[common])
    sub.add_parser("pipeline-check", parents=[common])
    sub.add_parser("delegation", parents=[common])
    for command in ("plan", "deploy", "local-apply"):
        p = sub.add_parser(command, parents=[common])
        p.add_argument("--stack", action="append")
        p.add_argument("--group", default="default")
        if command != "deploy":
            p.add_argument("--profile", help="AWS CLI profile (an SSO profile); AWS_PROFILE works too")
        if command == "plan":
            p.add_argument("--local", action="store_true", help="local operator mode: check the account and that the checkout is current")
        if command == "local-apply":
            p.add_argument("--role-arn", help="the CloudFormation service role for every selected stack (default: serviceRoleName from the config, in this account)")
    fb = sub.add_parser("first-build", parents=[common], help="run or check the Amplify first build by hand")
    fb.add_argument("action", choices=["check", "run"])
    fb.add_argument("--profile", help="AWS CLI profile (an SSO profile); AWS_PROFILE works too")
    fb.add_argument("--stack-name", required=True, help="the app-shell stack; its output CmsAppId is the Amplify app")
    fb.add_argument("--branch", default="main")
    fb.add_argument("--commit-id", help="run only: the commit Amplify builds (default: HEAD of this checkout, which must be pushed)")
    fb.add_argument("--timeout-minutes", type=float, default=None)
    fb.add_argument("--retry-failed", action="store_true")
    sub.add_parser("changed", parents=[common]).add_argument("--group", default="default")
    shell = sub.add_parser("app-shell-local", help="deploy the app-shell CDK stack by hand: change set shown, then executed")
    shell.add_argument("--site", required=True, help="the site's own site.json, relative to the deployment checkout (the working directory)")
    shell.add_argument("--stack-name", required=True, help="the one CloudFormation stack name the synth must produce (the same as the app-shell workflow's stack-name)")
    shell.add_argument("--profile", help="AWS CLI profile (an SSO profile); AWS_PROFILE works too")
    shell.add_argument("--region", help="default: aws.region of the site file, then us-east-1")
    shell.add_argument("--allowed", type=Path, default=None, help="allowed-changes.json (default: the one next to this script)")
    shell.add_argument("--out", help="keep the synthesized cloud assembly here (default: a temporary directory that is removed)")
    shell.add_argument("--part", choices=["shell", "chat"], default="shell", help="chat: the site's private chat data stack (its chat block's stack name) instead of the app shell")
    args = parser.parse_args(argv)
    if args.command == "app-shell-local":
        return app_shell_local_command(args, Path.cwd().resolve())
    config_path = args.config.resolve()
    try:
        config, root = load_config(config_path)
    except Stop as stop:
        print(f"::error::STOPPED, nothing executed: {stop}")
        return 2
    enabled = [s for s in config["stacks"] if s.get("enabled", True) and (not held_reason(s) or getattr(args, "plan", False))]

    if args.command == "scope":
        done = subprocess.run(["git", "-C", str(root), "diff", "--name-only", "--relative", args.base, args.head], capture_output=True, text=True)
        # A base git cannot resolve (first run, force push) means every stack is in scope; the live comparison then decides.
        names = [s["name"] for s in enabled] if done.returncode != 0 else changed_stacks(config, done.stdout.split())
        try:
            gate = Context(None, config, [], "scope", root=root, config_dir=config_path.parent)   # no cloud: only a stack's own delegation gate applies
            names = [s["name"] for s in in_scope(gate, [s for s in enabled if s["name"] in names], dependents=False)]
        except Stop as stop:
            print(f"::error::STOPPED, nothing executed: {stop}")
            return 2
        # The default group deploys with the monitoring role; every other group has roles of its own, so the workflow reads one list per group.
        by_name = {s["name"]: s for s in enabled}
        shared = [n for n in names if by_name[n].get("group", "default") == "shared"]
        others = [n for n in names if n not in shared]
        github_output("stacks", ",".join(others))
        github_output("shared_stacks", ",".join(shared))
        github_output("deploy", "true" if names else "false")
        print(f"stacks in scope: {others or 'none'}; shared stacks in scope: {shared or 'none'}")
        return 0
    if args.command == "requirements":
        sys.path.insert(0, str(ROOT / "infra" / "monitoring"))
        import build  # noqa: PLC0415

        print("\n".join(vendored_requirements((ROOT / "poetry.lock").read_text(encoding="utf-8"), build.VENDORED)))
        return 0

    if args.command == "delegation":
        return delegation_command(Context(None, config, [], "delegation", root=root, config_dir=config_path.parent))

    local = args.command in ("local-apply", "first-build") or getattr(args, "local", False)
    if getattr(args, "profile", None):
        os.environ["AWS_PROFILE"] = args.profile
    cloud = AwsCli(config["region"])
    show, short_sha = None, None
    if local:
        lo = local_operator()
        try:
            short_sha = local_preflight(lo, cloud, config_path, root, args.command, getattr(args, "action", None))
        except lo.Refused as refused:
            print(f"::error::STOPPED, nothing executed: {refused}")
            return 2
        if args.command == "first-build":
            return first_build_command(args, config, root)
        if args.command == "local-apply":
            show = lo.show_and_record
    else:
        expected = os.environ.get("AWS_ACCOUNT_ID", "")
        if not expected or cloud.account() != expected:
            print("refusing: the caller account is not the AWS_ACCOUNT_ID variable", file=sys.stderr)
            return 2
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    tag = lo.run_tag(short_sha) if local else f"{os.environ.get('GITHUB_SHA', 'local')[:12]}-{os.environ.get('GITHUB_RUN_ID', '0')}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
    allowed_path = args.allowed or (config_path.parent / "allowed-changes.json")
    ctx = Context(cloud, config, load_json(allowed_path)["allowed"], tag, root=root, summary=Path(summary) if summary else None,
                  check_pipeline=config.get("pipelineCheck", True), config_dir=config_path.parent, show=show, role_arn=getattr(args, "role_arn", None))
    if args.command == "pipeline-check":
        state, detail = pipeline_state(cloud, PIPELINE_TEMPLATE.read_text(encoding="utf-8"))
        print(f"{state}: {detail}")
        return 0 if state == "same" else 1
    try:
        if args.command == "changed":
            flags = []
            for cfg in in_scope(ctx, selected(config, None, args.group)):
                differs, why = changed_stack(ctx, cfg)
                flags.append(differs)
                print(f"{cfg['name']}: {'changed' if differs else 'unchanged'} ({why})")
            github_output("changed", "true" if any(flags) else "false")
            return 0
        for cfg in in_scope(ctx, selected(config, args.stack, args.group, include_held=args.command == "plan")):
            (plan_stack if args.command == "plan" else deploy_stack)(ctx, cfg)   # deploy and local-apply: the same code, local-apply with ctx.show
        if ctx.failed_checks:
            print("::error::CHECK FAILED: " + "; ".join(ctx.failed_checks))
            return 1
    except Stop as stop:
        print(f"::error::STOPPED, nothing executed: {stop}")
        return 2
    except (Failed, AwsError) as failure:
        print(f"::error::DEPLOY FAILED: {failure}")
        hint = bootstrap_hint(str(failure))
        ctx.write_summary(f"### DEPLOY FAILED\n```\n{failure}\n```" + (f"\n**{hint}**" if hint else ""))
        if hint:
            print(f"::error::{hint}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
