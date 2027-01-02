"""Steps for features_backend/mcp/mcp-reference-pdf-attach.feature. Everything is in memory: no network, no AWS."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden  # noqa: E402
from papyrus_content.reference_pdf_attachment_test import PDF_BYTES, PDF_SHA256, SiteWithOneReference  # noqa: E402

EDITOR = Principal("staff", "sub-1")


def staff_for(context, **site_options):
    context.site = SiteWithOneReference(**site_options)
    context.puts = []
    context.refusal = None
    StaffReads.put_pdf = staticmethod(lambda url, data, headers: context.puts.append((url, data, headers)))
    context.staff = StaffReads(context.site, single_publication=True)


def file_with(context, content: bytes) -> str:
    folder = Path(tempfile.mkdtemp())
    path = folder / "report.pdf"
    path.write_bytes(content)
    return str(path)


def attempt(context, action):
    try:
        context.answer = action()
    except (InvalidArgument, ToolForbidden) as refusal:
        context.refusal = refusal


@given("a Reference whose captured text is thin")
def thin_reference(context):
    staff_for(context)


@given("a Reference that belongs to another publication")
def foreign_reference(context):
    staff_for(context, tenant_id="machines-on-machines", tenant_stamp="shipped")


@given("the server finds no text in the PDF")
def no_text(context):
    context.site.correction_answer = {"ok": False, "errors": [{"message": "That PDF has no text we can read; it looks like a scan. Paste the text instead."}]}


@when("the editor asks for an upload slot for a PDF and attaches it with its upload id")
def slot_then_attach(context):
    def action():
        upload = context.staff.reference_upload_create(EDITOR, lineageId="ref", filename="report.pdf", byteSize=len(PDF_BYTES), sha256=PDF_SHA256)["uploadId"]
        return context.staff.reference_attach_pdf(EDITOR, lineageId="ref", upload=upload)

    attempt(context, action)


@when("the editor attaches a PDF file from this machine")
def attach_file(context):
    context.staff.local_inputs = {"file": file_with(context, PDF_BYTES)}
    attempt(context, lambda: context.staff.reference_attach_pdf(EDITOR, lineageId="ref"))


@when("the editor attaches a PDF file from this machine as a dry run")
def attach_file_dry(context):
    context.staff.local_inputs = {"file": file_with(context, PDF_BYTES)}
    attempt(context, lambda: context.staff.reference_attach_pdf(EDITOR, lineageId="ref", dryRun=True))


@when("the editor attaches a file from this machine that is not a PDF")
def attach_not_pdf(context):
    context.staff.local_inputs = {"file": file_with(context, b"just some words")}
    attempt(context, lambda: context.staff.reference_attach_pdf(EDITOR, lineageId="ref"))


@when("the editor asks for an upload slot for a PDF of {size:d} bytes")
def slot_of_size(context, size):
    attempt(context, lambda: context.staff.reference_upload_create(EDITOR, lineageId="ref", filename="big.pdf", byteSize=size, sha256=PDF_SHA256))


@when("the editor asks for an upload slot for a PDF")
def slot_only(context):
    attempt(context, lambda: context.staff.reference_upload_create(EDITOR, lineageId="ref", filename="report.pdf", byteSize=len(PDF_BYTES), sha256=PDF_SHA256))


@then("the server read the text of the stored PDF as the Reference's capture")
def server_read(context):
    assert context.refusal is None, context.refusal
    assert context.site.corrections and context.site.corrections[0]["pdfAttachmentId"] == "attachment-1", context.site.corrections


@then("the Reference's stored capture is {state}")
def capture_state_is(context, state):
    assert context.site.row["captureState"] == state, context.site.row["captureState"]


@then("the PDF was put to the slot's address exactly once")
def put_once(context):
    assert context.puts == [("https://storage.example/put", PDF_BYTES, {"content-type": "application/pdf"})], context.puts


@then('the request is refused naming "{words}"')
def refused_naming(context, words):
    assert context.refusal is not None and words in str(context.refusal), context.refusal


@then("the request is refused as forbidden")
def refused_forbidden(context):
    assert isinstance(context.refusal, ToolForbidden), context.refusal


@then("no upload slot was requested")
def no_slot_taken(context):
    assert context.site.slots_requested == [], context.site.slots_requested


@then("the stored PDF was deleted")
def stored_deleted(context):
    assert len(context.site.aborted) == 1, context.site.aborted
