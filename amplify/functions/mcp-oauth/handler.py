"""Private IAM-invoked grant operations; browser identity is established by the CMS."""
import json
import os
import time

import boto3

from grants import Grants, InvalidClient, InvalidGrant, NotPermitted, SignInRefused
from staff_provider import StaffProvider, fetch_jwks
from staff_upstream import CognitoDirectory, StaffUpstream
from store import DynamoGrantStore

# Bearer values, codes and verifiers are fixed-shape and short; client and redirect identifiers are URLs. Oversized fields
# are refused before any storage or key-management call. The principal carries upstream JWTs, so it gets a larger bound.
MAX_FIELD = 2048
MAX_PRINCIPAL = 32768


AUDIT_FIELDS = ("stage", "outcome", "grant", "kind", "expires", "reason")


def audit_line(event: dict) -> None:
    """One JSON line per grant decision in the function log. Only the whitelisted fields are written: the stage, the outcome, the one-way
    grant identifier the service computes, for an issue the grant kind and expiry time, and for a refusal a fixed reason label. Never a token, code, verifier or credential."""
    print(json.dumps({"event": "papyrus_mcp_grant", **{key: event[key] for key in AUDIT_FIELDS if key in event}}, sort_keys=True, separators=(",", ":")))


_JWKS: dict[str, tuple[float, dict]] = {}


def _jwks(issuer: str):
    """The pool's signing keys, cached for an hour; an unknown key id after that is simply refused."""
    cached = _JWKS.get(issuer)
    if cached is None or time.time() - cached[0] > 3600:
        cached = _JWKS[issuer] = (time.time(), dict(fetch_jwks(issuer)))
    return cached[1]


def staff_upstream():
    """The staff provider, only when the site opted in. Partial or mismatched settings raise: the staff lane stays closed, never half open."""
    if not any(key.startswith("MCP_STAFF_") for key in os.environ):
        return None
    provider = StaffProvider.from_environment(os.environ)   # raises ProviderConfigError on partial settings
    return StaffUpstream(provider, jwks=_jwks, directory=CognitoDirectory(boto3.client("cognito-idp", region_name=provider.region), provider.user_pool_id))


# The operations that reach the staff provider: renewing or checking a staff grant, and redeeming the provider's code, which pending_approve does
# for the renewable staff sign-in (Grants.pending_approve calls issue_staff_code). Without the provider an approval is refused as if expired.
STAFF_OPERATIONS = ("verify", "refresh", "revoke", "issue_staff", "pending_approve")


def handler(event, _context):
    origin = os.environ["MCP_ORIGIN"]
    store = DynamoGrantStore(boto3.client("dynamodb"), boto3.client("kms"), os.environ["MCP_GRANT_TABLE"],
                             os.environ["MCP_KMS_KEY"], origin)
    if not isinstance(event, dict):
        return {"error": "invalid_request"}
    operation = event.get("operation")
    grants = Grants(store, origin, audit=audit_line, staff=staff_upstream() if operation in STAFF_OPERATIONS else None)
    fields = {
        "verify": ("token", "resource"),
        "exchange": ("code", "client", "redirect", "resource", "verifier"),
        "refresh": ("token", "client", "resource"),
        "revoke": ("token", "client"),
        "list": ("kind", "subject"),
        "disconnect": ("kind", "subject", "grant"),
        "issue_staff": ("client", "redirect", "resource", "challenge", "transaction_id", "upstream_code", "upstream_verifier", "nonce"),
        "issue": ("client", "redirect", "resource", "challenge", "principal", "upstream_expiry", "transaction_id"),
        "pending_create": ("client", "redirect", "resource", "challenge", "host_state", "client_name"),
        "pending_read": ("handle",),
        "pending_provider_start": ("handle",),
        "pending_provider_complete": ("handle", "provider_state", "upstream_code"),
        "pending_approve": ("handle", "kind"),
        "pending_deny": ("handle",),
    }
    # Fields a caller may add; each is checked with the same type and size rules as the required ones.
    optional = {"pending_approve": ("principal", "upstream_expiry")}
    if not isinstance(operation, str) or operation not in fields or any(key not in event for key in fields[operation]):
        return {"error": "invalid_request"}
    for key in (*fields[operation], *(k for k in optional.get(operation, ()) if k in event)):
        expected = dict if key == "principal" else int if key == "upstream_expiry" else str
        if not isinstance(event[key], expected) or isinstance(event[key], bool):
            return {"error": "invalid_request"}
        size = len(json.dumps(event[key])) if key == "principal" else len(event[key]) if expected is str else 0
        if size > (MAX_PRINCIPAL if key == "principal" else MAX_FIELD):
            return {"error": "invalid_request"}
    if operation == "list" and "cursor" in event and (not isinstance(event["cursor"], str) or len(event["cursor"]) > MAX_FIELD):
        return {"error": "invalid_request"}
    try:
        if operation == "list":
            return grants.list_owned(event["kind"], event["subject"], event.get("cursor"))
        if operation == "disconnect":
            return {"disconnected": True} if grants.disconnect(event["kind"], event["subject"], event["grant"]) else {"error": "not_found"}
        if operation == "verify":
            return {"principal": grants.verify(event["token"], resource=event["resource"])}
        if operation == "exchange":
            return grants.exchange(event["code"], client=event["client"], redirect=event["redirect"],
                                   resource=event["resource"], verifier=event["verifier"])
        if operation == "refresh":
            return grants.refresh(event["token"], client=event["client"], resource=event["resource"])
        if operation == "revoke":
            grants.revoke(event["token"], client=event["client"])
            return {}
        # The caller must derive principal, client registration, redirect and expiry from trusted server-side
        # state, never copy these fields from an unauthenticated browser request.
        if operation == "issue":
            return {"code": grants.issue_code(client=event["client"], redirect=event["redirect"],
                    resource=event["resource"], challenge=event["challenge"], principal=event["principal"],
                    upstream_expiry=event["upstream_expiry"], transaction_id=event["transaction_id"])}
        if operation == "issue_staff":
            return {"code": grants.issue_staff_code(client=event["client"], redirect=event["redirect"], resource=event["resource"],
                    challenge=event["challenge"], transaction_id=event["transaction_id"], upstream_code=event["upstream_code"],
                    upstream_verifier=event["upstream_verifier"], nonce=event["nonce"])}
        if operation == "pending_create":
            return grants.pending_create(client=event["client"], redirect=event["redirect"], resource=event["resource"],
                                         challenge=event["challenge"], host_state=event["host_state"],
                                         client_name=event["client_name"])
        if operation == "pending_read":
            return grants.pending_read(event["handle"])
        if operation == "pending_provider_start":
            return grants.pending_provider_start(event["handle"])
        if operation == "pending_provider_complete":
            return grants.pending_provider_complete(event["handle"], event["provider_state"], event["upstream_code"])
        if operation == "pending_approve":
            return grants.pending_approve(event["handle"], kind=event["kind"], principal=event.get("principal"),
                                          upstream_expiry=event.get("upstream_expiry"))
        if operation == "pending_deny":
            return grants.pending_deny(event["handle"])
    except InvalidClient:
        return {"error": "invalid_client"}
    except SignInRefused:
        return {"error": "sign_in_refused"} if operation == "pending_approve" else {"error": "invalid_grant"}
    except NotPermitted:
        return {"error": "not_permitted"} if operation == "pending_approve" else {"error": "invalid_grant"}
    except InvalidGrant:
        return {"error": "invalid_request"} if operation in ("list", "disconnect") else {"error": "invalid_grant"}
    except ValueError as error:
        if operation == "list" and str(error) == "Invalid cursor":
            return {"error": "invalid_request"}
        raise
    return {"error": "invalid_request"}
