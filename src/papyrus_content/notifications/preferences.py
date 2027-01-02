"""The reader's preferences page: every list is its own choice; joining a list the reader does not hold asks for consent (PPY-2f9b22).

A reader may hold any of a site's lists, the weekly and the daily together (Ryan, 2026-12-14). Turning lists off, or saving the ones already held, is a plain save
(``PublicAudience.update_preferences``). Joining a list the reader does not hold is not a preference: it needs the double opt-in the subscribe form has. The page asks
Caducus for a confirmation of the reader's own address, with the site's consent wording it showed, and the list begins only when the reader presses the link. Whatever
else the same save changed is saved.

* **One exception, kept from before.** A reader suppressed for a bounce or a complaint is sent no confirmation (Caducus ignores a signup for that address), so their own choice on
  their manage page still lifts the suppression, as it did.
* **Nothing enrols a reader.** A list added to the site's settings has no members until readers choose it, and no migration or new feature calls anything here.

``consent_by_list`` reads the consent evidence (wording, time, form) a reader's confirmations stored, grouped by the lists each one covers.
"""
from __future__ import annotations

import time
from typing import Any, Mapping

from caducus.notify.audience import AudienceKeys, PublicAudience, SubscribeRequest
from caducus.notify.audience import tokens

Answer = dict[str, Any]

#: Suppressions the reader's own opt-in on their manage page lifts without a confirmation, because Caducus sends none to such an address.
LIFTED_BY_OPT_IN = frozenset({"bounce", "complaint"})


def _answer(status_code: int, **body: Any) -> Answer:
    return {"statusCode": status_code, "body": body}


def update_preferences(audience: PublicAudience, keys: AudienceKeys, event: Mapping[str, Any]) -> Answer:
    """Save a reader's choice. ``event`` is ``update_preferences`` as the route sends it: ``token``, ``lists`` and, for a list the reader is joining, the ``consent``
    wording the page showed with ``formId``, ``page``, ``origin``, ``ip`` and ``userAgent`` as evidence (the subscribe form's fields)."""
    token = event.get("token")
    state = audience.preferences_state(token)
    if state["statusCode"] != 200:
        return state
    requested = event.get("lists")
    known = {entry.id for entry in audience.settings.lists}
    chosen = [list_id for list_id in dict.fromkeys(requested if isinstance(requested, list) else []) if list_id in known]
    held = {view["id"] for view in state["body"]["lists"] if view["subscribed"]}
    joining = [list_id for list_id in chosen if list_id not in held]
    claims = tokens.verify(keys.token, token, "manage", time.time())
    # A bounce or a complaint suppresses the address, and Caducus ignores a signup for it, so no confirmation could reach them: their own opt-in on their
    # manage page is what lifts it (their consent was never withdrawn through us). Everything else that joins a list asks.
    if not joining or audience.suppression(claims.key) in LIFTED_BY_OPT_IN:
        return audience.update_preferences(token, chosen)
    address = audience.address_of(claims.key)
    if address is None:
        return _answer(400, status="invalid")
    asked = audience.subscribe(
        SubscribeRequest(
            address=address, lists=joining, consent=event.get("consent"), form_id=event.get("formId", ""), page=event.get("page", ""),
            origin=event.get("origin", ""), ip=event.get("ip", ""), user_agent=event.get("userAgent", ""),
        )
    )
    if asked["statusCode"] != 202:
        return asked
    kept = [list_id for list_id in chosen if list_id not in joining]
    saved = sorted(held)
    if kept:
        answer = audience.update_preferences(token, kept)
        if answer["statusCode"] != 200:
            return answer
        saved = kept
    return _answer(202, status="check_email", lists=saved, confirming=joining)


def consent_by_list(audience: PublicAudience, address: str) -> dict[str, list[dict[str, Any]]]:
    """The consent evidence one address has stored, grouped by list, oldest first: each record's ``wording``, ``confirmedAt``, ``formId``, ``source`` and the ``lists`` it covered.

    An admin read (Caducus's export); no public route sends it. A record that covers two lists appears under each."""
    exported = audience.export(address)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in sorted(exported.get("body", {}).get("consent", []), key=lambda row: row.get("confirmedAt", "")):
        for list_id in dict.fromkeys(record.get("lists", [])):
            grouped.setdefault(list_id, []).append(record)
    return grouped
