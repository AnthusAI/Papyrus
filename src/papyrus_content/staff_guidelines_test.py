"""The guidelines commands of the papyrus grammar (PPY-9ee137): reading and saving a kind, checking a draft, the editorial checks and the site's languages."""
from __future__ import annotations

import json

import pytest

from . import editorial_checks as editorial
from .guidelines.fakes import FakeBackend as GuidelineBackend, FakeFiles
from .guidelines.handlers import with_client
from .images.profile_fakes import FakeBackend as ImageBackend
from .editorial_checks import StaleLanguageSettings
from .command_runner import InvalidArgument, Principal, StaleRevision, StaffReads

PERSON = Principal("staff", "Ada Admin", is_agent=False)


@pytest.fixture(autouse=True)
def a_person_at_a_terminal(monkeypatch):
    """The command line treats a session with no terminal as an agent's (papyrus_content.actor_identity); these tests are a person's unless they say otherwise."""
    monkeypatch.setattr("papyrus_content.actor_identity.terminal_is_interactive", lambda: True)
RULE = """---
id: https://example.org/id/plain
type: papyrus:Guideline
name: plain-claims
description: No hype words.
kind: writing
scope: publication
severity: error
avoid:
  - game-changing
maxLength: 400
---
Say what happened, plainly.
"""
SECTION_RULE = RULE.replace("plain-claims", "news-only").replace("/plain", "/news").replace("publication", "section/news").replace("game-changing", "revolutionary")


def staff(backend, files, *, admin=True):
    adapter = StaffReads(backend)
    adapter.site_admin = admin
    adapter.document_files = files
    adapter._bound = lambda: with_client(backend, files)
    return adapter


def saved_rules(backend, files, rules):
    adapter = staff(backend, files)
    adapter.guideline_save_version(PERSON, kind="writing", files=rules, reason="Rules", expectedCurrentVersionId="none")
    return adapter


def test_guideline_reads_and_save_run_the_guideline_operations():
    backend = GuidelineBackend(publication="ours")
    files = FakeFiles(backend)
    adapter = saved_rules(backend, files, {"plain-claims/GUIDELINE.md": RULE})
    shown = adapter.guideline_show(PERSON, kind="writing")
    assert shown["versionNumber"] == 1 and shown["files"] == {"plain-claims/GUIDELINE.md": RULE} and shown["expectedCurrentVersionId"].endswith("-v1")
    assert adapter.guideline_list_versions(PERSON, kind="writing")["versions"][0]["reason"] == "Rules"
    with pytest.raises(StaleRevision):
        adapter.guideline_save_version(PERSON, kind="writing", files={"plain-claims/GUIDELINE.md": RULE + "\nMore."}, reason="x", expectedCurrentVersionId="none")


def test_image_kind_reads_the_style_profile():
    backend = ImageBackend("ours", profile={"schemaVersion": 2, "identity": {"summary": "Calm."}})
    adapter = StaffReads(backend)
    adapter.site_admin = True
    from .images.profile_handlers import with_client as profile_handlers

    adapter._bound = lambda: {**profile_handlers(backend, files=backend.document_files), **with_client(backend, backend.document_files)}
    shown = adapter.guideline_show(PERSON, kind="image")
    assert shown["profile"]["identity"]["summary"] == "Calm." and shown["versionNumber"] == 1
    assert adapter.guideline_list_versions(PERSON, kind="image")["versions"][0]["versionNumber"] == 1


def test_check_draft_checks_the_body_against_stored_guideline_files():
    backend = GuidelineBackend(publication="ours")
    files = FakeFiles(backend)
    adapter = saved_rules(backend, files, {"plain-claims/GUIDELINE.md": RULE})
    adapter.guideline_save_version(PERSON, kind="writing", section="news", files={"news-only/GUIDELINE.md": SECTION_RULE}, reason="News rules", expectedCurrentVersionId="none")
    found = adapter.guideline_check_draft(PERSON, body="A game-changing and revolutionary day.")
    assert [item["rule"] for item in found["findings"]] == ["avoid"] and found["findings"][0]["match"] == "game-changing" and found["summary"]["errors"] == 1
    with_section = adapter.guideline_check_draft(PERSON, body="A game-changing and revolutionary day.", section="news")
    assert {item["match"] for item in with_section["findings"]} == {"game-changing", "revolutionary"}
    assert adapter.guideline_check_draft(PERSON, body="A calm day.")["findings"] == []
    video = adapter.guideline_check_draft(PERSON, body="x", kind="video")
    assert video["findings"] == [] and "no rules a program can check" in video["notCheckedOffline"][0]["reason"]
    with pytest.raises(InvalidArgument):
        adapter.guideline_check_draft(PERSON, body="x", kind="poetry")


def test_check_draft_with_nothing_stored_says_so():
    backend = GuidelineBackend(publication="ours")
    answer = staff(backend, FakeFiles(backend)).guideline_check_draft(PERSON, body="x")
    assert answer["findings"] == [] and "no writing guideline files" in answer["notCheckedOffline"][0]["reason"]


class SiteStore:
    """The editorial models of one site, in memory, with the GraphQL store's contract (JSON fields as strings, a settings row with an updatedAt)."""

    def __init__(self, settings=None, stale=False):
        self.policies: dict[str, dict] = {}
        self.row = {"id": "settings", "settings": json.dumps(settings), "updatedAt": "2026-12-01T00:00:00Z"} if settings is not None else None
        self.puts: list[dict] = []
        self.stale = stale

    def list_policies(self):
        return [dict(record) for record in self.policies.values()]

    def get_settings(self):
        return self.row

    def put_settings(self, values, *, exists, expected_updated_at=None):
        if self.stale or (expected_updated_at is not None and self.row and expected_updated_at != self.row["updatedAt"]):
            raise StaleLanguageSettings("The language settings changed. Read them again and retry.")
        self.puts.append({"values": values, "expected": expected_updated_at})
        self.row = {"id": "settings", "settings": json.dumps(values), "updatedAt": "2026-12-08T00:00:00Z"}

    def list_feedback(self):
        return []

    def create_policy(self, record):
        self.policies[record["id"]] = json.loads(json.dumps(editorial.policy_input(record)))

    update_policy = create_policy

    def get_editorial_context(self, section):
        from .editorial_context import build_context

        entries = [{"scope": "publication", "kind": "mission", "text": "Mission", "source": {"id": "mission"}}]
        return build_context({"key": "ours"}, {"sectionId": section}, entries, mode="cloud")


def with_site_store(adapter, store):
    adapter._services = lambda: editorial.Services(store=store, decision_model=None, generator=type("Generator", (), {"generate": lambda self, **kwargs: {"options": []}})())
    return adapter


LANGUAGES = {"languages": {"primary": "en", "enabled": ["en", "es-419"]}, "lanes": {"rules": True, "classifier": False}}


def test_run_editorial_checks_uses_the_sites_policies():
    store = SiteStore(LANGUAGES)
    policy = {"id": "no-hype", "version": 1, "title": "No hype", "guidance": "Avoid hype.", "severity": "warn", "enabled": True,
              "detectors": [{"id": "no-hype-phrase", "lane": "rules", "kind": "phrase", "phrases": ["game-changing"]}]}
    store.create_policy(editorial.record_from_policy(policy, scope="publication", language="en", source="test"))
    adapter = with_site_store(StaffReads(GuidelineBackend(publication="ours")), store)
    result = adapter.guideline_run_editorial_checks(PERSON, body="A game-changing day.")
    assert [finding["policyId"] if "policyId" in finding else finding.get("policy") for finding in result["findings"]]
    assert any("game-changing" in json.dumps(finding) for finding in result["findings"])
    with pytest.raises(InvalidArgument, match="finding-id or --select"):
        adapter.guideline_suggest_rewrite(PERSON, body="x")


def test_list_languages_returns_the_serving_and_a_revision():
    adapter = with_site_store(StaffReads(GuidelineBackend(publication="ours")), SiteStore(LANGUAGES))
    listed = adapter.guideline_list_languages(PERSON)
    assert listed["revision"] == "2026-12-01T00:00:00Z" and listed["languages"]["enabled"] == ["en", "es-419"] and listed["serving"]["primary"] == "en"
    assert with_site_store(StaffReads(GuidelineBackend(publication="ours")), SiteStore(None)).guideline_list_languages(PERSON)["revision"] == "none"


def test_set_languages_is_conditional_on_the_revision_and_refuses_a_language_with_translations(monkeypatch):
    store = SiteStore(LANGUAGES)
    adapter = with_site_store(StaffReads(GuidelineBackend(publication="ours")), store)
    monkeypatch.setattr("papyrus_content.editorial_commands.translation_counts", lambda tags, client=None: {tag: 0 for tag in tags})
    with pytest.raises(StaleRevision):
        adapter.guideline_set_languages(PERSON, expectedRevision="2026-11-01T00:00:00Z", setPublic="es-419")
    assert store.puts == []
    done = adapter.guideline_set_languages(PERSON, expectedRevision="2026-12-01T00:00:00Z", setPublic="es-419", setPrefix="es-419=es-latam")
    assert done["written"] is True and done["revision"] == "2026-12-08T00:00:00Z"
    assert store.puts[0]["expected"] == "2026-12-01T00:00:00Z" and store.puts[0]["values"]["languages"]["public"] == ["en", "es-419"]
    assert store.puts[0]["values"]["lanes"] == LANGUAGES["lanes"]   # every other stored setting is kept
    monkeypatch.setattr("papyrus_content.editorial_commands.translation_counts", lambda tags, client=None: {tag: 3 for tag in tags})
    with pytest.raises(InvalidArgument, match="es-419 has 3 translated Stories"):
        adapter.guideline_set_languages(PERSON, expectedRevision="2026-12-08T00:00:00Z", disable="es-419")


def test_set_languages_dry_run_writes_nothing():
    store = SiteStore(LANGUAGES)
    adapter = with_site_store(StaffReads(GuidelineBackend(publication="ours")), store)
    shown = adapter.guideline_set_languages(PERSON, expectedRevision="2026-12-01T00:00:00Z", setPublic="es-419", dryRun=True)
    assert shown["written"] is False and shown["dryRun"] is True and shown["languages"]["public"] == ["en", "es-419"] and store.puts == []
    assert shown["revision"] == "2026-12-01T00:00:00Z"
    with pytest.raises(InvalidArgument, match="TAG=VALUE"):
        adapter.guideline_set_languages(PERSON, expectedRevision="2026-12-01T00:00:00Z", setPrefix="nonsense")


def test_the_folder_commands_read_and_write_files_on_this_machine(tmp_path):
    backend = GuidelineBackend(publication="ours")
    files = FakeFiles(backend)
    folder = tmp_path / "guidelines" / "plain-claims"
    folder.mkdir(parents=True)
    (folder / "GUIDELINE.md").write_text(RULE, encoding="utf-8")
    adapter = staff(backend, files)
    draft = tmp_path / "draft.md"
    draft.write_text("A game-changing day.", encoding="utf-8")
    checked = adapter.guideline_check_files(PERSON, dir=str(tmp_path / "guidelines"), files=str(draft))
    assert checked["ok"] is False and checked["summary"]["errors"] == 1
    with pytest.raises(InvalidArgument, match="Not a file"):
        adapter.guideline_check_files(PERSON, dir=str(tmp_path / "guidelines"), files=str(tmp_path / "nope.md"))
    saved = adapter.guideline_save_files(PERSON, kind="writing", dir=str(tmp_path / "guidelines"), reason="From files", expectedCurrentVersionId="none")
    assert saved["versionNumber"] == 1
    out = tmp_path / "out"
    exported = adapter.guideline_export_files(PERSON, kind="writing", dir=str(out))
    assert exported["files"] == ["plain-claims/GUIDELINE.md"] and (out / "plain-claims" / "GUIDELINE.md").read_text(encoding="utf-8") == RULE
    assert adapter.guideline_diff_files(PERSON, kind="writing", dir=str(out))["fileChanges"] == []
    with pytest.raises(InvalidArgument, match="not a folder"):
        adapter.guideline_diff_files(PERSON, kind="writing", dir=str(tmp_path / "missing"))


def test_check_announcement_asks_the_editorial_checks_function_and_returns_its_answer():
    asked = []

    class BackendThatAnswers(GuidelineBackend):
        def graphql(self, query, variables=None):
            asked.append(variables)
            return {"checkAnnouncementWords": json.dumps({"posts": 1, "rulesApplied": 5, "problems": ["Do not close on a saying."], "clean": False})}

    result = StaffReads(BackendThatAnswers(publication="ours")).guideline_check_announcement(PERSON, body="It never lies.", section="news")
    assert result["clean"] is False and result["problems"] == ["Do not close on a saying."] and asked == [{"body": "It never lies.", "section": "news", "language": None}]
