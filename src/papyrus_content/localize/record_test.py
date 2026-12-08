"""What a localization version without a provenance record means to the run and to the survey (PPY-ca4f1e): made before the agent loop, never reviewed."""
from __future__ import annotations

import json

from papyrus_content.localize.record import previous_alignment, version_reviewed


class Client:
    """A site whose versions have no provenance attachment."""

    def __init__(self, *versions):
        self.versions = list(versions)

    def list_by_index(self, index, key, **_kwargs):
        return [row for row in self.versions if row["lineageId"] == key]

    def get_record(self, model, record_id):
        return None


def version(translation="machine", **localization):
    return {"id": "s--es-419-v4", "lineageId": "s--es-419", "versionNumber": 4, "versionState": "current",
            "metadata": json.dumps({"localization": {"translation": translation, **localization}})}


def test_a_machine_version_with_no_provenance_was_never_reviewed() -> None:
    assert version_reviewed(Client(), version()) is False
    assert version_reviewed(Client(), version(agentReviewed=True)) is True   # the version's own record says so: no provenance is read


def test_a_persons_copy_is_never_planned_again_whatever_its_provenance() -> None:
    assert version_reviewed(Client(), version(translation="human")) is True


def test_a_run_over_a_version_with_no_provenance_has_no_alignment_and_does_not_stop() -> None:
    row = version()
    assert previous_alignment(Client(row), "s--es-419") == (row, None)
