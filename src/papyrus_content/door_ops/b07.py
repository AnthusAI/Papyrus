"""Work item B07 on the staff door: marking a public form submission handled, and storing the preview of a Reference's source page.

A submission is a ``Message`` a visitor left through a public form. Editors' tokens cannot update a Message, so the function does, and because its right covers the whole
row this module is what limits it: only a form submission, only its status and who handled it, when and why. The name comes from the caller's token.

A preview is one ``ReferenceAttachment``, a model editors' tokens only read. The caller names a Reference and nothing else: the page read is the address stored on it, the row
is always the one of role ``preview`` and sort key ``002-preview``, and its columns come from the page. The page is read with ``link_exploration.explore`` and its picture is
fetched and judged with ``images.safe_fetch``: public addresses only, a size limit, and a type read from the bytes. The picture is not kept; its address is, as before.
A picture an editor chose is never replaced, and one that already works is not lost because its host refused a fetch.

The Reference row itself is outside this function's rights, so its card copies are not written here; the answer says when they no longer match the preview,
and the command then asks ``correctReferenceCapture`` to refresh them.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

from ..form_submissions_commands import FORM_SUBMISSION_KIND, HANDLED_STATUS, handled_update
from ..reference_images import page_was_read, preview_attachment, preview_attachment_id
from ..reference_public_fields import card_fields, changed_card_fields, preview_metadata
from ..reference_thumbnails import EDITOR_IMAGE
from ..tenant_context import TenantContext
from .door import EDITOR, STAFF_DOOR, DeclaredGrant, DoorCall, DoorOperation, DoorRefusal, TextField

PAGE_SECONDS = 9.0
ONE_PAGE_REQUEST_SECONDS = 5.0
PICTURE_SECONDS = 6.0
ONE_PICTURE_READ_SECONDS = 3.0
YES = "true"


def row_is_of_tenant(row: dict[str, Any], context: TenantContext) -> bool:
    stored_tenant = row.get("tenantId")
    if context.mode == "shared":
        return bool(context.tenant_id) and stored_tenant == context.tenant_id
    return not stored_tenant or context.tenant_id is None or stored_tenant == context.tenant_id


def mark_submission_handled(call: DoorCall) -> dict[str, Any]:
    client = call.site_client()
    message = client.get_record("Message", call.input["messageId"])
    if not message or message.get("messageKind") != FORM_SUBMISSION_KIND or not row_is_of_tenant(message, call.context):
        raise DoorRefusal("not_found", "There is no form submission with that id.")
    if message.get("status") == HANDLED_STATUS:
        return {"messageId": message["id"], "action": "noop"}
    update = handled_update(message, note=call.input.get("note"), author=call.caller.label, now=call.now)
    unchanged = {"messageKind": {"eq": FORM_SUBMISSION_KIND}, "status": {"eq": message["status"]}, "updatedAt": {"eq": message["updatedAt"]}}
    if not client.update_record_if("Message", update, unchanged):
        raise DoorRefusal("changed_meanwhile", "The submission changed while it was being marked handled. Read it again.")
    return {"messageId": message["id"], "action": "mark-handled"}


def read_page(address: str):
    from ..link_exploration import explore, http_transport

    return explore(address, want_text=False, use_search=False, deadline_seconds=PAGE_SECONDS, transport=lambda url: http_transport(url, timeout=ONE_PAGE_REQUEST_SECONDS))


def picture_type_at(address: str) -> str:
    from ..images.safe_fetch import SafeFetcher

    return SafeFetcher(socket_seconds=ONE_PICTURE_READ_SECONDS, deadline_seconds=PICTURE_SECONDS).fetch(address).media_type


def checked_picture(declared_address: str) -> tuple[str, str] | None:
    """The picture's https address and its real type, or None when the safe fetch refuses it."""
    from ..images.safe_fetch import FetchRefused

    scheme, _, rest = declared_address.partition("://")
    address = f"https://{rest}" if scheme.lower() == "http" else declared_address
    try:
        return address, picture_type_at(address)
    except FetchRefused:
        return None


def switch(call: DoorCall, name: str) -> bool:
    value = call.input.get(name)
    if value not in (None, YES):
        raise DoorRefusal("invalid_input", f"{name} is {YES} or is left out.")
    return value == YES


def capture_reference_preview(call: DoorCall) -> dict[str, Any]:
    refresh, dry_run = switch(call, "refresh"), switch(call, "dryRun")
    client = call.site_client()
    reference = client.get_record("Reference", call.input["referenceId"])
    if not reference or reference.get("versionState") not in (None, "current") or not row_is_of_tenant(reference, call.context):
        raise DoorRefusal("not_found", "There is no current Reference with that id.")
    stored = client.get_record("ReferenceAttachment", preview_attachment_id(reference))
    if stored and (not refresh or preview_metadata(stored).get("via") == EDITOR_IMAGE):
        return {"referenceId": reference["id"], "action": "exists"}
    page = read_page(str(reference.get("sourceUri") or ""))
    if not page_was_read(page):
        return {"referenceId": reference["id"], "action": "page-unreadable"}
    picture = None
    if page.metadata and page.metadata.image_url:
        picture = checked_picture(page.metadata.image_url)
        if picture is None and stored and stored.get("sourceUri"):
            return {"referenceId": reference["id"], "action": "picture-refused"}
        page = replace(page, metadata=replace(page.metadata, image_url=picture[0] if picture else None))
    row = preview_attachment(reference, page, datetime.fromisoformat(call.now.replace("Z", "+00:00")))
    if picture:
        row["mediaType"] = picture[1]
    if not dry_run:
        if stored:
            client.update_record("ReferenceAttachment", row)
        elif not client.create_record_if_absent("ReferenceAttachment", row):
            return {"referenceId": reference["id"], "action": "exists"}
    return {
        "referenceId": reference["id"],
        "action": "would-write" if dry_run else "written",
        "withImage": picture is not None,
        "pageTitle": page.metadata.title if page.metadata else None,
        "cardCopiesDiffer": bool(changed_card_fields(reference, card_fields(reference, row))),
    }


OPERATIONS = (
    DoorOperation(
        name="submission.mark_handled",
        door=STAFF_DOOR,
        summary="Mark one public form submission handled, with an optional note.",
        handler=mark_submission_handled,
        input_rule={"messageId": TextField(required=True), "note": TextField(max_length=2000)},
        least_role=EDITOR,
        tenant_safe=True,
        grants=(DeclaredGrant("appsync:GraphQL", "site-api:Query/getMessage"), DeclaredGrant("appsync:GraphQL", "site-api:Mutation/updateMessage")),
    ),
    DoorOperation(
        name="reference.preview",
        door=STAFF_DOOR,
        summary="Read one Reference's source page and store its preview picture, description and site name.",
        handler=capture_reference_preview,
        input_rule={"referenceId": TextField(required=True, max_length=300), "refresh": TextField(max_length=5), "dryRun": TextField(max_length=5)},
        least_role=EDITOR,
        grants=(
            DeclaredGrant("appsync:GraphQL", "site-api:Query/getReference"),
            DeclaredGrant("appsync:GraphQL", "site-api:Query/getReferenceAttachment"),
            DeclaredGrant("appsync:GraphQL", "site-api:Mutation/createReferenceAttachment"),
            DeclaredGrant("appsync:GraphQL", "site-api:Mutation/updateReferenceAttachment"),
        ),
    ),
)
