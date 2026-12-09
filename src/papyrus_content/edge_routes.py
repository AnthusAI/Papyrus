"""The edge routing of a site, in Python: the twin of ``amplify/publication/redirect-and-index.js`` for the local preview.

The CloudFront Function is the authority. Both are run against ``features_backend/fixtures/edge-routes-golden.json`` (the
function by ``scripts/test-redirect-and-index-function.mjs``, this module by ``edge_routes_test.py``), so they cannot drift
apart. Left out because they are not routing: the ``www`` redirect and the query string (a redirect keeps it).

Order, with ``story_address_id`` on: the redirect store on the raw path (old addresses first); the id route, where a path
with a segment of exactly 8 lowercase hex characters followed by exactly one more segment (``<id>/<slug>/``,
``<id>/<slug>/index.html``, ``<id>/<slug>/index.md``, ``<id>/<slug>.md``) is rewritten to ``<id>/`` (or ``<id>/index.md``);
the store again on that id path (a retired Story redirects for any slug); the pattern rules; the index document; the
directory twin; Markdown negotiation. With it off, only the first, fourth and later steps run, exactly as before.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Mapping, Protocol

#: A KeyValueStore key is at most 512 bytes; a longer path is stored and looked up as ``h:`` + the SHA-256 hex of the path.
MAX_STORE_KEY_BYTES = 512
HASHED_KEY_PREFIX = "h:"

_PUBLIC_ID = re.compile(r"^[0-9a-f]{8}$")


def store_key(path: str) -> str:
    """The key a redirect for ``path`` is written and looked up under (the same rule as ``storeKey`` in the edge function)."""
    if len(path.encode("utf-8")) <= MAX_STORE_KEY_BYTES:
        return path
    return HASHED_KEY_PREFIX + hashlib.sha256(path.encode("utf-8")).hexdigest()


class RedirectLookup(Protocol):
    def get(self, key: str, default: str | None = None) -> str | None: ...


@dataclass(frozen=True)
class EdgeRule:
    """One pattern redirect: regex, target with ``$1..$9``, status, excluded paths (``p``, ``t``, ``s``, ``x`` in the function)."""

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
    """Either a redirect (``status`` and ``location``) or the path to serve (``uri``)."""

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
    store: RedirectLookup,
    rules: tuple[EdgeRule, ...] = (),
    flags: EdgeFlags = EdgeFlags(),
    accept: str | None = None,
) -> EdgeResult:
    """What the edge does with a request for ``uri``. ``store`` maps ``store_key(path)`` to a redirect target."""
    target = store.get(store_key(uri))
    if target:
        return EdgeResult(status=301, location=str(target))
    if flags.story_address_id:
        routed = id_route(uri)
        if routed != uri:
            target = store.get(store_key(routed))
            if target:
                return EdgeResult(status=301, location=str(target))
            uri = routed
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
