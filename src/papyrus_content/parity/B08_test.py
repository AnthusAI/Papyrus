import json

import boto3
import pytest

from procedures.newsroom.tests.test_tenancy import InMemoryGraphQLBackend

from .. import parity_ledger
from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..graphql_authoring import PapyrusGraphQLAuthoringClient
from ..markus_import import DirMediaStore
from ..operator_errors import GraphQLRequestError
from . import B08
from .audit import audit_captured
from .roles import ADMIN, EDITOR

ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_PERSON = Principal("staff", "ed@example.test")
NO_GROUP_PERSON = Principal("staff", "noah@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "start the staging build"}
ALL_WORDS = frozenset({B08.START_REBUILD_WORDS, B08.IMPORT_MARKUS_WORDS, B08.EXPORT_PUBLISHED_WORDS})
PIXEL_PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


class ImportBackend(InMemoryGraphQLBackend):
    def _read(self, field, variables):
        if field == "listItems":
            return {"items": [dict(row) for row in self.tables.get("Item", {}).values()], "nextToken": None}
        return super()._read(field, variables)


class SiteThatEnforcesTheGroupRules(PapyrusGraphQLAuthoringClient):
    """A site API where only the editor and admin groups reach anything, and one staging build is started through its own mutation."""

    def __init__(self, backend, *, groups, tenant_id="alpha", build=None):
        super().__init__(endpoint="https://api.example.test/graphql", header_factory=lambda payload: {}, tenant_id=tenant_id)
        self.backend, self.groups, self.build_requests = backend, groups, 0
        self.build = build or {"ok": True, "build": {"started": True, "jobId": "7"}}

    def graphql(self, query, variables=None):
        if not set(self.groups) & {"editor", "admin"}:
            raise GraphQLRequestError("Not Authorized to access this field on type Mutation", status_code=401)
        if "requestStagingBuild(" in query:
            self.build_requests += 1
            return {"requestStagingBuild": json.dumps(self.build)}
        return self.backend(query, variables)


@pytest.fixture(autouse=True)
def signed_in_with_poisoned_aws(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    monkeypatch.setenv("PAPYRUS_MEDIA_BUCKET", "example-media")
    monkeypatch.setattr(B08, "media_store_for_the_caller", lambda bucket: DirMediaStore(tmp_path / "bucket"))


def run(words, principal, site, *, through=None, admin=False, **arguments):
    staff = StaffReads(site)
    staff.site_admin = admin
    staff.available_commands = ALL_WORDS
    if through:
        staff.through = through
    return run_command(principal, words, arguments, staff=staff)


def content(tmp_path, title="Hello", name="content"):
    folder = tmp_path / name
    (folder / "articles").mkdir(parents=True, exist_ok=True)
    (folder / "assets").mkdir(exist_ok=True)
    (folder / "assets" / "cover.png").write_bytes(PIXEL_PNG)
    (folder / "articles" / "hello.md").write_text(f"---\ntitle: {title}\ncover: assets/cover.png\n---\nBody of the hello article.\n", encoding="utf-8")
    return str(folder)


def items_of(backend, tenant):
    return {key: row for key, row in backend.tables.get("Item", {}).items() if row.get("tenantId") == tenant}


def bundle_of(tmp_path, title="Hello"):
    return json.dumps({"files": {"articles/hello.md": f"---\ntitle: {title}\n---\nBody of the hello article.\n"}})


def test_the_verbs_move_with_their_least_roles_and_all_three_are_offered_on_the_hosted_tools():
    assert {words: B08.MOVED[words].least_role for words in ALL_WORDS} == {B08.START_REBUILD_WORDS: ADMIN, B08.IMPORT_MARKUS_WORDS: ADMIN, B08.EXPORT_PUBLISHED_WORDS: EDITOR}
    assert BY_ROUTE[BY_PATH[tuple(B08.EXPORT_PUBLISHED_WORDS.split())].route].writes == "reads"
    withheld = PARITY.withheld_words(shared_stack=False, tenant=None, single_publication=True)
    assert not ALL_WORDS & withheld


def test_only_derive_markus_stays_in_the_command_line_only_ledger_and_nothing_is_withheld_from_the_hosted_tools():
    ledger = parity_ledger.load_ledger_files()["B08"]
    assert set(ledger["verbs"]) == {"system content derive-markus"} and not ledger.get("hosted_withheld")


@pytest.mark.parametrize("through", ["cli", None])
def test_start_rebuild_asks_the_sites_staging_build_once_and_both_surfaces_answer_the_same(through):
    answers = []
    for surface in ("cli", None):
        site = SiteThatEnforcesTheGroupRules(ImportBackend(), groups=["admin"])
        answers.append(run(B08.START_REBUILD_WORDS, ADMIN_PERSON, site, through=surface, admin=True, staging=True))
        assert site.build_requests == 1
    assert answers[0] == answers[1] and json.loads(answers[0]["text"]) == {"started": True, "jobId": "7"} and answers[0]["exitCode"] == 0


@pytest.mark.parametrize("through", ["cli", None])
def test_a_build_the_site_would_not_start_exits_1_and_says_why(through):
    site = SiteThatEnforcesTheGroupRules(ImportBackend(), groups=["admin"], build={"ok": False, "errors": [{"code": "staging-build-not-configured", "message": "This site has no staging build configured."}]})
    answer = run(B08.START_REBUILD_WORDS, ADMIN_PERSON, site, through=through, admin=True, staging=True)
    assert answer["exitCode"] == 1 and "no staging build configured" in answer["text"]


@pytest.mark.parametrize("flags", [{"reader": True}, {"staging": True, "appId": "other-app"}, {"staging": True, "branch": "main"}])
@pytest.mark.parametrize("through, refusal", [("cli", ValueError), (None, InvalidArgument)])
def test_the_reader_and_another_app_need_aws_credentials_and_nothing_is_asked(through, refusal, flags):
    site = SiteThatEnforcesTheGroupRules(ImportBackend(), groups=["admin"])
    with pytest.raises(refusal, match="needs AWS credentials"):
        run(B08.START_REBUILD_WORDS, ADMIN_PERSON, site, through=through, admin=True, **flags)
    assert site.build_requests == 0


@pytest.mark.parametrize("words, arguments", [(B08.START_REBUILD_WORDS, {"staging": True}), (B08.IMPORT_MARKUS_WORDS, {"contentDir": "x"})])
@pytest.mark.parametrize("person, groups", [(EDITOR_PERSON, ["editor"]), (NO_GROUP_PERSON, [])])
@pytest.mark.parametrize("through", ["cli", None])
def test_an_editor_and_an_account_in_no_group_are_refused_an_admin_verb(words, arguments, person, groups, through):
    site = SiteThatEnforcesTheGroupRules(ImportBackend(), groups=groups)
    with pytest.raises(ToolForbidden, match="admin group"):
        run(words, person, site, through=through, **arguments)
    assert site.build_requests == 0 and site.backend.queries == []


def test_an_agent_doing_an_admin_write_quotes_the_instruction_and_the_record_names_both():
    site = SiteThatEnforcesTheGroupRules(ImportBackend(), groups=["admin"])
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run(B08.START_REBUILD_WORDS, ADMIN_AGENT, site, admin=True, staging=True)
    with audit_captured() as records:
        run(B08.START_REBUILD_WORDS, ADMIN_AGENT, site, admin=True, staging=True, **INSTRUCTION)
    assert records[-1]["person"] == "ada@example.test" and records[-1]["agentSubject"] == "agent-1" and records[-1]["onInstructionOf"] == "Ada" and records[-1]["outcome"] == "done"


def test_import_dry_run_writes_nothing_and_apply_creates_the_items_in_the_signed_in_tenant_only(tmp_path):
    through = "cli"
    backend = ImportBackend()
    beta = SiteThatEnforcesTheGroupRules(backend, groups=["admin"], tenant_id="beta")
    run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, beta, through=through, admin=True, contentDir=content(tmp_path, "Beta", "beta"))
    beta_rows = {key: dict(row) for key, row in items_of(backend, "beta").items()}
    assert beta_rows
    alpha = SiteThatEnforcesTheGroupRules(backend, groups=["admin"], tenant_id="alpha")
    before = json.dumps(backend.tables, sort_keys=True, default=str)
    stored_before = sorted((tmp_path / "bucket").rglob("*"))
    dry = run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, alpha, through=through, admin=True, contentDir=content(tmp_path), dryRun=True)
    assert dry["exitCode"] == 0 and json.dumps(backend.tables, sort_keys=True, default=str) == before and sorted((tmp_path / "bucket").rglob("*")) == stored_before
    answer = run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, alpha, through=through, admin=True, contentDir=content(tmp_path))
    assert answer["exitCode"] == 0 and "created: 1" in answer["text"] and "not run on a sign-in" in answer["text"]
    assert len(items_of(backend, "alpha")) == len(beta_rows) and all(backend.tables["Item"][key] == row for key, row in beta_rows.items())


def test_import_only_creates_until_replace_is_given(tmp_path):
    backend = ImportBackend()
    site = SiteThatEnforcesTheGroupRules(backend, groups=["admin"])
    run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, through="cli", admin=True, contentDir=content(tmp_path))
    item_id = next(iter(items_of(backend, "alpha")))
    first_title = backend.tables["Item"][item_id]["title"]
    kept = run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, through="cli", admin=True, contentDir=content(tmp_path, "Changed"))
    assert backend.tables["Item"][item_id]["title"] == first_title and "left as they are: add --replace" in kept["text"]
    run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, through="cli", admin=True, contentDir=content(tmp_path, "Changed"), replace=True)
    assert backend.tables["Item"][item_id]["title"] == "Changed"
    with pytest.raises(ValueError, match="goes with --replace"):
        run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, through="cli", admin=True, contentDir=content(tmp_path), force=True)


@pytest.mark.parametrize("flag", ["tenant", "bucket", "rebuildAppId"])
def test_import_flags_that_choose_a_tenant_or_a_bucket_or_an_app_need_aws_credentials(tmp_path, flag):
    backend = ImportBackend()
    with pytest.raises(ValueError, match="needs AWS credentials"):
        run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, SiteThatEnforcesTheGroupRules(backend, groups=["admin"]), through="cli", admin=True, contentDir=content(tmp_path), **{flag: "beta"})
    assert backend.queries == []


def test_the_hosted_import_takes_the_files_as_bundle_text_dry_run_writes_nothing_and_apply_creates_the_item(tmp_path):
    backend = ImportBackend()
    site = SiteThatEnforcesTheGroupRules(backend, groups=["admin"])
    before = json.dumps(backend.tables, sort_keys=True, default=str)
    dry = run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, admin=True, bundleText=bundle_of(tmp_path), dryRun=True)
    assert dry["exitCode"] == 0 and json.dumps(backend.tables, sort_keys=True, default=str) == before and not list((tmp_path / "bucket").rglob("*"))
    answer = run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, admin=True, bundleText=bundle_of(tmp_path))
    assert answer["exitCode"] == 0 and "created: 1" in answer["text"]
    assert "Hello" in [row["title"] for row in items_of(backend, "alpha").values()]


def test_the_hosted_import_gives_the_same_result_as_the_command_lines_folder(tmp_path):
    from_folder, from_bundle = ImportBackend(), ImportBackend()
    folder = tmp_path / "folder"
    (folder / "articles").mkdir(parents=True)
    (folder / "articles" / "hello.md").write_text("---\ntitle: Hello\n---\nBody of the hello article.\n", encoding="utf-8")
    run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, SiteThatEnforcesTheGroupRules(from_folder, groups=["admin"]), through="cli", admin=True, contentDir=str(folder))
    run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, SiteThatEnforcesTheGroupRules(from_bundle, groups=["admin"]), admin=True, bundleText=bundle_of(tmp_path))
    assert items_of(from_folder, "alpha") == items_of(from_bundle, "alpha")


def test_the_hosted_import_refuses_a_folder_path_a_missing_bundle_an_unsafe_path_and_a_bundle_over_the_limit(tmp_path, monkeypatch):
    backend = ImportBackend()
    site = SiteThatEnforcesTheGroupRules(backend, groups=["admin"])
    with pytest.raises(InvalidArgument, match="folder on your own computer"):
        run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, admin=True, contentDir="x", bundleText=bundle_of(tmp_path))
    with pytest.raises(InvalidArgument, match="bundleText"):
        run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, admin=True)
    with pytest.raises(InvalidArgument, match="not a path inside the folder"):
        run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, admin=True, bundleText=json.dumps({"files": {"../escape.md": "x"}}))
    monkeypatch.setattr(B08, "BUNDLE_LIMIT_BYTES", 20)
    with pytest.raises(InvalidArgument, match="Import them from the command line"):
        run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, site, admin=True, bundleText=bundle_of(tmp_path))
    assert backend.queries == []


@pytest.mark.parametrize("person, groups", [(EDITOR_PERSON, ["editor"]), (NO_GROUP_PERSON, [])])
def test_the_hosted_import_is_refused_to_an_editor_and_an_account_in_no_group(tmp_path, person, groups):
    backend = ImportBackend()
    with pytest.raises(ToolForbidden, match="admin group"):
        run(B08.IMPORT_MARKUS_WORDS, person, SiteThatEnforcesTheGroupRules(backend, groups=groups), bundleText=bundle_of(tmp_path))
    assert items_of(backend, "alpha") == {}


def test_the_hosted_export_answers_with_the_files_as_content_and_names_the_pictures_it_leaves_out(tmp_path):
    backend = ImportBackend()
    run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, SiteThatEnforcesTheGroupRules(backend, groups=["admin"]), through="cli", admin=True, contentDir=content(tmp_path))
    site = SiteThatEnforcesTheGroupRules(backend, groups=["editor"])
    tables_before = json.dumps(backend.tables, sort_keys=True, default=str)
    answer = run(B08.EXPORT_PUBLISHED_WORDS, EDITOR_PERSON, site, drafts=True)
    bundle = json.loads(answer["bundle"])
    assert answer["exitCode"] == 0 and "Hello" in bundle["files"]["articles/hello.md"] and bundle["mediaNotIncluded"] == ["assets/cover.png"]
    assert json.dumps(backend.tables, sort_keys=True, default=str) == tables_before


def test_the_hosted_export_refuses_a_folder_and_an_answer_over_the_limit_and_an_account_in_no_group(tmp_path, monkeypatch):
    backend = ImportBackend()
    run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, SiteThatEnforcesTheGroupRules(backend, groups=["admin"]), through="cli", admin=True, contentDir=content(tmp_path))
    editor = SiteThatEnforcesTheGroupRules(backend, groups=["editor"])
    with pytest.raises(InvalidArgument, match="folder on your own computer"):
        run(B08.EXPORT_PUBLISHED_WORDS, EDITOR_PERSON, editor, drafts=True, out="x")
    monkeypatch.setattr(B08, "BUNDLE_LIMIT_BYTES", 20)
    with pytest.raises(InvalidArgument, match="Export them from the command line"):
        run(B08.EXPORT_PUBLISHED_WORDS, EDITOR_PERSON, editor, drafts=True)
    with pytest.raises(ToolForbidden, match="editors and admins"):
        run(B08.EXPORT_PUBLISHED_WORDS, NO_GROUP_PERSON, SiteThatEnforcesTheGroupRules(backend, groups=[]), drafts=True)


def test_the_site_build_keeps_running_the_old_wrapped_export():
    from papyrus import site_build

    assert site_build.TASKS["export-published"].function == "system_cli:content_export_published"


def test_export_is_for_editors_reads_only_the_signed_in_tenant_and_changes_nothing_on_the_site(tmp_path):
    backend = ImportBackend()
    for tenant, title in (("beta", "Beta"), ("alpha", "Alpha")):
        run(B08.IMPORT_MARKUS_WORDS, ADMIN_PERSON, SiteThatEnforcesTheGroupRules(backend, groups=["admin"], tenant_id=tenant), through="cli", admin=True,
            contentDir=content(tmp_path, title, tenant))
    for row in backend.tables["Item"].values():
        backend.tables.setdefault("PublishedItem", {})[row["id"]] = {**row, "status": "published", "sourceItemId": row["id"]}
    site = SiteThatEnforcesTheGroupRules(backend, groups=["editor"], tenant_id="alpha")
    tables_before = json.dumps(backend.tables, sort_keys=True, default=str)
    out = tmp_path / "export"
    answer = run(B08.EXPORT_PUBLISHED_WORDS, EDITOR_PERSON, site, through="cli", out=str(out), drafts=True)
    assert answer["exitCode"] == 0 and "Exported 1 items" in answer["text"]
    assert "Alpha" in (out / "articles" / "hello.md").read_text() and json.dumps(backend.tables, sort_keys=True, default=str) == tables_before


def test_an_account_in_no_group_is_refused_the_export_with_one_plain_message(tmp_path):
    backend = ImportBackend()
    with pytest.raises(ToolForbidden, match="editors and admins. Your signed-in account is not in that group"):
        run(B08.EXPORT_PUBLISHED_WORDS, NO_GROUP_PERSON, SiteThatEnforcesTheGroupRules(backend, groups=[]), through="cli", out=str(tmp_path / "export"))
    assert not (tmp_path / "export").exists()


def test_the_aws_credentials_lane_keeps_running_the_commands_it_always_ran(monkeypatch):
    seen = []
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    from .. import system_cli

    monkeypatch.setattr(system_cli, "deployments_start_rebuild", lambda flags: seen.append(flags) or 0)
    site = SiteThatEnforcesTheGroupRules(ImportBackend(), groups=["admin"])
    run(B08.START_REBUILD_WORDS, Principal("staff", "operator", is_operator=True), site, through="cli", reader=True, appId="reader-app")
    assert seen == [["--reader", "--app-id", "reader-app"]] and site.build_requests == 0
