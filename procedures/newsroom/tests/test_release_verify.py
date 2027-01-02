"""`papyrus system release verify` against a fake runner and a fake CloudWatch Logs client; the shipped checks file loads."""
import io
import json

import pytest

from papyrus.operator import release_verify as rv
from papyrus_content.operator_errors import OperatorError


class Logs:
    def __init__(self, groups):
        self.groups = groups

    def get_paginator(self, name):
        groups = self.groups

        class P:
            def paginate(self, **kw):
                if name == "describe_log_groups":
                    return [{"logGroups": [{"logGroupName": g} for g in groups if g.startswith(kw["logGroupNamePrefix"])]}]
                return [{"events": [{"message": m} for m in groups[kw["logGroupName"]]]}]

        return P()


def check(**kw):
    base = dict(id="c", site="s", proves=("#1",), kind="exit_within", pass_means="ok", command="papyrus --site {site} x", max_seconds=25)
    base.update(kw)
    return rv.Check(**base)


def run(c, code=0, output="", site="", logs=None):
    return rv.run_check(c, lambda argv: rv.Completed(code, output), lambda: Logs(logs or {}), site)


def test_shipped_checks_file_loads_with_the_seeded_checks():
    ids = {c.id for c in rv.load_checks(rv.default_checks_path())}
    assert {"mom-announcements-list-fast", "anthus-fact-check-verbs-hosted", "distinctive-ttab-procedure-fast", "mom-agentcore-no-access-denied",
            "story-leads-file-written", "item-url-style-builds", "issue-story-save-authorized", "distinctive-ttab-monitor-not-partial"} <= ids


def test_exit_within_passes_and_fails_on_exit_code():
    assert run(check()).verdict == rv.PASS
    assert run(check(), code=1).verdict == rv.FAIL


def test_exit_within_fails_when_slow(monkeypatch):
    ticks = iter([0.0, 30.0])
    monkeypatch.setattr(rv.time, "monotonic", lambda: next(ticks))
    result = run(check())
    assert result.verdict == rv.FAIL and "over 25 s" in result.evidence


def test_output_contains_and_lacks():
    assert run(check(kind="output_contains", text="worklist"), output="stories citations worklist").verdict == rv.PASS
    assert run(check(kind="output_contains", text="worklist"), output="stories show").verdict == rv.FAIL
    assert run(check(kind="output_lacks", text="partial"), output="ok").verdict == rv.PASS
    assert run(check(kind="output_lacks", text="partial"), output="partial").verdict == rv.FAIL


def test_manual_shows_evidence_but_never_passes():
    result = run(check(kind="manual"), output="line")
    assert result.verdict == rv.MANUAL and "line" in result.evidence
    assert run(check(kind="manual", command="")).verdict == rv.MANUAL


def test_logs_absent():
    c = check(kind="logs_absent", log_group_prefix="/g/", pattern="AccessDenied", command="")
    assert run(c, logs={"/g/a": []}).verdict == rv.PASS
    assert run(c, logs={"/g/a": ["AccessDenied x"]}).verdict == rv.FAIL
    assert run(c, logs={}).verdict == rv.FAIL  # no group: nothing was checked


def test_site_all_check_takes_the_named_site():
    seen = []
    c = check(site="all", command="papyrus ideas leads list", kind="manual")
    rv.run_check(c, lambda argv: seen.append(argv) or rv.Completed(0, ""), lambda: Logs({}), "mom.example")
    assert seen == [["papyrus", "--site", "mom.example", "ideas", "leads", "list"]]


def test_applicable_filters_site_and_version():
    cs = [check(id="a", site="x"), check(id="b", site="all"), check(id="c", site="all", since_version="5.140.0"), check(id="d", site="all", since_version="5.100.0")]
    assert [c.id for c in rv.applicable(cs, "x")] == ["a", "b", "c", "d"]
    assert [c.id for c in rv.applicable(cs, "y")] == ["b", "c", "d"]
    assert [c.id for c in rv.applicable(cs, "", "5.130.0")] == ["a", "b", "c"]


def test_a_crashing_check_is_a_failure_with_the_reason():
    def boom(argv):
        raise RuntimeError("nope")

    result = rv.verify([check()], boom, lambda: Logs({}))[0]
    assert result.verdict == rv.FAIL and "nope" in result.evidence


def test_bad_checks_file_is_refused(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("checks:\n  - id: a\n    site: s\n    proves: ['#1']\n    kind: exit_within\n    pass: p\n")
    with pytest.raises(OperatorError, match="needs command"):
        rv.load_checks(path)


def test_command_json_and_exit_code(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("checks:\n  - id: a\n    site: s\n    proves: ['#1']\n    kind: manual\n    pass: p\n")
    out = io.StringIO()
    assert rv.verify_command(["--checks", str(path), "--json"], runner=lambda a: rv.Completed(0, ""), out=out) == 0
    assert json.loads(out.getvalue())[0]["verdict"] == "manual"
