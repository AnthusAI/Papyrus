"""One reader for a Story argument: a lineage id, a public id, or a web address of the Story (PPY-1db4fe9c).

A command that takes a Story ``<id>`` takes, besides the lineage id it always took:

* the bare public id, eight lowercase hex characters (``0b7f8be0``);
* a public page address, with or without its host, slug, language prefix, query, fragment, ``index.html`` or Markdown twin and trailing slash
  (``https://site/articles/0b7f8be0/the-slug/``, ``/es/articulos/0b7f8be0/``, ``site/articles/0b7f8be0``);
* the pre-switch slug-only address of a published Story (``/articles/the-slug/``): a page kept at its old address after the site switched to id addresses
  (docs/story-public-ids.md), and the current address on a site still addressed by slug;
* a newsroom console address (``/stories/0b7f8be0``, with a language, or ``/versions/N``).

``resolve_story_arguments`` is the one place a command's Story arguments are read. ``command_runner._dispatch`` calls it for the CLI and the hosted tools alike, so no
command parses an address itself and a new command that takes a Story gets the forms by naming the argument (``story_argument_names``).

Resolution is by key and never by scan. An exact lineage id (or a slug, or any word that is not one of the forms above) passes through untouched and costs no
extra read. A public id is one read of its ``PublicIdClaim`` row (the id on a tenant's client carries the tenant, so a tenant resolves only its own claims); a
language is one query of the language group's partition; a slug-only address is one query of the slug index and a read of each hit's published row.
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from .story_public_id import COMPUTED_ID_SHAPE
from .url_paths import decoded_path

PUBLIC_ID = "public id"
PUBLIC_ADDRESS = "public address"
CONSOLE_ADDRESS = "console address"
SLUG_ADDRESS = "slug-only address"

#: A BCP 47 tag as Humanus spells one (``en``, ``es-419``, ``zh-Hans``): the shape a language segment of an address has.
LANGUAGE_TAG = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
_FILE_ENDINGS = ("/index.html", "/index.md")
_PAGE_SUFFIXES = (".html", ".md")

BACKFILL_NOTE = ("A published Story always has a claim; a Story made before claims existed, or a draft made before 2026-12-11, has none until an operator runs "
                 "`papyrus --auth iam system content backfill-public-id-claims` (reads every Story once; --dry-run first). Say so rather than running it.")


class StoryReferenceError(ValueError):
    """The argument names a Story that cannot be found, or an address that is not this site's. ``papyrus_content.command_runner`` re-raises it as a tool error."""

    def __init__(self, message: str, *, code: str = "not_found", field: str | None = None) -> None:
        super().__init__(message)
        self.code, self.field = code, field


@dataclass(frozen=True)
class StoryReference:
    """What a Story argument said, before anything is read."""

    given: str
    kind: str
    public_id: str | None = None
    slug: str | None = None
    host: str | None = None
    #: The segments before the type segment of a public address (a base path and a language prefix), nearest the type last: candidates for a language.
    prefix: tuple[str, ...] = ()
    #: A language the address names outright (a console address's language segment).
    language: str | None = None
    version: int | None = None


@dataclass(frozen=True)
class ResolvedStory:
    """The Story an argument named: its lineage id (the translation's, when the address named a language) and how it was found."""

    lineage_id: str
    public_id: str
    given: str
    kind: str
    language: str | None = None
    version: int | None = None

    def card(self) -> dict[str, Any]:
        found: dict[str, Any] = {"given": self.given, "form": self.kind, "lineageId": self.lineage_id, "publicId": self.public_id}
        if self.language:
            found["language"] = self.language
        if self.version is not None:
            found["version"] = self.version
        return found


def _segments(path: str) -> list[str]:
    text = decoded_path(path.split("#", 1)[0].split("?", 1)[0])
    for ending in _FILE_ENDINGS:
        if text.endswith(ending):
            text = text[: -len(ending)]
    parts = [part for part in text.split("/") if part]
    if parts:
        for suffix in _PAGE_SUFFIXES:   # `<slug>.md`, the Markdown twin of a page; `<slug>.html` on a slug site
            if parts[-1].endswith(suffix) and len(parts[-1]) > len(suffix):
                parts[-1] = parts[-1][: -len(suffix)]
                break
    return parts


def _host_and_path(value: str) -> tuple[str | None, str]:
    """The host (lower case, no port, no ``www.``) and the path of an address given with or without its scheme; no host for a path."""
    if "://" in value:
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        return (host or None), parts.path or "/"
    if value.startswith("/"):
        return None, value
    head, _, rest = value.partition("/")
    return head.lower().split(":", 1)[0], "/" + rest   # `site.example/articles/0b7f8be0/`: a scheme-less address


def _normal_host(host: str) -> str:
    host = host.strip().lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _console_form(rest: list[str]) -> tuple[str | None, int | None] | None:
    """``(language, version)`` when the segments after a console Story id are a console route (``[language] [versions N]``), else ``None``."""
    language: str | None = None
    if rest and rest[0] != "versions":
        if not LANGUAGE_TAG.match(rest[0]):
            return None
        language, rest = rest[0], rest[1:]
    if not rest:
        return language, None
    if len(rest) == 2 and rest[0] == "versions" and rest[1].isdigit():
        return language, int(rest[1])
    return None


def parse_story_reference(value: object) -> StoryReference | None:
    """The form a Story argument takes, or ``None`` when it is a lineage id (or a slug, or anything that is not an address): then it passes through untouched."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if COMPUTED_ID_SHAPE.match(text):
        return StoryReference(text, PUBLIC_ID, public_id=text)
    if "/" not in text:
        return None
    host, path = _host_and_path(text)
    segments = _segments(path)
    for index, segment in enumerate(segments):   # a newsroom console address: .../stories/<public id>[/<language>][/versions/N]
        if segment == "stories" and index + 1 < len(segments) and COMPUTED_ID_SHAPE.match(segments[index + 1]):
            rest = segments[index + 2:]
            form = _console_form(rest)
            console = host is not None and (host.startswith("newsroom.") or "newsroom" in segments[:index]) or "versions" in rest
            if form is not None and (console or not rest):
                return StoryReference(text, CONSOLE_ADDRESS, public_id=segments[index + 1], host=host, language=form[0], version=form[1])
            break
    for index in range(1, len(segments)):   # a public page address: /<type base>/<id>[/<slug>], after an optional base path and language prefix
        if COMPUTED_ID_SHAPE.match(segments[index]) and len(segments) - 1 - index in (0, 1):
            slug = segments[index + 1] if len(segments) - 1 - index == 1 else None
            return StoryReference(text, PUBLIC_ADDRESS, public_id=segments[index], slug=slug, host=host, prefix=tuple(segments[: max(index - 1, 0)]))
    if not segments:
        raise StoryReferenceError(f"The address {text!r} names no Story: it has no path. Pass the Story's public address, its public id (eight hex characters) or its lineage id.",
                                  code="invalid_argument")
    return StoryReference(text, SLUG_ADDRESS, slug=segments[-1], host=host, prefix=tuple(segments[: max(len(segments) - 2, 0)]))


# ------------------------------------------------------------------------------------------------------------------------------ which host is this site's

def _hostname(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    text = value.strip()
    host = urlsplit(text if "://" in text else "https://" + text).hostname
    return _normal_host(host) if host else None


def _with_newsroom_alias(hosts: Iterable[str]) -> set[str]:
    """A site's public host and its newsroom host name one site (``shipped.anth.us`` and ``newsroom.shipped.anth.us``)."""
    found: set[str] = set()
    for host in hosts:
        found.add(host)
        found.add(host[len("newsroom."):] if host.startswith("newsroom.") else "newsroom." + host)
    return found


def own_hosts(staff: Any, environ: Mapping[str, str] | None = None) -> frozenset[str]:
    """The hosts that are this site's: the ones the caller set (the CLI: the site it is signed in to), the hosted function's own environment, and the public
    address in the site's settings. Empty when none is known; an address is then taken at its path, since nothing says it is another site's."""
    environment = os.environ if environ is None else environ
    named = [_hostname(host) for host in getattr(staff, "site_hosts", None) or ()]
    if any(named):   # the caller said which site this is (the CLI: the one it is signed in to); a checkout's settings or environment would name another
        return frozenset(_with_newsroom_alias(host for host in named if host))
    named += [_hostname(environment.get(name)) for name in ("PAPYRUS_SITE_HOST", "PAPYRUS_SITE_ORIGIN", "PAPYRUS_SITE_PUBLIC_URL", "PAPYRUS_CONSOLE_URL")]
    try:
        from .story_public_mapping import site_origin

        named.append(_hostname(site_origin(environment)))
    except Exception:   # noqa: BLE001 - the settings are one more place a host may be named; an unreadable file names none
        pass
    return frozenset(_with_newsroom_alias(host for host in named if host))


def other_site_hosts(staff: Any) -> dict[str, str]:
    """``{host: site name}`` of the other sites the caller knows: on the command line, those it is signed in to. A hosted server knows no other site."""
    if getattr(staff, "through", None) != "cli":
        return {}
    try:
        from .cli_user_auth import load_registry, site_aliases, site_host
    except Exception:   # noqa: BLE001
        return {}
    found: dict[str, str] = {}
    try:
        for config in load_registry():
            name = site_host(config)
            for origin in site_aliases(config.publication):
                found[_normal_host(origin.split("://", 1)[-1])] = name
    except Exception:   # noqa: BLE001 - an unreadable registry names no other site
        pass
    return found


def check_host(reference: StoryReference, staff: Any, environ: Mapping[str, str] | None = None) -> None:
    """Refuse an address that names another site's host. An address with no host (a path) is this site's by definition."""
    if reference.host is None:
        return
    host = _normal_host(reference.host)
    own = own_hosts(staff, environ)
    if not own or host in own:
        return
    mine = sorted(own, key=lambda name: (name.startswith("newsroom."), name))[0]
    other = other_site_hosts(staff).get(host)
    if other:
        raise StoryReferenceError(f"{reference.given!r} is an address on {host}, which is the site {other}, not this one ({mine}). Run the command on that site "
                                  f"(papyrus --site {other} ... on the command line, or that site's connector).", code="invalid_argument", field="story")
    raise StoryReferenceError(f"{reference.given!r} is an address on {host}, which is not this site ({mine}). Use the connector or --site for the site that serves {host}; "
                              f"or pass the Story's public id, the eight hex characters after the type in its address ({reference.public_id or 'none in this address'}).",
                              code="invalid_argument", field="story")


# ------------------------------------------------------------------------------------------------------------------------------ resolving

def _claim(client: Any, public_id: str) -> dict[str, Any] | None:
    from .public_id_claims import CLAIM_MODEL, claim_id

    claim = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
    tenant = getattr(client, "tenant_id", None)
    if claim is not None and tenant and claim.get("tenantId") not in (None, tenant):
        return None   # another tenant's claim is not this tenant's Story
    return claim


def _bare(value: Any) -> str:
    return str(value or "").split("#")[-1]


def _members_by_language(client: Any, group: str) -> dict[str, set[str]]:
    """``{language: {lineage ids}}`` of a language group: one query of the group's partition (the original and every translation, every saved version)."""
    members: dict[str, set[str]] = {}
    for row in client.list_by_index("itemsByLanguageGroup", group):
        language, lineage = row.get("language"), row.get("lineageId")
        if language and lineage:
            members.setdefault(str(language).lower(), set()).add(str(lineage))
    return members


def _language_lineage(client: Any, group: str, original: str, public_id: str, given: str, *, named: str | None, prefix: tuple[str, ...]) -> tuple[str, str | None]:
    """``(lineage id, language)`` of the translation an address names; the original when it names no language. A language segment that matches no member of the group is
    refused, naming the languages the Story has: a translation is never silently swapped for the original."""
    candidate = named
    if candidate is None and prefix and LANGUAGE_TAG.match(prefix[-1]):
        candidate = prefix[-1]
    if candidate is None:
        return original, None
    members = _members_by_language(client, group)
    found = members.get(candidate.lower())
    if found:
        if len(found) > 1:
            raise StoryReferenceError(f"{given!r} names the {candidate} edition of the Story with public id {public_id}, and {len(found)} lineages hold it ({', '.join(sorted(found))}). "
                                      "Pass the lineage id of the one you mean.", code="invalid_argument", field="story")
        return next(iter(found)), candidate
    have = ", ".join(sorted(members)) or "none recorded"
    raise StoryReferenceError(f"The Story with public id {public_id} has no {candidate} edition (it has: {have}); tried the language group of {group}.", field="story")


def _by_public_id(client: Any, reference: StoryReference) -> ResolvedStory:
    from .public_id_claims import original_lineage_of_claim

    assert reference.public_id is not None
    claim = _claim(client, reference.public_id)
    if claim is None:
        raise StoryReferenceError(f"No Story has the public id {reference.public_id} (from {reference.given!r}). Tried: the claim of that public id on this site, "
                                  f"then nothing else, because a lineage id is never eight hex characters. {BACKFILL_NOTE}", field="story")
    group = _bare(claim.get("languageGroupId")) or _bare(claim.get("itemLineageId"))
    original = original_lineage_of_claim(claim) or group
    if not group:
        raise StoryReferenceError(f"The claim of public id {reference.public_id} names no Story; ask an operator to check it.", field="story")
    lineage, language = _language_lineage(client, group, original, reference.public_id, reference.given, named=reference.language, prefix=reference.prefix)
    return ResolvedStory(lineage, reference.public_id, reference.given, reference.kind, language, reference.version)


def _by_slug(client: Any, reference: StoryReference) -> ResolvedStory:
    from .content_item_lifecycle import is_story_item_type
    from .publishing import published_item_id_for
    from .story_public_id import story_public_id

    assert reference.slug is not None
    rows = [row for row in client.list_by_index("itemBySlug", reference.slug) if row.get("lineageId") and is_story_item_type(row.get("type"))]
    lineages = list(dict.fromkeys(str(row["lineageId"]) for row in rows if row.get("versionState") in (None, "current")))
    tenant = getattr(client, "tenant_id", None)
    published: dict[str, dict[str, Any]] = {}
    for lineage in lineages:
        row = client.get_record("PublishedItem", published_item_id_for(lineage))
        if row is not None:
            published[lineage] = row
    if not published:
        raise StoryReferenceError(f"No published Story has the slug {reference.slug!r} (from {reference.given!r}). Tried: the slug index of this site, then the published row of each "
                                  "Story that has the slug. A slug-only address names a Story published before its site switched to id addresses; give the public address "
                                  "(the id in it is eight hex characters) or the lineage id for any other Story.", field="story")
    if len(published) > 1:
        names = ", ".join(f"{lineage} (public id {story_public_id(row, tenant)})" for lineage, row in sorted(published.items()))
        raise StoryReferenceError(f"{reference.given!r} is ambiguous: {len(published)} published Stories have the slug {reference.slug!r}: {names}. Pass one's public id.",
                                  code="invalid_argument", field="story")
    lineage, row = next(iter(published.items()))
    return ResolvedStory(lineage, story_public_id(row, tenant), reference.given, reference.kind, None, reference.version)


def resolve_story_reference(client: Any, reference: StoryReference) -> ResolvedStory:
    """The Story a parsed argument names. Keyed reads only: a claim, a language-group partition, a slug partition."""
    return _by_slug(client, reference) if reference.kind == SLUG_ADDRESS else _by_public_id(client, reference)


# ------------------------------------------------------------------------------------------------------------------------------ the one reader of a command's Story arguments

def story_argument_names(words: str, properties: Mapping[str, Any]) -> list[str]:
    """The arguments of a command that name a Story, by the command's words (``stories show``) and the arguments its schema has. ``lineageId`` is a Story's in the
    ``stories`` group (it is a Reference's in ``references``); ``story`` and ``storyLineageId`` are a Story's wherever they appear; ``--to`` is the second Story of
    ``stories related link`` and ``unlink``."""
    names = [name for name in ("story", "storyLineageId") if name in properties]
    if words.split(" ", 1)[0] == "stories" and "lineageId" in properties:
        names.append("lineageId")
    if words in ("stories related link", "stories related unlink") and "to" in properties:
        names.append("to")
    return names


def resolve_story_arguments(staff: Any, words: str, properties: Mapping[str, Any], arguments: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """``arguments`` with each Story argument that was an address or a public id replaced by its lineage id, and a card for each (``given``, ``form``, ``lineageId``,
    ``publicId``). An argument that is anything else is left exactly as it was, with no read. A console address that names a version also fills ``version``
    when the command has one and the caller gave none."""
    names = story_argument_names(words, properties)
    parsed: dict[str, StoryReference] = {}
    for name in names:
        try:
            reference = parse_story_reference(arguments.get(name))
        except StoryReferenceError as error:
            raise _tool_error(error, name) from None
        if reference is not None:
            parsed[name] = reference
    if not parsed:
        return arguments, []
    client = getattr(staff, "client", None)
    if client is None:
        raise _tool_error(StoryReferenceError("This command cannot read the site, so it cannot look a Story up by its address; pass the lineage id.", code="invalid_argument"), names[0])
    resolved_arguments, cards = dict(arguments), []
    for name, reference in parsed.items():
        try:
            check_host(reference, staff)
            found = resolve_story_reference(client, reference)
        except StoryReferenceError as error:
            raise _tool_error(error, name) from None
        resolved_arguments[name] = found.lineage_id
        if found.version is not None and "version" in properties and resolved_arguments.get("version") is None and name == names[0]:
            resolved_arguments["version"] = found.version
        cards.append(found.card())
    return resolved_arguments, cards


def _tool_error(error: StoryReferenceError, argument: str) -> Exception:
    from .command_runner import InvalidArgument, NotFound

    field_name = error.field or argument
    return InvalidArgument(str(error), field=field_name) if error.code == "invalid_argument" else NotFound(str(error), field=field_name)
