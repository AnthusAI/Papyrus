"""Steps for features_backend/mcp/mcp-system-read.feature: the private tools function, driven as the site's compute role drives it."""
from __future__ import annotations

from features_backend.fixtures.tool_session import connection_arguments
import base64
import importlib.util
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from papyrus_content.command_registry import GRAMMAR, SYSTEM_READ
from papyrus_content.staff_system import SystemSources

ENVIRONMENT = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_SITE_HOST", "PAPYRUS_CMS_AMPLIFY_APP_ID",
               "PAPYRUS_CMS_BRANCH", "PAPYRUS_STAGING_BRANCH", "PAPYRUS_READER_AMPLIFY_APP_ID", "PAPYRUS_MONITORING_TABLE_PARAMETER", "PAPYRUS_SITE_CONFIG")


def _handler():
    path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"
    spec = importlib.util.spec_from_file_location("papyrus_mcp_handler_system", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _token(claims):
    part = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")   # noqa: E731
    return f"{part({'alg': 'none'})}.{part(claims)}.signature"


class Amplify:
    def __init__(self):
        self.calls = []

    def list_jobs(self, **arguments):
        self.calls.append(arguments)
        return {"jobSummaries": [{"jobId": "7", "status": "SUCCEED", "jobType": "RELEASE", "commitId": "abc", "commitMessage": "Ship it",
                                  "startTime": datetime(2026, 12, 8, 1, tzinfo=timezone.utc)}]}


@given("a site with MCP and its builds configured")
def site(context):
    saved = {key: os.environ.get(key) for key in ENVIRONMENT}

    def restore():
        for key, value in saved.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)

    context.add_cleanup(restore)
    for key in ENVIRONMENT:
        os.environ.pop(key, None)
    os.environ.update({"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", "PAPYRUS_SITE_HOST": "news.example",
                       "PAPYRUS_CMS_AMPLIFY_APP_ID": "app-cms", "PAPYRUS_CMS_BRANCH": "main"})
    context.handler, context.claims, context.amplify, context.table_reads = _handler(), {}, Amplify(), []

    def table():
        context.table_reads.append(1)
        raise AssertionError("the ledger must not be read")

    sources = patch.object(SystemSources, "from_environment", classmethod(lambda cls, environment=None, **fakes: cls(lambda: context.amplify, table, lambda: None, os.environ)))
    sources.start()
    context.add_cleanup(sources.stop)


@given("the site's cost ledger is configured")
def ledger(context):
    os.environ.update({"PAPYRUS_TENANT_ID": "news", "PAPYRUS_MONITORING_TABLE_PARAMETER": "/papyrus/monitoring/table-name"})


@given('the site serves the tenant "{tenant}"')
def tenant(context, tenant):
    os.environ["PAPYRUS_TENANT_ID"] = tenant


@given('the person\'s sign-in carries the group "{group}"')
def group(context, group):
    context.claims = {"cognito:groups": [group]}


@given('the person\'s tenant sign-in for "{tenant}" carries the group "{group}"')
def group_for_tenant(context, tenant, group):
    context.claims = {"cognito:groups": [group], "papyrus_tenant_admin": tenant}


@given("the build service reports a successful release job")
def build_service(context):
    context.amplify = Amplify()


def _call(context, tool, command):
    principal = {"kind": "staff", "subject": "someone", "idToken": _token(context.claims)}
    context.result = context.handler.handler({"operation": "call", "principal": principal, "name": tool, "arguments": connection_arguments({"command": command})}, None)
    context.answer = context.result["structuredContent"]


@when('the person runs "{command}" on the read tool')
def read_tool(context, command):
    _call(context, "papyrus", command)


@when('the person runs "{command}" on the write tool')
def write_tool(context, command):
    _call(context, "papyrus_write", command)


@then('the answer lists the "{target}" build with its job "{job}" as "{status}"')
def lists_build(context, target, job, status):
    builds = {item["target"]: item for item in context.answer["result"]["targets"]}
    assert context.answer["ok"] is True and builds[target]["jobs"][0]["jobId"] == job and builds[target]["jobs"][0]["status"] == status, context.answer


@then("the build service was asked for {count:d} jobs")
def asked(context, count):
    assert context.amplify.calls == [{"appId": "app-cms", "branchName": "main", "maxResults": count}], context.amplify.calls


@then('the answer is the error "{code}" naming the site\'s admin group')
def forbidden_admin(context, code):
    error = context.answer["error"]
    assert error["code"] == code and "site's admin group (admin)" in error["message"], context.answer


@then("nothing was read from the build service or the ledger")
def nothing_read(context):
    assert context.amplify.calls == [] and context.table_reads == []


@then('the help lists "{words}" and none of the admin group\'s system reads')
def help_lists_no_admin_read(context, words):
    text = context.answer["result"]["text"]
    listed = {" ".join(line.split("  [")[0].split(" <")[0].split()) for line in text.splitlines() if "  [" in line}
    admin_reads = {verb.words.removeprefix("system ") for verb in GRAMMAR if verb.noun == "system" and verb.lane == SYSTEM_READ}
    assert words in listed and admin_reads and not listed & admin_reads, text


@then('the answer is the error "wrong_tool" naming the read tool')
def wrong_tool(context):
    error = context.answer["error"]
    assert error["code"] == "wrong_tool" and "Run it with papyrus." in error["message"], context.answer
