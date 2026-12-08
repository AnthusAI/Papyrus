"""Who counts as newsroom staff. ``admin`` has every editor right.

An admin who is not in the ``editor`` group (a site owner, say) can do everything an editor can, so every editor check
reads :data:`STAFF_GROUPS` through :func:`has_editor_rights` rather than comparing against ``"editor"`` alone. The
TypeScript twin is ``lib/staff-groups.ts``; the standalone Lambdas (proposal-actions, reader-steering) carry a copy of
:func:`claim_groups` and a test keeps the copies in step.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

STAFF_GROUPS = frozenset({"editor", "admin"})
_SEPARATORS = re.compile(r"[\s,]+")
_BRACKETS = "\"'[](){}"


def claim_groups(value: Any) -> list[str]:
    """Groups from a ``cognito:groups`` claim: a list, a JSON list, ``[a b]``, or ``a,b`` as the forwarder happened to send it."""
    if isinstance(value, (list, tuple, set, frozenset)):
        raw = [item for item in value if isinstance(item, str)]
    elif isinstance(value, str):
        raw = _SEPARATORS.split(value)
    else:
        return []
    cleaned = (item.strip().strip(_BRACKETS).strip() for item in raw)
    return [item for item in cleaned if item]


def has_editor_rights(groups: Iterable[Any] | str | None) -> bool:
    """True when any group is ``editor`` or ``admin`` (any case)."""
    return any(group.lower() in STAFF_GROUPS for group in claim_groups(groups))


# --- the site's admin group (PPY-7f1d9e) ------------------------------------------------------------------------------------------------------------
SITE_ADMIN_GROUP = "admin"


def id_token_claims(token: Any) -> dict[str, Any]:
    """The claims of an ID token the caller already verified (a leading ``Bearer `` is allowed), or ``{}`` when it is not a token.

    It reads the payload and checks no signature: the site's authentication service verified the token before it reached this code, and a
    caller of this function uses the claims only to describe who is asking, never to prove it."""
    import base64
    import json

    try:
        text = str(token).strip()
        if text.lower().startswith("bearer "):
            text = text[7:].strip()
        payload = text.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return {}
    return claims if isinstance(claims, dict) else {}


def is_site_admin(claims: Any, tenant: str | None) -> bool:
    """True when the claims put the person in the ``admin`` group. A token whose tenant claims name another tenant is never this site's admin."""
    from .tenant_context import ROLE_CLAIMS

    if not isinstance(claims, dict) or SITE_ADMIN_GROUP not in {group.lower() for group in claim_groups(claims.get("cognito:groups"))}:
        return False
    named = [claims.get(claim) for _, claim in ROLE_CLAIMS if claims.get(claim) not in (None, "")]
    return not tenant or all(value == tenant for value in named)
