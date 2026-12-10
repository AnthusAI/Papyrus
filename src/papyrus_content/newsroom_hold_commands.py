"""``papyrus system newsroom hold on|off|status``: hold a newsroom for a move, lift the hold, or say whether it is held.

It runs with AWS credentials for the site's account, finds the backend's tables and buckets in the deployed stacks and puts one Deny statement in each policy
(``newsroom_hold.py``), so every writer is refused whatever release it runs.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from typing import Any, Callable, TextIO

from .newsroom_hold import format_since
from .newsroom_hold_aws import HoldError, HoldReport, HoldSession, hold_off, hold_on, hold_status, open_hold_session, stack_name_from_spec
from .operator_errors import OperatorError

DEFAULT_REGION = "us-east-1"
ACTIONS = ("on", "off", "status")

USAGE = """\
Usage: papyrus system newsroom hold <on|off|status> --outputs stack:NAME [--profile NAME] [--expect-account ID] [--region NAME] [--json]

  on      Refuse every write to the newsroom: a Deny statement in each DynamoDB table policy and bucket policy of the backend. Reading and the public pages keep working.
          Refused while a scheduled publish exists. Safe to repeat; it keeps the original since-time.
  off     Remove only the hold statements, and delete a policy that has nothing else left.
  status  Say whether the newsroom is held, since when, and any table or bucket that differs from the others (a partial hold) with the fix.

  --outputs stack:NAME   The backend's root CloudFormation stack, the same stack copy-backend reads (the tables and buckets are found in it at run time).
  --expect-account ID    Stop before any read or write unless the credentials belong to this account.

An old release shows a raw access-denied error while the hold is on and has no console banner; the hold works on it all the same.
"""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise OperatorError(f"papyrus system newsroom hold: {message}\n\n{USAGE}")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="papyrus system newsroom hold", add_help=False)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--outputs")
    parser.add_argument("--profile")
    parser.add_argument("--expect-account")
    parser.add_argument("--region")
    parser.add_argument("--json", action="store_true")
    return parser


def make_boto3_session(profile: str | None, region: str | None) -> Any:
    import boto3

    return boto3.Session(profile_name=profile, region_name=region)


def open_session_for(options: argparse.Namespace, session_factory: Callable[[str | None, str | None], Any]) -> HoldSession:
    stack = stack_name_from_spec(options.outputs or "")
    session = session_factory(options.profile, options.region)
    account = str(session.client("sts").get_caller_identity()["Account"])
    if options.expect_account and account != options.expect_account:
        raise OperatorError(f"The credentials belong to account {account}, not the expected {options.expect_account}. Nothing was read or changed.")
    return open_hold_session(session, stack, options.region or getattr(session, "region_name", None) or DEFAULT_REGION, account)


def describe(report: HoldReport) -> list[str]:
    if report.state == "open":
        return ["Not held: writes are accepted. Put the hold on with `papyrus system newsroom hold on`."]
    since = f" since {format_since(report.since)}" if report.since else ""
    if report.state == "held":
        return [f"Held{since}: every table and bucket refuses writes. Reading and the public pages are unaffected."]
    lines = [f"Partly held{since}: {len(report.held_names)} of {len(report.targets)} targets refuse writes."]
    lines += [f"  not held: {name}" for name in report.open_names]
    lines.append("Fix: run `hold on` to finish the hold, or `hold off` to lift it everywhere.")
    return lines


def command(argv: list[str], *, out: TextIO | None = None, session_factory: Callable[[str | None, str | None], Any] = make_boto3_session,
            now: Callable[[], datetime] | None = None) -> int:
    out = out or sys.stdout
    if not argv or argv[0] in {"--help", "-h"}:
        print(USAGE, file=out)
        return 0
    options = _parser().parse_args(argv)
    try:
        hold = open_session_for(options, session_factory)
        if options.action == "on":
            report = hold_on(hold, now) if now else hold_on(hold)
        elif options.action == "off":
            report = hold_off(hold)
        else:
            report = hold_status(hold)
    except HoldError as error:
        raise OperatorError(str(error)) from None
    if options.json:
        print(json.dumps(report.to_dict(), indent=2), file=out)
    else:
        tables = sum(1 for target in hold.targets if target.kind == "table")
        print(f"Account {hold.account}, stack {hold.root_stack}: {len(hold.targets)} targets ({tables} tables, {len(hold.targets) - tables} buckets).", file=out)
        for line in describe(report):
            print(line, file=out)
    return 1 if report.state == "partial" else 0


def newsroom_hold_command(argv: list[str]) -> int:
    return command(argv)
