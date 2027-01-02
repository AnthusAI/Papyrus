import io
import json

import boto3
import pytest

from .. import editorial_model_context, grammar_cli
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import A10, discover
from .roles import ADMIN, EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
MOVED_WORDS = ["guidelines show-policy-pack", "guidelines list-policies", "guidelines export-policies", "guidelines import-style-profile",
               "guidelines import-starter-policies", "guidelines ensure-default-policies", "guidelines add-policies"]
EDITOR_WORDS = {"guidelines show-policy-pack", "guidelines list-policies", "guidelines export-policies"}
STYLE_PROFILE_TEXT = json.dumps({"publicationKey": "anthus", "lexicon": {"avoid": ["synergy"], "prefer": ["teamwork"]}})


class SiteThatEnforcesTheGroupRules:
    """A fake site API: any signed-in editor reads policies and settings, and only the admin group writes them, as the schema says."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, *, admin):
        self.admin = admin
        self.policies: dict[str, dict] = {}
        self.writes: list[str] = []

    def graphql(self, query, variables=None):
        variables = variables or {}
        if "listEditorialPolicies" in query:
            return {"listEditorialPolicies": {"items": list(self.policies.values()), "nextToken": None}}
        if "getEditorialCheckSettings" in query:
            return {"getEditorialCheckSettings": None}
        if "mutation" in query:
            if not self.admin:
                raise PermissionError("Not Authorized to access this operation: only the admin group writes editorial policies.")
            row = variables["input"]
            self.writes.append(row["id"])
            if "EditorialPolicy" in query:
                self.policies[row["id"]] = {**self.policies.get(row["id"], {}), "tenantId": None, **row}
            return {"written": {"id": row["id"]}}
        raise AssertionError(f"Unexpected site query: {query[:80]}")


@pytest.fixture(autouse=True)
def poisoned_aws(monkeypatch):
    def refuse(*arguments, **keywords):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    monkeypatch.setattr("papyrus_content.graphql_http.execute_graphql", refuse)


def staff_for(site, *, through=None):
    staff = StaffReads(site)
    staff.site_admin = site.admin
    if through:
        staff.through = through
    staff.available_commands = frozenset(MOVED_WORDS)
    return staff


def run(words, principal, site, *, through=None, **arguments):
    return run_command(principal, words, arguments, staff=staff_for(site, through=through))


def test_the_module_declares_seven_verbs_on_registered_commands_and_leaves_apply_copy_edits_out():
    module = next(item for item in discover() if item.name == "A10")
    assert sorted(module.moved) == sorted(MOVED_WORDS)
    assert "guidelines apply-copy-edits" not in module.moved
    for words in MOVED_WORDS:
        verb = BY_PATH[tuple(words.split())]
        assert not verb.cli_function and verb.route in BY_ROUTE


def test_reads_are_editor_verbs_and_every_write_to_a_policy_is_an_admin_verb():
    roles = {words: declaration.least_role for words, declaration in A10.MOVED.items()}
    assert {words for words, role in roles.items() if role == EDITOR} == EDITOR_WORDS
    assert {words for words, role in roles.items() if role == ADMIN} == set(MOVED_WORDS) - EDITOR_WORDS
    assert BY_PATH[("guidelines", "list-policies")].command.writes == "reads"
    assert BY_PATH[("guidelines", "add-policies")].command.writes == "writes"


def test_an_admin_imports_a_starter_pack_and_an_editor_lists_the_same_policies_from_the_command_line_and_the_connector():
    site = SiteThatEnforcesTheGroupRules(admin=True)
    imported = run("guidelines import-starter-policies", ADMIN_PERSON, site, name="plain-language")
    assert imported["exitCode"] == 0 and "plain-language:" in imported["text"] and site.policies
    reading = SiteThatEnforcesTheGroupRules(admin=False)
    reading.policies = site.policies
    on_the_line, on_the_connector = (run("guidelines list-policies", EDITOR_PERSON, reading, through=through, json=True) for through in ("cli", None))
    assert on_the_line["text"] == on_the_connector["text"] and on_the_connector["json"]
    assert len(on_the_connector["json"]) == len(site.policies)


def test_an_editor_is_refused_every_policy_write_with_one_plain_message():
    site = SiteThatEnforcesTheGroupRules(admin=False)
    attempts = [("guidelines import-starter-policies", {"name": "plain-language"}), ("guidelines ensure-default-policies", {}),
                ("guidelines import-style-profile", {"profileText": STYLE_PROFILE_TEXT}), ("guidelines add-policies", {"fileText": "{}"})]
    for words, arguments in attempts:
        with pytest.raises(ToolForbidden, match="admin"):
            run(words, EDITOR_PERSON, site, **arguments)
    assert site.writes == []


def test_a_signed_in_editor_still_cannot_write_a_policy_the_site_refuses():
    editor_site = SiteThatEnforcesTheGroupRules(admin=False)
    staff = staff_for(editor_site)
    staff.site_admin = True
    with pytest.raises(PermissionError, match="admin group"):
        run_command(ADMIN_PERSON, "guidelines import-starter-policies", {"name": "plain-language"}, staff=staff)


def test_an_admin_agent_must_quote_the_instruction_before_it_writes_a_policy():
    site = SiteThatEnforcesTheGroupRules(admin=True)
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run("guidelines import-starter-policies", ADMIN_AGENT, site, name="plain-language")
    answer = run("guidelines import-starter-policies", ADMIN_AGENT, site, name="plain-language", onInstructionOf="Ada", quote="add the plain-language pack")
    assert answer["exitCode"] == 0 and site.policies


def test_a_style_profile_travels_as_text_and_adds_policies():
    site = SiteThatEnforcesTheGroupRules(admin=True)
    answer = run("guidelines import-style-profile", ADMIN_PERSON, site, profileText=STYLE_PROFILE_TEXT)
    assert answer["exitCode"] == 0 and "created" in answer["text"] and any(row["policyKey"] == "avoid-lexicon" for row in site.policies.values())
    again = run("guidelines import-style-profile", ADMIN_PERSON, site, profileText=STYLE_PROFILE_TEXT)
    assert "already present" in again["text"] and "0 created" in again["text"]


def test_a_pack_exports_as_text_and_comes_back_through_add_policies_as_a_plan_with_nothing_to_change():
    site = SiteThatEnforcesTheGroupRules(admin=True)
    run("guidelines import-style-profile", ADMIN_PERSON, site, profileText=STYLE_PROFILE_TEXT)
    exported = run("guidelines export-policies", ADMIN_PERSON, site)
    assert exported["exitCode"] == 0 and "Exported" in exported["text"]
    pack = json.loads(exported["file"])
    assert pack["policies"]
    writes_before = len(site.writes)
    planned = run("guidelines add-policies", ADMIN_PERSON, site, fileText=exported["file"], dryRun=True)
    assert planned["exitCode"] == 0 and "Dry run: 0 of" in planned["text"] and len(site.writes) == writes_before


def test_an_editor_may_export_because_the_site_lets_an_editor_read_every_policy():
    admin_site = SiteThatEnforcesTheGroupRules(admin=True)
    run("guidelines import-style-profile", ADMIN_PERSON, admin_site, profileText=STYLE_PROFILE_TEXT)
    reader = SiteThatEnforcesTheGroupRules(admin=False)
    reader.policies = admin_site.policies
    answer = run("guidelines export-policies", EDITOR_PERSON, reader)
    assert answer["exitCode"] == 0 and json.loads(answer["file"])["policies"]


def test_ensure_default_policies_writes_the_starter_packs_and_the_settings_as_the_admin():
    site = SiteThatEnforcesTheGroupRules(admin=True)
    answer = run("guidelines ensure-default-policies", ADMIN_PERSON, site)
    assert answer["exitCode"] == 0 and site.policies


def test_show_policy_pack_reads_on_the_callers_client_for_an_editor(monkeypatch):
    seen = []
    monkeypatch.setattr(editorial_model_context, "editing_pack", lambda store, section, settings, language: seen.append((section, language)) or {"policies": [], "language": language})
    site = SiteThatEnforcesTheGroupRules(admin=False)
    answer = run("guidelines show-policy-pack", EDITOR_PERSON, site, section="news", language="en")
    assert json.loads(answer["text"]) == {"policies": [], "language": "en"} and seen[0][0] == "news"


def test_the_connector_refuses_the_flags_that_choose_a_sign_in():
    site = SiteThatEnforcesTheGroupRules(admin=False)
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run_command(EDITOR_PERSON, "guidelines list-policies", {"site": "other"}, staff=staff_for(site))


def test_the_connector_refuses_a_path_to_write_and_the_command_line_writes_the_pack_where_asked(monkeypatch, tmp_path):
    monkeypatch.setattr(editorial_model_context, "editing_pack", lambda store, section, settings, language: {"policies": []})
    site = SiteThatEnforcesTheGroupRules(admin=False)
    with pytest.raises(InvalidArgument, match="not available on the hosted tools"):
        run("guidelines show-policy-pack", EDITOR_PERSON, site, output=str(tmp_path / "pack.json"))
    answer = run("guidelines show-policy-pack", EDITOR_PERSON, site, through="cli", output=str(tmp_path / "pack.json"))
    assert answer["exitCode"] == 0 and json.loads((tmp_path / "pack.json").read_text()) == {"policies": []}


def test_the_command_line_reads_a_profile_file_and_writes_the_exported_pack_to_the_named_file(monkeypatch, tmp_path):
    monkeypatch.setattr(grammar_cli, "_site_for", lambda verb, site: None)
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: ADMIN_PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: True)
    site = SiteThatEnforcesTheGroupRules(admin=True)
    profile = tmp_path / "profile.json"
    profile.write_text(STYLE_PROFILE_TEXT)
    assert grammar_cli.run(["guidelines", "import-style-profile", "--profile", str(profile)], client=site, out=io.StringIO()) == 0 and site.policies
    target = tmp_path / "pack.json"
    assert grammar_cli.run(["guidelines", "export-policies", "--file", str(target)], client=site, out=io.StringIO()) == 0
    assert json.loads(target.read_text())["policies"]
