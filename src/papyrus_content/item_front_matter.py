"""Reading a stored Item row without the newsletter or the data store: its public path and its front matter.

Kept free of third-party imports at module level so the functions that bundle only the standard library (the image service, which also serves the announcement
operations) can read an Item's path and front matter without pulling in the newsletter's DynamoDB store.
"""
from __future__ import annotations

import json
from typing import Any, Mapping


#: The front matter keys that hold a Story's dek, in precedence order. ``dek`` is the canonical spelling (the one the guides, the console editor and
#: ``papyrus stories save-revision`` use); the others are accepted so that a Story written with them keeps its deck. The first non-blank one wins.
DEK_KEYS = ("dek", "deck", "standfirst", "description")


def dek_from_front_matter(front_matter: Mapping[str, Any]) -> str | None:
    """The one derivation of a Story's dek from its front matter, which is also what the Item's ``deck`` column holds (``None`` when it has none)."""
    for key in DEK_KEYS:
        value = front_matter.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def item_path(section: str | None, slug: str, url_style: str) -> str:
    base = f"/{section}" if section else ""
    if url_style == "directory":
        return f"{base}/{slug}/"
    if url_style == "clean":
        return f"{base}/{slug}"
    return f"{base}/{slug}.html"


class UnreadableMetadata(ValueError):
    """A row holds metadata that is not a JSON object, so changing one key of it would erase the rest."""


def metadata_to_change(row: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of the row's metadata, for a writer that changes one key and stores the whole again. A row with none gives an empty one; a row whose metadata is there and cannot be
    read is refused, never taken for empty: that is how a Story lost its front matter (PPY-3147e8). ``parse_object`` is for readers, which may show a bad value as nothing."""
    value = row.get("metadata")
    if value is None or value == "":
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = None
    if not isinstance(value, dict):
        raise UnreadableMetadata(f"unreadable_metadata: The metadata of {row.get('id')} is not a JSON object, so nothing was changed.")
    return dict(value)


def parse_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def front_matter(row: Mapping[str, Any]) -> dict[str, Any]:
    text = parse_object(row.get("metadata")).get("frontMatterYaml")
    if not isinstance(text, str) or not text.strip():
        return {}
    import yaml

    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError:
        return {}
    return loaded if isinstance(loaded, dict) else {}
