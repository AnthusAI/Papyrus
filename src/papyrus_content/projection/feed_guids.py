"""Feed identities that survive a site's switch to id addresses.

A feed reader remembers each item by its ``guid``. Before ``urls.storyAddress: "id"`` a Story's guid was its slug address, so when a site switches, every Story
already in the feed keeps that address as its guid (a permalink): readers see nothing new. A Story published after the switch gets its id address without the
slug (not a permalink), so a slug edit never changes it either.

"Published before the switch" is decided by the item states the projection keeps (``item_state.py``): a Story whose state remembers a page that was not an id
address was served at a slug address, and the last of those is what the feed named. The full render that makes the switch writes them once, to one small object
in the site store (``_papyrus/feed-guids.json``, ``{id page key: old path}``) and never rewrites an entry, so a later slug edit, a later render or a state that is
pruned cannot change a guid. Every projection reads that object and hands it to the projector.
"""

from __future__ import annotations

import json

from ..story_public_id import COMPUTED_ID_SHAPE
from .item_state import ItemState
from .writers import STATE_PREFIX, PageWriter

FEED_GUIDS_KEY = STATE_PREFIX + "feed-guids.json"


def read_feed_guids(store: PageWriter) -> dict[str, str]:
    body = store.get(FEED_GUIDS_KEY)
    return dict(json.loads(body.decode("utf-8")).get("guids") or {}) if body is not None else {}


def write_feed_guids(store: PageWriter, guids: dict[str, str]) -> None:
    store.put(FEED_GUIDS_KEY, json.dumps({"guids": guids}, sort_keys=True).encode("utf-8"))


def _is_id_page(key: str) -> bool:
    """An id address' own page: the key ends at the id (``articles/8100ac59/index.html``), after at least one segment."""
    segments = [part for part in key.split("/") if part]
    if segments and segments[-1] in ("index.html", "index.md"):
        segments.pop()
    return len(segments) >= 2 and COMPUTED_ID_SHAPE.match(segments[-1]) is not None


def _page_key(keys: tuple[str, ...]) -> str | None:
    return next((key for key in keys if not key.endswith(".md")), None)


def switched_feed_guids(projector, states: list[ItemState]) -> dict[str, str]:
    """``{id page key: the public path the Story had before its page moved to the id address}`` for the states of a render on an id-addressed site."""
    found: dict[str, str] = {}
    for state in states:
        current = _page_key(state.page_keys)
        if current is None:
            continue
        former = [key for key in state.former_page_keys if not key.endswith(".md") and key != current and not _is_id_page(key)]
        if former:
            canonical = getattr(projector, "canonical_path", None)
            found[current] = canonical(former[-1]) if canonical is not None else "/" + former[-1]
    return found
