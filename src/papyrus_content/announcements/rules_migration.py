"""Moves a site's stored announcement settings from the one rule object to the list of rules (the release that made announcement rules a list).

Before, the settings document held ONE ``rules`` object: ``{minStars, storyTypes, sections, requireReviewedSource}``. Now it holds a list of rules and ``requireReviewedSource`` beside it
(``settings.py``). This is the only code that knows the old shape. After it has run, every reader reads the list and nothing else: a document still in the old shape is refused in words
(``settings.AnnouncementSettings.read``), never read in two ways. Like the other post-deploy migrations (``localize/legacy_flags.py``) a clean run leaves a marker in the site store
(``_papyrus/migrations/announcement-rules.json``) and a later deploy reads the marker and nothing else.

**Nothing becomes newly announceable.** The one rule the old object becomes takes effect at the moment of the migration, and a Story is announced under a rule only if it was published, or
reached the rule's bar, at or after that moment (``eligibility.py``). Every Story that is already published and rated stays as it is: one that was announced is not announced again (the
Announcement's own once-only key stands), and one that never was is not swept up. What the old rule announced from here on, the new rule announces.

The document is the ``AnnouncementSettings`` row (id ``settings``, the JSON in its ``settings`` field), read and written through the data API with the deploy's own access.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Mapping

from .settings import MAX_STARS, QUALITY_FLOOR_STARS, STORY_TYPES, decode_document

MARKER_KEY = "_papyrus/migrations/announcement-rules.json"
GET_SETTINGS = "query GetAnnouncementSettings($id: ID!) { getAnnouncementSettings(id: $id) { id settings } }"
UPDATE_SETTINGS = "mutation UpdateAnnouncementSettings($input: UpdateAnnouncementSettingsInput!) { updateAnnouncementSettings(input: $input) { id } }"


def list_shape(document: Mapping[str, Any], at: str) -> dict[str, Any]:
    """The document with its single ``rules`` object turned into a one-rule list that takes effect at ``at``, and its ``requireReviewedSource`` moved out beside it. A rule that cannot be
    one (no Story types, or a bar outside 3 to 5) becomes no rule at all: nothing is announced until the owner adds one, which is the safe way to be wrong."""
    old = document.get("rules")
    if not isinstance(old, Mapping):
        return dict(document)
    types = [kind for kind in STORY_TYPES if kind in (old.get("storyTypes") or [])]
    stars = old.get("minStars")
    valid = bool(types) and isinstance(stars, int) and not isinstance(stars, bool) and QUALITY_FLOOR_STARS <= stars <= MAX_STARS
    rules = [{"storyTypes": types, "sections": list(old.get("sections") or []), "minStars": stars, "effectiveFrom": at}] if valid else []
    return {**{key: value for key, value in document.items() if key != "rules"}, "rules": rules, "requireReviewedSource": bool(old.get("requireReviewedSource", document.get("requireReviewedSource", False)))}


def migrate(graphql: Callable[[str, dict[str, Any]], dict[str, Any]], *, now: Callable[[], str]) -> dict[str, Any]:
    """Rewrites the stored document when it is in the old shape. Returns what it found: ``no settings`` (a site that never saved any), ``already a list`` or ``moved``."""
    row = (graphql(GET_SETTINGS, {"id": "settings"}) or {}).get("getAnnouncementSettings")
    if not row:
        return {"announcementRules": "no settings"}
    document, depth = decode_document(row["settings"])
    if isinstance(document.get("rules", []), list):
        return {"announcementRules": "already a list"}
    migrated = list_shape(document, now())
    # Written back in the form it was read in, so the reader that reads it next finds the form it already reads.
    stored: Any = migrated
    for _ in range(max(depth, 1)):
        stored = json.dumps(stored)
    graphql(UPDATE_SETTINGS, {"input": {"id": "settings", "settings": stored}})
    return {"announcementRules": "moved", "rules": len(migrated["rules"])}


class RulesMigrationFailed(RuntimeError):
    """The move of a site's announcement rules failed. Names the site and the reason; no marker was written, so the next deploy tries again."""

    def __init__(self, site: str, cause: Exception) -> None:
        super().__init__(f"The announcement rules of {site} were not moved to the list: {type(cause).__name__}: {cause}. Nothing was changed; the next deploy tries again, and until it succeeds "
                         "the announcement settings say they are being moved.")
        self.site = site


def site_name() -> str:
    """The site this deploy is for, from the function's environment."""
    import os

    return os.environ.get("SITE_ID") or os.environ.get("PAPYRUS_SITE_PUBLIC_URL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or "this site"


def ensure_rules_are_a_list(client, store, *, now: Callable[[], str]) -> dict[str, Any]:
    """The deploy's step: move the stored rules to the list shape, once per site. ``client`` is the deploy's data API client (``graphql``); ``store`` is the site store, whose marker says
    the site is done. A failure raises and the next deploy finishes it."""
    if store.get(MARKER_KEY) is not None:
        return {"announcementRules": "already moved"}
    try:
        summary = migrate(client.graphql, now=now)
    except Exception as error:   # noqa: BLE001 - the deploy needs the site and the reason, whatever failed
        raise RulesMigrationFailed(site_name(), error) from error
    store.put(MARKER_KEY, json.dumps({**summary, "at": now()}).encode("utf-8"))
    return summary
