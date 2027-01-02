"""The reader-facing actions the ``/api/notifications`` routes send, answered by Caducus's public audience.

The routes have already checked that a request came from the site's own pages (``lib/notifications-api.ts``). Subscribers,
consent, suppression and tokens are Caducus's (``caducus.notify.audience``, docs/public-audiences.md in AnthusAI/Caducus);
this module only builds the audience's settings from the site's and hands the event over.
"""

from __future__ import annotations

from typing import Any, Mapping

from caducus.notify.audience import AudienceList, AudienceSettings
from caducus.notify.handlers.public import READER_ACTIONS, dispatch

from .links import SiteLinks
from .preferences import update_preferences
from .settings import Settings

KIND, PRODUCT = "story.published", "papyrus"

__all__ = ["READER_ACTIONS", "audience_settings", "handle"]


def audience_settings(settings: Settings, unsuppress: Any = None) -> AudienceSettings:
    """The site's lists as Caducus's audience settings. Every list is its own choice: a reader may hold any of them (the weekly and the daily together)."""
    return AudienceSettings(
        lists=tuple(
            AudienceList(id=entry["id"], kind=entry.get("kind", KIND), name=entry["name"], description=entry.get("description", ""))
            for entry in settings.lists
        ),
        consent=settings.consent,
        confirm_window_seconds=settings.confirm_window_seconds,
        links=SiteLinks(settings),
        product=PRODUCT,
        site=settings.site_id,
        provider_unsuppress=unsuppress,
    )


def handle(audience: Any, keys: Any, event: Mapping[str, Any]) -> dict[str, Any]:
    """Hand a reader action to Caducus, except the preferences save: joining a list the reader does not hold needs their consent (``preferences.py``)."""
    if event.get("action") == "update_preferences":
        return update_preferences(audience, keys, event)
    return dispatch(audience, event)
