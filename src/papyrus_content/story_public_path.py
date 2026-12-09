"""Where a Story is named on the public site, in one place (PPY-461dbb task 5).

A site that sets ``urls.storyAddress: "id"`` stores each Story at ``/<base>/<id>/`` and names it ``/<base>/<id>/<slug>/`` with its current slug. Every
caller that puts a Story's public address in front of a reader (a roundup, an X post, a Concept page, a feed of pages, the newsroom) asks here instead of
rebuilding it from the slug, so after a slug change they all name the current one, and a path that carries an old slug is read by its id.

There are two askers. A caller that has the site's projector asks :func:`story_public_path`, which is the projector's own answer. A caller that runs where
no projector does (the newsletter and announcements functions) reads the address from the site's sitemap by the Story's public id
(:func:`path_by_id`); ``announcements/public_paths.py`` and ``newsletter/roundup.py`` do that. A site without the setting is answered exactly as before.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from .story_public_id import COMPUTED_ID_SHAPE


def story_public_path(projector, summary, fallback: Callable[[str], str] | None = None) -> str | None:
    """The public path of a Story's page as its site's projector names it (with the current slug on an id-addressed site), or ``None`` when it has no page.

    ``fallback`` turns the page key into a path for a projector that has neither ``canonical_path`` nor a URL policy (default: ``"/" + key``)."""
    keys = projector.item_page_paths(summary)
    if not keys:
        return None
    canonical = getattr(projector, "canonical_path", None)
    if canonical is not None:
        return canonical(keys[0])
    policy = getattr(projector, "policy", None)
    if policy is not None:
        return policy.url_for_key(keys[0])
    return fallback(keys[0]) if fallback is not None else "/" + keys[0]


def _id_position(segments: list[str]) -> int | None:
    """The index of the id segment of ``['', 'articles', '<id>', '<slug>']``-shaped segments (the id is never the first real segment and has at most one
    segment after it), or ``None``."""
    for position in range(2, len(segments)):
        if COMPUTED_ID_SHAPE.match(segments[position]) and len(segments) - 1 - position in (0, 1):
            return position
    return None


def id_path(path: str) -> str | None:
    """``/<base>/<id>/<slug>/`` (or ``/<base>/<id>/``, ``/<base>/<id>/<slug>``, ``.../index.html``) reduced to ``/<base>/<id>/``: the key a Story is stored under
    and every slug of it is routed to. ``None`` for a path that has no id segment, and for a Markdown twin or a file."""
    text = path.split("#", 1)[0].split("?", 1)[0]
    segments = text.split("/")
    if segments and segments[-1] == "index.html":
        segments[-1] = ""
    if segments and segments[-1] == "":
        segments.pop()
    if not segments or segments[0] != "" or "." in segments[-1]:
        return None
    position = _id_position(segments)
    return None if position is None else "/".join(segments[: position + 1]) + "/"


def id_of_path(path: str) -> str | None:
    """The public id a path names, or ``None``."""
    reduced = id_path(path)
    return None if reduced is None else reduced.rstrip("/").rsplit("/", 1)[-1]


def has_slug_segment(path: str) -> bool:
    """Whether ``path`` is ``/<base>/<id>/<slug>/`` (an id followed by a slug) and not the bare id address."""
    reduced = id_path(path)
    return reduced is not None and path.split("#", 1)[0].split("?", 1)[0].rstrip("/") != reduced.rstrip("/")


def path_by_id(paths: Iterable[str], public_id: str, slug: str = "") -> str | None:
    """The path among ``paths`` (a sitemap's) that names the Story with ``public_id``, ``None`` when there is none or it cannot be told which.

    A language edition repeats a Story under its own prefix with its own slug, so the primary page is the one with the fewest segments before the id; when
    several have as few, the one that ends in the Story's current ``slug``."""
    found = [(path, id_path(path)) for path in paths if has_slug_segment(path) and id_of_path(path) == public_id]
    if not found:
        return None
    fewest = min(reduced.count("/") for _path, reduced in found if reduced)
    nearest = sorted({path for path, reduced in found if reduced and reduced.count("/") == fewest})
    if len(nearest) == 1:
        return nearest[0]
    named = [path for path in nearest if path.rstrip("/").rsplit("/", 1)[-1] == slug] if slug else []
    return named[0] if len(named) == 1 else None


def same_story_address(first: str, second: str, public_id: str) -> bool:
    """Whether two paths name the Story of ``public_id`` at the same place, differing at most in the slug that decorates the id."""
    one = id_path(first)
    return one is not None and one == id_path(second) and id_of_path(first) == public_id
