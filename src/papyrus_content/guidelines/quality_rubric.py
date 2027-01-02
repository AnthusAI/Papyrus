"""The site's explicit quality rubric (PPY-d1e586): what a good Story is on this site, written by a person, one text for each Story type and one for the whole site.

Different publications, and different kinds of Story on one publication, are good in different ways, so the rating agent's star suggestion is a learned Cyclotron decision
for each site and Story type (``story_quality_cyclotron.py``). This document is the part of that decision a person writes. It is a publication-only site rule, saved,
versioned and read like the others (``papyrus guidelines save-revision --kind quality-rubric``, or ``papyrus stories quality-rubric set``), and it has two fields:

``rubric``  the site-wide rubric, which applies to every Story type that has none of its own;
``types``   one rubric for each Story type, keyed by the type's name (``article``, ``release``, anything the site offers).

The decision puts the text in front of the learned rubric as editorial guidance (``editorial_model_context.effective_rubric``), so the optimizer never rewrites it; the
learned criteria that come from the site's person ratings and their comments only add to it. A type is never listed here from an engine list: the keys are whatever Story
types the site has, checked only for being a lowercase type name that is not a system type.
"""
from __future__ import annotations

from typing import Any

from .document import Field, KindSpec, register_kind
from .site_rules import publication_only_validator, read_rule

KIND = "quality-rubric"
SITE_WIDE, FOR_TYPE = "site", "type"


def _text(value: Any) -> str | None:
    return None if isinstance(value, str) and value.strip() else "must be a non-empty rubric text"


def _types(value: Any) -> str | None:
    from papyrus_content.story_types import require_story_type

    if not isinstance(value, dict) or not value:
        return "must be an object that gives, for at least one Story type, its rubric; leave the field out when no type has its own"
    for name, rubric in value.items():
        try:
            require_story_type(name, f"The Story type {name!r}")
        except ValueError as error:
            return str(error)
        if (message := _text(rubric)):
            return f"the rubric of {name} {message}"
    return None


_FIELDS = {"rubric": Field(_text, "prose"), "types": Field(_types, "prose")}


register_kind(KindSpec(KIND, KIND, 1, validate=publication_only_validator(KIND, _FIELDS), layers=False))

EMPTY: dict[str, Any] = {}


def rubric_for(document: dict[str, Any] | None, story_type: str | None) -> dict[str, Any]:
    """The rubric that governs a Story type: its own, else the site-wide one, else none. ``{"text", "scope", "type"}``; ``scope`` is ``type``, ``site`` or ``None``."""
    document = document or {}
    own = (document.get("types") or {}).get(story_type) if story_type else None
    if own:
        return {"text": own, "scope": FOR_TYPE, "type": story_type}
    if document.get("rubric"):
        return {"text": document["rubric"], "scope": SITE_WIDE, "type": story_type}
    return {"text": None, "scope": None, "type": story_type}


def read_quality_rubric(store: Any, story_type: str | None, guidelines: Any = None) -> dict[str, Any]:
    """The rubric in force for a Story type, with the version it came from: ``{text, scope, type, reference}`` (``reference`` is None when the site saved no document)."""
    found = read_rule(store, KIND, EMPTY, guidelines)
    return {**rubric_for(found["document"], story_type), "reference": found["reference"], "document": found["document"]}


def document_with(document: dict[str, Any] | None, *, text: str | None, story_type: str | None) -> dict[str, Any]:
    """The document that results from setting (or, with no text, removing) one rubric: the site-wide one when ``story_type`` is None. Everything else is kept."""
    current = {key: value for key, value in (document or {}).items() if key != "schemaVersion"}
    if story_type is None:
        if text is None:
            current.pop("rubric", None)
        else:
            current["rubric"] = text
    else:
        types = dict(current.get("types") or {})
        if text is None:
            types.pop(story_type, None)
        else:
            types[story_type] = text
        if types:
            current["types"] = types
        else:
            current.pop("types", None)
    return {"schemaVersion": 1, **current}
