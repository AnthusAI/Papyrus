"""The ``sites list`` and ``today`` commands of the papyrus grammar (PPY-ad528a, PPY-50ce3b).

``StaffNavigation`` is mixed into ``command_runner.StaffReads``, so the hosted ``papyrus`` tool and the papyrus CLI run the same handlers. Both are reached by their words, on the papyrus tools and the CLI.

``sites list`` answers from what the caller already holds and nothing on the server. A hosted server is bound to one site, so it lists that one. The
CLI lists the sites the person has signed in to. The role shown is read from an already-trusted token: it describes the person's access and never
grants any, because the site checks the real token on every request.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any, Mapping

#: The roles a site gives a person, highest first.
ROLE_ORDER = ("admin", "editor", "curator", "member")


#: How many Needs attention items Today shows when the caller does not say.
ATTENTION_PAGE = 10


@dataclass(frozen=True)
class SiteEntry:
    id: str
    name: str
    domain: str
    role: str | None
    default: bool
    signed_in: bool = True

    def card(self) -> dict:
        return {"id": self.id, "name": self.name, "domain": self.domain, "role": self.role, "default": self.default, "signedIn": self.signed_in}


def jwt_claims(token: str) -> dict:
    """The claims of an already-trusted token (``Bearer `` stripped), or ``{}`` when it is not a token. It describes a role and never authorizes."""
    try:
        text = token.strip()
        if text.lower().startswith("bearer "):
            text = text[7:].strip()
        payload = text.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (AttributeError, IndexError, ValueError):
        return {}
    return claims if isinstance(claims, dict) else {}


def role_from_claims(claims: Mapping[str, Any], tenant: str | None) -> str | None:
    """The highest role the claims give. For a tenant, the roles in its ``papyrus_tenant_*`` claims when they name that tenant; with no tenant, or claims
    that name none, the first of ``ROLE_ORDER`` among the Cognito groups."""
    from .staff_groups import claim_groups
    from .tenant_context import TenantContextRefusal, _claimed

    if tenant:
        try:
            claimed, roles = _claimed(claims)
        except TenantContextRefusal:
            return None
        if claimed is not None:
            return roles[0] if roles and claimed == tenant else None
    groups = {group.lower() for group in claim_groups(claims.get("cognito:groups"))}
    return next((role for role in ROLE_ORDER if role in groups), None)


def _normal(name: str) -> str:
    return name.strip().lower().rstrip(".")


def site_entry_for_server(environ: Mapping[str, str], id_token: str, tenant: str | None) -> SiteEntry:
    """The one site a hosted server serves: its id is the tenant, else its host, else its site id."""
    domain = _normal(environ.get("PAPYRUS_SITE_HOST", ""))
    identifier = tenant or domain or environ.get("PAPYRUS_SITE_ID", "").strip()
    name = environ.get("PAPYRUS_PUBLICATION_NAME", "").strip() or domain or identifier
    return SiteEntry(identifier, name, domain, role_from_claims(jwt_claims(id_token), tenant), True)


def server_site_names(entry: SiteEntry, environ: Mapping[str, str]) -> frozenset[str]:
    """The names ``--site`` may use on a hosted server: the site's id and its host, and its configured site id."""
    return frozenset(_normal(name) for name in (entry.id, entry.domain, environ.get("PAPYRUS_SITE_ID", "")) if name and name.strip())


def cli_site_entries() -> list[SiteEntry]:
    """The sites this person has signed in to, with the role each token carries and the one a command with no ``--site`` would use."""
    from . import site_document, site_selection
    from .cli_user_auth import AuthError, SiteRequired, load_registry, session_for, site_host

    try:
        chosen = site_selection.choose()
    except (SiteRequired, AuthError):
        chosen = None
    entries = []
    for config in load_registry():
        host = site_host(config)
        try:
            tenant = site_document.for_site(config.publication).get("tenant_id") or None
        except Exception:
            tenant = None
        role, signed_in = None, True
        try:
            session = session_for(config)
            if session.status().get("signed_in"):
                headers = session.headers(config.graphql_endpoint)
                token = next((value for key, value in headers.items() if key.lower() == "authorization"), "")
                role = role_from_claims(jwt_claims(token), tenant)
            else:
                signed_in = False
        except (AuthError, ValueError):
            signed_in = False
        entries.append(SiteEntry(tenant or host, host, host, role, chosen is not None and chosen.config.publication == config.publication, signed_in))
    return entries


def page_attention(overview: dict, limit: int | None, token: str | None) -> dict:
    """One page of Needs attention. A site can have hundreds of unacknowledged items, so Today carries the first ``ATTENTION_PAGE`` (the order Needs attention
    already has: unknown outcomes, failures, overdue records, then flags), ``attentionCount`` says how many there are, and ``attentionNextToken`` (the offset of the
    next item) is present while more remain. The token and ``--attention-limit`` page through the rest, as ``--next-token`` does for the list commands."""
    from .command_runner import InvalidArgument

    try:
        start = int(token) if token is not None else 0
    except ValueError:
        start = -1
    if start < 0:
        raise InvalidArgument("--attention-next-token is the value Today printed as attentionNextToken.")
    items = overview["attention"]
    stop = start + (limit or ATTENTION_PAGE)
    page = {**overview, "attention": items[start:stop], "attentionCount": len(items)}
    return {**page, "attentionNextToken": str(stop)} if stop < len(items) else page


class StaffNavigation:
    """Where a person is and what needs them: the handlers of ``sites list`` and ``today``."""

    sites: tuple[SiteEntry, ...] = ()

    def sites_list(self, principal) -> dict:
        return {"sites": [site.card() for site in self.sites], "count": len(self.sites)}

    def today(self, principal, *, day: str | None = None, timeZone: str | None = None, runs: bool = False, attentionLimit: int | None = None,
              attentionNextToken: str | None = None) -> dict:
        from .command_runner import InvalidArgument, ToolForbidden, Unavailable
        from .operator_errors import GraphQLRequestError
        from .today import OVERVIEW_QUERY

        try:
            data = self.client.graphql(OVERVIEW_QUERY, {"day": day, "timeZone": timeZone})
        except GraphQLRequestError as error:
            text = str(error).lower()
            if error.status_code in (401, 403) or any(word in text for word in ("unauthorized", "not authorized", "forbidden")):
                raise ToolForbidden("Today is for editors and admins.") from None
            raise
        raw = data.get("todayOverview")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = None
        if not isinstance(raw, dict):
            raise Unavailable("Today is unavailable for this site right now.")
        if raw.get("error") == "forbidden":
            raise ToolForbidden("Today is for editors and admins.")
        if raw.get("error") == "bad_request":
            raise InvalidArgument(raw.get("message") or "Give --day as YYYY-MM-DD and --time-zone as a zone name.")
        if raw.get("error") or raw.get("state") != "ready":
            raise Unavailable("Today is unavailable for this site right now.")
        raw = page_attention(raw, attentionLimit, attentionNextToken)
        if runs:
            return raw
        return {**raw, "rows": [{key: value for key, value in group.items() if key != "runs"} for group in raw["rows"]]}
