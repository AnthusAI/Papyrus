"""The LinkedIn operations of the ``announcements`` function: the owner connects the page or member the site posts from.

Same shape as X's (``actions.py``): each answers ``{"ok": true, ...}`` or ``{"ok": false, "error": code, "message": plain words}``, editors read and admins change, and no answer holds a secret.
"""
from __future__ import annotations

from typing import Any, Callable

from .linkedin_account import LinkedInAccounts
from .x_account import AnnouncementError

LINKEDIN_READS = {"announcementsLinkedInStatus"}
LINKEDIN_CHANGES = {"announcementsLinkedInSaveApp", "announcementsLinkedInSetAuthor", "announcementsLinkedInSetMode", "announcementsLinkedInBegin", "announcementsLinkedInComplete", "announcementsLinkedInDisconnect"}
LINKEDIN_OPERATIONS = LINKEDIN_READS | LINKEDIN_CHANGES
ADMIN = "admin"
EDITING_GROUPS = {"admin", "editor", "operator"}


def handle_linkedin(operation: str, payload: dict[str, Any], groups: list[str], actor: str, accounts: LinkedInAccounts | None) -> dict[str, Any]:
    try:
        if accounts is None:
            raise AnnouncementError("not_configured", "LinkedIn is not set up on this site's announcements function.")
        allowed = {ADMIN} if operation in LINKEDIN_CHANGES else EDITING_GROUPS
        if not allowed.intersection(groups):
            raise AnnouncementError("forbidden", "Your role cannot do this.")
        return {"ok": True, **_run(operation, payload, actor, accounts)}
    except KeyError as error:
        return {"ok": False, "error": "missing_field", "message": f"The request is missing {error.args[0]}."}
    except AnnouncementError as error:
        return {"ok": False, "error": error.code, "message": error.message}


def _run(operation: str, payload: dict[str, Any], actor: str, accounts: LinkedInAccounts) -> dict[str, Any]:
    table: dict[str, Callable[[], dict[str, Any]]] = {
        "announcementsLinkedInStatus": lambda: {"status": accounts.status()},
        "announcementsLinkedInSaveApp": lambda: {"status": accounts.save_app(payload["clientId"], payload["clientSecret"], actor)},
        "announcementsLinkedInSetAuthor": lambda: {"status": accounts.set_author(payload["authorType"], payload.get("authorId"), actor)},
        "announcementsLinkedInSetMode": lambda: {"status": accounts.set_mode(payload["mode"], actor)},
        "announcementsLinkedInBegin": lambda: accounts.begin(payload["redirectUri"]),
        "announcementsLinkedInComplete": lambda: {"status": accounts.complete(payload["code"], payload["state"], payload["redirectUri"], actor)},
        "announcementsLinkedInDisconnect": lambda: {"status": accounts.disconnect(actor)},
    }
    return table[operation]()
