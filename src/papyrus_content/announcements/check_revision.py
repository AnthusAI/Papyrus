"""Which version of the checks a blocked X Delivery was last judged by.

A Delivery blocked by a check (its facts, its link or share image) is looked at again only when an input changed: the Story, the guidelines, the examples, the site's address. A fix in
our own code, to a check that blocked a post wrongly, changes none of those, so the posts it blocked stayed blocked. The recorded inputs therefore name the checks too: ``current()`` is a
fingerprint of the modules that decide a draft's facts, its link and its send, and a blocked Delivery recorded under another one (or under none, from before this was recorded) is looked
at again by the next wake for its Story (``papyrus procedures wake announce --subject <story>``), which is how a deploy releases what its own fix unblocks.
"""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

#: The modules whose code decides whether an X post passes: the facts check and what it is given, the link and image guard, and the send step that applies it.
CHECK_MODULES = ("fact_check.py", "announcements/drafting.py", "announcements/link_guard.py", "announcements/x_runner.py")


def fingerprint(root: Path, names: tuple[str, ...] = CHECK_MODULES) -> str:
    """A short digest of the named files under ``root``, in order. A file that cannot be read raises: a run never guesses which checks judged a post."""
    digest = hashlib.sha256()
    for name in names:
        digest.update(name.encode("utf-8") + b"\0" + (root / name).read_bytes() + b"\0")
    return digest.hexdigest()[:16]


@lru_cache(maxsize=1)
def current() -> str:
    return fingerprint(Path(__file__).resolve().parents[1])
