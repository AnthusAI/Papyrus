"""The MCP staff client opt-in and provider verification (features_backend/mcp/mcp-staff-client.feature, mcp-staff-provider.feature).

Synthesis runs `scripts/test-mcp-staff-client.ts` and the app shell test; provider verification runs the grant function's own pytest file.
No network, login or AWS.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
SYNTH = "scripts/test-mcp-staff-client.ts"
PROVIDER_TESTS = REPO_ROOT / "amplify/functions/mcp-oauth/test_staff_provider.py"


def _run(context, key, argv, cwd=REPO_ROOT, needle=None):
    runs = getattr(context, "mcp_runs", {})
    if key not in runs:
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=300)
        assert done.returncode == 0, done.stdout + done.stderr
        if needle:
            assert needle in done.stdout, done.stdout
        runs[key] = done
        context.mcp_runs = runs


def synth(context, behaviour):
    _run(context, behaviour, ["node", "--import", "tsx", SYNTH, behaviour], needle=f"ok {behaviour}")


def provider(context, expression):
    _run(context, ("provider", expression), [sys.executable, "-m", "pytest", "-q", "-k", expression, str(PROVIDER_TESTS)], cwd=PROVIDER_TESTS.parent)


def step(text, kind, action):
    def run(context):
        action(context)
    run.__name__ = "step_" + "".join(c if c.isalnum() else "_" for c in text)[:80]
    return kind(text)(run)


for text in ("a site that has MCP enabled and no renewable staff setting", "a site that turns renewable staff access on", "a site that opted in",
             "a site with cms.mcp enabled", "tokens from the configured pool and client signed by its key", "the grant service's provider environment"):
    step(text, given, lambda context: None)

OFF, NEEDS, SHAPE, POOL, DISTINCT, GRANT = ("the_site_opt_in_defaults_off", "the_opt_in_needs_mcp_google_and_the_console_origin",
    "the_client_is_public_google_only_code_with_rotation_and_fifteen_minute_tokens", "no_other_client_changes_and_the_identity_pool_never_trusts_it",
    "duplicated_or_incomplete_client_settings_are_refused", "the_grant_service_gets_the_reviewed_provider_configuration_server_side")
for text, behaviour, kind in (
    ("the backend feature flags are resolved", OFF, when), ("no MCP staff client is planned", OFF, then), ("the user pool has only its existing clients", OFF, then),
    ("MCP is off, or Google sign-in is disabled, or the console origin is not HTTPS", NEEDS, when),
    ("the backend refuses to build", None, then), ("with all three present the callback is the console origin's exact /mcp/callback", NEEDS, then),
    ("the user pool is synthesized", SHAPE, when),
    ("the MCP staff client has no secret, only Google, only the code grant and the one exact callback", SHAPE, then),
    ("it has no password, SRP, custom, implicit, client-credentials or legacy refresh-token flow", SHAPE, then),
    ("its refresh tokens rotate with no grace, access and ID tokens last fifteen minutes and refresh lasts seven days", SHAPE, then),
    ("the user pool and identity pool are synthesized", POOL, when), ("the web and federation clients are unchanged", POOL, then),
    ("the identity pool providers and role mappings are unchanged", POOL, then),
    ("the agent client equals the web client or the CLI client, or a client ID is missing", DISTINCT, when),
    ("the grant function is synthesized", GRANT, when),
    ("its environment names the exact pool, region, client, callback and token endpoint", GRANT, then),
    ("a site that did not opt in has none of those settings", GRANT, then),
):
    if behaviour is None:
        continue
    step(text, kind, lambda context, b=behaviour: synth(context, b))


@then("the backend refuses to build")
def _refuses(context):
    # The refusal is what the preceding When's behaviour asserts (it throws on each case); run both so the Then is never vacuous.
    synth(context, NEEDS)
    synth(context, DISTINCT)


@when("the app shell template is synthesized with and without cms.mcp.renewableStaff")
def _shell(context):
    _run(context, "shell", ["node", "--import", "tsx", "scripts/test-mcp-site-switch.ts"], needle="renewable staff access is off unless the site asks for it")


@then("the production branch gets the opt-in variable only when it is true")
def _shell_then(context):
    assert "fail 0" in context.mcp_runs["shell"].stdout


for text, expression, kind in (
    ("the pair is verified with the nonce of the authorization request", "matching_pair", when),
    ("one staff identity with the signed subject and authentication time is returned", "matching_pair", then),
    ("the issuer, client, token use, expiry, nonce, subject, username, authentication time or group differs", "anything_else", when),
    ("verification is refused", "anything_else or signature_algorithm", then),
    ("a token is signed by another key, uses another algorithm, names an unknown key or is altered", "signature_algorithm", when),
    ("the pool, region, client, callback or token endpoint is missing or does not match", "configuration_comes", when),
    ("the settings are refused", "configuration_comes", then),
):
    step(text, kind, lambda context, e=expression: provider(context, e))
