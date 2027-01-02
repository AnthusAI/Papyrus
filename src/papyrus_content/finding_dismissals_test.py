from __future__ import annotations

import json

import pytest

from .finding_dismissals import DISMISSALS_METADATA_KEY, describe_open_findings, dismiss_finding, open_findings

VERSION = {"id": "story-1-v2", "metadata": json.dumps({"frontMatterYaml": "title: T"})}


def finding(identifier: str, *, status: str = "violation", severity: str = "warn") -> dict:
    return {"id": identifier, "status": status, "severity": severity, "policyId": "no-hype", "excerpt": "game-changing"}


class Client:
    def __init__(self) -> None:
        self.updated: list[dict] = []

    def get_record(self, model: str, record_id: str) -> dict:
        return dict(VERSION)

    def update_record(self, model: str, record: dict) -> None:
        self.updated.append(record)


def test_warnings_and_review_findings_are_open_but_info_findings_and_passes_are_not() -> None:
    run = {"findings": [finding("a"), finding("b", status="review"), finding("c", severity="info"), finding("d", status="pass")]}
    assert [item["id"] for item in open_findings(run, {})] == ["a", "b"]


def test_a_dismissed_finding_is_no_longer_open() -> None:
    run = {"findings": [finding("a"), finding("b")]}
    metadata = {DISMISSALS_METADATA_KEY: {"a": {"reason": "quoted on purpose"}}}
    assert [item["id"] for item in open_findings(run, metadata)] == ["b"]


def test_dismissing_records_the_reason_and_who_on_the_version_and_reports_what_is_left() -> None:
    client = Client()
    run = {"findings": [finding("a"), finding("b")]}
    outcome = dismiss_finding(client, run, VERSION, finding_id="a", reason="  quoted\non purpose ", by="agent-1", kind="agent", at="2026-12-25T21:00:00Z")
    stored = json.loads(client.updated[0]["metadata"])
    assert stored["frontMatterYaml"] == "title: T"
    assert stored[DISMISSALS_METADATA_KEY]["a"] == {"reason": "quoted on purpose", "by": "agent-1", "actorKind": "agent", "at": "2026-12-25T21:00:00Z", "policyId": "no-hype"}
    assert outcome["openFlags"] == 1 and outcome["open"] == ["b"]


@pytest.mark.parametrize("reason, run, finding_id, message", [
    ("", {"findings": [finding("a")]}, "a", "needs a reason"),
    ("why", None, "a", "no stored check"),
    ("why", {"findings": [finding("a")]}, "zzz", "No finding zzz"),
    ("why", {"findings": [finding("a", severity="info")]}, "a", "nothing to dismiss"),
])
def test_a_dismissal_without_a_reason_or_a_matching_finding_is_refused_and_writes_nothing(reason, run, finding_id, message) -> None:
    client = Client()
    with pytest.raises(ValueError, match=message):
        dismiss_finding(client, run, VERSION, finding_id=finding_id, reason=reason, by="x", kind="person", at="now")
    assert client.updated == []


def test_the_open_flags_are_listed_with_the_command_that_dismisses_them() -> None:
    text = describe_open_findings([finding("a"), finding("b")], "story-1-v2")
    assert text.startswith("2 open flags: a (no-hype, warn)") and "papyrus guidelines findings dismiss story-1-v2" in text
