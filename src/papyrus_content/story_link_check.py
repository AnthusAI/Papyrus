"""Links from a Story's text to one of the site's own Stories: does each one reach a published Story? (PPY-461dbb, slug-agnostic Story addresses.)

A site addressed by id (``urls.storyAddress: "id"``) names a Story ``/<base>/<id>/<slug>/``: the id selects the Story and the slug only decorates the
address. So a link in the text to one of the site's own Stories is right when it carries the id of a published Story, and wrong when

* it has no id (``/articles/some-slug/``): the page answers only where an old address was kept, and the id is the only address that cannot move;
* its id names no published Story: the page is a 404;
* it names a base the Story does not live under.

The check reads nothing it does not need: for each link one record by public id (``PublicIdClaim``, then ``PublishedItem``), or for a link with no id one
index read by slug (``itemBySlug``) and one record per candidate. It never scans the library, and it never redirects or locks a slug: where exactly one
published Story has the slug, the finding names that Story's id address, which is what the author writes instead.

The lookup is a small interface so the lens (``lens_evidence`` P19) and ``papyrus stories list-link-problems`` ask the same question of the same
records, and the tests can answer it from a dict."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

from .story_address import WIKI_TYPES, SiteAddresses
from .story_public_id import COMPUTED_ID_SHAPE, story_public_id

_MARKDOWN_LINK = re.compile(r"(?<!!)\[(?P<text>[^\]]+)\]\((?P<href>[^)\s]+)[^)]*\)")
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")

NO_ID = "no id"
UNKNOWN_ID = "no Story has this id"
NOT_PUBLISHED = "the Story is not published"
NO_SUCH_SLUG = "no Story has this slug"
WRONG_BASE = "the Story lives under another address"
PROBLEMS = (NO_ID, UNKNOWN_ID, NOT_PUBLISHED, NO_SUCH_SLUG, WRONG_BASE)
#: How bad a finding is. ``broken``: the link reaches no published Story. ``note``: it has no id but a published Story has that slug, so the page may still
#: answer (an address kept from before the site used ids); the id address is the one that cannot move. Neither blocks anything (P19 is a warning).
BROKEN, NOTE = "broken", "note"


@dataclass(frozen=True)
class Target:
    """A Story as the link check needs it: where its page is and whether it is published."""

    lineage: str
    public_id: str
    item_type: str | None
    section: str | None
    slug: str
    published: bool


class Lookup(Protocol):
    def by_public_id(self, public_id: str) -> Target | None: ...

    def by_slug(self, slug: str) -> list[Target]: ...


class ClientLookup:
    """The lookup over the authoring client: ``PublicIdClaim`` and ``PublishedItem`` records by id, and the ``itemBySlug`` index. Nothing is scanned."""

    def __init__(self, client) -> None:
        self.client = client
        self._seen: dict[str, Target | None] = {}

    def by_public_id(self, public_id: str) -> Target | None:
        from .public_id_claims import CLAIM_MODEL, claim_id, original_lineage_of_claim

        claim = self.client.get_record(CLAIM_MODEL, claim_id(self.client, public_id))
        if claim is None:
            return None
        lineage = original_lineage_of_claim(claim)
        if not lineage:
            return None
        return self._target(lineage)

    def by_slug(self, slug: str) -> list[Target]:
        rows = [row for row in self.client.list_by_index("itemBySlug", slug) if row.get("lineageId")]
        # The Story that has the slug now; failing that the Story that had it in an earlier version (a slug that was changed: the link was right once).
        current = [row for row in rows if row.get("versionState") in (None, "current")]
        lineages = list(dict.fromkeys(str(row["lineageId"]) for row in (current or rows)))
        found = [self._target(lineage) for lineage in lineages]
        return [target for target in found if target is not None]

    def _target(self, lineage: str) -> Target | None:
        from .publishing import published_item_id_for

        if lineage not in self._seen:
            row = self.client.get_record("PublishedItem", published_item_id_for(lineage))
            if row is not None:
                self._seen[lineage] = Target(lineage, story_public_id(row, getattr(self.client, "tenant_id", None)), row.get("type"), row.get("section"),
                                             str(row.get("slug") or ""), True)
            else:
                self._seen[lineage] = Target(lineage, "", None, None, "", False)
        return self._seen[lineage]


def links_in(body: str) -> list[dict[str, Any]]:
    """Every Markdown link of ``body`` outside code fences: ``{line, text, href}``."""
    rows: list[dict[str, Any]] = []
    fenced = False
    for number, line in enumerate(body.split("\n"), 1):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        rows += [{"line": number, "text": match.group("text").strip(), "href": match.group("href")} for match in _MARKDOWN_LINK.finditer(line)]
    return rows


def own_path(href: str, origin: str | None) -> str | None:
    """The path of ``href`` when it is one of the site's own pages (a root-relative path, or an address on the site's own origin), else ``None``."""
    if href.startswith("//"):
        return None
    if href.startswith("/"):
        return urlsplit(href).path or "/"
    parts = urlsplit(href)
    if parts.scheme in ("http", "https") and origin and parts.netloc and parts.netloc == urlsplit(origin).netloc:
        return parts.path or "/"
    return None


def _story_bases(addresses: SiteAddresses) -> list[tuple[str, str]]:
    """``(path prefix, group name)`` of every group whose pages are Stories at an id address, longest prefix first."""
    from .content_item_lifecycle import is_story_item_type

    root = f"{addresses.base_path}/" if addresses.base_path else ""
    found = []
    for group in addresses.groups:
        if not group.pages or not group.base:
            continue
        if group.item_type is not None and (not is_story_item_type(group.item_type) or group.item_type in WIKI_TYPES):
            continue
        found.append((f"/{root}{group.base}/", group.name))
    return sorted(found, key=lambda pair: -len(pair[0]))


def right_address(addresses: SiteAddresses, target: Target) -> str | None:
    return addresses.path(item_type=target.item_type, section=target.section, slug=target.slug, public_id=target.public_id)


def check_links(links: Iterable[Mapping[str, Any]], addresses: SiteAddresses | None, lookup: Lookup, *, origin: str | None = None) -> list[dict[str, Any]]:
    """The links to the site's own Stories that do not reach a published Story, each ``{line, text, href, problem, detail, right}``; ``right`` is the id
    address of the one Story that clearly matches, else ``None``. A site not addressed by id, or a link to anything but a Story page, is not judged."""
    if addresses is None or addresses.story_address != "id":
        return []
    bases = _story_bases(addresses)
    problems: list[dict[str, Any]] = []
    for link in links:
        path = own_path(str(link["href"]), origin)
        base = next((prefix for prefix, _name in bases if path is not None and path.startswith(prefix)), None) if path else None
        if path is None or base is None:
            continue
        rest = [segment for segment in path[len(base):].split("/") if segment and segment != "index.html"]
        if not rest:
            continue   # the group's own index page
        verdict = _judge(rest, base, addresses, lookup)
        if verdict is not None:
            problems.append({"line": link.get("line"), "text": link.get("text"), "href": link["href"], "level": NOTE if verdict["problem"] == NO_ID else BROKEN, **verdict})
    return problems


def _judge(rest: list[str], base: str, addresses: SiteAddresses, lookup: Lookup) -> dict[str, Any] | None:
    if COMPUTED_ID_SHAPE.match(rest[0]) and len(rest) <= 2:
        target = lookup.by_public_id(rest[0])
        if target is None:
            return {"problem": UNKNOWN_ID, "detail": f"no Story has the id {rest[0]}, so the page is not found", "right": None}
        if not target.published:
            return {"problem": NOT_PUBLISHED, "detail": f"the Story with the id {rest[0]} ({target.lineage}) is not published, so the page is not found", "right": None}
        right = right_address(addresses, target)
        if right is not None and not right.startswith(base):
            return {"problem": WRONG_BASE, "detail": f"the Story lives at {right}", "right": right}
        return None
    if len(rest) == 1:
        found = lookup.by_slug(rest[0])
        published = [target for target in found if target.published]
        if len(published) == 1 and right_address(addresses, published[0]):
            right = right_address(addresses, published[0])
            return {"problem": NO_ID, "detail": f"the link has no id; the Story ({published[0].lineage}) is at {right}", "right": right}
        if len(published) > 1:
            return {"problem": NO_ID, "detail": f"the link has no id, and {len(published)} Stories have that slug ({', '.join(t.lineage for t in published)}); link the one you mean by its id address", "right": None}
        if found:
            return {"problem": NOT_PUBLISHED, "detail": f"the link has no id, and the Story with that slug ({found[0].lineage}) is not published, so the page is not found", "right": None}
        return {"problem": NO_SUCH_SLUG, "detail": "the link has no id, and no Story has that slug, so the page is not found", "right": None}
    return {"problem": NO_ID, "detail": "the link has no Story id after the base; a Story's address is /<base>/<id>/<slug>/", "right": None}


def audit_text_links(client, lineage_ids: list[str], urls: Mapping[str, Any] | None, *, origin: str | None = None, lookup: Lookup | None = None) -> list[dict[str, Any]]:
    """``papyrus stories list-link-problems``' part for the links in the Stories' text, in the shape of its other findings (``owner``, ``problem``, ``detail``...).

    Read only. Each Story's current text is read once and each link answered by the lookup (see the module's cost note); a site whose ``urls`` are unknown (no
    ``projection.json``) or not addressed by id has nothing to judge, and the caller says so."""
    from .story_reporting import current_story_version

    if not urls:
        return []
    addresses = SiteAddresses.from_urls(urls)
    lookup = lookup or ClientLookup(client)
    findings: list[dict[str, Any]] = []
    for lineage in lineage_ids:
        links = links_in(str(current_story_version(client, lineage).get("bodyMarkus") or ""))
        for row in check_links(links, addresses, lookup, origin=origin):
            findings.append({"owner": lineage, "relationId": f"line {row['line']}", "predicate": "text link", "state": "-", "object": row["href"],
                             "problem": "text link: " + row["problem"], "detail": ("broken: " if row["level"] == BROKEN else "note: ") + row["detail"] + (f" -> {row['right']}" if row.get("right") else "")})
    return findings


def describe(problem: Mapping[str, Any]) -> str:
    """One finding in plain words."""
    where = f"line {problem['line']}" if problem.get("line") else "the text"
    return f"{problem['href']} ({where}): {problem['detail']}"


def split(problems: Iterable[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    """``(broken, notes)`` of the findings of ``check_links``."""
    rows = list(problems)
    return [row for row in rows if row["level"] == BROKEN], [row for row in rows if row["level"] == NOTE]
