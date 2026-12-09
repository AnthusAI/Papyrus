"""Approving a renewable staff sign-in (features_backend/mcp/mcp-staff-renewal.feature): the grant function's handler, with its store and
provider replaced by stand-ins, receives the approval exactly as the consent page sends it."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest.mock import Mock, patch

from behave import given, then, when

FUNCTION = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-oauth"
HANDLE = "a" * 43 + "." + "b" * 43


def _handler():
    if str(FUNCTION) not in sys.path:
        sys.path.insert(0, str(FUNCTION))
    spec = importlib.util.spec_from_file_location("mcp_oauth_handler_for_approval", FUNCTION / "handler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@given("a person has signed in to the newsroom for a connection that is waiting for approval")
def signed_in(context):
    context.approval = {"provider": object(), "started_with": None}
    handler = _handler()

    class Service:
        def __init__(self, store, origin, *, audit, staff):
            context.approval["started_with"] = staff

        def pending_approve(self, handle, *, kind, principal, upstream_expiry):
            return {"code": "host-code"} if self_staff() is context.approval["provider"] and kind == "staff" and principal is None else {"error": "invalid_grant"}

    def self_staff():
        return context.approval["started_with"]

    for started in (patch.dict("os.environ", {"MCP_ORIGIN": "https://cms.example", "MCP_GRANT_TABLE": "table", "MCP_KMS_KEY": "key"}),
                    patch.object(handler.boto3, "client", lambda service: Mock()), patch.object(handler, "DynamoGrantStore", lambda *args: Mock()),
                    patch.object(handler, "staff_upstream", lambda: context.approval["provider"]), patch.object(handler, "Grants", Service)):
        started.start()
        context.add_cleanup(started.stop)
    context.approval["handler"] = handler


@when("they allow the connection")
def allow(context):
    # The consent page sends no principal for the renewable staff sign-in: the escrowed provider code stands behind it.
    context.approval["answer"] = context.approval["handler"].handler({"operation": "pending_approve", "handle": HANDLE, "kind": "staff"}, None)


@then("the grant service is started with the staff provider for the approval")
def started_with_provider(context):
    assert context.approval["started_with"] is context.approval["provider"], context.approval


@then("the host is given an authorization code")
def code_given(context):
    assert context.approval["answer"] == {"code": "host-code"}, context.approval["answer"]
