"""``papyrus procedures apply-definitions`` as the deploy runs it: the command's flags, its output and its exit codes (the rules are in agent-definitions-on-release.feature)."""
import io
import json
import shutil

import pytest
import yaml

from papyrus_content.agent_definitions import cli, definition
from papyrus_content.agent_definitions.release import registered_schedules


class Site:
    def __init__(self):
        self.rows, self.writes = {}, 0

    def list_tenant_rows(self, model, fields):
        return list(self.rows.values())

    def list_row_owners(self, model, **ignored):
        return [{"id": row["id"], "tenantId": row.get("tenantId")} for row in self.rows.values()]

    def get_record(self, model, record_id):
        return self.rows.get(record_id)

    def create_record(self, model, payload):
        self.writes += 1
        self.rows[payload["id"]] = dict(payload)

    def update_record(self, model, payload):
        self.writes += 1
        self.rows[payload["id"]] = {**self.rows[payload["id"]], **payload}


@pytest.fixture
def core(tmp_path):
    folder = tmp_path / "core"
    shutil.copytree(definition.CORE_DIRECTORY, folder, ignore=shutil.ignore_patterns(".*"))
    return folder   # the shipped definitions as they are: the rating agent's procedure is in the registry


def run(argv, site, core, tmp_path):
    out = io.StringIO()
    code = cli.apply_command([*argv, "--core", str(core), "--root", str(tmp_path)], out, client_factory=lambda: site)
    return code, json.loads(out.getvalue())


def test_apply_writes_then_writes_nothing(core, tmp_path):
    site = Site()
    code, body = run([], site, core, tmp_path)
    assert code == 0 and body["result"]["action"] == "apply"
    assert [(item["definitionId"], item["status"], item["applied"]) for item in body["result"]["definitions"]] == [("announce", "new", True), ("assembler", "new", True), ("hygiene", "new", True), ("intake", "new", True), ("rate", "new", True), ("section", "new", True), ("translate", "new", True)]
    record = site.rows["rate"]
    assert record["enabled"] is False and record["definitionVersion"] == 1 and "responsibility" not in record
    written = site.writes
    code, body = run([], site, core, tmp_path)
    assert code == 0 and site.writes == written and body["result"]["definitions"][0]["status"] == "unchanged"


def test_dry_run_reads_and_writes_nothing(core, tmp_path):
    site = Site()
    code, body = run(["--dry-run"], site, core, tmp_path)
    assert code == 0 and body["result"]["action"] == "dry-run" and body["result"]["definitions"][0]["status"] == "new"
    assert site.writes == 0


def test_check_exits_2_on_drift_and_0_when_in_step(core, tmp_path):
    site = Site()
    code, body = run(["--check"], site, core, tmp_path)
    assert code == 2 and body["error"]["code"] == "constraint_conflict" and "announce is missing" in body["error"]["message"] and "rate is missing" in body["error"]["message"]
    run([], site, core, tmp_path)
    code, body = run(["--check"], site, core, tmp_path)
    assert code == 0 and body["result"]["action"] == "check" and site.writes == 14


def test_unknown_procedure_stops_before_any_write(core, tmp_path):
    data = yaml.safe_load((core / "rate.yaml").read_text(encoding="utf-8"))
    data["procedure"] = "nothing.registered"   # a procedure no registry lists
    (core / "rate.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    site = Site()
    code, body = run([], site, core, tmp_path)
    assert code == 2 and "rate: the procedure nothing.registered is not registered" in body["error"]["message"] and site.writes == 0


def test_the_shipped_rating_definition_names_a_registered_procedure(tmp_path):
    site = Site()
    code, body = run(["--dry-run"], site, definition.CORE_DIRECTORY, tmp_path)
    assert code == 0 and body["result"]["definitions"][0]["status"] == "new" and site.writes == 0


def test_a_site_folder_is_read_from_the_root_and_validated_first(core, tmp_path):
    folder = tmp_path / "papyrus-site-agents"
    folder.mkdir()
    (folder / "extra.yaml").write_text("id: extra\n", encoding="utf-8")
    site = Site()
    code, body = run([], site, core, tmp_path)
    assert code == 2 and "extra" in body["error"]["message"] and "Nothing was written" in body["error"]["message"] and site.writes == 0


def test_flags_are_checked(core, tmp_path):
    for argv in (["--dry-run", "--check"], ["--nope"], ["--dir", str(tmp_path / "missing")]):
        code, body = run(argv, Site(), core, tmp_path)
        assert code == 2 and body["ok"] is False


def test_registered_schedules_skip_retired_and_unscheduled():
    live = {"id": "a", "definition": json.dumps({"wakes": {"schedule": {"cron": "0 1 * * *", "timeZone": "UTC"}}})}
    retired = {**live, "id": "b", "definitionRetiredAt": "2026-11-17T00:00:00Z"}
    changes_only = {"id": "c", "definition": json.dumps({"wakes": {"changes": [{"kind": "Item", "change": "step_changed"}]}})}
    assert list(registered_schedules([live, retired, changes_only, {"id": "d"}])) == ["a"]


def test_an_automation_that_carries_a_tenant_id_on_a_site_with_no_tenant_stops_the_apply_and_does_not_name_the_backfill(core, tmp_path):
    site = Site()
    site.list_tenant_rows = lambda model, fields: []   # the untenanted read lists only rows with no tenantId: this one carries one
    site.rows["rate"] = {"id": "rate", "tenantId": "anth-us"}
    code, body = run([], site, core, tmp_path)
    message = body["error"]["message"]
    assert code == 2 and "rate" in message and "carries a tenantId" in message and "this site has no tenant" in message
    assert "clear-tenant-id" in message and "delete the row" in message and "backfill-tenant-id" not in message and site.writes == 0


def test_an_automation_that_exists_without_a_tenant_id_stops_the_apply_and_names_the_backfill(core, tmp_path):
    site = Site()
    site.tenant_id = "alpha"
    site.list_tenant_rows = lambda model, fields: []   # the tenantId index lists nothing: the row carries no tenantId
    site.rows["rate"] = {"id": "rate"}
    code, body = run([], site, core, tmp_path)
    assert code == 2 and "rate" in body["error"]["message"] and "carries no tenantId" in body["error"]["message"]
    assert "content backfill-tenant-id" in body["error"]["message"] and site.writes == 0


class StoreSite(Site):
    tenant_id = "alpha"


def listeners_run(argv, core, tmp_path, store, site=None):
    out = io.StringIO()
    if site is None:
        site = StoreSite()
        run([], site, core, tmp_path)
    code = cli.listeners_command([*argv, "--core", str(core), "--root", str(tmp_path)], out, client_factory=lambda: site, site_store_factory=lambda client: store)
    return code, json.loads(out.getvalue())


def test_listeners_writes_the_index_once_and_check_fails_on_a_difference(core, tmp_path, monkeypatch):
    from papyrus_content.site_store import SiteStore

    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")   # the deploy's own role
    from papyrus_content.site_store_test import FakeS3, FakeTable

    store = SiteStore(FakeS3(), "bucket", FakeTable(), now=lambda: "2026-11-18T00:00:00Z")
    code, body = listeners_run(["--check"], core, tmp_path, store)
    assert code == 2 and body["error"]["code"] == "constraint_conflict" and store.current_version("alpha", "listeners") == 0
    code, body = listeners_run(["--dry-run"], core, tmp_path, store)
    assert code == 0 and body["result"]["action"] == "dry-run" and body["result"]["index"]["applied"] is False and store.current_version("alpha", "listeners") == 0
    code, body = listeners_run([], core, tmp_path, store)
    assert code == 0 and body["result"]["index"]["applied"] is True and store.current_version("alpha", "listeners") == 1
    code, body = listeners_run([], core, tmp_path, store)
    assert code == 0 and body["result"]["index"]["action"] == "unchanged" and store.current_version("alpha", "listeners") == 1
    assert listeners_run(["--check"], core, tmp_path, store)[0] == 0


def test_a_signed_in_session_cannot_write_the_listener_index_and_nothing_is_read(core, tmp_path, monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "user")
    out = io.StringIO()
    code = cli.listeners_command(["--core", str(core), "--root", str(tmp_path)], out,
                                 client_factory=lambda: pytest.fail("no site is read"), site_store_factory=lambda client: pytest.fail("no store is opened"))
    error = json.loads(out.getvalue())["error"]
    assert code == 2 and error["code"] == "not_authorized" and "PAPYRUS_GRAPHQL_AUTH=iam" in error["message"]


def test_listeners_on_an_untenanted_site_write_no_index_and_do_not_stop_the_build(core, tmp_path, monkeypatch):
    # No change feed reads an untenanted site's index (the feed needs PAPYRUS_TENANT_ID), so none is written and the deploy goes on.
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    out, stores = io.StringIO(), []
    code = cli.listeners_command(["--core", str(core), "--root", str(tmp_path)], out, client_factory=lambda: Site(), site_store_factory=stores.append)
    envelope = json.loads(out.getvalue())
    assert code == 0 and envelope["result"] == {"action": "skipped", "index": None} and stores == []
    assert "no tenant" in envelope["warnings"][0] and "woken by a schedule (the cleanup agent) are not affected" in envelope["warnings"][0]


def test_an_untenanted_site_has_no_periodic_lists_and_reads_no_site_store():
    stores = []
    assert cli._lists_for_site(Site(), stores.append) == {} and stores == []


def _real_client(tenant, rows):
    """The real authoring client over an in-memory API: the tenantId index is sparse, and a whole-table list returns every row."""
    from procedures.newsroom.tests.test_tenancy import InMemoryGraphQLBackend, tenant_client

    class Backend(InMemoryGraphQLBackend):
        def _read(self, field, variables):
            if field == "listAutomations":
                return {"items": [dict(row) for row in self.tables.get("Automation", {}).values()], "nextToken": None}
            return super()._read(field, variables)

    backend = Backend()
    backend.tables["Automation"] = {row["id"]: dict(row) for row in rows}
    return tenant_client(backend, tenant), backend


def _stored(automation_id, **extra):
    from papyrus_content import automations as au

    record = au.build_record({"id": automation_id, "title": automation_id, "enabled": False, "procedureKey": "rate_items",
                              "trigger": {"kind": "schedule", "config": {}}}, actor="seed", now="2026-11-17T04:00:00Z")
    return {**au.stored_payload(record), **extra}


def test_an_untenanted_site_plans_from_its_own_untenanted_rows(core):
    from papyrus_content.agent_definitions import release

    client, backend = _real_client(None, [_stored("rate"), _stored("elsewhere", tenantId="other-site")])
    entries, _ = release.plan(client, release.load(None, core), {"rate_items", "announce_story", "assemble_issue", "story.localize", "assign_section", "operations_hygiene", "references.curate"})
    assert {entry.definition_id: entry.status for entry in entries}["rate"] != "new", "the untenanted row 'rate' was not found"
    assert not any("ListAutomationsByTenant" in query for query, _ in backend.queries)
    assert "elsewhere" not in {row["id"] for row in client.list_tenant_rows("Automation", "id")}


def test_a_tenanted_site_still_reads_through_its_tenant_index():
    client, backend = _real_client("alpha", [_stored("rate", tenantId="alpha"), _stored("untenanted"), _stored("other", tenantId="beta")])
    assert {row["id"] for row in client.list_tenant_rows("Automation", "id")} == {"rate"}
    assert all("ListAutomations(" not in query for query, _ in backend.queries)
    assert any("ListAutomationsByTenant" in query for query, _ in backend.queries)


def test_an_untenanted_apply_creates_then_writes_nothing(core, tmp_path):
    client, backend = _real_client(None, [])
    argv = ["--core", str(core), "--root", str(tmp_path)]
    assert cli.apply_command(argv, io.StringIO(), client_factory=lambda: client) == 0
    assert "rate" in backend.tables["Automation"]
    before = {name: dict(row) for name, row in backend.tables["Automation"].items()}
    assert cli.apply_command(argv, io.StringIO(), client_factory=lambda: client) == 0
    assert backend.tables["Automation"] == before


def test_folded_by_is_agent_and_only_for_a_paid_agent():
    import copy

    from papyrus_content.agent_definitions import definition as agent_definition

    data = copy.deepcopy(yaml.safe_load((agent_definition.CORE_DIRECTORY / "assembler.yaml").read_text(encoding="utf-8")))
    assert agent_definition.validate_definition("assembler", data) == []
    for change in ({"foldedBy": "subject"}, {"paid": False}):
        refused = agent_definition.validate_definition("assembler", {**data, **change})
        assert [problem.line for problem in refused] == ["foldedBy"], refused


STAGE_TRIGGER = {"kind": "event", "config": {"event": "story.stage_entered", "onStage": "reporting", "nextStage": "review", "monitorId": "ttab", "publicationId": "distinctive"}}


def site_with_stage_bot(core, tmp_path, trigger=None, automation="bot.one"):
    from papyrus_content.automations import build_record, stored_payload

    data = yaml.safe_load((core / "rate.yaml").read_text(encoding="utf-8"))
    data.update(id="bot-one", responsibility="improve", procedure="rate_items", wakes={"stage": {"on": "reporting", "next": "review"}}, automation=automation,
                operations={"stories_save_version": "draft"})
    folder = tmp_path / "papyrus-site-agents"
    folder.mkdir()
    (folder / "bot-one.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    site = Site()
    record = build_record({"id": "bot.one", "title": "Bot", "enabled": True, "trigger": trigger or STAGE_TRIGGER, "procedureKey": "rate_items"}, actor="test", now="2026-12-11T00:00:00Z")
    site.rows["bot.one"] = stored_payload(record)
    return site


def test_a_definition_registers_onto_the_automation_it_names_and_adds_no_listener(core, tmp_path):
    from papyrus_content import agent_listeners

    site = site_with_stage_bot(core, tmp_path)
    code, body = run([], site, core, tmp_path)
    assert code == 0, body
    entry = next(item for item in body["result"]["definitions"] if item["definitionId"] == "bot-one")
    assert entry["automationId"] == "bot.one" and entry["applied"] is True
    assert "bot-one" not in site.rows and site.rows["bot.one"]["definitionId"] == "bot-one"
    loaded = definition.load_sets(tmp_path / "papyrus-site-agents", core)
    assert not any("bot-one" == agent["agent"] for entries in agent_listeners.build(loaded.definitions)["changes"].values() for agent in entries)


def test_a_definition_whose_wakes_disagree_with_the_automations_trigger_is_refused(core, tmp_path):
    other = {"kind": "event", "config": {**STAGE_TRIGGER["config"], "onStage": "idea", "nextStage": "reporting"}}
    site = site_with_stage_bot(core, tmp_path, trigger=other)
    writes = site.writes
    code, body = run([], site, core, tmp_path)
    assert code == 2 and "entering reporting" in body["error"]["message"] and site.writes == writes


def test_a_definition_never_creates_the_automation_it_names(core, tmp_path):
    site = site_with_stage_bot(core, tmp_path, automation="missing.one")
    code, body = run([], site, core, tmp_path)
    assert code == 2 and "missing.one, which the site does not have" in body["error"]["message"] and "missing.one" not in site.rows and "bot-one" not in site.rows


def test_wakes_that_name_a_stage_need_the_automation_they_are_checked_against():
    data = yaml.safe_load((definition.CORE_DIRECTORY / "rate.yaml").read_text(encoding="utf-8"))
    data.update(id="bot-one", wakes={"stage": {"on": "reporting"}})
    assert [problem.line for problem in definition.validate_definition("bot-one", data)] == ["automation"]
    data.update(automation="bot.one", wakes={"monitor": {"id": "TTAB"}})
    assert [problem.line for problem in definition.validate_definition("bot-one", data)] == ["wakes.monitor"]


def test_the_listener_index_names_the_automation_a_definition_is_registered_onto(core, tmp_path, monkeypatch, the_runtime_record_names_the_tenant):
    from papyrus_content.site_store import SiteStore
    from papyrus_content.site_store_test import FakeS3, FakeTable

    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = StoreSite()
    site.rows["site.rating"] = {"id": "site.rating", "title": "Rating", "enabled": True, "trigger": {"kind": "event", "config": {}}, "procedureKey": "story.rate", "responsibility": "rate"}
    run([], site, core, tmp_path)
    assert site.rows["site.rating"]["definitionId"] == "rate" and "rate" not in site.rows
    store = SiteStore(FakeS3(), "bucket", FakeTable(), now=lambda: "2026-11-18T00:00:00Z")
    code, body = listeners_run([], core, tmp_path, store, site)
    assert code == 0
    agents = {entry["agent"] for entries in store.read_current("alpha", "listeners")["changes"].values() for entry in entries}
    assert "site.rating" in agents and "rate" not in agents


def test_a_definition_registered_nowhere_is_warned_about_and_the_others_are_still_listed(core, tmp_path, monkeypatch, the_runtime_record_names_the_tenant):
    from papyrus_content.site_store import SiteStore
    from papyrus_content.site_store_test import FakeS3, FakeTable

    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = StoreSite()
    run([], site, core, tmp_path)
    del site.rows["section"]
    store = SiteStore(FakeS3(), "bucket", FakeTable(), now=lambda: "2026-11-18T00:00:00Z")
    out = io.StringIO()
    code = cli.listeners_command(["--core", str(core), "--root", str(tmp_path)], out, client_factory=lambda: site, site_store_factory=lambda client: store)
    body = json.loads(out.getvalue())
    agents = {entry["agent"] for entries in store.read_current("alpha", "listeners")["changes"].values() for entry in entries}
    assert code == 0 and "rate" in agents and "section" not in agents
    assert any("section" in warning and "left out of the listener index" in warning for warning in body["warnings"])


def test_two_adopted_automations_of_one_responsibility_stop_the_apply_and_write_nothing(core, tmp_path):
    site = Site()
    for name in ("site.rating", "site.rating-again"):
        site.rows[name] = {"id": name, "title": name, "enabled": True, "trigger": {"kind": "event", "config": {}}, "procedureKey": "story.rate", "responsibility": "rate"}
    code, body = run([], site, core, tmp_path)
    message = body["error"]["message"]
    assert code == 2 and "site.rating" in message and "site.rating-again" in message and "a definition lands on one" in message and site.writes == 0


@pytest.fixture
def the_runtime_record_names_the_tenant(monkeypatch):
    from papyrus_content import site_runtime_record

    monkeypatch.setattr(site_runtime_record, "record_of_the_endpoint", lambda endpoint, **options: {"tenantId": "alpha", "policyOwner": None})


@pytest.fixture
def the_site_document_names_no_tenant(monkeypatch):
    from papyrus_content import site_document

    monkeypatch.setenv("PAPYRUS_SITE_ORIGIN", "https://newsroom.example.test")
    monkeypatch.setattr("papyrus_content.env.site_tenant_id", lambda endpoint=None: None)
    monkeypatch.setattr(site_document, "for_site", lambda origin, refresh=False, opener=None: {"papyrus_version": "6.61.0"})


def test_an_apply_that_acts_for_a_tenant_on_a_site_with_no_tenant_writes_no_row(core, tmp_path, the_site_document_names_no_tenant):
    site = Site()
    site.tenant_id = "anth-us"
    code, body = run([], site, core, tmp_path)
    assert code == 2 and "this site has no tenant" in body["error"]["message"] and "Unset PAPYRUS_TENANT_ID" in body["error"]["message"]
    assert site.writes == 0 and site.rows == {}


def test_registering_a_definition_and_adopting_an_automation_for_the_wrong_tenant_write_nothing(the_site_document_names_no_tenant):
    from papyrus_content.agent_definitions import definition as agent_definition
    from papyrus_content.agent_definitions import release
    from papyrus_content.agent_definitions.registered import register
    from papyrus_content.automation_adoption import adopt
    from papyrus_content.automations import AutomationError, build_record, stored_payload
    from papyrus_content.images.handlers import Caller

    site = Site()
    site.tenant_id = "anth-us"
    site.rows["rate"] = dict(stored_payload(build_record({"id": "rate", "title": "rate", "enabled": False, "trigger": {"kind": "manual"}, "procedureKey": "rate"}, actor="test", now="2026-12-26T00:00:00Z")))
    first = release.load(None, agent_definition.CORE_DIRECTORY)[0]
    with pytest.raises(AutomationError, match="has no tenant"):
        register(site, "rate", first, actor="test", apply=True)
    with pytest.raises(AutomationError, match="has no tenant"):
        adopt(site, Caller(kind="person", subject="ada@example.test", is_admin=True), "rate", "rate", apply=True)
    assert site.writes == 0
