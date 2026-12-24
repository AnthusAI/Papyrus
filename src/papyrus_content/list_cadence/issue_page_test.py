"""The send's last check publishes an issue's landing page itself, and only that page (PPY-0c1aac)."""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from papyrus_content import publishing
from papyrus_content import story_reporting as sr
from papyrus_content.announcements import delivery_text, issue_story
from papyrus_content.announcements.decisions import DECISION_MODEL
from papyrus_content.list_cadence import issue_page
from papyrus_content.publishing import PublishError, publish_item
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

KEY = "roundup:weekly:2026-W53"
NOW = "2026-12-28T09:00:00Z"
ORIGIN = "https://example.test"
LIST_ENTRY = {"name": "The weekly", "issueType": "newsletter_issue", "archiveSection": "issues", "maxEmailBytes": 90000}


class Deliveries:
    def __init__(self, client: FakeAuthoringClient, *, releasable: bool = True) -> None:
        self.client, self.is_releasable = client, releasable

    def releasable(self, row, now):
        return self.is_releasable, None if self.is_releasable else "waits for a person to approve it"

    def text(self, row):
        return ""


def issue_page_of(client: FakeAuthoringClient, *, issue_type: str = "newsletter_issue", section: str = "issues") -> dict:
    lineage, _made = issue_story.ensure_story(client, KEY, title="The weekly", section=section, issue_type=issue_type, by="newsletter-assembler", now="2026-12-24T12:00:00Z")
    client.upsert(DECISION_MODEL, {"id": "announcement-1", "dedupeKey": KEY})
    return sr.current_story_version(client, lineage)


def gate_over(client: FakeAuthoringClient, monkeypatch: pytest.MonkeyPatch, *, releasable: bool = True, listed_at: str | None = None):
    address = f"{ORIGIN}/issues/5c153da7/2026-w53/"
    monkeypatch.setattr(delivery_text, "head_entry", lambda row: {"closing": f"[34 more stories]({address})"})
    monkeypatch.setattr("papyrus_content.list_cadence.issue_size.html_bytes", lambda *args, **kwargs: 1000)
    monkeypatch.setattr("papyrus_content.announcements.public_paths.canonical_published_path", lambda *args, **kwargs: listed_at)
    return issue_page.gate(client, Deliveries(client, releasable=releasable), origin=ORIGIN, lists=lambda: {"weekly": LIST_ENTRY}), address


ROW = {"id": "d1", "channel": "email", "accountId": "machines-on-machines", "announcementId": "announcement-1", "audience": ["weekly"], "versions": [{}], "version": 1}


def flags_of(client: FakeAuthoringClient) -> list[dict]:
    return [row for row in client.tables.get("ReviewRequest", {}).values() if row.get("mode") == "flag"]


def test_an_issue_page_has_an_editors_checklist_that_blocks_an_ordinary_publish(real_checklist_gate) -> None:
    client = FakeAuthoringClient()
    page = issue_page_of(client)
    with pytest.raises(PublishError) as refused:
        publish_item(client, page["id"], actor="someone", now=NOW)
    assert refused.value.code == "checklist-open"


def test_the_gate_publishes_the_page_of_an_approved_issue_though_its_checklist_is_open(real_checklist_gate, monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeAuthoringClient()
    page = issue_page_of(client)
    gate, address = gate_over(client, monkeypatch, listed_at="/issues/5c153da7/2026-w53/")
    assert gate(ROW, NOW) is True
    assert page["stage"] != "published" and sr.current_story_version(client, issue_story.issue_lineage(KEY))["stage"] == "published"
    assert flags_of(client) == []
    assert address.endswith("/issues/5c153da7/2026-w53/")


def test_an_issue_that_cannot_go_yet_does_not_publish_its_page(real_checklist_gate, monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeAuthoringClient()
    issue_page_of(client)
    gate, _address = gate_over(client, monkeypatch, releasable=False)
    assert gate(ROW, NOW) is True
    assert sr.current_story_version(client, issue_story.issue_lineage(KEY))["stage"] != "published"


def test_a_page_that_is_not_of_the_lists_issue_type_is_never_published_by_the_gate_and_a_flag_says_so(real_checklist_gate, monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeAuthoringClient()
    issue_page_of(client, issue_type="article", section="articles")
    gate, _address = gate_over(client, monkeypatch)
    assert gate(ROW, NOW) is False
    assert sr.current_story_version(client, issue_story.issue_lineage(KEY))["stage"] != "published"
    assert len(flags_of(client)) == 1 and "issue type" in flags_of(client)[0]["reason"]


def test_a_refused_publish_waits_and_raises_one_flag_for_a_person(real_checklist_gate, monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeAuthoringClient()
    issue_page_of(client)

    def refuse(*args, **kwargs):
        raise PublishError("picture-unreviewed", "a picture is waiting for a person")

    monkeypatch.setattr("papyrus_content.publishing.publish_item", refuse)
    gate, _address = gate_over(client, monkeypatch)
    assert gate(ROW, NOW) is False and gate(ROW, NOW) is False
    (flag,) = flags_of(client)
    assert "could not be published" in flag["reason"] and "a picture is waiting for a person" in flag["reason"]


def test_only_the_issue_page_gate_asks_to_skip_the_editorial_checklist() -> None:
    assert inspect.signature(publishing.publish_item).parameters["without_editorial_checklist"].default is False
    root = Path(publishing.__file__).resolve().parent
    users = sorted(str(path.relative_to(root)) for path in root.rglob("*.py") if "without_editorial_checklist" in path.read_text() and not path.name.endswith("_test.py"))
    assert users == ["list_cadence/issue_page.py", "publishing.py"]

