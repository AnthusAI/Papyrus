"""Where curation-before-review keeps its outputs on a Reference, and the editor's way to correct them.

Nothing here changes a model. A Reference's curation lives in two existing places (``docs/reference-curation-pipeline.md`` has the
shapes, for the UI):

* **The curation card**: one ``ReferenceAttachment`` per Reference (role ``curation``, sort key ``003-curation``), like the feed's
  ``preview`` card. Its ``metadata`` is JSON: status, completeness signals, the summary, the paper/GROBID facts, the editor edits and
  the labels they leave. The newsroom already loads every ReferenceAttachment with the References, so a list needs no extra request.
* **The bodies**: ``ModelAttachment`` rows owned by the Reference version (role ``metadata``, sort keys ``curation-*``): the captured
  text, the GROBID fields and TEI, and one new body per editor correction. Corrections never overwrite the machine capture.

This module imports no network or PDF code so the content-actions Lambda can use ``apply_editor_correction`` as it is.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Callable

from .ids import hash_short
from .reference_capture_state import sync_capture_state
from .model_attachments import build_model_payload_attachment, download_attachment_buffer, upload_attachment_body

PIPELINE_VERSION = "reference-curation-v1"
CARD_SCHEMA_VERSION = 1
CARD_ATTACHMENT_TYPE = "curation"
CARD_SORT_KEY = "003-curation"
BODY_ROLE = "metadata"
TEXT_SORT_KEY = "curation-text"
GROBID_SORT_KEY = "curation-grobid"
GROBID_TEI_SORT_KEY = "curation-grobid-tei"
LINKS_SORT_KEY = "curation-links"
METADATA_SORT_KEY = "metadata"
EDITOR_PROVENANCE = "edited by editor"
MACHINE_PROVENANCE = "captured by machine"
MACHINE_ORIGINS = ("youtube-transcript",)
ASSESSMENTS = ("complete", "incomplete", "incorrect")
GROBID_FIELD_NAMES = ("title", "authors", "abstract", "doi", "keywords", "sections", "references")
LEASE_SECONDS = 30 * 60

STATUS_RUNNING = "running"
STATUS_READY = "ready"
STATUS_DEGRADED = "degraded"
STATUS_CAPTURE_FAILED = "capture_failed"


class CurationError(ValueError):
    """A request the curation store refuses (an unknown Reference, a malformed correction)."""


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def edit_sort_key(number: int, kind: str) -> str:
    return f"curation-edit-{number:04d}-{kind}"


# --- the card --------------------------------------------------------------------------------------------------------


def card_id(reference: dict[str, Any]) -> str:
    return f"reference-attachment-{hash_short([f'reference#{reference['id']}', CARD_ATTACHMENT_TYPE, CARD_SORT_KEY])}"


def new_card(reference: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "reference-curation", "schemaVersion": CARD_SCHEMA_VERSION, "pipelineVersion": PIPELINE_VERSION,
        "referenceId": reference["id"], "referenceLineageId": reference.get("lineageId") or reference["id"],
        "status": STATUS_DEGRADED, "capture": {"status": "not_run"}, "signals": {}, "paper": {}, "summary": {"status": "not_run"},
        "grobid": {"status": "not_run"}, "current": {}, "edits": [], "labels": [],
    }


def read_card(client: Any, reference: dict[str, Any]) -> dict[str, Any] | None:
    row = client.get_record("ReferenceAttachment", card_id(reference))
    if not row:
        return None
    try:
        card = json.loads(row.get("metadata") or "{}")
    except (TypeError, ValueError):
        return None
    return card if isinstance(card, dict) and card.get("kind") == "reference-curation" else None


def write_card(client: Any, reference: dict[str, Any], card: dict[str, Any], now: datetime) -> None:
    version_key = f"reference#{reference['id']}"
    card["updatedAt"] = iso(now)
    client.upsert("ReferenceAttachment", {
        "id": card_id(reference), "referenceId": reference["id"], "referenceLineageId": reference.get("lineageId") or reference["id"],
        "referenceVersionNumber": reference.get("versionNumber"), "referenceVersionKey": version_key,
        "role": CARD_ATTACHMENT_TYPE, "sortKey": CARD_SORT_KEY, "sourceUri": None, "filename": "curation.json", "mediaType": "application/json",
        "importedAt": iso(now), "metadata": json.dumps(card, sort_keys=True),
    })
    # Every path that changes captured text or the card writes the card (the curation run at its start and end, an editor's paste, corrected
    # text, PDF upload or assessment), so this is where the Reference's stored capture state is kept right (docs/reference-curation-pipeline.md).
    sync_capture_state(client, reference, card)


def compute_status(card: dict[str, Any]) -> str:
    """ready: there is text (captured or pasted by an editor) and a summary of it. capture_failed: there is no text at all.
    degraded: there is text but a stage that was needed has not finished (the summary, usually)."""
    current = card.get("current") or {}
    has_text = (card.get("capture") or {}).get("status") == "completed" or bool(current.get("textSortKey"))
    if not has_text:
        return STATUS_CAPTURE_FAILED if (card.get("capture") or {}).get("status") == "failed" else STATUS_DEGRADED
    summary = card.get("summary") or {}
    return STATUS_READY if summary.get("text") else STATUS_DEGRADED


def has_text_edit(card: dict[str, Any]) -> bool:
    return any(edit.get("kind") == "text" for edit in card.get("edits") or [])


# --- the bodies ------------------------------------------------------------------------------------------------------


class AttachmentStore:
    """Reads and writes the ``curation-*`` bodies (and the Reference's ``metadata.json``) as ModelAttachments of the Reference version."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def write(self, reference: dict[str, Any], sort_key: str, filename: str, media_type: str, content: str, now: datetime) -> dict[str, Any]:
        entry = build_model_payload_attachment({
            "ownerKind": "reference", "ownerId": reference["id"], "ownerLineageId": reference.get("lineageId") or reference["id"],
            "ownerVersionNumber": reference.get("versionNumber"), "ownerVersionKey": f"reference#{reference['id']}",
            "role": BODY_ROLE, "sortKey": sort_key, "filename": filename, "mediaType": media_type, "content": content,
            "importRunId": reference.get("importRunId"), "now": iso(now), "status": "active"})
        upload_attachment_body(self.client, entry["attachment"], entry["body"])
        return entry["attachment"]

    def find(self, reference: dict[str, Any], sort_key: str) -> dict[str, Any] | None:
        """The active body of ``sort_key`` for this Reference version, found through the owner index (``modelAttachmentsByOwnerRoleAndSortKey``).

        The id is the upload function's to make (TypeScript ``safeId``), so the client does not build one: that disagreed for Reference ids longer than
        80 characters and made a stored body read as missing (PPY-caa222). The index lists only this Reference's few bodies, never a table.
        """
        rows = self.client.list_by_index("modelAttachmentsByOwnerRoleAndSortKey", reference["id"])
        found = [row for row in rows if row.get("ownerKind") == "reference" and row.get("ownerId") == reference["id"] and row.get("role") == BODY_ROLE
                 and row.get("sortKey") == sort_key and row.get("status") in (None, "", "active") and row.get("storagePath")]
        return max(found, key=lambda row: str(row.get("updatedAt") or row.get("createdAt") or "")) if found else None

    def read(self, reference: dict[str, Any], sort_key: str) -> bytes | None:
        attachment = self.find(reference, sort_key)
        return download_attachment_buffer(self.client, attachment) if attachment else None

    def get_attachment(self, attachment_id: str) -> dict[str, Any] | None:
        return self.client.get_record("ModelAttachment", attachment_id)

    def download(self, attachment: dict[str, Any]) -> bytes | None:
        return download_attachment_buffer(self.client, attachment)

    def read_text(self, reference: dict[str, Any], sort_key: str) -> str | None:
        body = self.read(reference, sort_key)
        return body.decode("utf-8") if body is not None else None

    def read_json(self, reference: dict[str, Any], sort_key: str) -> dict[str, Any] | None:
        text = self.read_text(reference, sort_key)
        try:
            parsed = json.loads(text) if text else None
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None


def current_text(card: dict[str, Any], reference: dict[str, Any], store: AttachmentStore) -> str | None:
    sort_key = (card.get("current") or {}).get("textSortKey")
    return store.read_text(reference, sort_key) if sort_key else None


# --- editor corrections ----------------------------------------------------------------------------------------------

EDITOR_PDF_VIA = "editor_pdf"
EDITOR_PDF_ROLE = "curation-upload-pdf"
# The same ceiling the capture's own PDF reader uses (ideas.source_text.MAXIMUM_PDF_BYTES): a PDF the pipeline would not read from the
# web is not read from an upload either, and the content-actions Lambda (1 GB, 60 s) reads a file of this size comfortably.
def _maximum_pdf_bytes() -> int:
    from .ideas.source_text import MAXIMUM_PDF_BYTES

    return MAXIMUM_PDF_BYTES


def text_from_uploaded_pdf(reference: dict[str, Any], attachment_id: Any, store: AttachmentStore) -> tuple[str, dict[str, Any]]:
    """The text of a PDF the editor uploaded as a ModelAttachment of this Reference, read with the one general extractor.

    Returns (text, facts for the edit record). Refuses, in plain words, a missing or foreign attachment, a file that is not a PDF, one
    that is too large, and one with no text layer (a scan).
    """
    from . import pdf_text, reference_capture

    if not isinstance(attachment_id, str) or not attachment_id.strip():
        raise CurationError("pdfAttachmentId must be the id of the uploaded PDF.")
    attachment = store.get_attachment(attachment_id)
    if not attachment or attachment.get("ownerKind") != "reference" or attachment.get("ownerId") != reference["id"]:
        raise CurationError("That PDF was not uploaded to this Reference.")
    if (attachment.get("byteSize") or 0) > _maximum_pdf_bytes():
        raise CurationError(f"That PDF is larger than we read ({_maximum_pdf_bytes() // 1_000_000} MB). Paste the text instead.")
    body = store.download(attachment)
    if not body or not pdf_text.is_pdf_bytes(body):
        raise CurationError("That file is not a PDF.")
    if len(body) > _maximum_pdf_bytes():
        raise CurationError(f"That PDF is larger than we read ({_maximum_pdf_bytes() // 1_000_000} MB). Paste the text instead.")
    try:
        text, facts = reference_capture.pdf_to_text(body)
    except Exception as error:  # pypdf raises several kinds for damaged or encrypted files
        if type(error).__name__ == "DependencyError":
            raise CurationError("That PDF uses an encryption this site cannot open yet, though it needs no password. Paste the text instead.") from error
        raise CurationError("That PDF could not be read. It may be damaged or password protected.") from error
    if not text.strip():
        raise CurationError("That PDF has no text we can read; it looks like a scan. Paste the text instead.")
    return text, {"via": EDITOR_PDF_VIA, "pdfAttachmentId": attachment_id, "pdfFilename": attachment.get("filename"), **facts}


def _validated_grobid_fields(fields: Any) -> dict[str, Any]:
    if not isinstance(fields, dict) or not fields:
        raise CurationError("grobid must be an object with at least one field.")
    unknown = sorted(set(fields) - set(GROBID_FIELD_NAMES))
    if unknown:
        raise CurationError(f"Unsupported GROBID field(s): {', '.join(unknown)}.")
    for name, value in fields.items():
        if name in {"title", "abstract", "doi"} and not isinstance(value, str):
            raise CurationError(f"{name} must be text.")
        if name in {"authors", "keywords", "sections", "references"} and not isinstance(value, list):
            raise CurationError(f"{name} must be a list.")
        if name in {"authors", "sections", "references"} and any(not isinstance(item, dict) for item in value):
            raise CurationError(f"Every entry of {name} must be an object.")
        if name == "keywords" and any(not isinstance(item, str) for item in value):
            raise CurationError("Every keyword must be text.")
    return fields


def apply_editor_correction(
    client: Any,
    reference: dict[str, Any],
    *,
    editor: str,
    text: str | None = None,
    grobid: dict[str, Any] | None = None,
    assessment: str | None = None,
    note: str = "",
    now: datetime | None = None,
    store: AttachmentStore | None = None,
    text_source: dict[str, Any] | None = None,
    paper: dict[str, Any] | None = None,
    capture_reason: str | None = None,
    machine_origin: str | None = None,
    run_by: str | None = None,
) -> dict[str, Any]:
    """Store an editor's correction as a new version, keep the original, and record the label it gives.

    ``text`` is the corrected or pasted full text. ``grobid`` holds corrected fields (any of ``GROBID_FIELD_NAMES``); they replace the
    same-named fields of the current extraction. ``assessment`` says whether the *machine capture* was ``complete``, ``incomplete`` or
    ``incorrect``; it is required with ``text`` because replacing the text is itself a judgment of the capture, and it is the training
    label for the future completeness classifier. A correction appends to ``edits`` and ``labels``; it never edits or deletes an earlier
    body. ``text_source`` says where ``text`` came from when it was not typed (an uploaded PDF: ``via`` and the attachment id); it is
    kept on the edit and as ``current.textVia``. ``capture_reason`` (``no_transcript``, ``unavailable`` or ``unsupported_platform``, a video only, never with ``text``) records that a person
    or the transcript worker tried and nothing can be captured automatically; it goes on the card's capture as ``textReason`` and takes the Reference
    out of the transcript worker's list (``sync_capture_state``). ``machine_origin`` (one of ``MACHINE_ORIGINS``) says the text is a machine's capture
    that nobody judged: it is stored as the Reference's text with the provenance "captured by machine", it needs and records no assessment (so it is
    never a training label), and ``run_by`` names the person whose command stored it. ``paper`` is the paper detection for that text and replaces the card's. The summary of replaced text is marked ``stale`` and is rewritten by the next ``papyrus references curate`` run.
    """
    editor = (editor or "").strip()
    if machine_origin is not None:
        if machine_origin not in MACHINE_ORIGINS:
            raise CurationError(f"origin must be one of {', '.join(MACHINE_ORIGINS)}.")
        if assessment is not None or text is None or grobid is not None or capture_reason is not None:
            raise CurationError("Machine-captured text is sent alone, as text, with no assessment.")
        editor = editor or machine_origin
    if not editor:
        raise CurationError("A correction needs the editor who made it.")
    if text is None and grobid is None and assessment is None and capture_reason is None:
        raise CurationError("Provide corrected text, corrected GROBID fields or an assessment of the capture.")
    if capture_reason is not None:
        from .reference_capture_state import SETTLED_CAPTURE_REASONS
        from .reference_medium import medium_of

        if capture_reason not in SETTLED_CAPTURE_REASONS:
            raise CurationError(f"captureReason must be one of {', '.join(SETTLED_CAPTURE_REASONS)}.")
        if text is not None:
            raise CurationError("Send either the text or a reason it cannot be captured, not both.")
        if medium_of(reference.get("sourceUri")) != "video":
            raise CurationError("A reason for a missing transcript can only be recorded on a video.")
    if assessment is not None and assessment not in ASSESSMENTS:
        raise CurationError(f"assessment must be one of {', '.join(ASSESSMENTS)}.")
    if text is not None and (not isinstance(text, str) or not text.strip()):
        raise CurationError("Corrected text must not be empty.")
    if text is not None and assessment is None and machine_origin is None:
        raise CurationError("Replacing the text needs an assessment of the original capture (complete, incomplete or incorrect).")
    fields = _validated_grobid_fields(grobid) if grobid is not None else None
    now = now or utc_now()
    store = store or AttachmentStore(client)
    card = read_card(client, reference) or new_card(reference)
    card.setdefault("edits", [])
    card.setdefault("labels", [])
    card.setdefault("current", {})
    stamp = iso(now)
    number = 1 + max([int(edit.get("n") or 0) for edit in card["edits"]] or [0])
    original_text_sha = (card.get("capture") or {}).get("textSha256")
    made: list[dict[str, Any]] = []

    if text is not None:
        sort_key = edit_sort_key(number, "text")
        store.write(reference, sort_key, f"{sort_key}.md", "text/markdown", text, now)
        made.append({"n": number, "kind": "text", "sortKey": sort_key, "editedBy": editor, "editedAt": stamp,
                     "provenance": MACHINE_PROVENANCE if machine_origin else EDITOR_PROVENANCE,
                     "basedOn": card["current"].get("textSortKey"), "originalSortKey": TEXT_SORT_KEY if original_text_sha else None,
                     "sha256": sha256_text(text), "note": note, **({"origin": machine_origin, "runBy": run_by} if machine_origin else {}),
                     **(text_source or {})})
        card["current"]["textSortKey"] = sort_key
        if machine_origin:
            card["current"]["textVia"] = machine_origin
        elif text_source and text_source.get("via"):
            card["current"]["textVia"] = text_source["via"]
        else:
            card["current"].pop("textVia", None)
        if paper is not None:
            card["paper"] = paper
        from .reference_capture import completeness_signals

        page_facts = {key: text_source[key] for key in ("pdfPageCount", "pdfEmptyPageCount") if text_source and key in text_source}
        card["editedSignals"] = {**completeness_signals(text, pdf=page_facts or None), "editedAt": stamp}
        summary = card.get("summary") or {}
        if summary.get("text"):
            card["summary"] = {**summary, "stale": True, "staleSince": stamp}
        number += 1

    if fields is not None:
        base = store.read_json(reference, card["current"].get("grobidSortKey") or GROBID_SORT_KEY) or {}
        merged = {**base, **fields}
        sort_key = edit_sort_key(number, "grobid")
        store.write(reference, sort_key, f"{sort_key}.json", "application/json", json.dumps(merged, indent=2, sort_keys=True) + "\n", now)
        made.append({"n": number, "kind": "grobid", "sortKey": sort_key, "editedBy": editor, "editedAt": stamp, "provenance": EDITOR_PROVENANCE,
                     "basedOn": card["current"].get("grobidSortKey"), "correctedFields": sorted(fields), "note": note})
        card["current"]["grobidSortKey"] = sort_key
        grobid_card = dict(card.get("grobid") or {})
        grobid_card.update({"status": "completed", "editedByEditor": True})
        from .reference_grobid import summarize_fields

        grobid_card.update(summarize_fields(merged))
        card["grobid"] = grobid_card

    if assessment is not None:
        capture = card.get("capture") or {}
        card["labels"].append({
            "kind": "capture_completeness", "assessment": assessment, "labeledBy": editor, "labeledAt": stamp, "note": note,
            "textReplaced": text is not None, "originalCaptureStatus": capture.get("status"), "originalFailure": capture.get("reason"),
            "originalSourceKind": capture.get("sourceKind"), "originalTextSortKey": TEXT_SORT_KEY if original_text_sha else None,
            "originalTextSha256": original_text_sha, "originalSignals": card.get("signals") or {},
            "originalPaper": (card.get("paper") or {}).get("isPaper"), "editSortKeys": [edit["sortKey"] for edit in made]})
    if capture_reason is not None:
        capture = dict(card.get("capture") or {})
        capture.update(textReason=capture_reason, textReasonBy=editor, textReasonAt=stamp)
        card["capture"] = capture
    card["edits"].extend(made)
    card["status"] = compute_status(card)
    write_card(client, reference, card, now)
    return {"referenceId": reference["id"], "status": card["status"], "edits": made, "label": card["labels"][-1] if assessment is not None else None,
            "summaryStale": bool((card.get("summary") or {}).get("stale"))}


def find_reference(client: Any, reference_id: str) -> dict[str, Any]:
    reference = client.get_record("Reference", reference_id)
    if not reference:
        raise CurationError("The Reference was not found.")
    return reference


_REFERENCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,300}$")


def correct_reference_capture(client: Any, arguments: dict[str, Any], identity: dict[str, Any],
                              now: Callable[[], datetime] = utc_now, store: AttachmentStore | None = None) -> dict[str, Any]:
    """The AppSync action ``correctReferenceCapture`` (content-actions Lambda): validated request in, stored correction out.

    ``arguments`` holds ``referenceId`` and any of ``text``, ``grobid`` (object), ``assessment``, ``note``, ``origin`` (machine-captured text, with no assessment), or ``pdfAttachmentId`` (the
    id of a PDF the editor uploaded to this Reference; its text replaces the capture's, instead of ``text``) or ``captureReason``
    (``no_transcript``, ``unavailable`` or ``unsupported_platform``: the transcript worker found nothing to capture on this video). The editor recorded is the
    signed-in caller (never a field of the request). ``pageTitle``, ``thumbnail`` and ``refreshCard`` are separate requests, each sent alone with ``referenceId``.
    """
    if set(arguments) - {"referenceId", "text", "grobid", "assessment", "note", "pdfAttachmentId", "captureReason", "thumbnail", "pageTitle", "origin", "refreshCard"}:
        raise CurationError("Unsupported correction fields; the editor is taken from the signed-in session.")
    reference_id = arguments.get("referenceId")
    if not isinstance(reference_id, str) or not _REFERENCE_ID.match(reference_id):
        raise CurationError("referenceId must be a Reference id.")
    if "refreshCard" in arguments:
        # `papyrus references enrich-images` asks for this after it stores a preview. The caller sends no card text or address: the four card fields are
        # worked out here from the stored preview, and nothing else on the Reference is written.
        if set(arguments) != {"referenceId", "refreshCard"} or arguments["refreshCard"] is not True:
            raise CurationError("A card refresh is sent alone, as true.")
        from .staff_groups import has_editor_rights

        if not has_editor_rights(((identity or {}).get("claims") or {}).get("cognito:groups")):
            raise CurationError("Refreshing a card is for editors and admins.")
        from .reference_public_fields import refresh_card

        reference = find_reference(client, reference_id)
        if reference.get("versionState") not in (None, "current"):
            raise CurationError("Only the current version of a Reference has a card.")
        return {"ok": True, "referenceId": reference_id, "changed": sorted(refresh_card(client, reference))}
    if arguments.get("pageTitle") is not None:
        # `papyrus references repair-titles` gives a Reference titled with its own address the title its page declares. Only that: a title that is
        # not an address (an editor's, or the source's own) is kept, and the answer says so.
        if set(arguments) - {"referenceId", "pageTitle"} or not isinstance(arguments["pageTitle"], str):
            raise CurationError("A page title is sent alone, as text.")
        from .reference_titles import record_page_title, usable_title

        if usable_title(arguments["pageTitle"]) is None:
            raise CurationError("That is not a page title: it is empty, an address or a stock error title.")
        reference = find_reference(client, reference_id)
        outcome = record_page_title(client, reference, arguments["pageTitle"])
        return {"ok": True, "referenceId": reference_id, "title": reference.get("title"), "changed": outcome == "set"}
    if arguments.get("thumbnail") is not None:
        # The thumbnail worker (`papyrus references capture-thumbnails`) records a video's own picture, already copied to the media bucket, on the Reference.
        if set(arguments) - {"referenceId", "thumbnail"} or not isinstance(arguments["thumbnail"], dict):
            raise CurationError("A thumbnail is sent alone, as an object.")
        from .reference_thumbnails import Refused, record_thumbnail

        try:
            return {"ok": True, **record_thumbnail(client, find_reference(client, reference_id), arguments["thumbnail"])}
        except Refused as refusal:
            raise CurationError(str(refusal)) from refusal
    editor = str((identity or {}).get("username") or (identity or {}).get("sub") or "").strip()
    note = arguments.get("note") or ""
    if not isinstance(note, str) or len(note) > 4000:
        raise CurationError("note must be text of at most 4000 characters.")
    reference = find_reference(client, reference_id)
    text, text_source, paper = arguments.get("text"), None, None
    if arguments.get("pdfAttachmentId") is not None:
        if text is not None:
            raise CurationError("Send either the text or an uploaded PDF, not both.")
        store = store or AttachmentStore(client)
        text, text_source = text_from_uploaded_pdf(reference, arguments["pdfAttachmentId"], store)
        from .reference_capture import detect_paper

        # GROBID itself runs in `papyrus references curate`, which decides by `paper.isPaper`; this Lambda has no GROBID.
        paper = detect_paper(str(reference.get("sourceUri") or ""), None, text=text)
    machine_origin = arguments.get("origin")
    if machine_origin is not None and arguments.get("pdfAttachmentId") is not None:
        raise CurationError("Machine-captured text is sent as text, not as an uploaded PDF.")
    result = apply_editor_correction(client, reference, editor="" if machine_origin else editor, text=text, grobid=arguments.get("grobid"),
                                     assessment=arguments.get("assessment"), note=note, now=now(), store=store,
                                     text_source=text_source, paper=paper, capture_reason=arguments.get("captureReason"),
                                     machine_origin=machine_origin, run_by=editor if machine_origin else None)
    return {"ok": True, **result}
