"""The site's public address, as the deploy knows it.

The stack sets ``PAPYRUS_SITE_ORIGIN`` (the site's configured public host) on every function and build step that starts an agent run: the change feeds, Run now, and
the build's ``sync-schedules``. Each puts it on the wake request as ``siteOrigin``; the procedure runner gives it to the run as ``SITE_ORIGIN`` (``procedure_runner.child_environment``),
which is what a procedure that links to a Story reads (the announce agent, the newsletter assembler). One name, one reader, so no wake leaves a run without the address.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

ENVIRONMENT = "PAPYRUS_SITE_ORIGIN"
_PLAIN_HTTPS_ORIGIN = re.compile(r"https://[A-Za-z0-9.-]+(:[0-9]+)?")


def is_plain_https_origin(value: object) -> bool:
    return isinstance(value, str) and _PLAIN_HTTPS_ORIGIN.fullmatch(value) is not None


def from_environment(environment: Mapping[str, str]) -> str | None:
    """The site's public origin the deploy named, or None when it named none or not a plain https origin (a wake then carries none, and the run says so)."""
    value = (environment.get(ENVIRONMENT) or "").strip()
    return value if is_plain_https_origin(value) else None


URLS_ENVIRONMENT = "SITE_URLS_JSON"


def urls_from_environment(environment: Mapping[str, str]) -> dict[str, Any] | None:
    """The ``urls`` block of the site's projection.json, as the deploy handed it to this function (``SITE_URLS_JSON``; it travels in the bundle, ``bundled_settings.py``), or None when
    the function has none. It goes on the wake request as ``siteUrls`` beside ``siteOrigin``, and the runner gives it to the run as ``SITE_URLS_JSON``, which is what names a Story's page
    (``story_address``) before the page is in the sitemap. A value that is not a JSON object is an error, not a missing setting."""
    text = (environment.get(URLS_ENVIRONMENT) or "").strip()
    if not text:
        return None
    urls = json.loads(text)
    if not isinstance(urls, dict):
        raise ValueError(f"{URLS_ENVIRONMENT} must be the urls object of the site's projection.json")
    return urls
