"""Which sign-in client a request came from: the Python port of ``amplify/functions/shared/curation-caller.ts`` (``classifyCurationCaller``).

The site tells the newsroom's web session from a CLI or MCP session by the app client the token names. Content-actions uses the lane to decide who is recorded
as acting and whether the caller may approve a publish: only a ``newsroom-session`` is a person at the newsroom; a CLI or MCP session may be driven by an agent,
so it cannot approve its own request. The client ids come from the same ``CURATION_*_CLIENT_ID`` variables the TypeScript reads.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .staff_groups import claim_groups

CLI_CLIENT_ID_VARIABLE = "CURATION_CLI_CLIENT_ID"
WEB_CLIENT_ID_VARIABLE = "CURATION_WEB_CLIENT_ID"
MCP_CLIENT_ID_VARIABLE = "CURATION_MCP_CLIENT_ID"
DIRECT_CLIENT_IDS_VARIABLE = "CURATION_DIRECT_CLIENT_IDS"


@dataclass(frozen=True)
class CurationClients:
    web: str | None = None
    cli: str | None = None
    mcp: str | None = None
    direct: tuple[str, ...] = ()


@dataclass(frozen=True)
class CurationCaller:
    """``lane`` is iam, invalid-identity, or one of cli-session, mcp-session, direct-session, newsroom-session, unseparated-session, unreadable-client-session."""
    lane: str
    sub: str = ""
    groups: tuple[str, ...] = field(default_factory=tuple)


def clients_from_environment(environment: Mapping[str, str | None]) -> CurationClients:
    def read(name: str) -> str | None:
        return (environment.get(name) or "").strip() or None

    direct = tuple(entry.strip() for entry in (environment.get(DIRECT_CLIENT_IDS_VARIABLE) or "").split(",") if entry.strip())
    return CurationClients(web=read(WEB_CLIENT_ID_VARIABLE), cli=read(CLI_CLIENT_ID_VARIABLE), mcp=read(MCP_CLIENT_ID_VARIABLE), direct=direct)


def token_client_id(claims: Mapping[str, Any]) -> str | None:
    """Cognito ID tokens name the client in ``aud``; access tokens in ``client_id``."""
    use = claims.get("token_use")
    if use is not None and use not in ("id", "access"):
        return None
    key = "client_id" if use == "access" else "aud" if use == "id" else None
    if key:
        value = claims.get(key)
        return value.strip() if isinstance(value, str) and value.strip() else None
    aud = claims["aud"].strip() if isinstance(claims.get("aud"), str) else ""
    client = claims["client_id"].strip() if isinstance(claims.get("client_id"), str) else ""
    return None if aud and client and aud != client else (aud or client or None)


def classify_caller(identity: Any, environment: Mapping[str, str | None] | CurationClients) -> CurationCaller:
    """The caller's lane from the AppSync identity and the environment (or the already-read clients)."""
    clients = environment if isinstance(environment, CurationClients) else clients_from_environment(environment)
    if not isinstance(identity, Mapping):
        return CurationCaller("invalid-identity")
    claims = identity.get("claims")
    if "claims" not in identity and isinstance(identity.get("userArn"), str) and identity["userArn"].strip() \
            and isinstance(identity.get("accountId"), str) and identity["accountId"].strip():
        return CurationCaller("iam")
    if not isinstance(claims, Mapping):
        return CurationCaller("invalid-identity")
    sub = claims["sub"].strip() if isinstance(claims.get("sub"), str) else ""
    if not sub:
        return CurationCaller("invalid-identity")
    groups = tuple(claim_groups(claims.get("cognito:groups")))

    def lane(name: str) -> CurationCaller:
        return CurationCaller(name, sub, groups)

    client = token_client_id(claims)
    if not client or not clients.web or (clients.mcp is not None and clients.mcp == clients.web):
        return lane("unreadable-client-session")
    if client == clients.web:
        return lane("unseparated-session" if not clients.cli or clients.cli == clients.web else "newsroom-session")
    if clients.cli and clients.mcp and clients.cli == clients.mcp and client == clients.cli:
        return lane("unreadable-client-session")
    if clients.cli and clients.cli != clients.web and client == clients.cli:
        return lane("cli-session")
    if clients.mcp and clients.mcp != clients.web and client == clients.mcp:
        return lane("mcp-session")
    if client in clients.direct:
        return lane("direct-session")
    return lane("unreadable-client-session")
