"""Settings the site backend bundles into a function's code at synth (`papyrus_settings.json` at the bundle root).

A plugin's structured settings (JSON from the site's config) live here, not in the function's environment: Lambda caps a function's
environment at 4 KB in all, and a settings blob there pushed content-actions over it (Shipped, Papyrus 6.1.2). The environment keeps
only short names and ids that are known at deploy time. The file is written by `amplify/site-backend.ts` (contentActionsBundledSettings).
"""
from __future__ import annotations

import json
import os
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


ENVIRONMENT_FILE = "papyrus_environment.json"


def load_bundled_environment(environ: dict[str, str] | None = None, root: Path | None = None) -> tuple[str, ...]:
    """Put the variables the deploy bundled (`papyrus_environment.json`) into the process environment, and return their names.

    Lambda caps a function's whole environment at 4 KB, so the site's URL settings, a newsletter's lists and its theme (each of any size) travel in the bundle with
    the names and the text they would have had as environment variables (`amplify/functions/shared/bundled-environment.ts`). A function's entry module calls this once, before
    anything reads them. No file means the function was bundled with none, so nothing is loaded. A variable the environment already holds with other text is an error.
    """
    target = os.environ if environ is None else environ
    path = (root or BUNDLE_ROOT) / ENVIRONMENT_FILE
    if not path.is_file():
        return ()
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not all(isinstance(value, str) for value in document.values()):
        raise ValueError(f"{ENVIRONMENT_FILE} must hold a JSON object of text values.")
    for name, value in document.items():
        if name in target and target[name] != value:
            raise ValueError(f"{name} is set in the environment and in {ENVIRONMENT_FILE} with different text.")
        target[name] = value
    return tuple(document)
