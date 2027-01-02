"""The card refresh of ``correctReferenceCapture``: who may ask, what it may carry and the only columns it can change. In memory: no network, no AWS."""
import copy
import json
import re
from pathlib import Path

import pytest

from .door_ops.door_fakes import person
from .reference_curation_store import CurationError, correct_reference_capture
from .reference_feed_keys import CARD_FIELDS
from .reference_images import preview_attachment_id

EDITOR = person("ed", "editor")
ADMIN = person("ada", "admin")
REFRESH = {"referenceId": "ref-1", "refreshCard": True}
OTHER_CORRECTION_FIELDS = {"text": "x", "grobid": {}, "assessment": "good", "note": "x", "pdfAttachmentId": "x", "captureReason": "unavailable",
                           "thumbnail": {"state": "none"}, "pageTitle": "Another title", "origin": "x", "cardImage": "https://caller.example.org/a.png",
                           "curationStatus": "accepted"}


def preview(attachment_id, image, imported_at, description="A dek", **metadata):
    return {"id": attachment_id, "role": "preview", "sourceUri": image, "importedAt": imported_at,
            "metadata": json.dumps({"description": description, "siteName": "Example News", "title": "Page title", **metadata})}


class SiteTables:
    def __init__(self, **reference_fields):
        self.reference = {"id": "ref-1", "lineageId": "lineage-1", "versionState": "current", "corpusId": "papers", "title": "https://example.org/a",
                          "sourceUri": "https://example.org/a", "curationStatus": "pending", "importedAt": "2026-12-01T00:00:00Z", **reference_fields}
        own_id = preview_attachment_id(self.reference)
        self.by_id = {own_id: preview(own_id, "https://pictures.example.org/new.png", "2026-12-25T00:00:00Z")}
        self.lineage_index = list(self.by_id.values())
        self.updates = []

    def get_record(self, model, record_id):
        rows = {"ref-1": self.reference} if model == "Reference" else self.by_id
        return copy.deepcopy(rows.get(record_id))

    def list_reference_attachments_by_lineage(self, lineage_id):
        assert lineage_id == "lineage-1"
        return copy.deepcopy(self.lineage_index)

    def update_record(self, model, payload):
        assert model == "Reference"
        self.updates.append(copy.deepcopy(payload))
        self.reference.update(payload)


@pytest.mark.parametrize("identity", [EDITOR, ADMIN])
def test_an_editor_or_an_admin_refreshes_the_card_from_the_stored_preview_and_no_other_column_changes(identity):
    site = SiteTables()
    before = copy.deepcopy(site.reference)
    answer = correct_reference_capture(site, dict(REFRESH), identity)
    assert answer == {"ok": True, "referenceId": "ref-1", "changed": sorted(CARD_FIELDS)}
    [update] = site.updates
    assert set(update) == {"id", *CARD_FIELDS}
    assert {name: value for name, value in site.reference.items() if name not in CARD_FIELDS} == before
    assert [site.reference[name] for name in CARD_FIELDS] == ["https://pictures.example.org/new.png", "A dek", "Example News", "Page title"]


def test_only_the_card_fields_that_differ_are_written_and_a_second_refresh_writes_nothing():
    site = SiteTables(cardSummary="A dek", cardSiteName="Example News", cardPageTitle="Page title", cardImage="https://pictures.example.org/old.png")
    correct_reference_capture(site, dict(REFRESH), EDITOR)
    assert correct_reference_capture(site, dict(REFRESH), EDITOR)["changed"] == []
    assert site.updates == [{"id": "ref-1", "cardImage": "https://pictures.example.org/new.png"}]


@pytest.mark.parametrize("name", sorted(OTHER_CORRECTION_FIELDS))
def test_a_refresh_sent_with_anything_else_is_refused_and_writes_nothing(name):
    site = SiteTables()
    with pytest.raises(CurationError):
        correct_reference_capture(site, {**REFRESH, name: OTHER_CORRECTION_FIELDS[name]}, EDITOR)
    assert site.updates == []


@pytest.mark.parametrize("value", [False, None, "true", 1, {"cardImage": "https://caller.example.org/a.png"}])
def test_a_refresh_is_the_word_true_and_carries_no_value(value):
    site = SiteTables()
    with pytest.raises(CurationError, match="sent alone, as true"):
        correct_reference_capture(site, {**REFRESH, "refreshCard": value}, EDITOR)
    assert site.updates == []


@pytest.mark.parametrize("identity", [person("rita", "reader"), person("nobody"), {}, None, {"username": "ed"}])
def test_a_reader_and_a_caller_without_verified_groups_are_refused(identity):
    site = SiteTables()
    with pytest.raises(CurationError, match="editors and admins"):
        correct_reference_capture(site, dict(REFRESH), identity)
    assert site.updates == []


def test_the_site_admits_only_editors_and_admins_to_the_mutation():
    schema = (Path(__file__).resolve().parents[2] / "amplify/data/resource.ts").read_text()
    assert 'const contentWriteGroups = ["editor", "admin"];' in schema
    assert re.search(r"correctReferenceCapture: a\s+\.mutation\(\)(?:(?!\.handler).)*\.authorization\(\(allow\) => \[allow\.groups\(contentWriteGroups\)\]\)", schema, re.DOTALL)


def test_a_superseded_version_and_a_missing_reference_are_refused():
    site = SiteTables(versionState="superseded")
    with pytest.raises(CurationError, match="current version"):
        correct_reference_capture(site, dict(REFRESH), EDITOR)
    with pytest.raises(CurationError, match="not found"):
        correct_reference_capture(site, {**REFRESH, "referenceId": "ref-2"}, EDITOR)
    assert site.updates == []


def test_the_preview_is_chosen_across_the_lineage():
    site = SiteTables()
    own_id = preview_attachment_id(site.reference)
    site.by_id[own_id]["sourceUri"] = None
    site.lineage_index = [preview("earlier-version", "https://pictures.example.org/earlier.png", "2026-12-02T00:00:00Z")]
    correct_reference_capture(site, dict(REFRESH), EDITOR)
    assert site.reference["cardImage"] == "https://pictures.example.org/earlier.png"


def test_a_lineage_index_that_lags_the_stored_preview_does_not_bring_the_old_card_back():
    site = SiteTables()
    site.lineage_index = [preview(preview_attachment_id(site.reference), "https://pictures.example.org/old.png", "2026-12-02T00:00:00Z", description="An old dek")]
    correct_reference_capture(site, dict(REFRESH), EDITOR)
    assert (site.reference["cardImage"], site.reference["cardSummary"]) == ("https://pictures.example.org/new.png", "A dek")


def test_a_videos_card_never_takes_an_address_on_the_platform():
    site = SiteTables(sourceUri="https://www.youtube.com/watch?v=dQw4w9WgXcQ", medium="video")
    correct_reference_capture(site, dict(REFRESH), EDITOR)
    assert not site.reference.get("cardImage") and site.reference["cardSummary"] == "A dek"
