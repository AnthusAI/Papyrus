"""Settings the site backend bundles into a function's code at synth (`papyrus_settings.json` at the bundle root).

A plugin's structured settings (JSON from the site's config) live here, not in the function's environment: Lambda caps a function's
environment at 4 KB in all, and a settings blob there pushed content-actions over it (Shipped, Papyrus 6.1.2). The environment keeps
only short names and ids that are known at deploy time. The file is written by `amplify/site-backend.ts` (contentActionsBundledSettings).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

SETTINGS_FILE = "papyrus_settings.json"
# The package is copied to the bundle root (`/var/task/papyrus_content`), so the file sits beside the package directory.
BUNDLE_ROOT = Path(__file__).resolve().parent.parent


def bundled_settings(root: Path | None = None) -> Mapping[str, Any]:
    """The whole bundled settings document, or an empty one when the function was bundled without it."""
    path = (root or BUNDLE_ROOT) / SETTINGS_FILE
    if not path.is_file():
        return {}
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{SETTINGS_FILE} must hold a JSON object.")
    return document


def plugin_settings(name: str, root: Path | None = None) -> Mapping[str, Any] | None:
    """One plugin's bundled settings, or None when the site does not enable the plugin."""
    plugins = bundled_settings(root).get("plugins") or {}
    settings = plugins.get(name)
    return settings if isinstance(settings, dict) else None
