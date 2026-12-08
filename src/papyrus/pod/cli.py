"""``papyrus pods create|generate-ids|check|build|load``: work on a folder of notes. ``create``, ``generate-ids``, ``check`` and ``build``'s refusal need no sign-in, no site and no
network, and ``check`` only reads. ``load`` signs in to a site and writes its notes there as private newsroom data (``load.py``).

Exit status: 0 for success, 1 when ``check`` found problems, 2 for a command that could not run (the operator-error status).
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import TextIO
import sys

from papyrus_content.operator_errors import OperatorError
from papyrus_content.relation_types import load_vocabulary_namespace

from . import context, profile
from .check import POD_LEVEL, REVIEW_CLAIMS_LINE, check_pod
from .load import apply_plan, commit_of, plan_load, refuse_private, render

ROUTES = {"init": {}, "id": {}, "check": {}, "build": {}, "load": {}}
USAGE = {
    "init": "papyrus pods create POD --id-base URL [--namespace URL]",
    "id": "papyrus pods generate-ids POD [N]",
    "check": "papyrus pods check POD",
    "build": "papyrus pods build POD",
    "load": "papyrus pods load POD [--dry-run] [--tenant ID]",
}
# The words a person types for each internal name (the grammar's pods group).
WORDS = {"init": "create", "id": "generate-ids", "check": "check", "build": "build", "load": "load"}


def command(argv: list[str], *, stdout: TextIO | None = None) -> int:
    out = stdout or sys.stdout
    if not argv or argv[0] not in ROUTES:
        raise ValueError("papyrus pods requires <command>: create, generate-ids, check, build or load.")
    name, rest = argv[0], argv[1:]
    return {"init": _init, "id": _id, "check": _check, "build": _build, "load": _load}[name](rest, out)


def _pod_argument(args: list[str], name: str) -> Path:
    if not args or args[0].startswith("-"):
        raise ValueError(f"papyrus pods {WORDS[name]} requires POD, the folder of notes.")
    return Path(args[0])


def _existing(pod: Path) -> Path:
    if not pod.is_dir():
        raise OperatorError(f"{pod} is not a folder. Nothing was read.")
    return pod


def _init(args: list[str], out: TextIO) -> int:
    pod = _pod_argument(args, "init")
    rest = args[1:]
    base, namespace = "", ""
    while rest:
        flag, separator, inline = rest[0].partition("=")
        if flag not in ("--id-base", "--namespace"):
            raise ValueError(f"papyrus pods create does not take {rest[0]!r}; the usage is {USAGE['init']}.")
        value, rest = (inline, rest[1:]) if separator else (rest[1] if len(rest) > 1 else "", rest[2:])
        if flag == "--id-base":
            base = value
        else:
            namespace = value
    if not base:
        raise ValueError("papyrus pods create requires --id-base URL, the address every note id starts with, such as https://example.org/id/.")
    namespace_error = context.namespace_problem(namespace) if namespace else None
    if namespace_error:
        raise OperatorError(f"--namespace: {namespace_error}. Nothing was written.")
    problem = context.id_base_problem(base)
    if problem:
        raise OperatorError(f"--id-base: {problem}. Nothing was written.")
    root = pod / profile.CONTEXT_FILE
    if root.exists():
        raise OperatorError(f"{pod} is already a level 1 pod ({profile.CONTEXT_FILE} exists). Edit that file by hand to change the id base or declare site keys. Nothing was written.")
    if pod.exists() and not pod.is_dir():
        raise OperatorError(f"{pod} is not a folder. Nothing was written.")
    pod.mkdir(parents=True, exist_ok=True)
    (pod / profile.PROFILE_CONTEXT_FILE).write_text(context.generate(namespace=namespace or None), encoding="utf-8")
    root.write_text(context.root_context(base), encoding="utf-8")
    print(f"{pod}: level 1 pod started with {profile.CONTEXT_FILE} and {profile.PROFILE_CONTEXT_FILE} (profile version {profile.PROFILE_VERSION}, id base {base}, vocabulary namespace {namespace or load_vocabulary_namespace()}). "
          "No note was changed.", file=out)
    return 0


def _id(args: list[str], out: TextIO) -> int:
    pod = _pod_argument(args, "id")
    rest = args[1:]
    if len(rest) > 1:
        raise ValueError(f"papyrus pods generate-ids does not take {rest[1]!r}; the usage is {USAGE['id']}.")
    count = 1
    if rest:
        if not rest[0].isdecimal() or int(rest[0]) < 1:
            raise ValueError(f"papyrus pods generate-ids takes a whole number of ids, one or more; got {rest[0]!r}.")
        count = int(rest[0])
    root = _existing(pod) / profile.CONTEXT_FILE
    if not root.is_file():
        raise OperatorError(f"{pod} has no {profile.CONTEXT_FILE}; run `papyrus pods create {pod} --id-base URL` first. No id was made.")
    declared, problems = context.read_root(root)
    if not declared.id_base:
        raise OperatorError(f"{root} does not name a usable id base ({'; '.join(problems)}). No id was made.")
    for _ in range(count):
        print(f"{declared.id_base}{uuid.uuid4()}", file=out)
    return 0


def _check(args: list[str], out: TextIO) -> int:
    pod = _pod_argument(args, "check")
    if len(args) > 1:
        raise ValueError(f"papyrus pods check does not take {args[1]!r}; the usage is {USAGE['check']}.")
    report = check_pod(_existing(pod))
    print(f"pod: {report.pod}", file=out)
    if report.level == 0:
        detail = "no notes yet" if not report.notes else f"{report.notes} notes, none typed"
        print(f"level: 0 ({detail})", file=out)
    else:
        print(f"level: 1 ({report.typed} of {report.notes} notes typed)", file=out)
        print(f"history: {report.history}", file=out)
        print(f"review: {REVIEW_CLAIMS_LINE}", file=out)
    if not report.problems:
        print("ok: no problems", file=out)
        return 0
    print(f"problems: {len(report.problems)}", file=out)
    for problem in report.problems:
        where = "" if problem.path == POD_LEVEL else f"{problem.path}: "
        print(f"  {where}{problem.message}", file=out)
    return 1


def _build(args: list[str], out: TextIO) -> int:
    pod = _pod_argument(args, "build")
    if len(args) > 1:
        raise ValueError(f"papyrus pods build does not take {args[1]!r}; the usage is {USAGE['build']}.")
    refuse_private(_existing(pod), "build")
    raise OperatorError(f"{pod} names a site, but building a site from a pod is not part of papyrus pods yet. Nothing was built.")


def _load(args: list[str], out: TextIO) -> int:
    from papyrus_content import graphql_authoring
    from papyrus_content.tenancy import tenant_id_from_options

    pod = _pod_argument(args, "load")
    options, dry_run, tenant = args[1:], False, None
    while options:
        flag, separator, inline = options[0].partition("=")
        if flag == "--dry-run" and not separator:
            dry_run, options = True, options[1:]
        elif flag == "--tenant":
            value, options = (inline, options[1:]) if separator else (options[1] if len(options) > 1 else "", options[2:])
            tenant = value
        else:
            raise ValueError(f"papyrus pods load does not take {options[0]!r}; the usage is {USAGE['load']}.")
    if tenant == "":
        raise ValueError("--tenant takes a tenant id.")
    commit = commit_of(_existing(pod))
    tenant_id = tenant_id_from_options({"tenant": tenant} if tenant else {})
    plan = plan_load(pod, commit, tenant_id, lambda: graphql_authoring.create_authoring_client(tenant_id)[0])
    if plan.problems:
        print(f"pod: {pod}", file=out)
        print(f"problems: {len(plan.problems)}", file=out)
        for problem in plan.problems:
            print(f"  {problem}", file=out)
        print("Nothing was loaded.", file=out)
        return 1
    if not dry_run:
        apply_plan(plan, plan.client)
    render(plan, out, dry_run=dry_run)
    return 0


# --- operator and session groups (PPY-6326a5): the grammar's pods verbs pass the words after them to the one command above ---
def create_command(argv: list[str]) -> int:
    return command(["init", *argv])


def generate_ids_command(argv: list[str]) -> int:
    return command(["id", *argv])


def check_command(argv: list[str]) -> int:
    return command(["check", *argv])


def build_command(argv: list[str]) -> int:
    return command(["build", *argv])


def load_command(argv: list[str]) -> int:
    return command(["load", *argv])
# --- end operator and session groups ---
