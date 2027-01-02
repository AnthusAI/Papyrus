"""Human and MCP agent identity (features_backend/mcp/mcp-agent-identity.feature).

The Newsroom's side runs the real category-action Lambda in `scripts/test-curation-delegation-signed-in.ts`, one named behaviour per
step. Person-only routes are checked against the shared Python gate itself. No network, login or AWS.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.actor_identity import credential_is_person  # noqa: E402


def run_ts(context, script: str, behaviour: str | None = None) -> None:
    """Run one named behaviour of a TypeScript test; a failure shows its output."""
    key = (script, behaviour)
    done = getattr(context, "ts_runs", {})
    if key not in done:
        argv = ["node", "--import", "tsx", script] + ([behaviour] if behaviour else [])
        result = subprocess.run(argv, cwd=REPO_ROOT, capture_output=True, text=True, timeout=240)
        assert result.returncode == 0, result.stdout + result.stderr
        if behaviour:
            assert f"ok {behaviour}" in result.stdout, result.stdout
        done[key] = result
        context.ts_runs = done


def behaviour_step(text: str, script: str, behaviour: str | None, kind):
    """One step whose whole meaning is that a named behaviour of a Lambda test holds."""
    def run(context):
        run_ts(context, script, behaviour)
    run.__name__ = "step_" + "".join(character if character.isalnum() else "_" for character in text)[:80]
    return kind(text)(run)


SIGNED_IN = "scripts/test-curation-delegation-signed-in.ts"


@given("a staff member has a verified MCP agent session and a delegation request")
def _agent_session_and_request(context):
    context.setup = "agent-session-and-request"


@given("a staff member has a verified MCP agent session")
def _agent_session(context):
    context.setup = "agent-session"


@given("the token comes from the site's user pool and has an editor group")
def _editor_token(context):
    context.setup = "editor-token"


@given("the backend names the same client for the agent and the newsroom, or names no newsroom client")
def _ambiguous_clients(context):
    context.setup = "ambiguous"


@given("a verified staff access token from another app client of the same pool")
def _other_client_token(context):
    context.setup = "other-client"


@given("the agent policy and announcements routes name the Newsroom client as person-only")
def _person_only(context):
    context.environ = {"PERSON_ONLY_CLIENT_IDS": "newsroom-client"}


behaviour_step("the agent attempts to approve its delegation", SIGNED_IN, "an_mcp_agent_client_cannot_approve_its_own_delegation", when)
behaviour_step("the system refuses it", SIGNED_IN, "an_mcp_agent_client_cannot_approve_its_own_delegation", then)
behaviour_step("the member can still approve as a person through an authorized newsroom session", SIGNED_IN, "an_mcp_agent_client_cannot_approve_its_own_delegation", then)

behaviour_step("it names neither the newsroom nor a registered agent audience", SIGNED_IN, "a_token_from_an_unexpected_client_is_denied_and_no_privileged_operation_runs", when)
behaviour_step("the curation gate denies it", SIGNED_IN, "a_token_from_an_unexpected_client_is_denied_and_no_privileged_operation_runs", then)
behaviour_step("no privileged operation is run", SIGNED_IN, "a_token_from_an_unexpected_client_is_denied_and_no_privileged_operation_runs", then)

behaviour_step("the agent accepts a Reference", SIGNED_IN, "an_mcp_agent_decision_is_the_verified_person_with_a_signed_in_note", when)
behaviour_step("the decision is recorded as that person's", SIGNED_IN, "an_mcp_agent_decision_is_the_verified_person_with_a_signed_in_note", then)
behaviour_step("it carries the agent's name and the signed-in note", SIGNED_IN, "an_mcp_agent_decision_is_the_verified_person_with_a_signed_in_note", then)
behaviour_step("a session without the staff role changes nothing", SIGNED_IN, "an_mcp_agent_decision_is_the_verified_person_with_a_signed_in_note", then)

behaviour_step("the clients of a token are classified", SIGNED_IN, "duplicated_or_incomplete_client_settings_trust_no_agent_client", when)
behaviour_step("no agent client is trusted and the Newsroom is not trusted on an ambiguous setting", SIGNED_IN, "duplicated_or_incomplete_client_settings_trust_no_agent_client", then)

behaviour_step("the newsroom chat identity is resolved", "scripts/test-newsroom-chat-identity.ts", None, when)
behaviour_step("newsroom chat has no identity for that token", "scripts/test-newsroom-chat-identity.ts", None, then)

behaviour_step("the Newsroom, the CLI and an operator on AWS credentials each use their usual routes", SIGNED_IN, "the_cli_session_asks_a_person_approves_and_the_agent_relays", when)
behaviour_step("each keeps the permissions it had before an agent client existed", SIGNED_IN, "an_operator_on_aws_credentials_cannot_approve_and_still_asks_as_before", then)


@when("a token from the MCP agent client, the CLI client or the Newsroom client is checked")
def _check_clients(context):
    context.verdicts = {name: credential_is_person({"token_use": "id", "aud": client}, context.environ)
                        for name, client in (("mcp", "mcp-client"), ("cli", "cli-client"), ("newsroom", "newsroom-client"))}
    context.verdicts["access-token"] = credential_is_person({"token_use": "access", "client_id": "mcp-client"}, context.environ)
    context.verdicts["unconfigured"] = credential_is_person({"token_use": "id", "aud": "newsroom-client"}, {})


@then("only the Newsroom client counts as a person")
def _only_newsroom(context):
    assert context.verdicts["newsroom"] is True
    assert context.verdicts["mcp"] is False and context.verdicts["cli"] is False and context.verdicts["access-token"] is False


@then("no configured client means no credential is a person's")
def _fail_closed(context):
    assert context.verdicts["unconfigured"] is False


@given("a site whose Alexa account-linking client is named to the curation gate")
def _alexa_client(context):
    context.setup = "alexa"


behaviour_step("a linked editor votes through that client and tries to approve or revoke a delegation", SIGNED_IN, "a_configured_direct_client_decides_as_the_person_but_manages_no_delegation", when)
behaviour_step("the vote is the person's with a signed-in note", SIGNED_IN, "a_configured_direct_client_decides_as_the_person_but_manages_no_delegation", then)
behaviour_step("the delegation routes refuse the session", SIGNED_IN, "a_configured_direct_client_decides_as_the_person_but_manages_no_delegation", then)
