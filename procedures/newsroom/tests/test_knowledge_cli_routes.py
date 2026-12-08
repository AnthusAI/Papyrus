from __future__ import annotations

import io

import pytest

from papyrus_content import grammar_cli
from papyrus_content.knowledge_snapshot import commands


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    return grammar_cli.run(list(args), out=out, err=err), out.getvalue(), err.getvalue()


@pytest.mark.parametrize(
    ("words", "flags", "routed"),
    [
        (["concepts", "rename"], ["--key", "k", "--name", "n", "--actor", "ai"], "knowledge_entities_rename"),
        (["concepts", "change-kind"], ["--key", "k", "--kind", "model", "--actor", "ai"], "knowledge_entities_retype"),
        (["concepts", "write-registry"], ["--out", "f"], "knowledge_entities_registry"),
        (["concepts", "create"], ["--kind", "person", "--name", "n", "--alias", "a", "--actor", "ai"], "knowledge_entities_add"),
        (["concepts", "list-duplicates"], [], "knowledge_entities_duplicates"),
        (["topics", "write-config"], ["--out", "f"], "knowledge_topic_config"),
        (["proposals", "name-cluster"], ["--uid", "u", "--name", "n", "--actor", "ai"], "knowledge_clusters_name"),
        (["runs", "publish"], ["--identity", "f"], "knowledge_publish_run"),
    ],
)
def test_knowledge_review_commands_route_to_the_content_commands(monkeypatch, words, flags, routed):
    """The old `papyrus knowledge entities|clusters|topic-config|publish-run ...` words, as the grammar's words: each hands every flag, unchanged, to the function it always ran."""
    seen = []
    monkeypatch.setattr(commands, routed, lambda rest: seen.append(rest))
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert run("knowledge", *words, *flags)[0] == 0
    assert seen == [flags]


@pytest.mark.parametrize("command", ["entities", "clusters"])
def test_an_old_review_group_without_a_command_lists_the_groups_words(command):
    status, _, err = run("knowledge", command)
    assert status == 2 and f"Unknown command 'knowledge {command}'" in err and "proposals|concepts" in err


def test_the_knowledge_help_lists_the_review_commands_and_the_actor_rule():
    status, out, _ = run("knowledge", "concepts")
    assert status == 0 and "rename" in out and "change-kind" in out and "create" in out
    status, out, _ = run("knowledge", "concepts", "rename", "--help")
    assert status == 0 and "--actor ai|human" in out
    assert "name-cluster" in run("knowledge", "proposals")[1]
