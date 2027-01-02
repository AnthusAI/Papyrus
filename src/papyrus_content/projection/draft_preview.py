"""Draw one saved version of a Story as its article, the way the site's projector draws the public page, and write nothing (PPY-42cd42).

The projector's single-Story build (``item_article`` on the standard projector) is the one the publish path renders its page from, so a draft is drawn with the
same templates, hooks and stylesheets. This module only chooses what to draw (a saved version, published or not) and what to draw it against (the published
site with that version in the place of the Story's published one), over a store that refuses writes, with no projection lease.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from .runtime import PUBLIC_URL_ENV, read_context_from_environment
from .source import with_saved_version


class PreviewUnavailable(ValueError):
    """This site cannot draw a preview, and says why in a sentence an agent can read."""


def render_saved_version(client: Any, row: dict, environ: Mapping[str, str] | None = None, *, s3_client: Any = None, bounded: bool = False) -> dict:
    """The article of the saved version ``row`` (an Item row): ``{"markup", "bodyClass", "stylesheets", "origin"}``. The stylesheets are absolute addresses on the site's public origin."""
    environment = os.environ if environ is None else environ
    origin = (environment.get(PUBLIC_URL_ENV) or "").strip().rstrip("/")
    if not origin:
        raise PreviewUnavailable("This site has no public address set, so the preview cannot load its stylesheets.")
    context = read_context_from_environment(client, environment, s3_client=s3_client)
    draw = getattr(context.projector, "item_article", None)
    if draw is None:
        raise PreviewUnavailable("This site's projector cannot draw a single Story as an article.")
    item = context.source.saved_version_item(row)
    if bounded:
        from .pending_context import pending_article_context

        site = pending_article_context(context.source, client, item, origin, environment.get("PAPYRUS_GRAPHQL_ENDPOINT", "").rstrip("/"))
    else:
        site = with_saved_version(context.source.site_index(), item.summary)
    article = draw(item, site)
    if article is None:
        raise PreviewUnavailable("This site draws no page for this kind of Story.")
    return {"markup": article["markup"], "bodyClass": article["bodyClass"], "stylesheets": [f"{origin}{address}" for address in article["stylesheets"]], "origin": origin}


def preview_link(client: Any, row: dict, environ: Mapping[str, str] | None = None, *, s3_client: Any = None) -> dict:
    """Where an editor shares a Story before it is published (PPY-afcd94): ``{"state", "url", "note"}``. ``state`` is ``draft-preview`` (the address is served now:
    drawn as it would publish, a DRAFT across it, noindex), ``published`` (the Story is live: ``url`` is its public address, there is nothing to preview) or
    ``unavailable`` (no address: the site addresses Stories by slug, or this Story is spiked, retired or a kind with no page; ``note`` says which).
    The address is the Story's id address, the one that becomes the live page when it publishes. Reads only."""
    from ..publishing import published_item_id_for

    environment = os.environ if environ is None else environ
    origin = (environment.get(PUBLIC_URL_ENV) or "").strip().rstrip("/")
    if not origin:
        raise PreviewUnavailable("This site has no public address set, so a preview link cannot be made.")
    context = read_context_from_environment(client, environment, s3_client=s3_client)
    projector = context.projector
    lineage = row.get("lineageId") or row["id"]
    item = context.source.saved_version_item(row)
    paths = getattr(projector, "item_page_paths", lambda _summary: [])(item.summary)
    address = origin + projector.policy.url_for_key(paths[0]) if paths else None
    if client.get_record("PublishedItem", published_item_id_for(lineage)) is not None:
        return {"state": "published", "url": address, "note": "This Story is published, so its public address is the live page. For a private review of a saved pending revision, use stories preview link --version N."}
    if not getattr(projector, "draft_previews_on", False):
        return {"state": "unavailable", "url": None, "note": "This site addresses Stories by slug, which has no stable address for a draft, so there is no public preview. Read the draft with stories preview show."}
    if address is None or context.source.draft_item(row["id"]) is None:
        return {"state": "unavailable", "url": None, "note": "This Story has no preview page: it is spiked or retired, or is a kind the site draws no page for."}
    return {"state": "draft-preview", "url": address,
            "note": "Anyone with this address can read the draft; it is marked DRAFT and is never indexed, listed or announced. Publishing the Story makes the same address the live page."}
