"""Attaching a PDF to a Reference from the command line and from a hosted connector, with the editor's own upload action behind both.

The newsroom's Upload PDF button stores the file as a ModelAttachment of the Reference (role ``curation-upload-pdf``) and then asks ``correctReferenceCapture`` to read its text
with the one general extractor (``reference_curation_store.text_from_uploaded_pdf``). This module is the same two steps as commands. ``references uploads create`` takes an
upload slot, the caller puts the bytes to the slot's private address, and ``references attach-pdf --upload`` completes the upload and asks for the text. On the command line,
``references attach-pdf --file`` does all of it in one command. The size ceiling, the PDF check, the tenant check and the editors-only permission are the editor's own: nothing
here extracts text, holds a storage permission or widens who may write.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import signed_in_lane as lane
from .reference_curation_store import EDITOR_PDF_ROLE
from .references_transcripts import CORRECT_MUTATION

UPLOAD_ID_PREFIX = "reference-pdf-upload-"
PDF_MEDIA_TYPE = "application/pdf"
_FILENAME = re.compile(r"^[A-Za-z0-9._ -]{1,200}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")


def _errors():
    from . import command_runner

    return command_runner


def maximum_pdf_bytes() -> int:
    from .ideas.source_text import MAXIMUM_PDF_BYTES

    return MAXIMUM_PDF_BYTES


def limit_sentence() -> str:
    return f"The limit for a PDF is {maximum_pdf_bytes() // 1_000_000} MB."


@dataclass(frozen=True)
class PdfSlot:
    sha256: str
    byte_size: int
    filename: str

    @property
    def sort_key(self) -> str:
        return f"{EDITOR_PDF_ROLE}-{self.sha256[:16]}"


def upload_id_of(slot: PdfSlot) -> str:
    body = json.dumps({"sha256": slot.sha256, "byteSize": slot.byte_size, "filename": slot.filename}, sort_keys=True, separators=(",", ":"))
    return UPLOAD_ID_PREFIX + base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")


def slot_from_upload_id(value: str) -> PdfSlot:
    refusal = _errors().InvalidArgument("--upload is not an upload id from references uploads create.", field="upload")
    if not value.startswith(UPLOAD_ID_PREFIX):
        raise refusal
    try:
        encoded = value[len(UPLOAD_ID_PREFIX):]
        body = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        slot = PdfSlot(str(body["sha256"]), int(body["byteSize"]), str(body["filename"]))
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise refusal from None
    if not _SHA256.match(slot.sha256) or slot.byte_size <= 0 or slot.byte_size > maximum_pdf_bytes():
        raise refusal
    return slot


def checked_slot(filename: str, byte_size: int, sha256: str) -> PdfSlot:
    invalid = _errors().InvalidArgument
    if not _FILENAME.match(filename) or filename in (".", ".."):
        raise invalid("--filename must be a plain file name with no folder.", field="filename")
    if byte_size <= 0:
        raise invalid("--bytes must be the length of the PDF.", field="byteSize")
    if byte_size > maximum_pdf_bytes():
        raise invalid(f"That PDF is {byte_size / 1_000_000:.1f} MB. {limit_sentence()} Paste the text instead.", field="byteSize")
    if not _SHA256.match(sha256.lower()):
        raise invalid("--sha256 must be 64 hexadecimal characters.", field="sha256")
    return PdfSlot(sha256.lower(), byte_size, filename)


def read_pdf_file(path: str) -> tuple[PdfSlot, bytes]:
    import hashlib

    from . import pdf_text

    invalid = _errors().InvalidArgument
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise invalid(f"Could not read {path}: {error.strerror or error}.", field="file") from error
    if not data:
        raise invalid(f"{path} is empty.", field="file")
    if len(data) > maximum_pdf_bytes():
        raise invalid(f"{path} is {len(data) / 1_000_000:.1f} MB. {limit_sentence()} Paste the text instead.", field="file")
    if not pdf_text.is_pdf_bytes(data):
        raise invalid(f"{path} is not a PDF (its type is read from its first bytes, not its name).", field="file")
    return checked_slot(Path(path).name, len(data), hashlib.sha256(data).hexdigest()), data


def attachment_record(reference: dict, slot: PdfSlot) -> dict:
    return {"ownerKind": "reference", "ownerId": reference["id"], "ownerLineageId": reference.get("lineageId") or reference["id"],
            "ownerVersionNumber": reference.get("versionNumber"), "ownerVersionKey": f"reference#{reference['id']}", "role": EDITOR_PDF_ROLE,
            "sortKey": slot.sort_key, "filename": slot.filename, "mediaType": PDF_MEDIA_TYPE, "byteSize": slot.byte_size, "sha256": slot.sha256, "status": "active"}


class StaffReferencePdfCommands:
    """``references uploads create`` and ``references attach-pdf``, mixed into ``command_runner.StaffReads``."""

    local_inputs: dict = {}

    @staticmethod
    def put_pdf(url: str, data: bytes, headers: dict) -> None:
        from .images.upload import put_bytes

        put_bytes(url, data, headers)

    def reference_upload_create(self, principal, *, lineageId: str, filename: str, byteSize: int, sha256: str) -> dict:
        slot = checked_slot(filename, byteSize, sha256)
        reference = self._reference_get(principal, lineageId=lineageId)["reference"]
        return self._slot_for(reference, slot)

    def _slot_for(self, reference: dict, slot: PdfSlot) -> dict:
        started = self.client.create_model_attachment_upload(attachment_record(reference, slot))
        return {"uploadId": upload_id_of(slot), "uploadUrl": started["uploadUrl"], "requiredHeaders": dict(started.get("requiredHeaders") or {}),
                "expiresAt": started.get("expiresAt"), "referenceId": reference["lineageId"], "maximumBytes": maximum_pdf_bytes(),
                "next": f"PUT the file to uploadUrl with requiredHeaders, then run: papyrus references attach-pdf {reference['lineageId']} --upload {upload_id_of(slot)}"}

    def reference_attach_pdf(self, principal, *, lineageId: str, upload: str | None = None, dryRun: bool | None = None) -> dict:
        invalid = _errors().InvalidArgument
        path = self.local_inputs.get("file")
        if (path is None) == (upload is None):
            raise invalid("Give --upload (the upload id from references uploads create) or, on the command line, --file, one of them.", field="upload")
        data = None
        if path is not None:
            slot, data = read_pdf_file(path)
        else:
            slot = slot_from_upload_id(upload)
        reference = self._reference_get(principal, lineageId=lineageId)["reference"]
        if dryRun:
            return {"dryRun": True, "referenceId": reference["lineageId"], "filename": slot.filename, "bytes": slot.byte_size, "sha256": slot.sha256,
                    "wouldDo": "Store the PDF as an attachment of the Reference and replace its captured text with the PDF's full text. Nothing was changed."}
        record = attachment_record(reference, slot)
        started = self.client.create_model_attachment_upload(record)
        if data is not None:
            self.put_pdf(started["uploadUrl"], data, dict(started.get("requiredHeaders") or {"content-type": PDF_MEDIA_TYPE}))
        try:
            stored = self.client.complete_model_attachment_upload(started["uploadId"], record)
        except Exception as error:
            self._discard_pdf(started["uploadId"], record)
            raise invalid(f"The file was not stored as the upload slot said ({str(error).splitlines()[0][:200]}). Put the bytes to the upload address first, "
                          "exactly the length and SHA-256 you asked for.", field="upload") from None
        attachment_id = str(stored.get("id") or started.get("attachmentId") or "")
        answer = self._read_pdf_text(principal, reference, attachment_id, started["uploadId"], record, slot)
        edits = answer.get("edits") or []
        refreshed = self._reference_get(principal, lineageId=lineageId)["reference"]
        return {"referenceId": reference["lineageId"], "attachmentId": attachment_id, "filename": slot.filename, "sha256": slot.sha256, "bytes": slot.byte_size,
                "textSortKey": next((edit.get("sortKey") for edit in edits if edit.get("kind") == "text"), None), "captureState": refreshed.get("captureState"),
                "next": f"Read it with: papyrus references text show {reference['lineageId']}"}

    def _read_pdf_text(self, principal, reference: dict, attachment_id: str, upload_id: str, record: dict, slot: PdfSlot) -> dict:
        invalid = _errors().InvalidArgument
        note = f"Full text read from the PDF {slot.filename}, attached by {'an agent' if getattr(principal, 'is_agent', False) else 'a person'}."
        try:
            answer = lane.fetch(self.client, CORRECT_MUTATION, "correctReferenceCapture",
                                {"input": json.dumps({"referenceId": reference["id"], "pdfAttachmentId": attachment_id, "assessment": "incomplete", "note": note})},
                                noun="Reading the PDF", forbidden=lambda: lane.Refusal("Attaching a PDF is for editors and admins; this sign-in does not have that access."),
                                keep_refusals=True)
        except lane.Refusal as refusal:
            raise _errors().ToolForbidden(str(refusal)) from None
        if isinstance(answer, dict) and answer.get("ok") is False:
            self._discard_pdf(upload_id, record)
            errors = answer.get("errors") or [{}]
            raise invalid(str(errors[0].get("message") or "The site could not read that PDF."), field="upload")
        if isinstance(answer, dict) and answer.get("error"):
            self._discard_pdf(upload_id, record)
            raise invalid(f"The site refused the PDF: {answer['error']}.", field="upload")
        return answer if isinstance(answer, dict) else {}

    def _discard_pdf(self, upload_id: str, record: dict) -> None:
        try:
            self.client.abort_model_attachment_upload(upload_id, record)
        except Exception:
            pass
