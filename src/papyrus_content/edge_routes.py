"""The edge routing of a site, in Python: the twin of ``amplify/publication/redirect-and-index.js`` for the local preview, plus the id route.

The viewer-request CloudFront Function is the authority for everything except the id route, which it does not do: the id route is plain routing here
for the local preview and for the origin-request function that will run it on cache misses only. The function's cases (those of
``features_backend/fixtures/edge-routes-golden.json`` that are not marked ``originRequest``) are run by ``scripts/test-redirect-and-index-function.mjs``;
this module runs all of them in ``edge_routes_test.py``. Left out because they are not routing: the ``www`` redirect and the query string.

The edge keeps no redirect store and does no lookup of any kind. Order, with ``story_address_id`` on: the id route, where a path with a segment of
exactly 8 lowercase hex characters followed by exactly one more segment (``<id>/<slug>/``, ``<id>/<slug>/index.html``, ``<id>/<slug>/index.md``,
``<id>/<slug>.md``) is rewritten to ``<id>/`` (or ``<id>/index.md``); the pattern rules (trailing slash and configured rules); the index document; the
directory twin; Markdown negotiation. A rewrite is not a redirect: the id route changes the object looked up, never the address.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping

_PUBLIC_ID = re.compile(r"^[0-9a-f]{8}$")


@dataclass(frozen=True)
class EdgeRule:
    """One pattern rule (a redirect such as the trailing slash): regex, target with ``$1..$9``, status, excluded paths (``p``, ``t``, ``s``, ``x`` in the function)."""

    pattern: str
    target: str
    status: int = 301
    excluded: tuple[str, ...] = ()

    @classmethod
    def from_wire(cls, rule: Mapping[str, object]) -> "EdgeRule":
        return cls(str(rule["p"]), str(rule["t"]), int(rule["s"]), tuple(rule.get("x", ())))  # type: ignore[arg-type, call-overload]


@dataclass(frozen=True)
class EdgeFlags:
    story_address_id: bool = False
    negotiate_markdown: bool = False
    directory_twins: bool = False


@dataclass(frozen=True)
class EdgeResult:
    """Either a pattern-rule redirect (``status`` and ``location``) or the path to serve (``uri``)."""

    uri: str | None = None
    status: int | None = None
    location: str | None = None


def id_route(uri: str) -> str:
    """``<base>/<id>/<slug>/`` and its ``index.html``, ``index.md`` and ``<slug>.md`` forms to the id's page; anything else as it is."""
    segments = uri.split("/")
    for index in range(len(segments) - 1):
        if not _PUBLIC_ID.match(segments[index]):
            continue
        rest = segments[index + 1 :]
        base = "/".join(segments[: index + 1]) + "/"
        slug = rest[0]
        if len(rest) == 2 and slug != "":
            if rest[1] in ("", "index.html"):
                return base
            if rest[1] == "index.md":
                return base + "index.md"
        if len(rest) == 1 and len(slug) > 3 and slug != "index.md" and slug.endswith(".md"):
            return base + "index.md"
    return uri


def _index_document(uri: str) -> str:
    if uri == "/404":
        return "/404.html"
    if uri.endswith("/"):
        return uri + "index.html"
    if "." not in uri[uri.rfind("/") + 1 :]:
        return uri + "/index.html"
    return uri


def _pattern_redirect(uri: str, rules: tuple[EdgeRule, ...]) -> tuple[int, str] | None:
    for rule in rules:
        if uri in rule.excluded:
            continue
        match = re.search(rule.pattern, uri)
        if match is not None:
            target = re.sub(r"\$([0-9])", lambda token: (match.group(int(token.group(1))) or "") if int(token.group(1)) <= match.re.groups else "", rule.target)
            return rule.status, target
    return None


def _quality(accept: str, media_type: str) -> float:
    quality = 0.0
    for part in accept.lower().split(","):
        fields = part.split(";")
        if fields[0].strip() != media_type:
            continue
        quality = 1.0
        for item in fields[1:]:
            pair = item.strip()
            if pair.startswith("q="):
                try:
                    quality = float(pair[2:])
                except ValueError:
                    quality = 0.0
    return quality


def prefers_markdown(accept: str | None) -> bool:
    if not accept:
        return False
    markdown = _quality(accept, "text/markdown")
    return markdown > 0 and markdown > _quality(accept, "text/html")


def _directory_twin(uri: str) -> str | None:
    if len(uri) < 5 or not uri.endswith(".md"):
        return None
    last = uri[uri.rfind("/") + 1 :]
    if last in ("index.md", ".md"):
        return None
    return uri[:-3] + "/index.md"


def route(
    uri: str,
    *,
    rules: tuple[EdgeRule, ...] = (),
    flags: EdgeFlags = EdgeFlags(),
    accept: str | None = None,
) -> EdgeResult:
    """What the edge does with a request for ``uri``."""
    if flags.story_address_id:
        uri = id_route(uri)
    pattern = _pattern_redirect(uri, rules)
    if pattern is not None:
        return EdgeResult(status=pattern[0], location=pattern[1])
    uri = _index_document(uri)
    if flags.directory_twins:
        twin = _directory_twin(uri)
        if twin is not None:
            uri = twin
    if flags.negotiate_markdown and prefers_markdown(accept) and uri != "/404.html" and uri.endswith(".html"):
        uri = uri[:-5] + ".md"
    return EdgeResult(uri=uri)
