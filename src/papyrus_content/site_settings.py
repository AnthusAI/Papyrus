"""Where a run finds the site's own settings (its ``projection.json``): one lookup for the checks that need them (PPY-4b669e).

A run reads the settings from the first place that has them, in this order, and from nowhere else:

1. an explicit web directory (a command's ``--static``);
2. the web directory ``PAPYRUS_SITE_STATIC_DIR`` names;
3. ``web/projection.json`` in the working directory: a CLI run from the site's checkout;
4. ``site_static/projection.json`` beside the ``papyrus_content`` package: the copy the deploy bundles into a hosted function
   (``amplify/mcp-tools/resource.ts``). It is a file in the bundle, never an environment variable (Lambda caps the environment at 4 KB).

Nothing is guessed: when none has a ``projection.json`` the answer is ``None``, and the check says it could not read the settings.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

from .bundled_settings import BUNDLE_ROOT

SITE_STATIC_DIRECTORY_ENV = "PAPYRUS_SITE_STATIC_DIR"
SETTINGS_FILE = "projection.json"
#: The directory of the bundle that holds the site's ``projection.json`` (``siteFiles`` in ``amplify/mcp-tools/resource.ts``).
BUNDLED_SITE_DIRECTORY = "site_static"


def site_static_directory(static: Path | str | None = None, environ: Mapping[str, str] | None = None, *, cwd: Path | None = None,
                          bundle_root: Path | None = None) -> Path | None:
    """The web directory whose ``projection.json`` describes the site, or None when no place in the order above has one."""
    if static:
        return Path(static)
    environment = os.environ if environ is None else environ
    configured = (environment.get(SITE_STATIC_DIRECTORY_ENV) or "").strip()
    if configured:
        return Path(configured)
    for candidate in ((cwd or Path.cwd()) / "web", (bundle_root or BUNDLE_ROOT) / BUNDLED_SITE_DIRECTORY):
        if (candidate / SETTINGS_FILE).is_file():
            return candidate
    return None


def site_urls_for_checks(environ: Mapping[str, str] | None = None) -> dict:
    """The site's ``urls`` block from the ``projection.json`` ``site_static_directory`` finds; empty when none is found."""
    import json

    directory = site_static_directory(None, environ)
    path = directory / SETTINGS_FILE if directory is not None else None
    if path is None or not path.is_file():
        return {}
    urls = json.loads(path.read_text(encoding="utf-8")).get("urls")
    return dict(urls) if isinstance(urls, dict) else {}
