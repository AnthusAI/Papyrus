#!/usr/bin/env python3
"""Refuse a build when the deployed CDK execution policy is older than this Papyrus version needs.

    execution_policy_version.py required
    execution_policy_version.py check --deployed N

`required` prints the PolicyVersion this checkout's infra/account/execution-policy.yaml declares. `check` exits 0 when N is at least that,
and exits 2 with a plain message when it is older, saying to apply the new policy first (docs/account-pipeline.md, "Narrowed execution
policy"). N is the `PolicyVersion` output of the deployed `<prefix>-execution-policy` stack:

    aws cloudformation describe-stacks --stack-name <prefix>-execution-policy \
      --query "Stacks[0].Outputs[?OutputKey=='PolicyVersion'].OutputValue" --output text

A site's build runs `check` with that value before it installs the Papyrus pin; the pin ships the template, so the pin is what says which
version is needed. Nothing here calls AWS and nothing needs a third-party package (a site build may not have PyYAML).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "account" / "execution-policy.yaml"
# The output is written as  PolicyVersion:\n    Value: "7"  in the template's Outputs section.
VERSION_PATTERN = re.compile(r"^  PolicyVersion:\s*\n(?:    [^\n]*\n)*?    Value:\s*\"?(\d+)\"?\s*$", re.MULTILINE)


class PolicyVersionError(Exception):
    """The template or the deployed value cannot be read as a version."""


def required_version(template: Path = TEMPLATE) -> int:
    """The PolicyVersion output of the template: an integer, bumped in the same change as any statement."""
    try:
        text = template.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyVersionError(f"{template} cannot be read: {exc}") from exc
    found = VERSION_PATTERN.findall(text)
    if len(found) != 1:
        raise PolicyVersionError(f"{template} must hold exactly one PolicyVersion output with an integer Value; found {len(found)}")
    return int(found[0])


def check_deployed(deployed: int, template: Path = TEMPLATE) -> str | None:
    """None when the deployed policy is current enough, else the message that says what to do."""
    needed = required_version(template)
    if deployed >= needed:
        return None
    return (
        f"The deployed CDK execution policy is version {deployed}; this Papyrus version needs {needed}. "
        "Apply infra/account/execution-policy.yaml first (docs/account-pipeline.md, 'Narrowed execution policy'), then run the build again."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("required", help="print the version this checkout's template declares")
    check = sub.add_parser("check", help="exit 2 when the deployed version is older than the template's")
    check.add_argument("--deployed", required=True, help="the PolicyVersion output of the deployed execution-policy stack")
    args = parser.parse_args(argv)
    try:
        if args.command == "required":
            print(required_version())
            return 0
        if not re.fullmatch(r"\d+", args.deployed.strip()):
            print(f"--deployed must be a whole number, got {args.deployed!r}; read the PolicyVersion output of the deployed stack.", file=sys.stderr)
            return 2
        message = check_deployed(int(args.deployed))
    except PolicyVersionError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if message:
        print(message, file=sys.stderr)
        return 2
    print(f"The deployed execution policy (version {int(args.deployed)}) is current enough.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
