"""The editors' private ratings of References, for a test projector.

Production keeps them in the projection lock table (``papyrus_content/home_page/ratings.py``); the public file carries none. A test projector gets the same thing from a
dict: every Reference in the file the projector reads is unrated unless the dict names it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from papyrus_content.home_page.snapshot import REFERENCES_FILE


def attach(projector: Any, read: Callable[[str], bytes | None], ratings: dict[str, int | None] | None = None) -> dict[str, int | None]:
    """Make ``projector`` read its ratings from the returned dict (``{public key: stars}``). ``read`` returns the bytes of a file of the site store, or None."""
    held: dict[str, int | None] = dict(ratings or {})

    def reader() -> dict[str, int | None]:
        body = read(projector.policy.asset_key(REFERENCES_FILE))
        keys = [record["key"] for record in json.loads(body)["references"]] if body is not None else []
        return {**dict.fromkeys(keys, None), **held}

    projector.attach_reference_ratings(reader)
    return held
