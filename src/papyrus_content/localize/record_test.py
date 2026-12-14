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


ENGLISH_BODY = "First paragraph.\n\nSecond [link](https://example.test/a) paragraph.\n"
SPANISH_BODY = "Primer párrafo.\n\nSegundo párrafo con [enlace](https://example.test/a).\n"


def _row(row_id, lineage, number, body, title, **more):
    return {"id": row_id, "lineageId": lineage, "versionNumber": number, "versionState": "current", "bodyMarkus": body, "title": title, "metadata": "{}", **more}


class Site(Client):
    """English version 2 and its translation saved by hand (no provenance record), from which a run must read the alignment."""

    def __init__(self, *versions, provenance=None):
        super().__init__(*versions)
        self.provenance, self.uploads = provenance, []

    def list_by_index(self, index, key, **_kwargs):
        return [row for row in self.versions if row["lineageId"] == key]


def test_a_persons_copy_saved_with_no_provenance_has_its_alignment_read_back_from_its_text() -> None:
    from papyrus_content.localize.blocks import blocks_of

    english = [_row("s-v1", "s", 1, "First paragraph.\n\nOld second.\n", "Title"), _row("s-v2", "s", 2, ENGLISH_BODY, "Title")]
    copy = _row("s--es-419-v3", "s--es-419", 3, SPANISH_BODY, "Título", languageGroupId="s", sourceVersionNumber=2,
                metadata=json.dumps({"localization": {"translation": "imported"}}))
    current, alignment = previous_alignment(Site(*english, copy), "s--es-419")
    assert current is copy
    wanted = blocks_of(ENGLISH_BODY, title="Title")
    assert [entry.source_block for entry in alignment] == [block.id for block in wanted]
    assert [entry.text for entry in alignment] == ["Título", "Primer párrafo.", "Segundo párrafo con [enlace](https://example.test/a)."]
    assert all(entry.owner == "human" and entry.pinned for entry in alignment)


def test_a_persons_copy_that_lines_up_with_no_english_version_says_so() -> None:
    import pytest

    english = [_row("s-v2", "s", 2, ENGLISH_BODY, "Title")]
    copy = _row("s--es-419-v3", "s--es-419", 3, "Solo uno.\n", "Título", languageGroupId="s", sourceVersionNumber=2,
                metadata=json.dumps({"localization": {"translation": "imported"}}))
    with pytest.raises(ValueError, match="line up with no version of the English Story"):
        previous_alignment(Site(*english, copy), "s--es-419")
