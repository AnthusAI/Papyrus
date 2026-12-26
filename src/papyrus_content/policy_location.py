"""Where a runner finds a site's agent policy (PPY-c8175e): the site's tenant id and its bucket.

A top-level module with no dependencies, because the monitoring router's package holds top-level modules only and the router copies this
onto every runner request it sends.
"""
from __future__ import annotations

import re

S3_BUCKET = re.compile(r"^[a-z0-9][a-z0-9.-]{2,62}$")


def policy_location(publication: dict) -> dict[str, str]:
    """The ``tenantId``, ``policyOwner`` and ``siteBucket`` of a router publication that name where its site policy is; what it does not name is left out.

    A site with a tenant keeps its policy under that tenant. A dedicated site with none has one owner, so it names itself as the ``policyOwner`` and its runs write no
    ``tenantId`` (its own readers list only rows without one)."""
    return {key: publication[key] for key in ("tenantId", "policyOwner", "siteBucket") if publication.get(key)}


def policy_owner_of(request: dict) -> str | None:
    """The key the site's agent policy is stored under for a wake: its tenant, else the owner the untenanted site names."""
    return request.get("tenantId") or request.get("policyOwner") or None
