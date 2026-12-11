"""The picture-guidance tripwire (PPY-c2747f, epic PPY-439a1a).

Ryan, 2026-12-11: "A tripwire that detects uploading a figure without looking at the figure guidelines first."

When an agent's write puts a picture on a Story and nothing in the call shows that the guidance for that picture was read at its current version, the
answer says so: ``warnings`` gains ``guidance-not-read`` and the answer carries one ``required`` hint with the exact command (the words are in
``data/hints/pictures.yaml``). The write still succeeds, unless the site's design-system setting ``requireGuidanceReceipt`` is on: then the write is refused
with ``guidance_required`` before anything is written, with the same hint.

What counts as having read the guidance, in order (any one is enough):
- a quoted receipt (``--guidance``, see ``receipts.py``) whose figure rules and design system are the site's current versions;
- a quoted receipt whose image guidelines or visual style are the current version, for the Story's section when the receipt names one;
- the ``guidance`` a rendered figure's ``SLUG.figure.json`` carries, for ``stories save-revision-from-files`` (the render applied the checks);
- the site stores no guidance of either kind: there is nothing to read.

Never: a person's write (the tripwire is for agents), and a write that adds no picture (a text-only save, a re-save whose pictures did not change).
A write inside a procedure run goes through the procedure's own tools, not this grammar; a run quotes the receipt of its context pack.

The site facts are read only when an agent's write adds a picture: the figure rules' version, the design system's version and the image guidelines'
version, one index query each, nothing downloaded; the ``requireGuidanceReceipt`` setting only when a write would warn.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .receipts import Part

WARNING = "guidance-not-read"
ERROR_CODE = "guidance_required"
SETTING = "requireGuidanceReceipt"


@dataclass(frozen=True)
class SiteGuidance:
    """The current version of each kind of picture guidance the site stores (None: it stores none)."""
    rules: int | None
    design: int | None
    image: int | None

    @property
    def figure(self) -> bool:
        return self.rules is not None or self.design is not None

    @property
    def any(self) -> bool:
        return self.figure or self.image is not None


def image_style_version(client) -> int | None:
    """The version of the image guidelines (the visual style) the site stores, or None: one index query on the lineage's slug, nothing downloaded."""
    from ..images.profile_store import IMAGE_KIND, current_version, document_store

    row = current_version(document_store(client).versions(IMAGE_KIND))
    return int(row.get("versionNumber") or 1) if row else None


def site_guidance(client) -> SiteGuidance:
    from ..figures.design_system_bundle import stored_version
    from ..figures.renderer import packaged_text
    from ..guidelines.figure_rules import figure_rules
    rules = (figure_rules(client, packaged_text("rules.md"))["reference"] or {}).get("versionNumber")
    return SiteGuidance(rules if isinstance(rules, int) else None, stored_version(client), image_style_version(client))


# --- does this write add a picture? -------------------------------------------------------------------------------------------------------------------

_FRONT_MATTER_PICTURE = re.compile(r"^(image|imageDark|cover|coverImage)\s*:\s*(.+)$", re.M)


def _front_matter_pictures(text: str | None) -> set[str]:
    return {match.group(2).strip().strip("'\"") for match in _FRONT_MATTER_PICTURE.finditer(text or "")}


def picture_kind(words: str, arguments: dict, staff: Any) -> tuple[str, str | None] | None:
    """``(kind, story)`` when the write puts a picture on a Story: ``figure`` (a picture in the body, or a figure's variant) or ``image`` (a cover or a
    candidate picture); None when it adds none."""
    if words in ("images candidates create", "images apply"):
        story = arguments.get("story")
        return ("image", story) if story else None
    if words == "figures variants save-revision":
        return "figure", arguments.get("story")
    if words in ("stories save-revision", "stories save-revision-from-files"):
        from ..story_images import body_image_sources

        story = arguments.get("lineageId")
        new_body, new_front = str(arguments.get("body") or ""), arguments.get("frontMatter")
        old = _current_row(staff, story)
        old_front = json.loads(old.get("metadata") or "{}").get("frontMatterYaml") if isinstance(old.get("metadata"), str) else (old.get("metadata") or {}).get("frontMatterYaml")
        if new_front is not None and _front_matter_pictures(new_front) - _front_matter_pictures(old_front):
            return "image", story
        if words == "stories save-revision-from-files" and arguments.get("images"):
            return "figure", story
        if "bodyMarkus" in old and set(body_image_sources(new_body)) - set(body_image_sources(str(old.get("bodyMarkus") or ""))):
            return "figure", story
    return None


def _current_row(staff: Any, story: str | None) -> dict:
    if not story:
        return {}
    from ..story_reporting import working_rows

    try:
        rows = working_rows(staff._story_versions(story))
    except Exception:   # noqa: BLE001 - a Story that cannot be read here is refused by the write itself
        return {}
    return rows[0] if len(rows) == 1 else {}


def _story_section(staff: Any, story: str | None) -> str:
    return str(_current_row(staff, story).get("section") or "")


# --- is the guidance shown to have been read? ---------------------------------------------------------------------------------------------------------

def figure_records(images: str | None) -> list[Part]:
    """The receipts the rendered figures in a pictures folder carry (``SLUG.figure.json``, ``guidance``)."""
    from ..figures.renderer import SIDECAR_SUFFIX
    from .receipts import MalformedReceipt, parse

    parts: list[Part] = []
    if not images:
        return parts
    for path in sorted(Path(images).glob(f"*{SIDECAR_SUFFIX}")):
        try:
            text = json.loads(path.read_text(encoding="utf-8")).get("guidance")
            parts += parse(text) if text else []
        except (OSError, ValueError, MalformedReceipt):
            continue
    return parts


def _current(part: Part | None, version: int | None, unversioned: tuple[str, ...]) -> bool:
    if part is None:
        return False
    return part.version == str(version) if version is not None else part.version in unversioned


def finding(kind: str, story: str | None, quoted: list[Part], site: SiteGuidance, section: str) -> dict | None:
    """What the write lacks, as facts for the hint, or None when the guidance is shown read (or there is none to read)."""
    if not site.any:
        return None
    rules = next((part for part in quoted if part.kind == "figure-rules"), None)
    design = next((part for part in quoted if part.kind == "design"), None)
    figure_read = (_current(rules, site.rules, ("packaged",)) and _current(design, site.design, ("none", "neutral"))) if site.figure else False
    image_parts = [part for part in quoted if part.kind in ("image", "style") and _current(part, site.image, ("none",))]
    image_read = bool(image_parts) and (not section or any(not part.section or part.section == section for part in image_parts)) if site.image is not None else False
    if figure_read or image_read:
        return None
    if kind == "figure" and not site.figure:
        kind = "image"
    if kind == "image" and site.image is None:
        kind = "figure"
    facts: dict[str, Any] = {"kind": kind, "story": story or "", "section": section, "rules": site.rules if site.rules is not None else "packaged",
                             "design": site.design if site.design is not None else "none", "image": site.image}
    if kind == "figure" and design is not None and design.version != str(site.design) and site.design is not None:
        facts["designRead"] = design.version
    return facts


def check(principal: Any, words: str, arguments: dict, quoted: list[Part], staff: Any) -> dict | None:
    """The finding for one write, or None. Only an agent's write that adds a picture is looked at."""
    from .receipts import WRITES

    if words not in WRITES or not getattr(principal, "is_agent", False):
        return None
    picture = picture_kind(words, arguments, staff)
    if picture is None:
        return None
    kind, story = picture
    local = getattr(staff, "local_inputs", {}) or {}
    quoted = [*quoted, *figure_records(arguments.get("images") or local.get("images"))]
    client = getattr(staff, "client", None)
    return finding(kind, story, quoted, site_guidance(client), _story_section(staff, story))


def required(staff: Any) -> bool:
    """The site's ``requireGuidanceReceipt`` setting, kept with its design system's settings: False when the site has no design system or does not set it."""
    from ..figures.records import DesignSystemRecords

    return bool(DesignSystemRecords(getattr(staff, "client", None)).settings().get(SETTING))


def with_warning(result: Any, found: dict) -> Any:
    """The write's answer with ``guidance-not-read`` in its warnings and the facts under ``guidanceNotRead`` (the hints read them)."""
    if not isinstance(result, dict):
        return result
    warnings = list(result.get("warnings") or [])
    message = "A picture was saved without the guidance for it; the hint names the command that reads it."
    warnings.append({"code": WARNING, "message": message} if any(isinstance(item, dict) for item in warnings) else WARNING)
    return {**result, "warnings": warnings, "guidanceNotRead": found}
