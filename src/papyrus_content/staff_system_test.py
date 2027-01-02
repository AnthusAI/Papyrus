"""The ``papyrus system`` commands (PPY-7f1d9e): the four reads against fake clients, the admin rule, and the operator commands that wrap the old ones."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, ToolForbidden
from .staff_system import SYSTEM_READ_COMMANDS, SystemSources, configured_system_commands

ADMIN = Principal("staff", "ada", is_agent=True)
OPERATOR = Principal("staff", "cli", is_operator=True)
ENVIRONMENT = {"PAPYRUS_CMS_AMPLIFY_APP_ID": "app-cms", "PAPYRUS_CMS_BRANCH": "main", "PAPYRUS_READER_AMPLIFY_APP_ID": "app-reader", "PAPYRUS_READER_BRANCH": "live",
               "PAPYRUS_STAGING_BRANCH": "staging", "PAPYRUS_TENANT_ID": "news", "PAPYRUS_MONITORING_TABLE_PARAMETER": "/papyrus/monitoring/table-name",
               "PAPYRUS_SITE_BUCKET": "site-bucket", "PAPYRUS_SITE_CONFIG": json.dumps({"publication": "news", "tenant": "news"})}


class Amplify:
    def __init__(self):
        self.calls = []

    def list_jobs(self, **arguments):
        self.calls.append(arguments)
        return {"jobSummaries": [{"jobId": "7", "status": "SUCCEED", "jobType": "RELEASE", "commitId": "abc", "commitMessage": "m" * 200,
                                  "startTime": datetime(2026, 12, 8, 1, tzinfo=timezone.utc), "endTime": datetime(2026, 12, 8, 2, tzinfo=timezone.utc)}]}


class Table:
    def __init__(self, items):
        self.items, self.keys = items, []

    def get_item(self, Key, ConsistentRead=False):
        self.keys.append(Key["pk"])
        return {"Item": self.items[Key["pk"]]} if Key["pk"] in self.items else {}


class Client:
    tenant_id = None

    def __init__(self, corpora=(), settings=None):
        self.corpora, self.settings = list(corpora), settings

    def list_by_index(self, index, value, **options):
        assert index == "knowledgeCorporaByRoleAndName"
        return [row for row in self.corpora if row.get("role") == value]

    def graphql(self, query, variables=None):
        if "GetEditorialCheckSettings" in query:
            return {"getEditorialCheckSettings": self.settings}
        if "ListPublishSettings" in query or "publish" in query.lower():
            return {"getPublishSettings": {"id": "publish-gate", "settings": json.dumps({"approval": "required"})}}
        raise AssertionError(query)

    def get_record(self, model, record_id):
        return {"id": record_id, "settings": json.dumps({"approval": "required"})}


def staff(client=None, *, admin=True, environment=ENVIRONMENT, amplify=None, table=None, s3=None):
    adapter = StaffReads(client or Client())
    adapter.site_admin = admin
    adapter.system_sources = SystemSources.from_environment(environment, amplify=lambda: amplify, table=lambda: table, s3=lambda: s3)
    return adapter


def test_deployments_status_lists_recent_jobs_for_each_configured_target():
    amplify = Amplify()
    result = staff(amplify=amplify).system_deployments_status(ADMIN, limit=3)
    assert [(item["target"], item["appId"], item["branch"]) for item in result["targets"]] == [("cms", "app-cms", "main"), ("reader", "app-reader", "live"), ("staging", "app-cms", "staging")]
    assert amplify.calls[0] == {"appId": "app-cms", "branchName": "main", "maxResults": 3}
    job = result["targets"][0]["jobs"][0]
    assert job["status"] == "SUCCEED" and len(job["commitMessage"]) == 120 and job["startTime"] == "2026-12-08T01:00:00+00:00"
    with pytest.raises(InvalidArgument, match="PAPYRUS_CMS_AMPLIFY_APP_ID"):
        staff(environment={}, amplify=amplify).system_deployments_status(ADMIN)


def test_costs_summary_reads_the_ai_scope_for_each_cycle_and_the_halt():
    from . import spend_ledger

    now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)   # a Wednesday mid-month: the day, week and month cycles start on different days
    items = {spend_ledger.partition_key("news", "ai:rating", spend_ledger.cycle_start("week", now)): {"microUsd": 1_250_000, "calls": 4, "unpricedCalls": 1},
             spend_ledger.halt_key("news"): {"reason": "over budget"}}
    table = Table(items)
    result = staff(table=table).system_costs_summary(ADMIN, responsibility="rating", now=now)
    assert result["scope"] == "ai:rating" and result["tenant"] == "news" and result["halted"] == "over budget"
    assert {cycle["period"]: cycle["usd"] for cycle in result["cycles"]} == {"day": "0", "week": "1.25", "month": "0"}
    week = next(cycle for cycle in result["cycles"] if cycle["period"] == "week")
    assert week["calls"] == 4 and week["partial"] is True and week["unpricedCalls"] == 1
    assert [cycle["period"] for cycle in staff(table=table).system_costs_summary(ADMIN, period="month", now=now)["cycles"]] == ["month"]


def test_costs_summary_needs_a_tenant():
    environment = {key: value for key, value in ENVIRONMENT.items() if key != "PAPYRUS_TENANT_ID"}
    with pytest.raises(InvalidArgument, match="needs the site's tenant"):
        staff(environment=environment, table=Table({})).system_costs_summary(ADMIN)


class S3:
    def __init__(self, objects):
        self.objects, self.gets = objects, []

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            error = Exception("missing")
            error.response = {"Error": {"Code": "404"}}
            raise error
        return {"ContentLength": len(self.objects[Key]) if isinstance(self.objects[Key], bytes) else self.objects[Key], "LastModified": datetime(2026, 12, 1, tzinfo=timezone.utc)}

    def get_object(self, Bucket, Key):
        self.gets.append(Key)
        return {"Body": type("Body", (), {"read": lambda self_: self.objects[Key]})()}


def test_corpora_status_reads_records_and_catalog_heads_without_whole_table_reads():
    catalog = json.dumps({"items": [{"item_id": "a"}, {"item_id": "b"}]}).encode()
    s3 = S3({"corpora/news/metadata/catalog.json": catalog, "corpora/huge/metadata/catalog.json": 9 * 1024 * 1024})
    client = Client(corpora=[{"id": "knowledge-corpus-news", "role": "canonical", "itemCount": 2}, {"id": "knowledge-corpus-gone", "role": "source", "itemCount": 5},
                             {"id": "knowledge-corpus-huge", "role": "supporting", "itemCount": 1}, {"id": "knowledge-corpus-off", "role": "archive", "itemCount": 3}])
    result = staff(client, s3=s3).system_corpora_status(ADMIN)
    by_key = {item["key"]: item for item in result["corpora"]}
    assert by_key["news"]["catalog"]["items"] == 2 and by_key["news"]["issues"] == [] and by_key["news"]["s3Prefix"] == "s3://site-bucket/corpora/news/"
    assert by_key["gone"]["issues"] == ["missing_s3_catalog"] and by_key["gone"]["catalog"]["exists"] is False
    assert by_key["huge"]["issues"] == ["catalog_not_readable"] and "larger than 5 MB" in by_key["huge"]["catalog"]["note"]
    assert s3.gets == ["corpora/news/metadata/catalog.json"]   # an over-size catalog is never downloaded
    mismatch = staff(Client(corpora=[{"id": "knowledge-corpus-news", "role": "canonical", "itemCount": 9}]), s3=s3).system_corpora_status(ADMIN, corpusKey="news")
    assert mismatch["corpora"][0]["issues"] == ["s3_not_registered_in_graphql"]
    with pytest.raises(NotFound):
        staff(client, s3=s3).system_corpora_status(ADMIN, corpusKey="nope")


def test_config_show_combines_the_snapshot_editorial_settings_and_publish_approval(monkeypatch):
    monkeypatch.setattr("papyrus_content.publish_gate.publish_approval", lambda client: "required")
    client = Client(settings={"id": "settings", "settings": json.dumps({"enabled": True, "languages": {"primary": "en", "enabled": ["en", "es-419"], "public": ["es-419"], "prefixes": {"es-419": "x"}}})})
    result = staff(client).system_config_show(ADMIN)
    assert result["site"]["publication"] == "news" and result["publishApproval"] == "required"
    assert result["editorial"] == {"enabled": True, "languages": {"primary": "en", "enabled": ["en", "es-419"], "public": ["es-419"]}}
    assert staff(client, environment={}).system_config_show(ADMIN)["site"] == {"source": "unavailable"}


def test_system_reads_refuse_a_non_admin_principal_and_allow_the_operator():
    for method, arguments in (("system_config_show", {}), ("system_costs_summary", {}), ("system_costs_impact", {}), ("system_corpora_status", {}), ("system_deployments_status", {})):
        with pytest.raises(ToolForbidden, match="admin group"):
            getattr(staff(admin=False), method)(ADMIN, **arguments)
    assert staff(admin=False, amplify=Amplify()).system_deployments_status(OPERATOR)["targets"]


def test_the_configured_commands_follow_the_environment():
    assert configured_system_commands({}) == {"system config show", "system corpora show"}
    assert configured_system_commands({"PAPYRUS_CMS_AMPLIFY_APP_ID": "a"}) >= {"system deployments show"}
    assert "system costs show" not in configured_system_commands({"PAPYRUS_TENANT_ID": "t"})
    assert "system costs impact" in configured_system_commands({"PAPYRUS_TENANT_ID": "t"})
    assert configured_system_commands(ENVIRONMENT) == SYSTEM_READ_COMMANDS


# --- the operator commands -------------------------------------------------------------------------------------------------------------------

def test_an_operator_command_hands_its_words_unparsed_to_the_command_it_replaced(monkeypatch):
    from . import cli as content_cli
    from . import system_cli

    ran = []
    monkeypatch.setattr(content_cli, "dispatch", lambda group, command, flags: ran.append((group, command, flags)))
    monkeypatch.setattr(content_cli, "load_dotenv", lambda: None)
    assert system_cli.pages_project(["--all", "--bucket", "b", "--json"]) == 0
    assert system_cli.config_set_publish_approval(["--approval", "required"]) == 0
    assert system_cli.content_list_published([]) == 0
    assert ran == [("content", "project", ["--all", "--bucket", "b", "--json"]), ("content", "publish-gate", ["set", "--approval", "required"]), ("content", "list", ["articles"])]


def test_an_operator_command_answers_help_from_its_usage_entry_and_runs_nothing(monkeypatch, capsys):
    from . import cli as content_cli
    from . import system_cli

    monkeypatch.setattr(content_cli, "dispatch", lambda *arguments: pytest.fail("help must run nothing"))
    assert system_cli.pages_project(["--help"]) == 0
    assert capsys.readouterr().out.startswith("Usage: papyrus system pages project")
    assert system_cli.site_copy(["-h"]) == 0
    assert capsys.readouterr().out.startswith("Usage: papyrus system site copy")


def test_every_operator_function_names_a_real_old_command_and_a_typed_verb():
    from .cli import PORTED_COMMANDS
    from .command_registry import BY_PATH, GRAMMAR, OPERATOR_WRITE, PARITY
    from .system_cli import CONTENT_COMMANDS

    moved_onto_both_surfaces = {name for name, (key, *_rest) in CONTENT_COMMANDS.items() if key in PARITY.declarations}   # parity/A15_test.py covers these
    for name, (key, group, command, leading) in CONTENT_COMMANDS.items():
        assert f"{group}:{command}" in PORTED_COMMANDS, name
        if name in moved_onto_both_surfaces:
            assert BY_PATH[tuple(key.split())].cli_function == "", key
            continue
        verb = BY_PATH[tuple(key.split())]
        assert verb.cli_function == f"system_cli:{name}" and verb.lane == OPERATOR_WRITE and verb.options is not None, key
    functions = {verb.cli_function.split(":")[1] for verb in GRAMMAR if verb.cli_function.startswith("system_cli:")}
    assert functions == (set(CONTENT_COMMANDS) - moved_onto_both_surfaces) | {"site_copy", "content_convert_guideline_files"}
