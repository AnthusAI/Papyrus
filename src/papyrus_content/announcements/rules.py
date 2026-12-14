"""The settings as the announcement pipeline reads them: one flat view over the settings document (``settings.py``) and the X connection (``x_account.py``).

``settings.py`` owns the document and every rule about what may be saved; ``x_account.py`` owns the connection and the tokens. This module only reads them together,
so the engine, the budget and the guard never learn the document's nesting, and never keep a second copy of anything.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from .x_account import CONNECTED

OFF, DRY_RUN, ON = "off", "dry_run", "on"
MODE_LABELS = {OFF: "Off", DRY_RUN: "Dry run", ON: "On"}
PAUSE_BUDGET = "budget"
SYSTEM = "system"


class SettingsIncomplete(ValueError):
    """The settings lack something announcing needs (named in the message)."""


def money(value: Any) -> Decimal | None:
    """A non-negative amount of US dollars, or None when ``value`` is not one."""
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value).strip().lstrip("$"))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def rule_list(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The document's rules as the list they are, each with the time it took effect. A document that is not in this shape (a rule object from before the list, a rule with no
    ``effectiveFrom``) is refused in words: there is no second reading, the deploy's migration (``rules_migration.py``) is what changes old documents."""
    rules = document.get("rules", [])
    if not isinstance(rules, list):
        raise SettingsIncomplete("The announcement rules are still the old single rule: this site's deploy has not moved them to the list yet.")
    for number, rule in enumerate(rules, 1):
        if not isinstance(rule, Mapping) or not rule.get("effectiveFrom") or not rule.get("storyTypes") or rule.get("minStars") is None:
            raise SettingsIncomplete(f"Rule {number} of the announcement rules is missing its Story types, its bar or the time it took effect.")
    return [dict(rule) for rule in rules]


def view(document: Mapping[str, Any], connection: Mapping[str, Any]) -> dict[str, Any]:
    """The flat view: mode, the rules (a list; each with Story types, sections, bar and effective-from time), the connected account, budget, cycle day, prices and the pause."""
    from .settings import RETIRED_SETTINGS

    kept = sorted(name for name in RETIRED_SETTINGS if name in document)
    if kept:
        raise SettingsIncomplete(f"The announcement settings still carry {', '.join(kept)}, which no longer exists. {RETIRED_SETTINGS[kept[0]]} The site's next deploy rewrites the stored settings without it; nobody needs to save them.")
    pause = document.get("pause") or {}
    return {
        "mode": document.get("mode", OFF), "rules": rule_list(document),
        "requireNativeImage": bool(document.get("requireNativeImage")),
        "accountId": connection.get("accountId"), "accountHandle": connection.get("handle"), "connected": connection.get("connection") == CONNECTED,
        "connectionStatus": connection.get("connection"), "budget": document.get("budget"), "billingCycleDay": document.get("billingCycleDay"),
        "prices": document.get("prices") or {}, "labelConfirmed": bool(document.get("labelConfirmed")),
        "spacing": dict(document.get("spacing") or {}),
        "paused": bool(pause.get("paused")), "pausedBy": pause.get("by"), "pausedAt": pause.get("at"), "pauseReason": pause.get("detail"), "pauseKind": pause.get("reason"),
    }


def price(settings: Mapping[str, Any], name: str) -> Decimal:
    value = money((settings.get("prices") or {}).get(name))
    if value is None:
        raise SettingsIncomplete(f"The site has no price for {name}.")
    return value


def post_price(settings: Mapping[str, Any]) -> Decimal:
    """Announcements always carry a link, so a post costs the link price."""
    return price(settings, "createPostWithUrl")
