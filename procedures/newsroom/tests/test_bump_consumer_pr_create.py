"""Recovery of the exact GraphQL internal error seen after pushing a site bump."""

import importlib.util
import json
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "infra" / "pipeline" / "bump_consumer.py"
spec = importlib.util.spec_from_file_location("bump_consumer_pr_create", SCRIPT)
bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bump)

ERROR = ("pull request create failed: GraphQL: Something went wrong while executing your query on "
         "2026-12-17T15:58:48Z. Please include `8400:17C690:15FEF71:3EDC4B1:6B2406B4` when reporting this issue.")
BRANCH = "chore/bump-papyrus-6.36.4"
REPO = "AnthusAI/Machines-on-Machines"
SHA = "a" * 40
DUPLICATE = f'a pull request for branch "{BRANCH}" into branch "develop" already exists:\nhttps://github.com/{REPO}/pull/615'


def record(*, repo=REPO, sha=SHA, branch=BRANCH, base="develop", state="open"):
    return {"number": 615, "state": state, "head": {"repo": {"full_name": repo}, "ref": branch, "sha": sha},
            "base": {"repo": {"full_name": REPO}, "ref": base}}


def exercise(tmp_path, monkeypatch, outcomes, replies, *, remote_sha=SHA):
    def read(argv, cwd):
        match argv[:2]:
            case ["git", "rev-parse"]:
                return SHA
            case ["gh", "repo"]:
                return REPO
            case ["gh", "api"]:
                assert argv[2].startswith(f"repos/{REPO}/pulls?")
                assert parse_qs(urlsplit(argv[2]).query) == {"state": ["open"], "head": [f"AnthusAI:{BRANCH}"],
                                                           "base": ["develop"], "per_page": ["100"]}
                reply = next(replies)
                if isinstance(reply, Exception):
                    raise reply
                return json.dumps(reply)
            case ["git", "ls-remote"]:
                return f"{remote_sha}\trefs/heads/{BRANCH}"
            case _:
                raise AssertionError(argv)

    create = Mock(side_effect=[CompletedProcess([], int(bool(e)), "", e) for e in outcomes])
    reads = Mock(side_effect=read)
    monkeypatch.setattr(bump.subprocess, "run", create)
    monkeypatch.setattr(bump, "run", reads)
    return lambda: bump.create_bump_pr(tmp_path, BRANCH, "develop", ["--title", "Bump"]), create, reads


@pytest.mark.parametrize("outcomes,replies,count", [
    ([""], [], 1),
    ([ERROR], [[record()]], 1),
    ([ERROR, ""], [[]], 2),
    ([ERROR, ERROR], [[], [record()]], 2),
    ([ERROR, DUPLICATE], [[], [record()]], 2),
])
def test_recovers_ambiguous_creation_without_a_duplicate(tmp_path, monkeypatch, outcomes, replies, count):
    action, create, _ = exercise(tmp_path, monkeypatch, outcomes, iter(replies))
    action()
    assert create.call_count == count


@pytest.mark.parametrize("reply", [
    [record(repo="Fork/Machines-on-Machines")], [record(sha="b"*40)], [record(base="main")],
    [record(branch="other")], [record(state="closed")], [record(), record()], {}, RuntimeError("read denied"),
])
def test_mismatch_or_lookup_failure_never_retries(tmp_path, monkeypatch, reply):
    action, create, _ = exercise(tmp_path, monkeypatch, [ERROR], iter([reply]))
    with pytest.raises((SystemExit, RuntimeError)):
        action()
    assert create.call_count == 1


@pytest.mark.parametrize("error", ["Resource not accessible by integration", ERROR + "\nNot authorized", DUPLICATE])
def test_permanent_error_never_reconciles_or_retries(tmp_path, monkeypatch, error):
    action, create, reads = exercise(tmp_path, monkeypatch, [error], iter([]))
    with pytest.raises(SystemExit):
        action()
    assert create.call_count == reads.call_count == 1


def test_stops_after_retry_or_if_the_remote_branch_moved(tmp_path, monkeypatch):
    action, create, _ = exercise(tmp_path, monkeypatch, [ERROR, ERROR], iter([[], []]))
    with pytest.raises(SystemExit, match="after one retry"):
        action()
    assert create.call_count == 2

    action, create, _ = exercise(tmp_path, monkeypatch, [ERROR], iter([[]]), remote_sha="b"*40)
    with pytest.raises(SystemExit, match="no longer points"):
        action()
    assert create.call_count == 1


@pytest.mark.parametrize("reply", [[], [record(sha="b" * 40)]])
def test_duplicate_after_retry_requires_exact_readback(tmp_path, monkeypatch, reply):
    action, create, _ = exercise(tmp_path, monkeypatch, [ERROR, DUPLICATE], iter([[], reply]))
    with pytest.raises(SystemExit):
        action()
    assert create.call_count == 2
