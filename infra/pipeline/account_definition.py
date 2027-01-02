"""An account as one checked-in definition (epic PPY-0758a1, slice PPY-29a172).

`infra/account.yaml` in a deployment repository is the whole setup of that customer's AWS account: the execution policies and boundary, the account
roles, the CDK bootstrap with its parameters, the budget, CloudTrail and SES, and the order between them. This module is the code behind
`papyrus system account plan | apply | write-stacks-file`:

  load / validate   the schema and the rules (no value shaped like an email, a 12-digit account id, an ARN or a key; no unknown key; `needs` is an
                    acyclic graph and an output a stack reads names the stack it comes from). Offline.
  resolve           every parameter of every stack: written in the definition, derived from another stack's output, discovered from the account
                    (account_discovery.py), or a secret the stack keeps. The template is the one the definition names.
  plan              READ-ONLY. For each stack, the definition against the live stack: "no changes", or the stack, the field and the kind of drift.
                    No change set is created and nothing is asked.
  render            the engine's own config (infra/stacks.json) for the stacks applied through the CloudFormation service role, so there is one
                    source and nobody edits that file.

Nothing here writes to AWS. `cloud` is stack_deploy.AwsCli (or a fake with the same read methods): describe_stack, get_template, account and the
discovery reads. stack_deploy is imported by name, as local_operator is, so this file works as a script helper and from the tests.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import account_discovery  # noqa: E402
import stack_deploy  # noqa: E402

PAPYRUS_ROOT = HERE.parents[1]
CDK_TEMPLATE_DIR = "infra/account/cdk-bootstrap"
DEFAULT_DEFINITION = "infra/account.yaml"

TOP_KEYS = {"account", "versions", "inputs", "protect", "stacks"}
ACCOUNT_KEYS = {"prefix", "brandId", "region", "aws"}
AWS_KEYS = {"profile", "ssoSession"}
SECRET_INPUT_KEYS = {"secret", "prompt", "validate", "keep", "env"}
STACK_KEYS = {"id", "name", "kind", "template", "identity", "needs", "parameters", "capabilities", "summary"}
KINDS = {"cdk-bootstrap"}
IDENTITIES = {"operator", "serviceRole"}
VALIDATORS = {"email"}
ID = re.compile(r"^[a-z][a-z0-9-]*$")
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,127}$")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
REFERENCE = re.compile(r"^\$[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z][A-Za-z0-9_-]*)?$")
HIDDEN = "****"   # what CloudFormation shows for a NoEcho parameter

SECRET_SHAPES = {
    "an email address": re.compile(r"[^\s@,]+@[^\s@,]+\.[A-Za-z]{2,}"),
    "a 12-digit account id": re.compile(r"(?<!\d)\d{12}(?!\d)"),
    "an ARN": re.compile(r"\barn:aws[a-z-]*:"),
    "a key": re.compile(r"(\b(AKIA|ASIA|AIza)[0-9A-Za-z_-]{12,}\b)|(-----BEGIN)|(^(?=[A-Za-z0-9+/_=-]*\d)(?=[A-Za-z0-9+/_=-]*[A-Za-z])[A-Za-z0-9+/_=-]{40,}$)"),
}


class DefinitionError(Exception):
    """The definition is not valid. Nothing was read from the account."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


# ------------------------------------------------------------------------------------------------------------------------ load, validate


def load(path: Path) -> dict:
    import yaml

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise DefinitionError([f"cannot read {path}: {error.strerror}"])
    except yaml.YAMLError as error:
        raise DefinitionError([f"{path} is not valid YAML: {error}"])
    if not isinstance(data, dict):
        raise DefinitionError([f"{path} must be a mapping"])
    validate(data)
    return data


def _strings(node, where=""):
    if isinstance(node, str):
        yield where, node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{where}.{key}" if where else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _strings(value, f"{where}[{index}]")


def secret_shape_problems(definition: dict) -> list[str]:
    """A secret, an email, an account id, an ARN or a key written in the definition. The value is never repeated in the message."""
    problems = []
    for where, text in _strings(definition):
        for token in re.split(r"[\s,]+", text):
            for shape, pattern in SECRET_SHAPES.items():
                if token and pattern.search(token):
                    problems.append(f"{where}: a value shaped like {shape} is not allowed in the definition (discover it, derive it, or make it a secret input)")
                    break
    return problems


def _unknown(where: str, node: dict, allowed: set[str]) -> list[str]:
    return [f"{where}: unknown key {key!r}" for key in sorted(set(node) - allowed, key=str)]


def _parameter_value_ok(value) -> bool:
    if isinstance(value, bool) or isinstance(value, (str, int)):
        return True
    return isinstance(value, list) and bool(value) and all(isinstance(item, str) and item for item in value)


def stack_name(definition: dict, stack: dict) -> str:
    if stack.get("name"):
        return stack["name"]
    if stack.get("kind") == "cdk-bootstrap":
        return "CDKToolkit"
    return f"{definition['account']['prefix']}-{stack['id']}"


def validate(definition: dict) -> None:
    """Every rule that needs no account. Raises DefinitionError with all the problems at once."""
    problems = _unknown("definition", definition, TOP_KEYS)
    problems += secret_shape_problems(definition)
    account = definition.get("account")
    if not isinstance(account, dict):
        problems.append("account: required (prefix, brandId, region, aws)")
        account = {}
    problems += _unknown("account", account, ACCOUNT_KEYS)
    for key in ("prefix", "brandId", "region"):
        if not isinstance(account.get(key), str) or not account.get(key):
            problems.append(f"account.{key}: required, a string")
    aws = account.get("aws")
    if not isinstance(aws, dict) or not isinstance(aws.get("profile"), str):
        problems.append("account.aws.profile: required, the name of the AWS profile (a name, never an account id)")
    else:
        problems += _unknown("account.aws", aws, AWS_KEYS)
    versions = definition.get("versions")
    if not isinstance(versions, dict) or set(versions) != {"papyrus", "cdk"} or not all(isinstance(v, str) and SEMVER.match(v) for v in versions.values()):
        problems.append("versions: required, exactly papyrus and cdk, each x.y.z (the definition pins both)")
    names = {"prefix", "brandId", "region", "protect"}
    inputs = definition.get("inputs") or {}
    if not isinstance(inputs, dict):
        problems.append("inputs: must be a mapping")
        inputs = {}
    for name, spec in inputs.items():
        if not re.match(r"^[a-z][A-Za-z0-9]*$", str(name)):
            problems.append(f"inputs.{name}: the name must be letters and digits, starting with a lower-case letter")
        if name in names:
            problems.append(f"inputs.{name}: the name is reserved")
        if not isinstance(spec, dict):
            problems.append(f"inputs.{name}: must be a mapping")
        elif "discover" in spec:
            try:
                account_discovery.validate_spec(spec)
            except account_discovery.DiscoveryError as error:
                problems.append(f"inputs.{name}: {error}")
        elif spec.get("secret") is True:
            problems += _unknown(f"inputs.{name}", spec, SECRET_INPUT_KEYS)
            if not isinstance(spec.get("prompt"), str) or not spec["prompt"].strip():
                problems.append(f"inputs.{name}.prompt: a secret input needs the prompt the CLI shows")
            if "validate" in spec and spec["validate"] not in VALIDATORS:
                problems.append(f"inputs.{name}.validate: one of {', '.join(sorted(VALIDATORS))}")
            if spec.get("keep") and not re.match(r"^[A-Z][A-Z0-9_]*$", str(spec.get("env", ""))):
                problems.append(f"inputs.{name}.env: a kept secret names the environment variable the engine reads (CAPITALS_AND_UNDERSCORES), the value is never written")
        else:
            problems.append(f"inputs.{name}: either {{discover: ...}} or {{secret: true, prompt: ...}}")
    protect = definition.get("protect") or {}
    if not isinstance(protect, dict) or not all(isinstance(v, list) and all(isinstance(i, str) for i in v) for v in protect.values()):
        problems.append("protect: a mapping of names to lists of strings")
    stacks = definition.get("stacks")
    if not isinstance(stacks, list) or not stacks:
        problems.append("stacks: required, a list")
        stacks = []
    ids = [s.get("id") for s in stacks if isinstance(s, dict)]
    for stack in stacks:
        if not isinstance(stack, dict):
            problems.append("stacks: every entry is a mapping")
            continue
        sid = stack.get("id")
        where = f"stacks[{sid}]"
        problems += _unknown(where, stack, STACK_KEYS)
        if not isinstance(sid, str) or not ID.match(sid):
            problems.append(f"{where}: id must be lower-case words joined by hyphens")
        elif ids.count(sid) > 1:
            problems.append(f"{where}: duplicate id")
        if sid in names or sid in inputs:
            problems.append(f"{where}: the id is reserved or the name of an input")
        if stack.get("kind") is not None and stack["kind"] not in KINDS:
            problems.append(f"{where}.kind: only {', '.join(sorted(KINDS))}")
        if stack.get("kind") == "cdk-bootstrap":
            if "template" in stack:
                problems.append(f"{where}: a cdk-bootstrap stack uses the vendored template of versions.cdk; remove template")
        elif not isinstance(stack.get("template"), str) or not stack["template"].startswith("papyrus:"):
            problems.append(f"{where}.template: required, papyrus:<path of a template in the Papyrus release>")
        if stack.get("identity") not in IDENTITIES:
            problems.append(f"{where}.identity: one of {', '.join(sorted(IDENTITIES))} (who applies it: the person, or the CloudFormation service role)")
        if "name" in stack and not NAME.match(str(stack["name"])):
            problems.append(f"{where}.name: not a stack name")
        needs = stack.get("needs") or []
        if not isinstance(needs, list) or any(n not in ids for n in needs):
            problems.append(f"{where}.needs: must list stack ids of this definition")
        parameters = stack.get("parameters") or {}
        if not isinstance(parameters, dict):
            problems.append(f"{where}.parameters: must be a mapping")
            parameters = {}
        for pname, value in parameters.items():
            if not _parameter_value_ok(value):
                problems.append(f"{where}.parameters.{pname}: a string, number, boolean or non-empty list of strings")
            elif isinstance(value, str) and value.startswith("$"):
                if not REFERENCE.match(value):
                    problems.append(f"{where}.parameters.{pname}: {value!r} is not a reference ($name or $stack.Output)")
                    continue
                head, _, tail = value[1:].partition(".")
                if tail and head in ids:
                    if head not in needs:
                        problems.append(f"{where}.parameters.{pname}: reads an output of {head}, so {head} must be in needs")
                elif head in inputs or head in {"prefix", "brandId", "region"}:
                    if tail:
                        problems.append(f"{where}.parameters.{pname}: {value!r} has a part that does not exist")
                elif head == "protect":
                    if tail not in protect:
                        problems.append(f"{where}.parameters.{pname}: protect has no {tail!r}")
                else:
                    problems.append(f"{where}.parameters.{pname}: {value!r} names no input, account value or stack")
        capabilities = stack.get("capabilities", [])
        if not isinstance(capabilities, list) or any(c not in ("CAPABILITY_IAM", "CAPABILITY_NAMED_IAM", "CAPABILITY_AUTO_EXPAND") for c in capabilities):
            problems.append(f"{where}.capabilities: CAPABILITY_IAM, CAPABILITY_NAMED_IAM or CAPABILITY_AUTO_EXPAND")
    if not problems:
        try:
            stages(definition)
        except DefinitionError as error:
            problems += error.problems
    if problems:
        raise DefinitionError(problems)


def stages(definition: dict) -> dict[str, int]:
    """Stack id -> stage number (1 is the first), from `needs` alone: a stack is one stage after the latest of the stacks it needs. A cycle is an error."""
    needs = {s["id"]: list(s.get("needs") or []) for s in definition["stacks"]}
    depth: dict[str, int] = {}

    def visit(sid: str, trail: tuple[str, ...]) -> int:
        if sid in trail:
            raise DefinitionError(["needs has a cycle: " + " -> ".join((*trail[trail.index(sid):], sid))])
        if sid not in depth:
            depth[sid] = 1 + max((visit(n, (*trail, sid)) for n in needs[sid]), default=0)
        return depth[sid]

    for sid in needs:
        visit(sid, ())
    return depth


def ordered_stacks(definition: dict) -> list[dict]:
    """Stacks by stage, then in the order written (so the definition's own order is the tie-break and the file reads top to bottom)."""
    depth = stages(definition)
    return sorted(definition["stacks"], key=lambda s: (depth[s["id"]], definition["stacks"].index(s)))


# --------------------------------------------------------------------------------------------------------------------------- the account


def profile_account_id(profile: str, environ=None) -> str:
    """The account id the AWS profile itself is configured for (`sso_account_id`), read from the AWS config file. It is never in the repository, and
    the caller identity must equal it before anything else is read."""
    import configparser
    import os

    environ = os.environ if environ is None else environ
    path = Path(environ.get("AWS_CONFIG_FILE") or Path.home() / ".aws" / "config")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error):
        pass
    for section in (f"profile {profile}", profile):
        if parser.has_option(section, "sso_account_id"):
            return parser.get(section, "sso_account_id").strip()
    raise stack_deploy.Stop(f"the AWS profile {profile} names no account (sso_account_id in the AWS config file); the definition's profile must be an SSO profile")


# ---------------------------------------------------------------------------------------------------------------------------------- resolve


@dataclass
class Param:
    value: str | None       # None: not known (an output of a stack that does not exist yet) or a secret
    origin: str             # written | default | discovery | output | secret
    unknown: str = ""       # why the value is not known
    items: bool = False     # a list value: compared as a set, shown as a count


@dataclass
class Desired:
    stack: dict
    name: str
    template_text: str
    template: dict
    params: dict[str, Param]
    stage: int


def template_path(definition: dict, stack: dict, papyrus_root: Path) -> Path:
    if stack.get("kind") == "cdk-bootstrap":
        return papyrus_root / CDK_TEMPLATE_DIR / f"{definition['versions']['cdk']}.yaml"
    return papyrus_root / stack["template"].removeprefix("papyrus:")


def input_values(definition: dict, cloud) -> dict[str, Param]:
    """Every input: discovered by reading the account, or a secret (never read here)."""
    values = {}
    for name, spec in (definition.get("inputs") or {}).items():
        if "discover" in spec:
            found = account_discovery.discover(cloud, spec)
            values[name] = Param(",".join(found) if isinstance(found, list) else found, "discovery", items=isinstance(found, list))
        else:
            values[name] = Param(None, "secret", unknown="a secret the stack keeps")
    return values


def _join(value) -> tuple[str, bool]:
    if isinstance(value, list):
        return ",".join(value), True
    if isinstance(value, bool):
        return "true" if value else "false", False
    return str(value), False


def _output(cloud, stack_names: dict[str, str], sid: str, output: str) -> Param:
    live = cloud.describe_stack(stack_names[sid])
    if live is None:
        return Param(None, "output", unknown=f"stack {stack_names[sid]} does not exist yet")
    found = [o["OutputValue"] for o in live.get("Outputs", []) if o.get("OutputKey") == output]
    if not found:
        return Param(None, "output", unknown=f"stack {stack_names[sid]} has no output {output}")
    return Param(found[0], "output", items="," in found[0])


def resolve(definition: dict, cloud, papyrus_root: Path = PAPYRUS_ROOT) -> list[Desired]:
    """Each stack's template and full parameter set, in stage order. Reads the account (discovery, stack outputs) and writes nothing."""
    inputs = input_values(definition, cloud)
    names = {s["id"]: stack_name(definition, s) for s in definition["stacks"]}
    stage = stages(definition)
    result = []
    for stack in ordered_stacks(definition):
        path = template_path(definition, stack, papyrus_root)
        if not path.is_file():
            raise DefinitionError([f"stacks[{stack['id']}]: the template {path.relative_to(papyrus_root)} does not exist in this Papyrus release"
                                   + (f" (no vendored CDK bootstrap template for CDK {definition['versions']['cdk']})" if stack.get("kind") == "cdk-bootstrap" else "")])
        text = path.read_text(encoding="utf-8")
        template = stack_deploy.parse_template(text)
        written: dict[str, Param] = {}
        for pname, value in (stack.get("parameters") or {}).items():
            if isinstance(value, str) and value.startswith("$"):
                head, _, tail = value[1:].partition(".")
                if head in names and tail:
                    written[pname] = _output(cloud, names, head, tail)
                elif head == "protect":
                    text_value, items = _join(definition["protect"][tail])
                    written[pname] = Param(text_value, "written", items=items)
                elif head in inputs:
                    written[pname] = inputs[head]
                else:
                    text_value, items = _join(definition["account"][head])
                    written[pname] = Param(text_value, "written", items=items)
            else:
                text_value, items = _join(value)
                written[pname] = Param(text_value, "written", items=items)
        declared = template.get("Parameters", {})
        unknown = sorted(set(written) - set(declared))
        if unknown:
            raise DefinitionError([f"stacks[{stack['id']}]: parameters not in the template: {', '.join(unknown)}"])
        params = {}
        for pname, spec in declared.items():
            if pname in written:
                params[pname] = written[pname]
            elif "Default" in spec:
                default = str(spec["Default"])
                params[pname] = Param(default, "default", items="List" in str(spec.get("Type")))
            else:
                raise DefinitionError([f"stacks[{stack['id']}]: parameter {pname} has no default and the definition does not write it"])
        result.append(Desired(stack, names[stack["id"]], text, template, params, stage[stack["id"]]))
    return result


# ------------------------------------------------------------------------------------------------------------------------------------- plan


@dataclass
class Finding:
    kind: str        # missing | blocked | template | parameter | discovery | unknown
    field: str
    detail: str


@dataclass
class StackPlan:
    id: str
    name: str
    stage: int
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.findings)


def redact(text: str) -> str:
    text = re.sub(r"arn:aws[a-z-]*:[^\s,]+", "<arn>", text)
    text = re.sub(r"(?<!\d)\d{12}(?!\d)", "<account-id>", text)
    return re.sub(r"[^\s@,]+@[^\s@,]+\.[A-Za-z]{2,}", "<email>", text)


def _members(text: str) -> set[str]:
    return {part for part in text.split(",") if part != ""}


def compare_parameters(plan: StackPlan, desired: Desired, live: dict[str, str]) -> None:
    for pname, param in desired.params.items():
        have = live.get(pname)
        if param.origin == "secret":
            plan.notes.append(f"{pname}: a secret, kept by the stack ({'held' if have == HIDDEN else 'NOT held'})")
            if have is None:
                plan.findings.append(Finding("parameter", pname, "the stack does not have this parameter"))
            continue
        if param.value is None:
            plan.findings.append(Finding("unknown", pname, f"cannot be compared: {param.unknown}"))
            continue
        if have is None:
            plan.findings.append(Finding("parameter", pname, "the live stack has no such parameter"))
            continue
        if have == HIDDEN:
            plan.notes.append(f"{pname}: hidden by the stack (NoEcho), not compared")
            continue
        same = _members(have) == _members(param.value) if (param.items or "," in have or "," in param.value) else have == param.value
        if same:
            continue
        derived = param.origin in ("discovery", "output")
        if param.items and derived:
            missing, extra = len(_members(param.value) - _members(have)), len(_members(have) - _members(param.value))
            detail = f"the account now gives {len(_members(param.value))} value(s), the stack holds {len(_members(have))}: {missing} not in the stack, {extra} no longer in the account"
        elif derived:
            detail = f"the {param.origin} gives a value different from the stack's"
        else:
            detail = f"the definition says {redact(param.value)!r} (written), the stack holds {redact(have)!r}" if param.origin == "written" else \
                f"the template default is {redact(param.value)!r}, the stack holds {redact(have)!r}"
        kind = "discovery" if param.origin == "discovery" else "parameter"
        plan.findings.append(Finding(kind, pname, detail))
    for pname in sorted(set(live) - set(desired.params)):
        plan.findings.append(Finding("parameter", pname, "the stack has a parameter the template no longer has"))


def plan_stack(desired: Desired, cloud) -> StackPlan:
    plan = StackPlan(desired.stack["id"], desired.name, desired.stage)
    live = cloud.describe_stack(desired.name)
    try:
        kind, status = stack_deploy.classify_stack(live)
    except stack_deploy.Stop as stop:
        plan.findings.append(Finding("blocked", "stack", str(stop)))
        return plan
    if live is None or kind == "create":
        plan.findings.append(Finding("missing", "stack", f"does not exist yet ({status}); an apply would create it with {len(desired.template.get('Resources', {}))} resources"))
        return plan
    deployed = stack_deploy.parse_template(cloud.get_template(desired.name))
    if deployed != desired.template:
        diff = stack_deploy.diff_templates(deployed, desired.template)
        parts = []
        if diff["added"]:
            parts.append(f"{len(diff['added'])} resource(s) to add ({', '.join(diff['added'])})")
        if diff["removed"]:
            parts.append(f"{len(diff['removed'])} to remove ({', '.join(diff['removed'])})")
        if diff["modified"]:
            parts.append("modified: " + "; ".join(f"{k} ({', '.join(v)})" for k, v in diff["modified"].items()))
        if diff["parameters_added"] or diff["parameters_removed"]:
            parts.append(f"parameters added {diff['parameters_added'] or 'none'}, removed {diff['parameters_removed'] or 'none'}")
        plan.findings.append(Finding("template", "template", "the live template is not the pinned release's template: " + (", ".join(parts) or "text differs")))
    compare_parameters(plan, desired, stack_deploy.param_map(live) or {})
    return plan


def plan(definition: dict, cloud, papyrus_root: Path = PAPYRUS_ROOT, running_papyrus: str | None = None) -> list[StackPlan]:
    """The definition against the live account. Read-only: describe, get-template and the discovery reads."""
    plans = [plan_stack(desired, cloud) for desired in resolve(definition, cloud, papyrus_root)]
    pinned = definition["versions"]["papyrus"]
    if running_papyrus and running_papyrus != pinned and plans:
        plans[0].notes.append(f"the definition pins Papyrus {pinned}, this is {running_papyrus}; the templates were compared by content")
    return plans


KIND_WORDS = {"missing": "pending", "blocked": "blocked", "template": "template drift", "parameter": "parameter drift", "discovery": "discovery drift", "unknown": "cannot compare"}


def format_plan(definition: dict, plans: list[StackPlan]) -> str:
    account = definition["account"]
    lines = [f"Account plan for {account['prefix']} ({account['region']}, profile {account['aws']['profile']}): read-only, no change set created, nothing asked."]
    width = max(len(p.id) for p in plans)
    for item in plans:
        status = "no changes" if not item.changed else "CHANGES"
        lines.append(f"  stage {item.stage}  {item.id.ljust(width)}  {item.name}  {status}")
        for finding in item.findings:
            lines.append(f"           {KIND_WORDS[finding.kind]}: {finding.field}: {finding.detail}")
        for note in item.notes:
            lines.append(f"           note: {note}")
    changed = [p for p in plans if p.changed]
    lines.append(f"{len(plans)} stacks: no changes." if not changed else
                 f"{len(changed)} of {len(plans)} stacks differ from the definition: {', '.join(p.id for p in changed)}.")
    return "\n".join(lines)


# ----------------------------------------------------------------------------------------------------------------------------------- render


def _config_parameter(definition: dict, stack: dict, pname: str, value):
    """One parameter in the engine's config: a literal, or the source the engine reads at run time."""
    names = {s["id"]: stack_name(definition, s) for s in definition["stacks"]}
    inputs = definition.get("inputs") or {}
    if isinstance(value, str) and value.startswith("$"):
        head, _, tail = value[1:].partition(".")
        if head in names and tail:
            return {"fromStackOutput": {"stack": names[head], "output": tail}}
        if head == "protect":
            return _join(definition["protect"][tail])[0]
        if head in inputs:
            spec = inputs[head]
            if "discover" in spec:
                return {"fromDiscovery": dict(spec)}
            out = {"fromEnv": spec["env"]}
            if spec.get("keep"):
                out["keepPrevious"] = True
            return out
        return _join(definition["account"][head])[0]
    return _join(value)[0]


def render(definition: dict) -> dict:
    """The engine's config (the shape of infra/stacks.json) for every stack the CloudFormation service role applies, in stage order."""
    account = definition["account"]
    stacks = []
    for stack in ordered_stacks(definition):
        if stack["identity"] != "serviceRole":
            continue
        entry = {"name": stack_name(definition, stack), "template": stack["template"], "enabled": True}
        if stack.get("capabilities"):
            entry["capabilities"] = list(stack["capabilities"])
        entry["parameters"] = {p: _config_parameter(definition, stack, p, v) for p, v in (stack.get("parameters") or {}).items()}
        stacks.append(entry)
    return {"region": account["region"], "serviceRoleName": f"{account['prefix']}-cloudformation", "pipelineCheck": False, "root": ".", "stacks": stacks}


def render_text(definition: dict) -> str:
    return json.dumps(render(definition), indent=2) + "\n"
