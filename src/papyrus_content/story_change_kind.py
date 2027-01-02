"""What kind of change one version of a Story is against another (PPY-cc6a0f, with the scoping of PPY-a2c230).

A Story's words are its text: the title, the dek, the blurb and every body block that is not a picture. Its pictures are the image directives in the body and
the cover's front matter (``image``, its alt text, credit and caption). Two versions compare as one of three kinds:

* ``text_unchanged``: the words and the pictures are the same (a republish, a change of section or type);
* ``picture_only``: the words are the same and a picture, its credit or its alt text differs;
* ``text_edited``: a word of the text differs.

A step whose answer depends on the text (a ``versioned`` step: the copy edit, the four review lenses, a translation's human review) is reopened when a version
after its skip is ``text_edited`` against the version the skip was made for; a picture-only change never reopens it.

A saved version is also a **tweak** or a **rewrite** (Ryan, 2026-12-15: "we should be able to make little tweaks to articles without redoing the whole entire
checklist"). The person or agent who saves it says when it is a rewrite (the claims, the argument or the structure change); everything else is a tweak. There is no
word-count or percentage threshold. The saving command stores the word on the version's metadata (``revisionKind``); only a rewrite reopens the steps that
reviewed the old text, and only a rewrite (anywhere in the chain of versions since the live one) makes a publish meet the whole checklist.
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping

from .item_front_matter import front_matter
from .localize.blocks import blocks_of, normalized

TEXT_UNCHANGED, PICTURE_ONLY, TEXT_EDITED = "text_unchanged", "picture_only", "text_edited"
CHANGE_KINDS = (TEXT_UNCHANGED, PICTURE_ONLY, TEXT_EDITED)
CHANGE_KIND_WORDS = {TEXT_UNCHANGED: "text unchanged", PICTURE_ONLY: "picture only", TEXT_EDITED: "text edited"}

#: The front matter of the cover picture: a change to any of them is a change of picture, not of text.
PICTURE_FRONT_MATTER = ("image", "cover", "imageAlt", "imageCredit", "imageCaption")
#: The front matter whose words are the Story's text, beside the title and the dek.
TEXT_FRONT_MATTER = ("blurb",)
_DEK_KEYS = ("dek", "deck")
_PICTURE_DIRECTIVES = ("::image",)


def _digest(parts: list[str]) -> str:
    return hashlib.sha256("\x1e".join(parts).encode("utf-8")).hexdigest()


def text_and_picture_fingerprints(row: Mapping[str, Any]) -> tuple[str, str]:
    """``(text, pictures)``: a hash of the version's words and a hash of its pictures, each insensitive to whitespace."""
    loaded = front_matter(row)
    deck = next((loaded[key] for key in _DEK_KEYS if isinstance(loaded.get(key), str)), None) or row.get("deck")
    fields = tuple((key, loaded[key]) for key in TEXT_FRONT_MATTER if isinstance(loaded.get(key), str) and loaded[key].strip())
    blocks = blocks_of(row.get("bodyMarkus") or "", title=row.get("title") or row.get("headline") or loaded.get("title"), deck=deck, fields=fields)
    is_picture = [block.kind == "directive" and block.text.lstrip().startswith(_PICTURE_DIRECTIVES) for block in blocks]
    text = [f"{block.kind}\x1f{normalized(block.text)}" for block, picture in zip(blocks, is_picture) if not picture]
    pictures = [normalized(block.text) for block, picture in zip(blocks, is_picture) if picture]
    pictures += [f"{key}\x1f{normalized(str(loaded[key]))}" for key in PICTURE_FRONT_MATTER if loaded.get(key) not in (None, "")]
    return _digest(text), _digest(pictures)


def change_kind(before: Mapping[str, Any] | None, after: Mapping[str, Any]) -> str:
    """The kind of change ``after`` is against ``before``. A first version (no ``before``) is all new text."""
    if before is None:
        return TEXT_EDITED
    before_text, before_pictures = text_and_picture_fingerprints(before)
    after_text, after_pictures = text_and_picture_fingerprints(after)
    if before_text != after_text:
        return TEXT_EDITED
    return PICTURE_ONLY if before_pictures != after_pictures else TEXT_UNCHANGED


def text_fingerprints_by_version(versions: list[Mapping[str, Any]]) -> dict[int, str]:
    """``{version number: text fingerprint}`` for a Story's versions, so a done step recorded against an earlier version can be compared with the current one
    (PPY-a2c230: a revision whose text is unchanged keeps the text-review steps closed; the pictures never count)."""
    return {int(row.get("versionNumber") or 0): text_and_picture_fingerprints(row)[0] for row in versions}


#: The metadata key of a version that says what kind of revision it is, and the one value ever stored: a tweak is the absence of the key.
REVISION_KIND_KEY = "revisionKind"
REWRITE = "rewrite"


def _metadata(row: Mapping[str, Any]) -> Mapping[str, Any]:
    import json

    raw = row.get("metadata")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "{}")
        except ValueError:
            return {}
    return raw if isinstance(raw, Mapping) else {}


def is_rewrite(row: Mapping[str, Any] | None) -> bool:
    """Whether the person or agent who saved this version said it is a rewrite (its claims, argument or structure changed)."""
    return row is not None and _metadata(row).get(REVISION_KIND_KEY) == REWRITE


def rewrite_between(versions: Mapping[int, Mapping[str, Any]], after: int | None, through: int) -> bool:
    """Whether any version numbered above ``after`` and up to ``through`` is a rewrite: a chain of saves that includes a rewrite is a rewrite even if the last
    save was a tweak. ``after`` None means every version up to ``through``."""
    return any(is_rewrite(row) for number, row in versions.items() if (after is None or number > after) and number <= through)
