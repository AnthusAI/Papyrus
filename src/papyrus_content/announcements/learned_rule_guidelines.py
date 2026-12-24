"""An accepted learned rule is a rule file in the publication's writing guidelines, and nothing else (PPY-a7174b).

Accepting a rule saves a new version of the writing guidelines that holds one more guideline folder, ``learned-<id>/GUIDELINE.md``, scoped to the rule's channel; retiring it saves another
version without that folder. The drafter reads the guidelines and nothing else, so a rule is in force exactly when its file is in the current version, and it can never count twice.
Each save is the guidelines' own: checked, with the actor and the reason, every version kept, so the version before an accept is what undoing the accept restores (slice O5). A rule is
``guidance`` or ``warn`` and has no ``avoid`` or ``pattern``, so it is words for the writer and never a check that finds or refuses anything.
"""
from __future__ import annotations

from typing import Any, Mapping

from papyrus_content.guidelines import front_matter
from papyrus_content.guidelines import files as guideline_files
from papyrus_content.guidelines.document import slug_for
from papyrus_content.guidelines.document import GuidelineError
from papyrus_content.guidelines.field_files import guideline_id

KIND = "writing"
NAME_PREFIX = "learned-"
EVERY_CHANNEL = "*"


class NoWritingGuidelines(GuidelineError):
    """The publication has no writing guidelines yet, so a rule has nothing to be added to."""


def folder_of(rule_id: str) -> str:
    """The rule's own folder, from its whole id (``rule-<hash>`` or ``change-<hash>``): two rules never share one."""
    return NAME_PREFIX + rule_id


def path_of(rule_id: str) -> str:
    return f"{folder_of(rule_id)}/{guideline_files.FILE_NAME}"


def file_text(rule: Mapping[str, Any]) -> str:
    name = folder_of(rule["id"])
    meta = {"id": guideline_id(slug_for(KIND), name), "type": guideline_files.TYPE, "name": name,
            "description": f"A rule learned from people's edits to {rule['channel']} posts: {rule['guidance']}"[:200],
            "kind": KIND, "scope": "publication" if rule["channel"] == EVERY_CHANNEL else f"channel/{rule['channel']}", "severity": rule["severity"]}
    return "---\n" + front_matter.dumps(meta) + "---\n" + rule["guidance"].strip() + "\n"


def _current(guidelines: Any) -> dict[str, Any]:
    current = guidelines.read(KIND)
    if current is None:
        raise NoWritingGuidelines("not_found", "This publication has no writing guidelines yet, so a learned rule has nothing to be added to. Save them first with papyrus guidelines save-revision --kind writing.")
    return current


def put(guidelines: Any, rule: Mapping[str, Any], *, actor: str, reason: str) -> dict[str, Any]:
    """Add the rule's file to the writing guidelines. The same file again saves nothing. ``{changed, reference}``."""
    current = _current(guidelines)
    files = dict(current["files"])
    text = file_text(rule)
    if files.get(path_of(rule["id"])) == text:
        return {"changed": False, "reference": current["reference"]}
    files[path_of(rule["id"])] = text
    return guidelines.save(KIND, current["document"], files=files, expected_current_version_id=current["row"]["id"], actor=actor, reason=reason)


def remove(guidelines: Any, rule: Mapping[str, Any], *, actor: str, reason: str) -> dict[str, Any]:
    """Take the rule's file out of the writing guidelines. A file already gone saves nothing. ``{changed, reference}``."""
    current = _current(guidelines)
    files = {path: text for path, text in current["files"].items() if not path.startswith(folder_of(rule["id"]) + "/")}
    if len(files) == len(current["files"]):
        return {"changed": False, "reference": current["reference"]}
    return guidelines.save(KIND, current["document"], files=files, expected_current_version_id=current["row"]["id"], actor=actor, reason=reason)


def replace(guidelines: Any, old: Mapping[str, Any], new: Mapping[str, Any], *, actor: str, reason: str) -> dict[str, Any]:
    """Narrow a rule in one version: the old rule's file goes and the narrower one's arrives together, so no draft reads both or neither."""
    current = _current(guidelines)
    files = {path: text for path, text in current["files"].items() if not path.startswith(folder_of(old["id"]) + "/")}
    files[path_of(new["id"])] = file_text(new)
    if files == current["files"]:
        return {"changed": False, "reference": current["reference"]}
    return guidelines.save(KIND, current["document"], files=files, expected_current_version_id=current["row"]["id"], actor=actor, reason=reason)
