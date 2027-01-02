"""A small CloudFormation evaluator for the account baseline templates (Ref, Sub, If, Equals, Not, Split, NoValue), so the tests can read the
service role's policy the way CloudFormation would resolve it for a given set of parameters. No AWS call."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ACCOUNT_DIR = ROOT / "infra" / "account"
PSEUDO = {"AWS::Partition": "aws", "AWS::Region": "us-east-1", "AWS::AccountId": "ACCOUNT"}
NOVALUE = object()


def parameter_defaults(template: dict) -> dict:
    return {name: spec["Default"] for name, spec in template.get("Parameters", {}).items() if "Default" in spec}


def resolve(node, template: dict, params: dict):
    conditions = template.get("Conditions", {})

    def ev(n):
        if isinstance(n, list):
            return [v for v in (ev(i) for i in n) if v is not NOVALUE]
        if not isinstance(n, dict):
            return n
        if len(n) == 1:
            (key, arg), = n.items()
            if key == "Ref":
                return NOVALUE if arg == "AWS::NoValue" else params.get(arg, PSEUDO.get(arg))
            if key == "Fn::Sub" and isinstance(arg, list):   # [text, {name: value}]: the named values first, then parameters and pseudo parameters
                text, names = arg
                named = {k: ev(v) for k, v in names.items()}
                return re.sub(r"\$\{([^}]+)\}", lambda m: str(named.get(m.group(1), params.get(m.group(1), PSEUDO.get(m.group(1))))), text)
            if key == "Fn::Sub":
                return re.sub(r"\$\{([^}]+)\}", lambda m: str(params.get(m.group(1), PSEUDO.get(m.group(1)))), arg)
            if key == "Fn::If":
                name, yes, no = arg
                return ev(yes if condition(name) else no)
            if key == "Fn::Split":
                return ev(arg[1]).split(arg[0])
            if key in ("Fn::Equals", "Fn::Not", "Condition"):
                return condition(n)
        return {k: v for k, v in ((k, ev(v)) for k, v in n.items()) if v is not NOVALUE}

    def condition(c):
        if isinstance(c, str):
            return condition(conditions[c])
        (key, arg), = c.items()
        if key == "Fn::Equals":
            return ev(arg[0]) == ev(arg[1])
        if key == "Fn::Not":
            return not condition(arg[0])
        if key == "Condition":
            return condition(arg)
        raise AssertionError(f"unsupported condition {key}")

    return ev(node)


def service_role_statements(template: dict, **overrides) -> list[dict]:
    """The statements of <Prefix>-cloudformation as CloudFormation would resolve them, with the parameter defaults plus the overrides."""
    params = {**parameter_defaults(template), "Prefix": "demo", **overrides}
    document = template["Resources"]["CloudFormationServiceRole"]["Properties"]["Policies"][0]["PolicyDocument"]
    return resolve(document, template, params)["Statement"]
