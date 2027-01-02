"""Returning automatic acceptances to pending lists only what nobody has decided since."""
from __future__ import annotations

from datetime import datetime, timezone

from papyrus_content.auto_accept import automatic_acceptances_since


class FakeClient:
    def __init__(self, accepted):
        self.accepted = accepted

    def list_by_index(self, index, key):
        return self.accepted if key.endswith("#accepted") else []


def accepted_by(identifier, label, kind, accepted_at):
    return {"id": identifier, "versionState": "current", "curationStatus": "accepted", "curationStatusUpdatedBy": label, "curationActorKind": kind,
            "curationStatusUpdatedAt": accepted_at}


SINCE = datetime(2026, 12, 26, 0, 0, tzinfo=timezone.utc)


def test_only_references_still_decided_by_the_automatic_acceptance_since_the_time_are_listed():
    client = FakeClient([
        accepted_by("auto-new", "auto:cyclotron", "cyclotron", "2026-12-26T03:41:00Z"),
        accepted_by("auto-old", "auto:cyclotron", "cyclotron", "2026-12-25T03:41:00Z"),
        accepted_by("person", "ada@example.test", "human", "2026-12-26T05:00:00Z"),
        accepted_by("rule", "auto:rule", "rule", "2026-12-26T03:41:00Z"),
    ])
    assert [row["id"] for row in automatic_acceptances_since(client, "corpus-1", SINCE)] == ["auto-new"]


def test_a_reference_an_editor_decided_after_the_automatic_acceptance_is_left_alone():
    client = FakeClient([accepted_by("edited", "ada@example.test", "human", "2026-12-26T04:00:00Z")])
    assert automatic_acceptances_since(client, "corpus-1", SINCE) == []
