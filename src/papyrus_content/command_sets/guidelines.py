"""The registered commands of ``papyrus guidelines``: writing, image and video guidelines, the editorial checks and the site's languages (PPY-9ee137).

The papyrus and papyrus_write tools and the CLI reach them by their words. The commands that name a folder on this machine are not offered on the hosted tools (``staff_visuals.HOSTED_UNAVAILABLE_COMMANDS``).
"""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand
from .figures import WITH_DESIGN_SYSTEM

SCOPE = {"section": STRING, "language": STRING}
VERSION = {"expectedCurrentVersionId": STRING}
ACTING_FOR = {"onInstructionOf": STRING, "quote": STRING, "agent": STRING}
DOCUMENT = {"body": STRING, "files": {"type": "object"}}
CHECK_FILE_TARGET = {"findingId": STRING, "select": STRING}
EDITORIAL_SCOPE = {"story": STRING, "section": STRING, "language": STRING}


def _command(command: str, handler: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand("guidelines", command, STAFF, handler, required or {}, optional or {}, writes=writes)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("show", "guideline_show", {"kind": STRING}, {**SCOPE, "version": {"type": "integer", "minimum": 1}}),
    _command("resolve", "guideline_resolve", {"kind": STRING}, {**SCOPE, "channel": STRING}),
    _command("versions-list", "guideline_list_versions", {"kind": STRING}, SCOPE),
    _command("versions-diff", "guideline_diff", {"kind": STRING}, {**SCOPE, **DOCUMENT}),
    _command("save-revision", "guideline_save_version", {"kind": STRING, "reason": STRING, **VERSION}, {**SCOPE, **DOCUMENT, **ACTING_FOR}, writes="writes"),
    _command("drafts-check", "guideline_check_draft", {"body": STRING}, {"kind": STRING, **SCOPE, "channel": STRING}),
    _command("checks-run", "guideline_run_editorial_checks", {"body": STRING}, EDITORIAL_SCOPE),
    _command("announcements-check", "guideline_check_announcement", {"body": STRING}, SCOPE),
    _command("rewrites-suggest", "guideline_suggest_rewrite", {"body": STRING}, {**CHECK_FILE_TARGET, "note": STRING, **EDITORIAL_SCOPE}),
    _command("versions-check", "guideline_check_version", {"itemId": STRING}, writes="writes"),
    _command("findings-dismiss", "guideline_dismiss_finding", {"itemId": STRING, "findingId": STRING, "reason": STRING}, writes="writes"),
    _command("languages-list", "guideline_list_languages"),
    _command("set-languages", "guideline_set_languages", {"expectedRevision": STRING}, {"enable": STRING, "disable": STRING, "setPublic": {"type": "string"}, "setPrefix": STRING, "setSlug": STRING, "setSegment": STRING,
                                           "auto": {"type": "string", "enum": ["on", "off"]}, "autoAutomation": STRING, "autoPublish": {"type": "string", "enum": ["on", "off"]},
                                           "dryRun": {"type": "boolean"}}, writes="writes"),
    _command("files-check", "guideline_check_files", {"dir": STRING, "files": STRING}, {"scopes": STRING, "language": STRING}),
    _command("files-diff", "guideline_diff_files", {"kind": STRING, "dir": STRING}, SCOPE),
    _command("files-save-revision", "guideline_save_files", {"kind": STRING, "dir": STRING, "reason": STRING, **VERSION}, {**SCOPE, **ACTING_FOR}, writes="writes"),
    _command("files-export", "guideline_export_files", {"kind": STRING, "dir": STRING}, {**SCOPE, "version": {"type": "integer", "minimum": 1}}),
    # --- guidelines operator commands (legacy-routes slice): the editorial context pack every procedure reads first ---
    _command("context-show", "guideline_editorial_context", {}, {"section": STRING, "story": STRING, "assignment": STRING, "maxCharacters": {"type": "integer", "minimum": 1}, **WITH_DESIGN_SYSTEM}),
    # --- end guidelines operator commands ---
)
