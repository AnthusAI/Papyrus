"""Attaching a PDF to a Reference: the slot, the one command that completes it, the command line's --file, and the refusals."""
from __future__ import annotations

import hashlib
import json

import pytest

from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, ToolForbidden
from .reference_pdf_attachment import UPLOAD_ID_PREFIX, maximum_pdf_bytes

EDITOR = Principal("staff", "sub-1")
PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
PDF_SHA256 = hashlib.sha256(PDF_BYTES).hexdigest()


class SiteWithOneReference:
    def __init__(self, tenant_id=None, tenant_stamp=None, correction_answer=None, correction_error=None):
        self.tenant_id = tenant_id
        self.row = {"id": "ref-v1", "lineageId": "ref", "tenantId": tenant_stamp, "versionNumber": 1, "versionState": "current", "title": "A report",
                    "sourceUri": "https://example.org/report", "curationStatus": "accepted", "updatedAt": "2026-12-25T10:00:00Z", "captureState": "thin"}
        self.slots_requested: list[dict] = []
        self.completed: list[dict] = []
        self.aborted: list[dict] = []
        self.corrections: list[dict] = []
        self.correction_answer = correction_answer if correction_answer is not None else {"ok": True, "edits": [{"kind": "text", "sortKey": "curation-edit-0001-text"}]}
        self.correction_error = correction_error

    def list_by_index(self, index, key, **_kwargs):
        return []

    def graphql(self, query, variables=None):
        if "listReferencesByLineageAndVersion" in query:
            return {"listReferencesByLineageAndVersion": {"items": [dict(self.row)], "nextToken": None}}
        if "correctReferenceCapture" in query:
            self.corrections.append(json.loads(variables["input"]))
            if self.correction_error:
                raise self.correction_error
            self.row.update(captureState="full")
            return {"correctReferenceCapture": json.dumps(self.correction_answer)}
        raise AssertionError(query)

    def create_model_attachment_upload(self, attachment):
        self.slots_requested.append(attachment)
        return {"uploadId": "upload-1", "attachmentId": "attachment-1", "uploadUrl": "https://storage.example/put", "requiredHeaders": {"content-type": "application/pdf"},
                "expiresAt": "2026-12-25T10:10:00Z"}

    def complete_model_attachment_upload(self, upload_id, attachment):
        self.completed.append(attachment)
        return {"id": "attachment-1"}

    def abort_model_attachment_upload(self, upload_id, attachment):
        self.aborted.append(attachment)
        return {}


@pytest.fixture
def puts(monkeypatch):
    sent = []
    monkeypatch.setattr(StaffReads, "put_pdf", staticmethod(lambda url, data, headers: sent.append((url, data, headers))))
    return sent


def test_a_slot_is_for_the_references_pdf_role_with_its_length_and_digest():
    site = SiteWithOneReference()
    answer = StaffReads(site).reference_upload_create(EDITOR, lineageId="ref", filename="report.pdf", byteSize=len(PDF_BYTES), sha256=PDF_SHA256)
    requested = site.slots_requested[0]
    assert (requested["ownerKind"], requested["ownerId"], requested["role"], requested["mediaType"], requested["byteSize"]) == ("reference", "ref-v1", "curation-upload-pdf", "application/pdf", len(PDF_BYTES))
    assert answer["uploadId"].startswith(UPLOAD_ID_PREFIX) and answer["uploadUrl"].startswith("https://")


def test_a_slot_over_the_ceiling_is_refused_naming_the_limit():
    with pytest.raises(InvalidArgument, match="8 MB"):
        StaffReads(SiteWithOneReference()).reference_upload_create(EDITOR, lineageId="ref", filename="big.pdf", byteSize=maximum_pdf_bytes() + 1, sha256=PDF_SHA256)


def test_attaching_by_upload_id_completes_the_upload_and_has_the_server_read_the_text():
    site = SiteWithOneReference()
    staff = StaffReads(site)
    upload = staff.reference_upload_create(EDITOR, lineageId="ref", filename="report.pdf", byteSize=len(PDF_BYTES), sha256=PDF_SHA256)["uploadId"]
    answer = staff.reference_attach_pdf(EDITOR, lineageId="ref", upload=upload)
    assert site.corrections == [{"referenceId": "ref-v1", "pdfAttachmentId": "attachment-1", "assessment": "incomplete", "note": site.corrections[0]["note"]}]
    assert (answer["attachmentId"], answer["captureState"], answer["textSortKey"]) == ("attachment-1", "full", "curation-edit-0001-text")
    assert site.aborted == []


def test_the_command_line_file_is_put_to_the_slot_and_attached_in_one_command(tmp_path, puts):
    path = tmp_path / "report.pdf"
    path.write_bytes(PDF_BYTES)
    site = SiteWithOneReference()
    staff = StaffReads(site)
    staff.local_inputs = {"file": str(path)}
    answer = staff.reference_attach_pdf(EDITOR, lineageId="ref")
    assert puts == [("https://storage.example/put", PDF_BYTES, {"content-type": "application/pdf"})]
    assert answer["sha256"] == PDF_SHA256 and site.corrections[0]["pdfAttachmentId"] == "attachment-1"


def test_a_file_that_is_not_a_pdf_is_refused_before_anything_is_uploaded(tmp_path, puts):
    path = tmp_path / "notes.pdf"
    path.write_bytes(b"just some words")
    site = SiteWithOneReference()
    staff = StaffReads(site)
    staff.local_inputs = {"file": str(path)}
    with pytest.raises(InvalidArgument, match="not a PDF"):
        staff.reference_attach_pdf(EDITOR, lineageId="ref")
    assert site.slots_requested == [] and puts == []


def test_a_dry_run_changes_nothing(tmp_path, puts):
    path = tmp_path / "report.pdf"
    path.write_bytes(PDF_BYTES)
    site = SiteWithOneReference()
    staff = StaffReads(site)
    staff.local_inputs = {"file": str(path)}
    answer = staff.reference_attach_pdf(EDITOR, lineageId="ref", dryRun=True)
    assert answer["dryRun"] is True and site.slots_requested == [] and site.corrections == [] and puts == []


def test_a_pdf_the_server_cannot_read_is_refused_and_its_upload_deleted():
    site = SiteWithOneReference(correction_answer={"ok": False, "errors": [{"message": "That PDF has no text we can read; it looks like a scan. Paste the text instead."}]})
    staff = StaffReads(site)
    upload = staff.reference_upload_create(EDITOR, lineageId="ref", filename="scan.pdf", byteSize=len(PDF_BYTES), sha256=PDF_SHA256)["uploadId"]
    with pytest.raises(InvalidArgument, match="looks like a scan"):
        staff.reference_attach_pdf(EDITOR, lineageId="ref", upload=upload)
    assert len(site.aborted) == 1


def test_another_publications_reference_is_refused():
    site = SiteWithOneReference(tenant_id="machines-on-machines", tenant_stamp="shipped")
    with pytest.raises(ToolForbidden):
        StaffReads(site, single_publication=True).reference_upload_create(EDITOR, lineageId="ref", filename="report.pdf", byteSize=len(PDF_BYTES), sha256=PDF_SHA256)


def test_giving_both_or_neither_of_file_and_upload_is_refused():
    with pytest.raises(InvalidArgument, match="--upload"):
        StaffReads(SiteWithOneReference()).reference_attach_pdf(EDITOR, lineageId="ref")


def test_a_malformed_upload_id_is_refused():
    with pytest.raises(InvalidArgument, match="upload id"):
        StaffReads(SiteWithOneReference()).reference_attach_pdf(EDITOR, lineageId="ref", upload="reference-pdf-upload-nonsense")
