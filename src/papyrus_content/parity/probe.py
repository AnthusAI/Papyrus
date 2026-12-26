"""Run-time proof that a command-line verb on the signed-in lane reaches no AWS service.

The ledger in ``data/cli_only/`` says why each verb is command-line only. A verb whose route is the caller's token (lane ``cli``, or a local verb) must never
create a boto3 client. This probe runs each wrapped verb from its own grammar example, in this process, with:

* every boto3 and botocore way to make a client, resource or session raising ``AwsReached`` (and recording where it was asked for),
* sockets and subprocesses refused and recorded,
* the site API replaced by a recording fake that answers every request with an empty page,
* a scratch working directory and home, standard input empty, and a time limit.

Each verb ends in one of four outcomes: ``reached_aws``, ``site_api_only``, ``no_external_calls`` or ``could_not_run_offline`` (with the cause). A run that stops
before it finishes is never called clean: what it did not get to, it did not prove. The results are written to ``data/cli_only/_probe_results.json`` with
``python -m papyrus_content.parity.probe --write``; the test compares a fresh run with that file.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

from .. import parity_ledger as ledger

RESULTS_PATH = ledger.LEDGER_DIRECTORY / "_probe_results.json"
PACKAGE_DIRECTORY = Path(__file__).resolve().parents[1]
SOURCE_DIRECTORY = PACKAGE_DIRECTORY.parent

REACHED_AWS = "reached_aws"
SITE_API_ONLY = "site_api_only"
NO_EXTERNAL_CALLS = "no_external_calls"
COULD_NOT_RUN_OFFLINE = "could_not_run_offline"
OUTCOMES = (REACHED_AWS, SITE_API_ONLY, NO_EXTERNAL_CALLS, COULD_NOT_RUN_OFFLINE)

CAUSE_OPERATOR_LANE = "refused_before_running_operator_lane_needs_aws_credentials"
CAUSE_NETWORK = "tried_a_network_connection"
CAUSE_SUBPROCESS = "tried_to_start_a_program"
CAUSE_TIME_LIMIT = "did_not_finish_in_the_time_limit"
CAUSE_NEEDS_A_FILE = "needs_a_file_the_example_does_not_supply"
CAUSE_CRASHED = "raised_an_error"
CAUSE_REFUSED = "stopped_with_exit_code_2_on_arguments_or_sign_in"
CAUSE_ENDED_EARLY = "ended_with_a_failure_exit_code"
CAUSE_ONLY_PRINTED_USAGE = "printed_its_usage_instead_of_running"

OPERATOR_LANE_VARIABLE = "PAPYRUS_GRAPHQL_AUTH"
OPERATOR_LANE_VALUE = "iam"
OPERATOR_REFUSAL_TEXT = "is an operator command"
PROGRAM_NAME = "papyrus"
SECONDS_PER_VERB = 20
FIRST_LINE_LIMIT = 140
SCRATCH_PATH_PATTERN = re.compile(r"\S*papyrus-probe-\w+")
PROBE_PROVENANCE = json.dumps({"actorKind": "agent", "executionMode": "autonomous", "agentVendor": "Probe", "agentProduct": "Probe", "modelName": "none", "modelVersionStatus": "unavailable"})
PLACEHOLDER_VALUE = "probe-value"
PLACEHOLDER_IDENTIFIER = "probe-id"
FAKE_ENDPOINT = "https://site.probe.invalid/graphql"
CATEGORIES_THAT_MAY_NEED_AWS = ("machine", "break-glass")
LANE_OF_THE_SIGNED_IN_CALLER = "cli"
CATEGORY_OF_LOCAL_VERBS = "local"


class AwsReached(Exception):
    """Raised in place of any boto3 or botocore client, resource or session."""


class NetworkRefused(OSError):
    """Raised in place of any socket connection."""


class ProgramRefused(OSError):
    """Raised in place of any subprocess."""


class EmptyPage(dict):
    """What the fake site answers: any field asked for is an empty page, so a reader finds no rows and carries on."""

    def __missing__(self, key: str) -> Any:
        return [] if key == "items" else (None if key == "nextToken" else EmptyPage())


class Recorder:
    """What one verb run touched."""

    def __init__(self) -> None:
        self.aws_calls: list[str] = []
        self.site_requests = 0
        self.network_attempts = 0
        self.program_attempts = 0

    def where_in_the_repository(self) -> str:
        for frame in reversed(traceback.extract_stack()):
            path = Path(frame.filename).resolve()
            if path == Path(__file__).resolve() or SOURCE_DIRECTORY not in path.parents:
                continue
            return f"{path.relative_to(SOURCE_DIRECTORY).as_posix()}:{frame.lineno} {frame.name}"
        return "outside the repository"


@contextlib.contextmanager
def poisoned_world(recorder: Recorder) -> Iterator[None]:
    """Everything that could leave the process raises, and each attempt is recorded; the site API answers from a fake."""
    import boto3
    import boto3.session
    import botocore.client
    import botocore.session

    from .. import graphql_authoring

    def refuse_aws(name: str):
        def refused(*_arguments: Any, **_keywords: Any) -> Any:
            recorder.aws_calls.append(f"{name} at {recorder.where_in_the_repository()}")
            raise AwsReached(f"{name} was asked for")

        return refused

    def refuse_network(*_arguments: Any, **_keywords: Any) -> Any:
        recorder.network_attempts += 1
        raise NetworkRefused("The probe allows no network connection.")

    def refuse_program(*_arguments: Any, **_keywords: Any) -> Any:
        recorder.program_attempts += 1
        raise ProgramRefused("The probe allows no program to start.")

    def fake_client_init(self: Any, endpoint: str | None = None, header_factory: Any = None, tenant_id: str | None = None, site_tenant: bool = True) -> None:
        self.endpoint, self.header_factory, self.tenant_id, self.timeout_seconds = FAKE_ENDPOINT, header_factory, tenant_id, 1
        self._schema_lacks_newer_reference_fields = self._schema_lacks_medium_fields = False

    def fake_site_request(self: Any, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        recorder.site_requests += 1
        return EmptyPage()

    patches = [
        mock.patch.object(boto3, "client", refuse_aws("boto3.client")),
        mock.patch.object(boto3, "resource", refuse_aws("boto3.resource")),
        mock.patch.object(boto3, "Session", refuse_aws("boto3.Session")),
        mock.patch.object(boto3.session, "Session", refuse_aws("boto3.session.Session")),
        mock.patch.object(boto3, "setup_default_session", refuse_aws("boto3.setup_default_session")),
        mock.patch.object(botocore.session, "Session", refuse_aws("botocore.session.Session")),
        mock.patch.object(botocore.session, "get_session", refuse_aws("botocore.session.get_session")),
        mock.patch.object(botocore.client.ClientCreator, "create_client", refuse_aws("botocore ClientCreator.create_client")),
        mock.patch.object(socket.socket, "connect", refuse_network),
        mock.patch.object(socket, "create_connection", refuse_network),
        mock.patch.object(socket, "getaddrinfo", refuse_network),
        mock.patch.object(subprocess.Popen, "__init__", refuse_program),
        mock.patch.object(os, "system", refuse_program),
        mock.patch.object(graphql_authoring.PapyrusGraphQLAuthoringClient, "__init__", fake_client_init),
        mock.patch.object(graphql_authoring.PapyrusGraphQLAuthoringClient, "_send_graphql", fake_site_request),
    ]
    with contextlib.ExitStack() as stack:
        for patch in patches:
            stack.enter_context(patch)
        yield


@contextlib.contextmanager
def scratch_environment(operator_lane: bool = False) -> Iterator[Path]:
    """A scratch directory as working directory and home, a declared agent (a run with no terminal is one), no site or sign-in settings, empty standard input."""
    kept = {name: os.environ.get(name) for name in os.environ if name.startswith(("PAPYRUS", "AWS_")) or name in ("HOME", "XDG_CONFIG_HOME")}
    with tempfile.TemporaryDirectory(prefix="papyrus-probe-") as scratch, contextlib.chdir(scratch):
        for name in kept:
            if name.startswith(("PAPYRUS", "AWS_")):
                del os.environ[name]
        os.environ["HOME"] = scratch
        os.environ["XDG_CONFIG_HOME"] = scratch
        os.environ["PAPYRUS_PROVENANCE"] = PROBE_PROVENANCE
        if operator_lane:
            os.environ[OPERATOR_LANE_VARIABLE] = OPERATOR_LANE_VALUE
        try:
            with mock.patch.object(sys, "stdin", io.StringIO("")), mock.patch.object(sys, "argv", [PROGRAM_NAME]):
                yield Path(scratch)
        finally:
            for name in [name for name in os.environ if name.startswith(("PAPYRUS", "AWS_"))]:
                del os.environ[name]
            for name, value in kept.items():
                if value is not None:
                    os.environ[name] = value


def example_argument_line(verb: Any) -> list[str]:
    """The verb's own first example with each placeholder given a harmless value, as the words after ``papyrus``."""
    words = shlex.split(verb.examples[0])[1:] if verb.examples else list(verb.path)
    filled = []
    skip_next = False
    for word in words:
        if skip_next:
            skip_next = False
            continue
        if word in ("--help", "-h"):
            continue
        if word == "--auth":
            skip_next = True
            continue
        if word == "VALUE":
            filled.append(PLACEHOLDER_VALUE)
        elif word.startswith("<") and word.endswith(">") and "|" not in word:
            filled.append(PLACEHOLDER_IDENTIFIER)
        elif word.startswith("<") and word.endswith(">"):
            filled.append(word[1:-1].split("|")[0])
        else:
            filled.append(word)
    return filled


class TimeLimit(BaseException):
    """The run took longer than the limit; a BaseException so a verb's own error handling does not swallow it."""


@contextlib.contextmanager
def time_limit(seconds: int) -> Iterator[None]:
    def expired(_signal: int, _frame: Any) -> None:
        raise TimeLimit()

    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def probe_verb(verb: Any, operator_lane: bool = False) -> dict[str, Any]:
    """Run one verb from its example and say what it touched. Nothing here depends on the time, the machine or the scratch path."""
    from .. import grammar_cli

    arguments = example_argument_line(verb)
    recorder = Recorder()
    out, err = io.StringIO(), io.StringIO()
    exit_code: int | None = None
    error_name = ""
    timed_out = False
    with scratch_environment(operator_lane), poisoned_world(recorder):
        try:
            with time_limit(SECONDS_PER_VERB), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                exit_code = grammar_cli.run(arguments, out=out, err=err)
        except TimeLimit:
            timed_out = True
        except SystemExit as stop:
            exit_code = stop.code if isinstance(stop.code, int) else 1
        except BaseException as error:   # noqa: BLE001 - whatever the verb raised is the finding
            error_name = type(error).__name__
    refused_as_operator_only = OPERATOR_REFUSAL_TEXT in err.getvalue() and exit_code not in (None, 0)
    first_stderr_line = (err.getvalue().strip().splitlines() or [""])[0][:FIRST_LINE_LIMIT]
    first_stderr_line = SCRATCH_PATH_PATTERN.sub("<scratch>", first_stderr_line)
    printed_usage_only = exit_code == 0 and (out.getvalue() + err.getvalue()).lstrip().startswith("Usage:")
    return classify(recorder, exit_code=exit_code, error_name=error_name, timed_out=timed_out, refused_as_operator_only=refused_as_operator_only,
                    printed_usage_only=printed_usage_only, first_stderr_line=first_stderr_line, example=" ".join(["papyrus", *arguments]))


def classify(recorder: Recorder, *, exit_code: int | None, error_name: str, timed_out: bool, refused_as_operator_only: bool, printed_usage_only: bool, first_stderr_line: str, example: str) -> dict[str, Any]:
    """One verb's record. Reaching AWS is a fact whenever it happened; a clean outcome needs the run to have finished with exit code 0."""
    base = {"example": example, "site_requests": recorder.site_requests}
    if recorder.aws_calls:
        return {**base, "outcome": REACHED_AWS, "aws_calls": sorted(set(recorder.aws_calls))}
    if refused_as_operator_only:
        return {**base, "outcome": COULD_NOT_RUN_OFFLINE, "cause": CAUSE_OPERATOR_LANE}
    cause = None
    if recorder.network_attempts:
        cause = CAUSE_NETWORK
    elif recorder.program_attempts:
        cause = CAUSE_SUBPROCESS
    elif timed_out:
        cause = CAUSE_TIME_LIMIT
    elif error_name == "FileNotFoundError":
        cause = CAUSE_NEEDS_A_FILE
    elif error_name:
        cause = CAUSE_CRASHED
    elif printed_usage_only:
        cause = CAUSE_ONLY_PRINTED_USAGE
    elif exit_code == 2:
        cause = CAUSE_REFUSED
    elif exit_code != 0:
        cause = CAUSE_ENDED_EARLY
    if cause:
        return {**base, "outcome": COULD_NOT_RUN_OFFLINE, "cause": cause, **({"error": error_name} if error_name else {}), "exit_code": exit_code,
                **({"first_stderr_line": first_stderr_line} if first_stderr_line and not error_name else {})}
    return {**base, "outcome": SITE_API_ONLY if recorder.site_requests else NO_EXTERNAL_CALLS}


def probed_verbs(files: dict[str, dict[str, Any]] | None = None) -> list[Any]:
    """Every command-line only verb the ledger lists, as its grammar row, in the order of the grammar."""
    from ..command_registry import GRAMMAR

    listed = ledger.entries_of("verbs", files)
    return [verb for verb in GRAMMAR if verb.words in listed and verb.cli_function]


def expected_on_the_callers_token(entry: dict[str, Any]) -> bool:
    """True when the ledger says the verb runs on the signed-in lane (lane cli) or on this machine alone: neither may reach AWS."""
    return entry.get("lane") == LANE_OF_THE_SIGNED_IN_CALLER or entry.get("category") == CATEGORY_OF_LOCAL_VERBS


def may_need_aws(entry: dict[str, Any]) -> bool:
    return entry.get("category") in CATEGORIES_THAT_MAY_NEED_AWS


def run_probe(files: dict[str, dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    entries = ledger.entries_of("verbs", files)
    results = {}
    for verb in probed_verbs(files):
        entry = entries[verb.words][1]
        record = probe_verb(verb)
        if record.get("cause") == CAUSE_OPERATOR_LANE:
            record["operator_lane_run"] = probe_verb(verb, operator_lane=True)
        results[verb.words] = {**record, "ledger_category": entry["category"], "ledger_lane": entry["lane"],
                               "expected_on_the_callers_token": expected_on_the_callers_token(entry)}
    return dict(sorted(results.items()))


def reached_aws_without_a_reason(results: dict[str, dict[str, Any]], files: dict[str, dict[str, Any]] | None = None) -> list[str]:
    """Verbs the ledger says run on the caller's token (or only here) that reached AWS, and whose category is not one that is allowed to."""
    entries = ledger.entries_of("verbs", files)
    return sorted(words for words, record in results.items()
                  if record["outcome"] == REACHED_AWS and record["expected_on_the_callers_token"] and not may_need_aws(entries[words][1]))


def inconclusive_words(results: dict[str, dict[str, Any]]) -> list[str]:
    return sorted(words for words, record in results.items() if record["outcome"] == COULD_NOT_RUN_OFFLINE and record["cause"] != CAUSE_OPERATOR_LANE)


def operator_lane_counts(results: dict[str, dict[str, Any]]) -> dict[str, int]:
    """For the verbs the signed-in lane refuses as operator commands: what each did when run with the AWS lane switched on and AWS still refused."""
    counts = {outcome: 0 for outcome in OUTCOMES}
    for record in results.values():
        if "operator_lane_run" in record:
            counts[record["operator_lane_run"]["outcome"]] += 1
    return counts


def counts_by_outcome(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, Any] = {outcome: 0 for outcome in OUTCOMES}
    causes: dict[str, int] = {}
    for record in results.values():
        counts[record["outcome"]] += 1
        if record["outcome"] == COULD_NOT_RUN_OFFLINE:
            causes[record["cause"]] = causes.get(record["cause"], 0) + 1
    return {**counts, "could_not_run_offline_by_cause": dict(sorted(causes.items())), "operator_lane_run_of_the_refused": operator_lane_counts(results)}


def build_report(results: dict[str, dict[str, Any]], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """The file's content. The two lists of accepted findings only ever shrink: a regeneration keeps the old entry only while the verb still has that finding."""
    reached = reached_aws_without_a_reason(results)
    inconclusive = inconclusive_words(results)
    if previous is None:
        accepted_reaching, accepted_inconclusive = reached, inconclusive
    else:
        accepted_reaching = sorted(set(previous["accepted"]["reached_aws_on_the_callers_token"]) & set(reached))
        accepted_inconclusive = sorted(set(previous["accepted"]["inconclusive"]) & set(inconclusive))
    return {"summary": counts_by_outcome(results),
            "accepted": {"reached_aws_on_the_callers_token": accepted_reaching, "inconclusive": accepted_inconclusive},
            "verbs": results}


def load_report() -> dict[str, Any]:
    return json.loads(RESULTS_PATH.read_text())


def write_report(report: dict[str, Any]) -> None:
    RESULTS_PATH.write_text(json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False) + "\n")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Probe every command-line only verb with AWS refused, and write data/cli_only/_probe_results.json.")
    parser.add_argument("--write", action="store_true", help="Write the results file; without it the results are printed.")
    options = parser.parse_args(arguments)
    results = run_probe()
    previous = load_report() if RESULTS_PATH.exists() else None
    report = build_report(results, previous)
    if options.write:
        write_report(report)
    print(json.dumps(report["summary"], indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
