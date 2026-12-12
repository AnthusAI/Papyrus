"""Generated jobs use their own credentials; the operator and agent interfaces keep their provenance contract."""
import json
import os

import pytest

from papyrus import site_build
from papyrus_content import actor_identity, grammar_cli, story_provenance

AGENT = {"actorKind": "agent", "executionMode": "autonomous", "agentVendor": "vendor", "agentProduct": "test",
         "modelName": "model", "modelVersionStatus": "unavailable"}


@pytest.fixture
def calls(monkeypatch):
    for key in (*actor_identity.AGENT_RUNTIME_MARKERS, actor_identity.ACTOR_KIND_VARIABLE,
                story_provenance.DECLARATION_ENV, "PAPYRUS_GRAPHQL_AUTH"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    observed = []

    def record(verb, words):
        observed.append((verb.path, words, os.environ["PAPYRUS_GRAPHQL_AUTH"], story_provenance.current_provenance()))
        return 0

    monkeypatch.setattr(grammar_cli, "_call_function", record)
    return observed


@pytest.mark.parametrize(("command", "path", "words", "lane"), [
    (["project-fixture", "--from-dir", "fixture", "--out", "dist", "--knowledge-dir", "knowledge", "--static-dir", "web"],
     ("system", "pages", "project"), ["--all", "--from-dir", "fixture", "--static-dir", "web", "--knowledge-dir", "knowledge", "--out", "dist"], "iam"),
    (["seed-required"], ("procedures", "seed-required"), [], "iam"),
    (["apply-definitions"], ("procedures", "apply-definitions"), [], "iam"),
    (["sync-schedules", "--brand", "press"], ("procedures", "sync-schedules"), ["--brand", "press"], "iam"),
    (["write-listeners"], ("procedures", "write-listeners"), [], "iam"),
    (["publish-design-system", "ds", "--reason", "release", "--author-label", "CI"],
     ("figures", "publish-design-system"), ["ds", "--reason", "release", "--author-label", "CI"], "iam"),
    (["export-published", "--auth", "guest", "--out", "dist", "--clean"], ("system", "content", "export-published"),
     ["--out", "dist", "--clean", "--auth", "guest"], "guest"),
    (["export-published", "--drafts", "--out", "dist"], ("system", "content", "export-published"), ["--out", "dist", "--drafts"], "iam"),
    (["upload-preview", "--dir", "dist", "--prefix", "preview/"], ("system", "deployments", "upload-preview"), ["--dir", "dist", "--prefix", "preview/"], "iam"),
])
def test_site_job_calls_only_its_registered_operation(command, path, words, lane, calls):
    assert site_build.main(command) == 0
    assert calls == [(path, words, lane, None)]
    assert "PAPYRUS_GRAPHQL_AUTH" not in os.environ


@pytest.mark.parametrize("command", [
    ["stories", "publish"], ["apply-definitions", "--site", "other"], ["export-published", "--out", "dist", "--auth", "guest", "--drafts"],
    ["project-fixture", "--from-dir", "fixture", "--static-dir", "web", "--knowledge-dir", "knowledge", "--out", "dist", "--bucket", "prod"],
    ["project-fixture", "--from-dir=--bucket", "--static-dir", "web", "--knowledge-dir", "knowledge", "--out", "dist"],
])
def test_other_operations_and_sources_are_rejected_before_running(command, calls):
    with pytest.raises(SystemExit) as refused:
        site_build.main(command)
    assert refused.value.code == 2
    assert calls == []


def test_model_host_using_a_build_task_declares_itself(monkeypatch, calls):
    monkeypatch.setenv("CLAUDECODE", "1")
    assert site_build.main(["seed-required"]) != 0
    assert calls == []
    monkeypatch.setenv(story_provenance.DECLARATION_ENV, json.dumps(AGENT))
    assert site_build.main(["seed-required"]) == 0
    assert calls[0][-1] == AGENT


def test_operator_cli_still_checks_ci_session_even_for_a_build_task(monkeypatch, calls):
    from papyrus.cli import main
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert main(["--auth", "iam", "procedures", "seed-required"]) != 0
    assert calls == []


def test_build_role_cannot_replace_a_guest_lane(monkeypatch, calls):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "guest")
    assert site_build.main(["write-listeners"]) != 0
    assert calls == []
