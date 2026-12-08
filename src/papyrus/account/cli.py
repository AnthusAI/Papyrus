"""``papyrus system account plan|apply|write-stacks-file``: a customer's AWS account as one checked-in definition (epic PPY-0758a1, slice PPY-29a172).

The definition (``infra/account.yaml`` in the deployment repository) is the whole account setup. ``plan`` reads the live account and reports, for every
stack, "no changes" or the field and kind of drift; ``apply`` is the same read plus a refusal to pretend it applied anything (applying is a later slice);
``write-stacks-file`` writes the engine's config, ``infra/stacks.json``, from the definition. ``plan`` and ``apply`` use only read calls (describe, get-template, the
discovery lists), create no change set and ask nothing.

Exit status: 0 done and, for plan and apply, no changes (plan exits 0 on drift too, unless --check); 4 drift or a pending change under --check, or apply with
changes; 3 the AWS sign-in has expired (the command prints the login to run); 2 a refusal or an invalid definition, before anything was read.

The deployer and the templates are the ones in this Papyrus checkout (infra/pipeline, infra/account). Packaging them into the installed wheel is a later
slice (PPY-48f191), so until then this runs from a checkout of the Papyrus release the definition pins.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import TextIO

from papyrus_content.operator_errors import OperatorError

ROUTES = {"plan": {}, "up": {}, "render": {}}
USAGE = {
    "plan": "papyrus system account plan [--definition PATH] [--check]",
    "up": "papyrus system account apply [--definition PATH]",
    "render": "papyrus system account write-stacks-file [--definition PATH] [--check]",
}
# The words a person types for each internal name.
WORDS = {"plan": "plan", "up": "apply", "render": "write-stacks-file"}
PIPELINE = Path(__file__).resolve().parents[3] / "infra" / "pipeline"
EXPIRED = re.compile(r"Token has expired|SSO session.*expired|Error loading SSO Token|ExpiredToken|The SSO session|refresh failed", re.IGNORECASE)


def _engine():
    """The deployer's modules from this checkout (infra/pipeline), imported on first use."""
    if not (PIPELINE / "account_definition.py").is_file():
        raise OperatorError("this install does not carry the account deployer (infra/pipeline); run papyrus from a checkout of the Papyrus release the definition pins. Nothing was read.")
    if str(PIPELINE) not in sys.path:
        sys.path.insert(0, str(PIPELINE))
    import account_definition  # noqa: PLC0415
    import stack_deploy  # noqa: PLC0415

    return account_definition, stack_deploy


def _options(args: list[str], name: str, flags: set[str]) -> dict:
    found: dict = {"definition": Path("infra/account.yaml")}
    rest = list(args)
    while rest:
        flag, separator, inline = rest[0].partition("=")
        if flag == "--check" and "--check" in flags and not separator:
            found["check"] = True
            rest = rest[1:]
        elif flag == "--definition":
            value, rest = (inline, rest[1:]) if separator else (rest[1] if len(rest) > 1 else "", rest[2:])
            if not value:
                raise ValueError(f"papyrus system account {WORDS[name]} --definition needs a path.")
            found["definition"] = Path(value)
        else:
            raise ValueError(f"papyrus system account {WORDS[name]} does not take {rest[0]!r}; the usage is {USAGE[name]}.")
    return found


def command(argv: list[str], *, stdout: TextIO | None = None, cloud=None, checkout=None, environ=None) -> int:
    """`cloud` and `checkout` are for tests: a fake with the AwsCli read methods, and a replacement for the clean-checkout check."""
    out = stdout or sys.stdout
    if not argv or argv[0] not in ROUTES:
        raise ValueError("papyrus system account requires <command>: plan, apply or write-stacks-file.")
    name, rest = argv[0], argv[1:]
    options = _options(rest, name, {"--check"} if name != "up" else set())
    ad, _ = _engine()
    try:
        definition = ad.load(options["definition"])
    except ad.DefinitionError as error:
        print(f"{options['definition']} is not a valid account definition. Nothing was read.", file=out)
        for problem in error.problems:
            print(f"  - {problem}", file=out)
        return 2
    if name == "render":
        return _render(ad, definition, options, out)
    return _plan(ad, ad.stack_deploy, definition, options, name, out, cloud, checkout, environ)


def _render(ad, definition: dict, options: dict, out: TextIO) -> int:
    target = options["definition"].resolve().parent / "stacks.json"
    text = ad.render_text(definition)
    if options.get("check"):
        current = target.read_text(encoding="utf-8") if target.is_file() else None
        if current == text:
            print(f"{target.name} is what the definition renders.", file=out)
            return 0
        print(f"{target.name} is not what the definition renders: run `papyrus system account write-stacks-file` and commit the result. Nothing was written.", file=out)
        return 4
    target.write_text(text, encoding="utf-8")
    print(f"Wrote {target.name}: {len(ad.render(definition)['stacks'])} stack(s) the CloudFormation service role applies. Do not edit it by hand.", file=out)
    return 0


def _checkout(root: Path) -> None:
    sys.path.insert(0, str(PIPELINE))
    import local_operator as lo  # noqa: PLC0415

    try:
        lo.check_checkout(root, ["infra"])
    except lo.Refused as refused:
        raise OperatorError(f"{refused}. Nothing was read from the account.")


def _toplevel(path: Path) -> Path:
    done = subprocess.run(["git", "-C", str(path.resolve().parent), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if done.returncode != 0:
        raise OperatorError(f"{path} is not in a git checkout: the account is defined in Git. Nothing was read.")
    return Path(done.stdout.strip())


def _plan(ad, sd, definition: dict, options: dict, name: str, out: TextIO, cloud, checkout, environ) -> int:
    from papyrus import installed_version

    account = definition["account"]
    profile = account["aws"]["profile"]
    (checkout or _checkout)(_toplevel(options["definition"]))
    if cloud is None:
        os.environ["AWS_PROFILE"] = profile
        cloud = sd.AwsCli(account["region"])
    try:
        expected = ad.profile_account_id(profile, environ)
        if cloud.account() != expected:
            raise sd.Stop(f"the AWS profile {profile} is signed in to a different account than the one it is configured for; run `aws sso login` for it")
        plans = ad.plan(definition, cloud, running_papyrus=installed_version())
    except sd.Stop as stop:
        raise OperatorError(f"{stop}. Nothing was changed.")
    except ad.account_discovery.DiscoveryError as error:
        raise OperatorError(f"{error}. Nothing was changed.")
    except ad.DefinitionError as error:
        raise OperatorError("; ".join(error.problems) + ". Nothing was changed.")
    except sd.AwsError as error:
        if EXPIRED.search(str(error)):
            session = account["aws"].get("ssoSession")
            login = f"aws sso login --sso-session {session}" if session else f"aws sso login --profile {profile}"
            print(f"The AWS sign-in has expired. A person signs in: {login}\nNothing was changed.", file=out)
            return 3
        raise OperatorError(f"AWS refused a read: {error}. Nothing was changed.")
    print(ad.format_plan(definition, plans), file=out)
    changed = any(p.changed for p in plans)
    if name == "up" and changed:
        print("apply applies nothing in this version (the apply stages are PPY-849f7e): it only reads. The changes above are pending. Nothing was changed.", file=out)
        return 4
    if name == "up":
        print("Nothing to do.", file=out)
    return 4 if changed and options.get("check") else 0


# --- operator and session groups (PPY-6326a5): the grammar's system account verbs pass the words after them to the one command above ---
def plan_command(argv: list[str]) -> int:
    return command(["plan", *argv])


def apply_command(argv: list[str]) -> int:
    return command(["up", *argv])


def write_stacks_file_command(argv: list[str]) -> int:
    return command(["render", *argv])
# --- end operator and session groups ---
