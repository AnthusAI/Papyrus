"""The flag review requests an older release raised for held translations are closed (features_backend/translation/localize-flags-closed.feature has the whole story)."""
from __future__ import annotations

import json

from procedures.newsroom.tests.fake_client import FakeAuthoringClient
from papyrus_content import review_requests
from papyrus_content.localize import legacy_flags, record

NOW = "2026-11-30T10:00:00Z"


class Store:
    def __init__(self):
        self.objects = {}

    def get(self, key):
        return self.objects.get(key)

    def put(self, key, body):
        self.objects[key] = body


def flag(client, request_id, *, raised_by="papyrus.story.localize", subject="story-a--es-419"):
    review_requests.raise_review(client, subject={"type": "story", "id": subject}, mode="flag", reason="The es-419 translation is held: numbers", raised_by=raised_by,
                                 request_id=request_id)


def open_ids(client):
    return sorted(request["id"] for request in review_requests.list_reviews(client, state="open"))


def test_every_open_localize_flag_is_closed_as_superseded_and_nothing_else_is() -> None:
    client = FakeAuthoringClient()
    for number in range(3):
        flag(client, f"localize-run{number}")
    flag(client, "localize-import1", raised_by="papyrus.story.import-translation", subject="story-b--zh-Hans")
    flag(client, "rr-budget-month-2026-11-01", raised_by="AI budget", subject="batch-1")
    flag(client, "localize-lookalike", raised_by="someone else")   # an id that looks the same, raised by nobody in the translation procedure
    review_requests.answer_review(client, "localize-run2", decision="acknowledge", by="An Editor")   # answered by a person: not open, left as it is
    lines: list[str] = []
    result = legacy_flags.close_all(client, echo=lines.append)
    assert sorted(result["closed"]) == ["localize-import1", "localize-run0", "localize-run1"] and len(lines) == 3
    assert open_ids(client) == ["localize-lookalike", "rr-budget-month-2026-11-01"]
    closed = review_requests.get_review(client, "localize-run0")
    assert closed["state"] == "withdrawn" and "Superseded" in json.dumps(closed["history"]) and "no translation is held" in json.dumps(closed["history"])
    assert review_requests.get_review(client, "localize-run2")["state"] == "answered"


def test_a_dry_run_names_the_flags_and_closes_none() -> None:
    client = FakeAuthoringClient()
    flag(client, "localize-run0")
    assert legacy_flags.close_all(client, dry_run=True, echo=lambda line: None) == {"localizeFlags": "found", "closed": ["localize-run0"]}
    assert open_ids(client) == ["localize-run0"]


def test_the_deploy_step_runs_once_per_site_and_leaves_a_marker() -> None:
    client, store = FakeAuthoringClient(), Store()
    flag(client, "localize-run0")
    assert legacy_flags.ensure_localize_flags_closed(client, store, now=lambda: NOW, echo=lambda line: None) == {"localizeFlags": "closed", "count": 1}
    assert json.loads(store.objects[legacy_flags.DEPLOY_MARKER_KEY])["at"] == NOW and open_ids(client) == []
    flag(client, "localize-late")   # raised after the migration (nothing does it any more): a later deploy reads the marker and nothing else
    assert legacy_flags.ensure_localize_flags_closed(client, store, now=lambda: NOW, echo=lambda line: None) == {"localizeFlags": "already closed"}
    assert open_ids(client) == ["localize-late"]


def test_a_save_closes_the_flag_of_every_version_of_the_lineage() -> None:
    client = FakeAuthoringClient()
    versions = [{"id": f"story-a--es-419-v{n}", "metadata": json.dumps({"localization": {"runKey": f"{n}" * 30}})} for n in range(1, 5)]
    for version in versions[:3]:
        flag(client, f"{record.LEGACY_HOLD_PREFIX}{json.loads(version['metadata'])['localization']['runKey'][:24]}")
    flag(client, "localize-other-lineage", subject="story-z--es-419")
    closed = record.close_superseded_flags(client, versions, {"versionNumber": 5}, now=NOW)
    assert len(closed) == 3 and open_ids(client) == ["localize-other-lineage"]
