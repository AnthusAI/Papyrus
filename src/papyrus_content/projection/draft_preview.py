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


def render_saved_version(client: Any, row: dict, environ: Mapping[str, str] | None = None, *, s3_client: Any = None) -> dict:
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
    site = with_saved_version(context.source.site_index(), item.summary)
    article = draw(item, site)
    if article is None:
        raise PreviewUnavailable("This site draws no page for this kind of Story.")
    return {"markup": article["markup"], "bodyClass": article["bodyClass"], "stylesheets": [f"{origin}{address}" for address in article["stylesheets"]], "origin": origin}
