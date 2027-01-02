"""The public id of a Story: the short, stable address segment of a site whose Stories live at ``/<type base>/<id>/<slug>/``.

The id is computed, never stored: the first eight hex characters of the SHA-256 of the Story's language group (the primary Story's lineage id; a Story
of its own is its own group), or of its lineage when the row has no group. Every version of a Story and every translation shares it. A person may pin
another with ``metadata.publicId`` (exactly 8 lowercase hex characters, the one length the edge routes).

``lib/story-public-id.ts`` is the TypeScript twin and gives the same result; ``scripts/fixtures/story-public-id-cases.json`` holds the cases both run.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping

from .ids import hash_stable
from .item_language import bare_group_id

PUBLIC_ID_LENGTH = 8
PUBLIC_ID_KEY = "publicId"
#: An id as the edge matches it: the segment after the type base. Only ids of this shape are routed by the id.
COMPUTED_ID_SHAPE = re.compile(r"^[0-9a-f]{8}$")
#: What ``metadata.publicId`` may be.
OVERRIDE_SHAPE = re.compile(r"^[0-9a-f]{8}$")


def ID_SEGMENT_KEY_SHAPE(key: str) -> bool:
    """Whether a page key has an id segment (8 lowercase hex characters, never the first segment) followed by exactly one more: the shape the edge treats
    as ``/<base>/<id>/<anything>/`` and serves the Story of that id for. Only a Story page may have it; a Story page's own key ends at the id."""
    segments = [part for part in key.split("/") if part]
    if segments and segments[-1] in ("index.html", "index.md"):
        segments.pop()
    return any(COMPUTED_ID_SHAPE.match(segment) and len(segments) - position == 2 for position, segment in enumerate(segments) if position >= 1)


class PublicIdError(ValueError):
    """A Story's public id is invalid, or two Stories have the same one."""


def computed_public_id(group_or_lineage_id: str) -> str:
    """The eight hex characters of a language group (or lineage) id."""
    if not group_or_lineage_id:
        raise PublicIdError("A Story's public id comes from its language group or lineage id, and this Story has neither.")
    return hash_stable(group_or_lineage_id)[:PUBLIC_ID_LENGTH]


def checked_override(value: object) -> str | None:
    """``metadata.publicId`` when it is set, validated; ``None`` when it is not."""
    if value is None or value == "":
        return None
    text = str(value)
    if not OVERRIDE_SHAPE.match(text):
        raise PublicIdError(f"metadata.publicId must be exactly 8 lowercase hex characters (no more, no fewer, no capitals), not {text!r}.")
    return text


def public_id_for(group_or_lineage_id: str | None, override: object = None) -> str:
    """The public id of a Story given its bare language group (else lineage) id and its ``metadata.publicId``, if any."""
    pinned = checked_override(override)
    return pinned if pinned is not None else computed_public_id(group_or_lineage_id or "")


def _metadata_of(row: Mapping) -> dict:
    value = row.get("metadata")
    if isinstance(value, str):
        value = json.loads(value) if value.strip() else {}
    return value if isinstance(value, dict) else {}


def story_public_id(row: Mapping, tenant_id: str | None = None) -> str:
    """The public id of an Item or PublishedItem row: its override, else the hash of its language group (without the tenant prefix) or lineage id."""
    group = bare_group_id(row.get("languageGroupId"), tenant_id) or row.get("itemLineageId") or row.get("lineageId") or row.get("id")
    return public_id_for(group, _metadata_of(row).get(PUBLIC_ID_KEY))


def story_asset_folder(row: Mapping) -> str:
    """The folder a Story's pictures are stored in, ``assets/<this>/``: eight hex characters of the SHA-256 of its lineage id (the console's twin is ``storyAssetFolder`` in ``lib/newsroom-media.ts``).

    It is keyed by the Story's identity, never its slug, because a slug changes while a Story is developed and an id never does: a slug change then cannot
    strand a Story's files under a name nobody uses, and a new Story that later takes the old slug cannot share its folder. ``metadata.publicId`` is ignored
    on purpose: a pinned id may be changed, the computed one cannot. Pictures already stored keep their paths; only new files are named with this."""
    return computed_public_id(row.get("itemLineageId") or row.get("lineageId") or row.get("id") or "")


def public_id_of(summary) -> str:
    """The public id of a projection ``ItemSummary``: from its language group, else lineage, else item id (a Story read from a folder of Markdown files has no
    lineage; its item id is ``file:<path>``), the same order as :func:`story_public_id` and :func:`group_key`."""
    return public_id_for(group_key(summary), summary.public_id_override)


def group_key(summary) -> str:
    """What makes two summaries one Story for the id: their language group, else lineage, else item id."""
    return summary.language_group_id or summary.lineage_id or summary.item_id


def check_unique(placed: Iterable[tuple[str, object]], slugs_by_base: Mapping[str, Iterable[str]] | None = None) -> None:
    """Refuse a site on which two different Stories share a public id, or a Story's id is the slug of another Story at the same base.

    ``placed`` is ``(URL base, summary)`` of each Story that is addressed by id. ``slugs_by_base`` maps a base to the slugs the site serves there by slug
    (the Stories as they were before the id address): ``/articles/<id>/`` must not also be the old page of a Story whose slug is that id."""
    placed = list(placed)
    owners: dict[str, str] = {}
    problems: list[str] = []
    for _base, summary in placed:
        public_id = public_id_of(summary)
        group = group_key(summary)
        other = owners.setdefault(public_id, group)
        if other != group:
            problems.append(f"the Stories {other!r} and {group!r} both have the public id {public_id!r}")
    slugs = {base: set(names) for base, names in (slugs_by_base or {}).items()}
    for base, summary in placed:
        public_id = public_id_of(summary)
        if public_id in slugs.get(base, ()) and summary.slug != public_id:
            problems.append(f"the public id {public_id!r} of {group_key(summary)!r} is also the slug of a Story at /{base}/{public_id}/")
    if problems:
        raise PublicIdError(
            "Stories must have distinct public ids: " + "; ".join(problems[:10]) + (f" and {len(problems) - 10} more" if len(problems) > 10 else "")
            + ". Set metadata.publicId on one of them to a different id of exactly 8 lowercase hex characters."
        )
