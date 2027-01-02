"""AppSync entry for the notifications plugin's newsroom operation (``notificationsTestSend``).

An Amplify custom operation needs an Amplify-defined function and the plugin's functions live in the plugin stack, so this thin function (``amplify/plugins/notifications/ops``) forwards
the operation to the plugin's email function (which holds the settings, the postal address parameters and the SES rights) with the verified identity: username, sub, groups, and the
email claim with whether the provider verified it. The input is passed unchanged; the email function checks the groups again.
"""
from __future__ import annotations

import json
import os
from typing import Any, Mapping

FIELD_ACTIONS = {"notificationsTestSend": "test_send"}


def forwarded_identity(identity: Mapping[str, Any] | None) -> dict[str, Any]:
    identity = identity or {}
    claims = identity.get("claims") if isinstance(identity.get("claims"), dict) else {}
    groups = identity.get("groups") if isinstance(identity.get("groups"), list) else claims.get("cognito:groups")
    return {
        "username": identity.get("username"),
        "sub": identity.get("sub"),
        "groups": [group for group in groups if isinstance(group, str)] if isinstance(groups, list) else [],
        "email": claims.get("email") if isinstance(claims.get("email"), str) else None,
        "emailVerified": claims.get("email_verified") in (True, "true", "True"),
    }


def sender_failure_answer(result: Any) -> dict[str, Any]:
    """The sending function exists but crashed: say so, with the kind of error it raised, so a broken release is not mistaken for a site that has no sender."""
    kind = result.get("errorType") if isinstance(result, dict) and isinstance(result.get("errorType"), str) else "an error"
    return {"ok": False, "error": "sender_failed", "message": f"The site's sending function failed ({kind}) before it could answer. The sender is installed but broken: look at that function's logs, not at the site's plugins."}


def handle(event: Mapping[str, Any], *, client: Any = None, environment: Mapping[str, str] = os.environ) -> Any:
    field = event.get("fieldName") or (event.get("info") or {}).get("fieldName")
    action = FIELD_ACTIONS.get(field) if isinstance(field, str) else None
    if action is None:
        return {"ok": False, "error": "unknown_operation"}
    payload = {"action": action, "input": (event.get("arguments") or {}).get("input"), "identity": forwarded_identity(event.get("identity"))}
    if client is None:
        import boto3

        client = boto3.client("lambda")
    response = client.invoke(FunctionName=environment["NOTIFICATIONS_EMAIL_FUNCTION_NAME"], InvocationType="RequestResponse", Payload=json.dumps(payload).encode("utf-8"))
    result = json.loads(response["Payload"].read() or b"{}")
    if response.get("FunctionError"):
        return sender_failure_answer(result)
    if not isinstance(result, dict):
        return {"ok": False, "error": "unavailable"}
    body = result.get("body")
    return body if isinstance(body, dict) else {"ok": False, "error": "unavailable"}
