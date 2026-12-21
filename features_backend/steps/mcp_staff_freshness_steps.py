"""Sign-in freshness for staff connections (features_backend/mcp/mcp-staff-sign-in-freshness.feature), run through the grant function's pytest
files and the consent page's TypeScript check."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
FUNCTION = ROOT / "amplify/functions/mcp-oauth"
PENDING = ("test_pending_staff.py", "a_reused_provider_session")
SKEW = ("test_pending_staff.py", "one_second_clock")
AUDIT = ("test_pending_staff.py", "the_audit_names_why")
HANDLER = ("test_handler.py", "refused_staff_approval")
RETRY = ("test_pending_staff.py", "an_ineligible_person")
LEEWAY = ("test_staff_provider.py", "clock_leeway")


def run(context, *checks):
    done = getattr(context, "freshness_runs", set())
    for file, expression in checks:
        if (file, expression) in done:
            continue
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-k", expression, file], cwd=FUNCTION, capture_output=True, text=True, timeout=300)
        assert result.returncode == 0 and "passed" in result.stdout, result.stdout + result.stderr
        done.add((file, expression))
    context.freshness_runs = done


def page(context):
    key = "freshness_page"
    if not getattr(context, key, False):
        result = subprocess.run(["npx", "tsx", "scripts/test-mcp-oauth-http.ts"], cwd=ROOT, capture_output=True, text=True, timeout=300)
        assert result.returncode == 0 and "checks passed" in result.stdout, result.stdout + result.stderr
        setattr(context, key, True)


def step(text, kind, action):
    def body(context):
        action(context)
    body.__name__ = "step_" + "".join(c if c.isalnum() else "_" for c in text)[:80]
    return kind(text)(body)


for text, kind, action in (
    ("a person signed in to the newsroom nineteen minutes ago and the provider skips the sign-in", given, lambda c: None),
    ("they approve the connection", when, lambda c: None),
    ("the connection is created from that sign-in", then, lambda c: run(c, PENDING, SKEW)),
    ("a sign-in older than the provider's session is still refused", then, lambda c: run(c, PENDING)),
    ("the provider stamps a sign-in one second after the service's clock", given, lambda c: None),
    ("an approval whose sign-in is stale, replayed or mismatched", given, lambda c: None),
    ("the service refuses it", when, lambda c: run(c, AUDIT, LEEWAY)),
    ("the audit line names the reason", then, lambda c: run(c, AUDIT, HANDLER)),
    ("no token or code appears in the audit line", then, lambda c: run(c, AUDIT, HANDLER)),
    ("an approval refused because the sign-in could not be used", given, lambda c: None),
    ("the person chooses to sign in again", when, lambda c: None),
    ("the same pending connection starts the provider again and the second sign-in succeeds", then, lambda c: run(c, RETRY)),
    ("the person sees a page that offers to sign in again rather than a generic expiry", then, page),
):
    step(text, kind, action)
