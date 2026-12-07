"""Server-side staff renewal (features_backend/mcp/mcp-staff-renewal.feature), run through the grant function's own pytest file.

A fake Cognito token endpoint, in-memory store with real compare-and-swap, fake directory and clock: no network or AWS.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from behave import given, then, when

FUNCTION = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-oauth"


def run_tests(context, *names):
    runs = getattr(context, "renewal_runs", {})
    key = tuple(names)
    if key not in runs:
        expression = " or ".join(names)
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-k", expression, "test_staff_renewal.py"], cwd=FUNCTION, capture_output=True, text=True, timeout=300)
        assert done.returncode == 0 and "passed" in done.stdout and "no tests ran" not in done.stdout, done.stdout + done.stderr
        runs[key] = done
        context.renewal_runs = runs


def step(text, kind, *names):
    def run(context):
        run_tests(context, *names)
    run.__name__ = "step_" + "".join(c if c.isalnum() else "_" for c in text)[:80]
    return kind(text)(run)


RENEW = "the_original_jwt_expires"
DAYS = "renewal_holds_through_seven_days"
AMBIGUOUS = "an_ambiguous_outcome or lost_provider_response"
LOST = "lost_provider_response"
ONCE = "concurrent_renewal"
REVOKE = "revoke_during_renewal"
STORAGE = "without_durable_storage"
RETRY = "did_not_consume"
REMOVED = "removal_or_a_changed_subject or deleted_user"
OUTAGE = "directory_outage"
NEW = "connecting_is_refused or cannot_be_stored"
LEGACY = "without_a_staff_provider"

for text in ("the connection is within its fixed deadline and the editor still has access", "a connection renewed every fourteen minutes",
             "a renewal was reserved and the provider outcome is ambiguous", "a renewal was reserved", "a renewal is in flight", "a renewal is reserved",
             "a formerly authorized connection still has an unexpired bearer token", "the site user pool cannot be read", "an upstream authorization code",
             "a site with no staff provider configured"):
    given(text)(lambda context: None)

for text, kind, name in (
    ("the host refreshes", when, RENEW), ("Papyrus uses a fresh JWT for the same verified editor", then, RENEW), ("the host receives only the replacement MCP pair", then, RENEW),
    ("it passes thirty-three hours and then the seven day deadline", when, DAYS), ("each refresh before the deadline succeeds with a fresh JWT", then, DAYS),
    ("a refresh at the deadline is refused", then, DAYS), ("connecting again needs a fresh sign-in", then, DAYS),
    ("another request tries to use the connection", when, AMBIGUOUS), ("the service cannot mint another pair or run a tool", then, AMBIGUOUS), ("the member must reconnect", then, AMBIGUOUS),
    ("the provider's answer never arrives", when, LOST), ("the connection is revoked and the spent provider secret is not sent again", then, LOST),
    ("a second request refreshes the same connection", when, ONCE), ("it is told to retry and the provider is called once", then, ONCE),
    ("the connection is revoked before the provider answers", when, REVOKE), ("the late response cannot reopen it and its replacement credential is revoked", then, REVOKE),
    ("the replacement credentials cannot be stored", when, STORAGE), ("the orphaned provider credential is revoked and the member must reconnect", then, STORAGE),
    ("the provider is unreachable or throttles", when, RETRY), ("the service answers unavailable, clears the reservation and keeps the connection", then, RETRY),
    ("the host attempts a protected operation", when, REMOVED), ("the operation is refused without changing data", then, REMOVED), ("restoring the role does not reactivate a revoked grant", then, REMOVED),
    ("the host uses or refreshes the connection", when, OUTAGE), ("the service answers unavailable and revokes nothing", then, OUTAGE),
    ("its sign-in is old, its nonce differs, it carries no refresh token, or the person is not staff", when, NEW),
    ("no connection is created and the provider credential is revoked", then, NEW),
    ("a connection is approved from the browser session", when, LEGACY),
    ("it ends at the browser token's expiry and renewable staff connections are refused", then, LEGACY),
):
    step(text, kind, *name.split(" or "))
