"""The Python classifier gives the same lane as ``amplify/functions/shared/curation-caller.ts`` for the cases in ``scripts/test-curation-caller.ts``."""
from __future__ import annotations

import pytest

from .curation_caller import CurationClients, classify_caller, clients_from_environment, token_client_id

CLIENTS = CurationClients(web="web", cli="cli", mcp="mcp")
EDITOR = {"sub": "person", "cognito:groups": ["editor"]}
ARN = {"userArn": "arn:aws:sts::1:assumed-role/x/y", "accountId": "1"}


def lane(claims, clients=CLIENTS):
    return classify_caller({"claims": claims}, clients).lane


@pytest.mark.parametrize("claims, expected", [
    ({**EDITOR, "token_use": "access", "client_id": "cli", "aud": "https://resource"}, "cli-session"),
    ({**EDITOR, "token_use": "id", "aud": "web"}, "newsroom-session"),
    ({**EDITOR, "aud": "mcp"}, "mcp-session"),
    ({**EDITOR, "aud": "unknown"}, "unreadable-client-session"),
    ({**EDITOR}, "unreadable-client-session"),
    ({"aud": "web", "cognito:groups": ["editor"]}, "invalid-identity"),
    ({**EDITOR, "token_use": "id", "client_id": "web"}, "unreadable-client-session"),
])
def test_matches_the_typescript_classifier(claims, expected):
    assert lane(claims) == expected


def test_matches_the_typescript_classifier_on_shared_clients_and_iam():
    assert token_client_id({"token_use": "id", "client_id": "web"}) is None
    assert token_client_id({"token_use": "access", "aud": "web"}) is None
    assert token_client_id({"aud": "web", "client_id": "cli"}) is None
    assert token_client_id({"aud": " web "}) == "web"
    assert lane({**EDITOR, "aud": "cli"}, CurationClients(web="web", cli="cli", mcp="cli")) == "unreadable-client-session"
    assert lane({**EDITOR, "aud": "web"}, CurationClients(web="web", cli="cli", mcp="cli")) == "newsroom-session"
    assert lane({**EDITOR, "aud": "web"}, CurationClients(web="web", cli="cli", mcp="web")) == "unreadable-client-session"
    assert lane({**EDITOR, "aud": "web"}, CurationClients(web="web")) == "unseparated-session"
    assert classify_caller({"claims": {}, **ARN}, CLIENTS).lane == "invalid-identity"
    assert classify_caller(ARN, CLIENTS).lane == "iam"
    assert classify_caller(None, CLIENTS).lane == "invalid-identity"
    assert classify_caller({"claims": {**EDITOR, "aud": "alexa"}}, CurationClients(web="web", direct=("alexa",))).lane == "direct-session"


def test_the_clients_and_groups_come_from_the_environment_and_the_claims():
    clients = clients_from_environment({"CURATION_WEB_CLIENT_ID": " web ", "CURATION_CLI_CLIENT_ID": "cli", "CURATION_DIRECT_CLIENT_IDS": "a, b"})
    assert (clients.web, clients.cli, clients.mcp, clients.direct) == ("web", "cli", None, ("a", "b"))
    caller = classify_caller({"claims": {"sub": "s", "aud": "cli", "token_use": "id", "cognito:groups": "[editor Google_1]"}}, clients)
    assert (caller.lane, caller.sub, caller.groups) == ("cli-session", "s", ("editor", "Google_1"))
