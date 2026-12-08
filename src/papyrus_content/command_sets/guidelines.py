"""The registered commands of ``papyrus guidelines``: writing, image and video guidelines, the editorial checks and the site's languages (PPY-9ee137).

The papyrus and papyrus_write tools and the CLI reach them by their words. The commands that name a folder on this machine are not offered on the hosted tools (``staff_visuals.HOSTED_UNAVAILABLE_COMMANDS``).
"""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand

SCOPE = {"section": STRING, "language": STRING}
VERSION = {"expectedCurrentVersionId": STRING}
DOCUMENT = {"body": STRING, "files": {"type": "object"}}
CHECK_FILE_TARGET = {"findingId": STRING, "select": STRING}
EDITORIAL_SCOPE = {"story": STRING, "section": STRING, "language": STRING}


def _command(command: str, handler: str, description: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand("guidelines", command, STAFF, handler, description, required or {}, optional or {}, writes=writes)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("show", "guideline_show", "Read a kind of guidelines (writing, image, video) for the site or one section: the stored document, its version, and the version id to pass to save-version.",
             {"kind": STRING}, {**SCOPE, "version": {"type": "integer", "minimum": 1}}),
    _command("resolve", "guideline_resolve", "Show the effective guidelines for the site, or a section laid over it, and for one language, with where every field came from.",
             {"kind": STRING}, {**SCOPE, "channel": STRING}),
    _command("list-versions", "guideline_list_versions", "List the versions of a kind of guidelines, newest first, with who changed it and why.", {"kind": STRING}, SCOPE),
    _command("diff", "guideline_diff", "Show what saving a guideline document would change, field by field and for binding rules. Saves nothing. Give the document in body (YAML or JSON), or for writing guidelines the files.",
             {"kind": STRING}, {**SCOPE, **DOCUMENT}),
    _command("save-version", "guideline_save_version", "Save a guideline document, or for writing guidelines a set of files, as the next version of its kind and scope. Admins only; changing a binding rule needs a person.",
             {"kind": STRING, "reason": STRING, **VERSION}, {**SCOPE, **DOCUMENT}, writes="writes"),
    _command("check-draft", "guideline_check_draft", "Check draft text against the site's stored guideline files, with no model: listed words, patterns and lengths are decided; a rule that needs judgement is listed as not checked offline.",
             {"body": STRING}, {"kind": STRING, **SCOPE, "channel": STRING}),
    _command("run-editorial-checks", "guideline_run_editorial_checks", "Check draft text against the site's editorial policies (read only): every finding with its policy and where it is.",
             {"body": STRING}, EDITORIAL_SCOPE),
    _command("suggest-rewrite", "guideline_suggest_rewrite", "Rewrite options for one finding of the editorial checks, or for a passage of the draft. Prints options; never edits the draft.",
             {"body": STRING}, {**CHECK_FILE_TARGET, "note": STRING, **EDITORIAL_SCOPE}),
    _command("check-version", "guideline_check_version", "Run the editorial checks on one saved version of a Story and store the result with it.", {"itemId": STRING}, writes="writes"),
    _command("list-languages", "guideline_list_languages", "Show how the site serves its languages: public, URL prefix and slug policy for each, and the revision to pass to set-languages."),
    _command("set-languages", "guideline_set_languages", "Enable or disable languages, choose which are public and set each language's prefix, slug policy and segments. The same rules as Administration > Editorial checks, checked before anything is saved.",
             {"expectedRevision": STRING}, {"enable": STRING, "disable": STRING, "setPublic": {"type": "string"}, "setPrefix": STRING, "setSlug": STRING, "setSegment": STRING,
                                           "auto": {"type": "string", "enum": ["on", "off"]}, "autoAutomation": STRING, "autoPublish": {"type": "string", "enum": ["on", "off"]},
                                           "dryRun": {"type": "boolean"}}, writes="writes"),
    _command("check-files", "guideline_check_files", "Check files on this machine against the guideline files in a folder (one folder per guideline, each with GUIDELINE.md), with no network and no model.",
             {"dir": STRING, "files": STRING}, {"scopes": STRING, "language": STRING}),
    _command("diff-files", "guideline_diff_files", "Show what saving the guideline files in a folder would change. Saves nothing.", {"kind": STRING, "dir": STRING}, SCOPE),
    _command("save-files", "guideline_save_files", "Save the guideline files in a folder as the next version of the writing guidelines. Admins only; changing a binding rule needs a person.",
             {"kind": STRING, "dir": STRING, "reason": STRING, **VERSION}, SCOPE, writes="writes"),
    _command("export-files", "guideline_export_files", "Write the guideline files of a kind (writing) to a folder, byte for byte as they were saved. Reads the site; changes nothing there.",
             {"kind": STRING, "dir": STRING}, {**SCOPE, "version": {"type": "integer", "minimum": 1}}),
    # --- guidelines operator commands (legacy-routes slice): the editorial context pack every procedure reads first ---
    _command("show-editorial-context", "guideline_editorial_context", "Read the editorial context pack: the publication's doctrine, the section's and the assignment's, with where each entry came from, and pointers to the guidelines the site stores. "
             "section, story and assignment narrow it; maxCharacters cuts the text.", {}, {"section": STRING, "story": STRING, "assignment": STRING, "maxCharacters": {"type": "integer", "minimum": 1}}),
    # --- end guidelines operator commands ---
)
