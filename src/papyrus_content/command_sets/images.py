"""The registered commands of ``papyrus images``: pictures made for Stories, and the publication's visual style (PPY-9ee137).

None is a named MCP tool; the papyrus and papyrus_write tools and the CLI reach them by their words. Each one runs an operation of the image operation
table (``images/operations.py``) through ``staff_visuals.StaffImageCommands``.
"""
from __future__ import annotations

from ..command_registry import LIMIT, PAGE, STAFF, STRING, RegisteredCommand  # noqa: F401  (LIMIT and PAGE are part of the shared vocabulary)

USE = {"type": "string", "enum": ["cover", "inline", "social"]}
TARGETS = {"story": STRING, "reference": STRING}
GENERATE = {**TARGETS, "sectionId": STRING, "imageType": STRING, "count": {"type": "integer", "minimum": 1, "maximum": 8},
            "spread": {"type": "string", "enum": ["variations", "types"]}, "imageTypes": STRING, "model": STRING, "acceptFallback": STRING,
            "references": STRING, "speed": {"type": "string", "enum": ["auto", "standard", "batch"]}}
GENERATE_REQUIRED = {"use": USE, "brief": STRING}
VERSION_GUARD = {"expectedCurrentVersionId": STRING}


def _command(command: str, handler: str, description: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand("images", command, STAFF, handler, description, required or {}, optional or {}, writes=writes, named_tool=False)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("show-capabilities", "image_show_capabilities", "Say which image models this site can use and whether spending on pictures is approved."),
    _command("preview-prompt", "image_preview_prompt", "Show exactly what would be asked of the image model for a brief, and what it would cost, without making anything.",
             GENERATE_REQUIRED, GENERATE),
    _command("generate", "image_generate", "Make pictures from a brief in the publication's style. This spends money, so the site's image guidelines must approve it. "
             "The pictures arrive in a round; read it with images_list-candidates.", GENERATE_REQUIRED, GENERATE, writes="writes"),
    _command("list-candidates", "image_list_candidates", "Read a round of pictures and say whether they are all done.", {"roundId": STRING}),
    _command("show-candidate", "image_show_candidate", "Read one picture's record with a short-lived preview address.", {"candidateId": STRING}),
    _command("select", "image_select", "Record a picture as the pick of its round. It changes no Story and is not approval.",
             {"candidateId": STRING, "reason": STRING}, writes="writes"),
    _command("apply", "image_apply", "Put a generated picture on a Story or Reference: copy it into the site's media and record where it came from. It never publishes.",
             {"candidateId": STRING, "use": USE, "alt": STRING, **VERSION_GUARD}, {**TARGETS, "imageType": STRING, "caption": STRING, "reviewed": {"type": "boolean"},
                                                                                   "save": {"type": "boolean"}}, writes="writes"),
    _command("discard", "image_discard", "Reject a picture, or a whole round (which keeps the placeholder). The private file is deleted; the record stays.",
             {"reason": STRING}, {"candidateId": STRING, "roundId": STRING}, writes="writes"),
    _command("resolve-style", "image_resolve_style", "Show the style that would apply to a Story, section and use, with the layer every field came from.",
             {"use": USE}, {**TARGETS, "sectionId": STRING, "imageType": STRING}),
    _command("draft-style", "image_draft_style", "Draft a starting style document from the site's brand, for an editor to correct and save. Saves nothing."),
    _command("add-style-example", "image_add_style_example", "Add an example or an avoid-this picture to the visual style, as a new version.",
             {"attachmentId": STRING, "kind": {"type": "string", "enum": ["exemplar", "negative"]}, "imageType": STRING, "note": STRING, "reason": STRING, **VERSION_GUARD},
             {"sendToProvider": {"type": "boolean"}}, writes="writes"),
    _command("remove-style-example", "image_remove_style_example", "Remove an example picture from the visual style, as a new version.",
             {"attachmentId": STRING, "reason": STRING, **VERSION_GUARD}, {"imageType": STRING}, writes="writes"),
    _command("upload-picture", "image_upload_picture", "Upload an example picture from a file on this machine and return its attachment id, for add-style-example.",
             {"path": STRING, "kind": {"type": "string", "enum": ["exemplar", "negative"]}}, writes="writes"),
)
