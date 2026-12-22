"""The registered commands of ``papyrus images``: pictures made for Stories, and the publication's visual style (PPY-9ee137).

The papyrus and papyrus_write tools and the CLI reach them by their words. Each one runs an operation of the image operation
table (``images/operations.py``) through ``staff_visuals.StaffImageCommands``.
"""
from __future__ import annotations

from ..command_registry import LIMIT, PAGE, STAFF, STRING, RegisteredCommand  # noqa: F401  (LIMIT and PAGE are part of the shared vocabulary)
from ..hints.receipts import FLAG_RULE as GUIDANCE   # a picture write quotes the guidance receipts it holds (PPY-66fe84)

USE = {"type": "string", "enum": ["cover", "inline", "social"]}
TARGETS = {"story": STRING, "reference": STRING}
GENERATE = {**TARGETS, "sectionId": STRING, "imageType": STRING, "count": {"type": "integer", "minimum": 1, "maximum": 8},
            "spread": {"type": "string", "enum": ["variations", "types"]}, "imageTypes": STRING, "model": STRING, "acceptFallback": STRING,
            "references": STRING, "speed": {"type": "string", "enum": ["auto", "standard", "batch"]}}
GENERATE_REQUIRED = {"use": USE, "brief": STRING}
VERSION_GUARD = {"expectedCurrentVersionId": STRING}


def _command(command: str, handler: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand("images", command, STAFF, handler, required or {}, optional or {}, writes=writes)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("capabilities-show", "image_show_capabilities"),
    _command("prompt-preview", "image_preview_prompt", GENERATE_REQUIRED, GENERATE),
    _command("generate", "image_generate", GENERATE_REQUIRED, {**GENERATE, "requestId": STRING}, writes="writes"),
    _command("candidates-list", "image_list_candidates", {"roundId": STRING}),
    _command("candidates-show", "image_show_candidate", {"candidateId": STRING}),
    _command("candidates-select", "image_select", {"candidateId": STRING, "reason": STRING}, writes="writes"),
    _command("apply", "image_apply", {"candidateId": STRING, "use": USE, "alt": STRING, **VERSION_GUARD}, {**TARGETS, "imageType": STRING, "caption": STRING, "reviewed": {"type": "boolean"}, "afterHeading": STRING, "afterParagraph": {"type": "integer", "minimum": 1}, "guidance": GUIDANCE},
             writes="writes"),
    _command("unapply", "image_unapply", {"mediaAssetId": STRING, "reason": STRING, **VERSION_GUARD}, TARGETS, writes="writes"),
    _command("candidates-discard", "image_discard", {"reason": STRING}, {"candidateId": STRING, "roundId": STRING}, writes="writes"),
    _command("style-resolve", "image_resolve_style", {"use": USE}, {**TARGETS, "sectionId": STRING, "imageType": STRING}),
    _command("style-create", "image_draft_style"),
    _command("examples-create", "image_add_style_example", {"attachmentId": STRING, "kind": {"type": "string", "enum": ["exemplar", "negative"]}, "imageType": STRING, "note": STRING, "reason": STRING, **VERSION_GUARD},
             {"sendToProvider": {"type": "boolean"}}, writes="writes"),
    _command("examples-delete", "image_remove_style_example", {"attachmentId": STRING, "reason": STRING, **VERSION_GUARD}, {"imageType": STRING}, writes="writes"),
    _command("uploads-create", "image_create_upload", {"filename": STRING, "mediaType": STRING, "byteSize": {"type": "integer", "minimum": 1}, "sha256": STRING},
             {**TARGETS, "imageType": STRING, "forFigure": {"type": "boolean"}}, writes="writes"),
    RegisteredCommand("images", "candidates-create", STAFF, "image_add_candidate", {"imageType": STRING},
                      {**TARGETS, "upload": STRING, "darkUpload": STRING, "url": STRING, "darkUrl": STRING, "credit": STRING, "licence": STRING, "sourceUrl": STRING,
                                                                                    "ours": {"type": "boolean"}, "dryRun": {"type": "boolean"}, "guidance": GUIDANCE}, writes="writes",
                      operator_extra={"file": STRING, "darkFile": STRING, "figure": STRING}, operator_optional=("imageType",)),
    _command("pictures-create", "image_upload_picture", {"path": STRING, "kind": {"type": "string", "enum": ["exemplar", "negative"]}}, writes="writes"),
)
