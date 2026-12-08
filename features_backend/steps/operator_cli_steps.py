from __future__ import annotations

import json
import os
import shlex
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import yaml
from behave import given, then, when

from papyrus.operator.commands.references import accepted_flags_for
from papyrus.operator.pod_references import find_reference_by_url, normalize_reference_url


def _run_papyrus(context, command: str, *, clean_env: bool = False) -> None:
    context.last_command = command
    from features_backend.fixtures.tool_session import AGENT_ENV

    env = {} if clean_env else os.environ.copy()
    env.update(AGENT_ENV)
    env["PYTHONPATH"] = f"{context.repo_root / 'src'}:{context.repo_root}"
    if context.config_path:
        env["PAPYRUS_OPERATOR_CONFIG"] = str(context.config_path)
    if getattr(context, "fixture_root_active", False) and not getattr(context, "pod_root", None):
        env["PAPYRUS_OPERATOR_FIXTURE_ROOT"] = str(context.fixture_root)
    if getattr(context, "no_aws_credentials", False):
        for name in (
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
            "AWS_PROFILE",
            "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
            "AWS_CONTAINER_CREDENTIALS_FULL_URI",
            "AWS_WEB_IDENTITY_TOKEN_FILE",
        ):
            env.pop(name, None)
        env["AWS_EC2_METADATA_DISABLED"] = "true"
        env["AWS_CONFIG_FILE"] = os.devnull
        env["AWS_SHARED_CREDENTIALS_FILE"] = os.devnull

    graphql_stub_endpoint = getattr(context, "graphql_stub_endpoint", None)
    if graphql_stub_endpoint:
        env["PAPYRUS_GRAPHQL_ENDPOINT"] = graphql_stub_endpoint
        env["SSL_CERT_FILE"] = str(context.graphql_stub_certificate_path)
        env["AWS_ACCESS_KEY_ID"] = "AKIDEXAMPLE"
        env["AWS_SECRET_ACCESS_KEY"] = "secret-example"
        env.pop("AWS_PROFILE", None)

    argv = shlex.split(command)
    if argv and argv[0] == "papyrus":
        argv = argv[1:]

    completed = subprocess.run(
        [sys.executable, "-m", "papyrus.cli", *argv],
        cwd=context.repo_root,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    context.last_result = completed


@given("the operator CLI fixture root is available")
def step_fixture_root(context):
    assert context.fixture_root.exists()


@given('operator CLI config selects backend "{backend}"')
def step_config_backend(context, backend):
    context.pending_backend = backend
    _write_config(context)


@given('operator CLI config sets default corpus key "{corpus_key}"')
def step_config_corpus(context, corpus_key):
    context.pending_corpus = corpus_key
    _write_config(context)


@given('the cloud references fixture is loaded')
def step_cloud_references_fixture(context):
    context.fixture_root_active = True


@given("the cloud assignments fixture is loaded")
def step_cloud_assignments_fixture(context):
    context.fixture_root_active = True


@given('the local pod fixture "anthus-blog" is configured')
def step_local_pod_fixture(context):
    context.fixture_root_active = True
    context.pending_backend = "local"
    _write_config(context)


@given("no operator CLI fixtures are loaded")
def step_no_fixtures(context):
    context.fixture_root_active = False


@given("a site's GraphQL endpoint is named with PAPYRUS_GRAPHQL_ENDPOINT")
def step_endpoint_named(context):
    os.environ["PAPYRUS_GRAPHQL_ENDPOINT"] = "https://127.0.0.1:9/graphql"   # nothing listens here; the command must stop at credentials first


@given("the operator lane is named on purpose with PAPYRUS_GRAPHQL_AUTH=iam")
def step_operator_lane_named(context):
    os.environ["PAPYRUS_GRAPHQL_AUTH"] = "iam"   # restored after the scenario (features_backend/environment.py)


@given("no AWS credentials are available")
def step_no_aws_credentials(context):
    context.no_aws_credentials = True


class _RejectingGraphQLHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = b'{"message":"The security token included in the request is expired"}'
        self.send_response(self.server.rejection_status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


@given("a GraphQL endpoint that rejects credentials with status {status_code:d}")
def step_graphql_endpoint_rejecting_credentials(context, status_code):
    certificate_directory = Path(tempfile.mkdtemp(prefix="operator-cli-tls-"))
    context.tmp_dirs.append(certificate_directory)
    certificate_path = certificate_directory / "certificate.pem"
    private_key_path = certificate_directory / "key.pem"
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(private_key_path), "-out", str(certificate_path),
            "-days", "1", "-subj", "/CN=localhost",
            "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
        ],
        check=True,
        capture_output=True,
    )
    server = HTTPServer(("127.0.0.1", 0), _RejectingGraphQLHandler)
    tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls_context.load_cert_chain(certificate_path, private_key_path)
    server.socket = tls_context.wrap_socket(server.socket, server_side=True)
    server.rejection_status_code = status_code
    context.graphql_stub_certificate_path = certificate_path
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    context.graphql_stub_endpoint = f"https://127.0.0.1:{server.server_port}/graphql"
    context.graphql_stub_server = server


@when("I run `{command}`")
def step_run_command(context, command):
    _run_papyrus(context, command)


@when("I run `{command}` from a clean environment without PYTHONPATH")
def step_run_clean_command(context, command):
    _run_papyrus(context, command, clean_env=True)


@when("I compare accepted flags for `{command}`")
def step_compare_flags(context, command):
    context.flag_command = command


@then("the exit code should be {code:d}")
def step_exit_code(context, code):
    assert context.last_result is not None
    assert context.last_result.returncode == code, context.last_result.stderr


@then("stderr should be empty")
def step_stderr_empty(context):
    assert (context.last_result.stderr or "").strip() == ""


@then('stderr should contain "{text}"')
def step_stderr_contains(context, text):
    assert text in (context.last_result.stderr or ""), context.last_result.stderr


@then('stdout should mention `list` and `show`')
def step_stdout_mentions_list_and_show(context):
    output = context.last_result.stdout or ""
    assert "list" in output
    assert "show" in output


@then('stderr should mention `local` and `cloud`')
def step_stderr_mentions_backends(context):
    stderr = context.last_result.stderr or ""
    assert "local" in stderr
    assert "cloud" in stderr


@given('the writable local pod fixture "anthus-blog" is configured')
def step_writable_local_pod_fixture(context):
    context.fixture_root_active = False
    context.pending_backend = "local"
    context.pod_root = _copy_writable_pod(context)
    context.include_default_story = True
    _write_config(context)


@given('the writable local pod fixture "anthus-blog" is configured without default story')
def step_writable_local_pod_without_default_story(context):
    context.fixture_root_active = False
    context.pending_backend = "local"
    context.pod_root = _copy_writable_pod(context)
    context.include_default_story = False
    _write_config(context)


@given('local pod story "{story_id}" has an accepted reference for URL "{url}"')
def step_local_pod_accepted_reference(context, story_id, url):
    pod_root = _active_pod_root(context)
    refs_dir = pod_root / "stories" / story_id / "references"
    refs_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "id": "ref-pod-accepted",
        "status": "accepted",
        "title": "Compaction Cliff",
        "corpus": "threat-intelligence",
        "url": normalize_reference_url(url),
        "why": "Accepted reference that must not be clobbered.",
        "story": story_id,
    }
    (refs_dir / "ref-pod-accepted.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


@then('stdout should contain "{text}"')
def step_stdout_contains(context, text):
    assert text in (context.last_result.stdout or "")


@then('stdout should report url "{url}"')
def step_stdout_reports_url(context, url):
    assert f"url: {url}" in (context.last_result.stdout or "")


@then('stdout should report why "{why}"')
def step_stdout_reports_why(context, why):
    assert f"why: {why}" in (context.last_result.stdout or "")


@then('the local pod reference file for URL "{url}" should still have status "{status}"')
def step_reference_file_status(context, url, status):
    record = find_reference_by_url(_active_pod_root(context), corpus_key="threat-intelligence", url=url)
    assert record is not None, f"no reference found for {url}"
    assert record.status == status


@then('the local pod reference file for URL "{url}" should not exist')
def step_reference_file_missing(context, url):
    record = find_reference_by_url(_active_pod_root(context), corpus_key="threat-intelligence", url=url)
    assert record is None


@then('stderr should mention `{item}`')
def step_stderr_mentions_item(context, item):
    assert item in (context.last_result.stderr or "")


@then('stderr should not mention `{item}`')
def step_stderr_not_mentions_item(context, item):
    assert item not in (context.last_result.stderr or "")


@then('stderr should not contain "{text}"')
def step_stderr_not_contains(context, text):
    assert text not in (context.last_result.stderr or "")


@then('stderr should not contain a Python traceback')
def step_no_traceback(context):
    assert "Traceback" not in (context.last_result.stderr or "")


@then('stdout should mention `references`, `assignments`, and `knowledge`')
def step_stdout_mentions_groups(context):
    output = context.last_result.stdout or ""
    for item in ("references", "assignments", "knowledge"):
        assert item in output


@then('stdout should mention `{item}`')
def step_stdout_mentions(context, item):
    assert item in (context.last_result.stdout or "")


@then("stdout should list the available `{group}` subcommands")
def step_stdout_lists_subcommands(context, group):
    output = context.last_result.stdout or ""
    assert group in output
    # A group that moved to the grammar (references, knowledge) prints its own help, which starts with the group's name instead of a usage line.
    assert "usage:" in output.lower() or "Usage:" in output or output.startswith(f"papyrus {group} ")


@then("stdout should explain that backend selection comes from project config or `--backend`")
def step_stdout_backend_help(context):
    output = context.last_result.stdout or ""
    assert "--backend" in output
    assert "config" in output.lower()


@then('stdout should report backend "{backend}"')
def step_stdout_reports_backend(context, backend):
    assert f"backend={backend}" in (context.last_result.stdout or "")


@then('stdout should report corpus key "{corpus_key}"')
def step_stdout_reports_corpus(context, corpus_key):
    assert f"corpusKey={corpus_key}" in (context.last_result.stdout or "")


@then("stdout should not require `--corpus-key` on the command line")
def step_no_corpus_flag_required(context):
    assert "--corpus-key" not in context.last_command


@then("stdout should be tabular operator output")
def step_tabular_output(context):
    lines = [line for line in (context.last_result.stdout or "").splitlines() if line.strip()]
    assert len(lines) >= 2
    assert "\t" in lines[-1] or "\t" in lines[0]


@then("stdout header should include columns:")
def step_header_columns(context):
    header_line = _table_header(context)
    for row in context.table:
        assert row["column"] in header_line


@then('stdout row kind should be "{kind}"')
def step_row_kind(context, kind):
    for line in _table_body_lines(context):
        assert line.split("\t", 1)[0] == kind


@then('stdout should contain reference id "{reference_id}"')
def step_contains_reference(context, reference_id):
    assert reference_id in (context.last_result.stdout or "")


@then('stdout should contain assignment id "{assignment_id}"')
def step_contains_assignment(context, assignment_id):
    assert assignment_id in (context.last_result.stdout or "")


@then('stdout should contain story id "{story_id}"')
def step_contains_story(context, story_id):
    assert story_id in (context.last_result.stdout or "")


@then('every listed reference should have status "{status}"')
def step_every_reference_status(context, status):
    for line in _table_body_lines(context):
        parts = line.split("\t")
        assert parts[1] == status


@then("stdout should read pod artifacts from the Kanbus project")
def step_reads_pod_artifacts(context):
    assert "pod-reference" in (context.last_result.stdout or "")


@then("stdout should not read a revived local Markdown content store")
def step_no_markdown_store(context):
    output = context.last_result.stdout or ""
    assert "content/articles" not in output


@then("stdout should be a single reference detail block")
def step_reference_detail_block(context):
    output = context.last_result.stdout or ""
    assert output.startswith("reference\n")
    assert "kind:" in output
    assert "id:" in output


@then('stdout should report kind "{kind}"')
def step_report_kind(context, kind):
    assert f"kind: {kind}" in (context.last_result.stdout or "")


@then('stdout should report id "{identifier}"')
def step_report_id(context, identifier):
    assert f"id: {identifier}" in (context.last_result.stdout or "")


@then("stdout should not label any row as a pod story")
def step_no_pod_story(context):
    for line in _table_body_lines(context):
        assert not line.startswith("pod-story")


@then("stdout should not label any row as a newsroom-assignment")
def step_no_newsroom_assignment(context):
    for line in _table_body_lines(context):
        assert not line.startswith("newsroom-assignment")


@then("stdout help context should direct board work to `kbs`")
def step_kbs_hint(context):
    assert "kbs" in (context.last_result.stdout or "")


@then("stdout should explain that cloud rows are GraphQL Assignment records")
def step_help_cloud_assignments(context):
    assert "GraphQL Assignment" in (context.last_result.stdout or "")


@then("stdout should explain that local rows are Kanbus pod stories")
def step_help_local_stories(context):
    assert "pod stor" in (context.last_result.stdout or "").lower()


@then("stdout should state that `kbs` owns board columns and transitions")
def step_help_kbs_owns_board(context):
    output = context.last_result.stdout or ""
    assert "kbs" in output
    assert "transitions" in output.lower() or "columns" in output.lower()


@then("local and cloud should accept the same flags:")
def step_same_flags(context):
    command = context.flag_command
    flags = {row["flag"] for row in context.table}
    assert accepted_flags_for(command) == flags


def _copy_writable_pod(context) -> Path:
    source = context.fixture_root / "local-pod" / "anthus-blog"
    tmp_dir = Path(tempfile.mkdtemp(prefix="operator-cli-pod-"))
    context.tmp_dirs.append(tmp_dir)
    shutil.copytree(source, tmp_dir, dirs_exist_ok=True)
    return tmp_dir


def _active_pod_root(context) -> Path:
    if getattr(context, "pod_root", None):
        return context.pod_root
    return context.fixture_root / "local-pod" / "anthus-blog"


def _write_config(context) -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="operator-cli-config-"))
    context.tmp_dirs.append(tmp_dir)
    pod_path = getattr(context, "pod_root", None) or (context.fixture_root / "local-pod" / "anthus-blog")
    local_section: dict[str, str] = {"podPath": str(pod_path)}
    if getattr(context, "include_default_story", True):
        local_section["defaultStory"] = "ANTH-33c4de"
    config = {
        "backend": getattr(context, "pending_backend", "cloud"),
        "defaultCorpusKey": getattr(context, "pending_corpus", "threat-intelligence"),
        "publicationKey": getattr(context, "pending_corpus", "threat-intelligence"),
        "local": local_section,
        "cloud": {"graphqlEndpoint": "https://example.appsync-api.example.com/graphql"},
    }
    context.config_path = tmp_dir / "operator-cli.config.yaml"
    context.config_path.write_text(yaml.safe_dump(config), encoding="utf-8")


def _table_header(context) -> str:
    for line in (context.last_result.stdout or "").splitlines():
        if line.startswith("kind\t"):
            return line
    raise AssertionError("missing tabular header")


def _table_body_lines(context) -> list[str]:
    lines = []
    for line in (context.last_result.stdout or "").splitlines():
        if line.startswith("kind\t") or line.startswith("backend=") or line.startswith("corpusKey="):
            continue
        if line.startswith("hint="):
            continue
        if "\t" in line:
            lines.append(line)
    return lines


# --- the version the command prints --------------------------------------------------------------------------------------

@given('the papyrus-newsroom distribution is installed as version "{installed}"')
def step_distribution_installed(context, installed):
    context.version_lookup = lambda _name: installed


@given("the papyrus-newsroom distribution is not installed")
def step_distribution_missing(context):
    from importlib.metadata import PackageNotFoundError

    def missing(name):
        raise PackageNotFoundError(name)

    context.version_lookup = missing


@when("I ask for the papyrus version")
def step_ask_version(context):
    import papyrus

    context.printed_version = papyrus.installed_version(lookup=context.version_lookup)


@then('the printed version is "{expected}"')
def step_printed_version(context, expected):
    assert context.printed_version == expected, context.printed_version


@then("the printed version is the checkout's fallback version")
def step_fallback_version(context):
    import papyrus

    assert context.printed_version == papyrus.SOURCE_CHECKOUT_VERSION
