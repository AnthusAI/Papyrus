"""Private IAM-invoked grant operations; browser identity is established by the CMS."""
import json
import os

import boto3

from grants import Grants, InvalidGrant
from store import DynamoGrantStore

# Bearer values, codes and verifiers are fixed-shape and short; client and redirect identifiers are URLs. Oversized fields
# are refused before any storage or key-management call. The principal carries upstream JWTs, so it gets a larger bound.
MAX_FIELD = 2048
MAX_PRINCIPAL = 32768


def handler(event, _context):
    origin = os.environ["MCP_ORIGIN"]
    store = DynamoGrantStore(boto3.client("dynamodb"), boto3.client("kms"), os.environ["MCP_GRANT_TABLE"],
                             os.environ["MCP_KMS_KEY"], origin)
    grants = Grants(store, origin)
    if not isinstance(event, dict):
        return {"error": "invalid_request"}
    operation = event.get("operation")
    fields = {
        "verify": ("token", "resource"),
        "exchange": ("code", "client", "redirect", "resource", "verifier"),
        "refresh": ("token", "client", "resource"),
        "revoke": ("token", "client"),
        "list": ("kind", "subject"),
        "disconnect": ("kind", "subject", "grant"),
        "issue": ("client", "redirect", "resource", "challenge", "principal", "upstream_expiry", "transaction_id"),
    }
    if not isinstance(operation, str) or operation not in fields or any(key not in event for key in fields[operation]):
        return {"error": "invalid_request"}
    for key in fields[operation]:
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
    except InvalidGrant:
        return {"error": "invalid_request"} if operation in ("list", "disconnect") else {"error": "invalid_grant"}
    except ValueError as error:
        if operation == "list" and str(error) == "Invalid cursor":
            return {"error": "invalid_request"}
        raise
    return {"error": "invalid_request"}
