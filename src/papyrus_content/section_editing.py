"""`papyrus knowledge doctrine update` edits publication doctrine; this module also holds what `knowledge sections update` (mcp_knowledge.py) changes in a newsroom section.

These make the same writes the newsroom does: the doctrine Item body (topic-steering workspace) and the NewsroomSection
update (Administration > Sections).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .graphql_authoring import create_authoring_client
from .newsroom_doctrine import DOCTRINE_DEFINITION_BY_KIND, DOCTRINE_KINDS, build_publication_doctrine_records
from .options import normalize_string, parse_options, resolve_mutation_apply
from .publishing import utc_now_iso
from .tenancy import tenant_id_from_options

def _read_text_file(path: str, label: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(f"Cannot read {label} {path}: {error.strerror or error}.") from error


def doctrine_text_to_body(text: str) -> list[str]:
    """The newsroom's doctrineTextToBody: paragraphs separated by blank lines."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return [paragraph.strip() for paragraph in re.split(r"\n\s*\n+", normalized) if paragraph.strip()]


def _current_doctrine_record(client, slug: str) -> dict[str, Any] | None:
    rows = [row for row in client.list_by_index("itemBySlug", slug) if row.get("versionState") in (None, "current")]
    return max(rows, key=lambda row: int(row.get("versionNumber") or 0)) if rows else None


def sections_doctrine_set(flags: list[str]) -> None:
    """papyrus knowledge doctrine update --kind mission|policy --file <md> [--dry-run]"""
    if not flags or flags[0] != "set":
        raise ValueError("Usage: papyrus knowledge doctrine update --kind mission|policy --file <md> [--dry-run]")
    options = parse_options(flags[1:])
    apply = resolve_mutation_apply(options, "knowledge doctrine update")
    kind = normalize_string(options.get("kind"))
    if kind not in DOCTRINE_KINDS:
        raise ValueError("--kind must be mission or policy.")
    file_path = normalize_string(options.get("file"))
    if not file_path:
        raise ValueError("--file is required.")
    body = doctrine_text_to_body(_read_text_file(file_path, "--file"))
    if not body:
        raise ValueError(f"{file_path} has no text; refusing to empty the {kind} doctrine.")
    client, _ = create_authoring_client(tenant_id_from_options(options))
    definition = DOCTRINE_DEFINITION_BY_KIND[kind]
    current = _current_doctrine_record(client, definition["slug"])
    before = len(current.get("body") or []) if current else 0
    mode = "write" if apply else "dry run"
    action = "update" if current else "create"
    print(f"sections\tdoctrine\tset\t{definition['slug']}\t{action}\t{before} -> {len(body)} paragraphs\t{mode}")
    if not apply:
        return
    now = utc_now_iso()
    if current:
        client.update_record("Item", {
            "id": current["id"], "title": definition["title"], "headline": definition["title"], "body": body,
            "editorial": json.dumps({"kind": kind}, separators=(",", ":")), "updatedAt": now,
        })
    else:
        record = build_publication_doctrine_records([{"kind": kind, "body": body}], now=now)[0]["expected"]
        client.upsert("Item", {**record, "headline": definition["title"], "editorial": json.dumps({"kind": kind}, separators=(",", ":"))})
    print(f"sections\tdoctrine\tset\tsaved\t{definition['slug']}")


#: The text fields of a newsroom section an editor changes, with the label an answer uses. Mission and policy can never be empty; guidance and kill criteria are cleared by empty text.
SECTION_TEXT_FIELDS = ("editorialMission", "editorialPolicy", "assignmentGuidance", "killCriteria")
SECTION_REQUIRED_TEXT = ("editorialMission", "editorialPolicy")


def plan_section_update(current: dict[str, Any], text: dict[str, str | None], enabled: bool | None) -> dict[str, Any]:
    """What an update changes in a section row: the fields whose new value differs, as ``{field: value}``. ``text`` maps a text field to the new text (stripped; empty clears
    guidance and kill criteria). Raises ValueError for empty mission or policy, or when nothing at all was asked for."""
    wanted: dict[str, Any] = {}
    for field, raw in text.items():
        if raw is None:
            continue
        value = raw.strip()
        if not value and field in SECTION_REQUIRED_TEXT:
            raise ValueError(f"{field} cannot be empty.")
        wanted[field] = value or None
    if enabled is not None:
        wanted["enabled"] = enabled
    if not wanted:
        raise ValueError("Nothing to update: give at least one of editorialMission, editorialPolicy, assignmentGuidance, killCriteria or enabled.")
    return {field: value for field, value in wanted.items() if current.get(field) != value}


def section_update_payload(section_id: str, changes: dict[str, Any], now: str) -> dict[str, Any]:
    """The row patch a section update writes: the changes, ``enabledStatus`` kept in step with ``enabled``, and the time."""
    payload = {"id": section_id, **changes, "updatedAt": now}
    if "enabled" in changes:
        payload["enabledStatus"] = "enabled" if changes["enabled"] else "disabled"
    return payload


def doctrine_update(argv: list[str]) -> None:
    """papyrus knowledge doctrine update --kind mission|policy --file <md> [--dry-run]"""
    sections_doctrine_set(["set", *argv])
