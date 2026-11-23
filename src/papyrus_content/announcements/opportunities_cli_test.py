import json
from io import StringIO
from unittest.mock import Mock

import pytest

from papyrus_content.announcements import opportunities_cli as cli
from papyrus_content.operator_errors import GraphQLRequestError, OperatorError
from papyrus_content.user_auth_mode import LANE_VARIABLE


@pytest.fixture
def client(monkeypatch):
    client = Mock()
    monkeypatch.setattr(cli, "choose", lambda: object())
    monkeypatch.setattr(cli, "create_authoring_client", lambda: (client, {}))
    monkeypatch.delenv(LANE_VARIABLE, raising=False)
    return client


def test_requires_explicit_cost_acceptance_and_user_lane(client, monkeypatch):
    with pytest.raises(SystemExit):
        cli.command(["--query", "test"])
    monkeypatch.setenv(LANE_VARIABLE, "iam")
    with pytest.raises(OperatorError, match="requires a signed-in"):
        cli.command(["--query", "test", "--accept-search-cost"])
    client.graphql.assert_not_called()


def test_cli_queries_once_and_preserves_empty_outcome_with_receipt(client):
    receipt = dict(publicPosts=0, postsReturnedByX=0, usersReturnedByX=0, estimatedUsd="0",
                   reservedUsd="0.15", reservedThisCycleUsd="0.45")
    client.graphql.return_value = {cli.PAID_SEARCH: json.dumps({
        "ok": True, "capture": {"test": {"data": [], "meta": {"more_available": False}}}, "receipt": receipt,
    })}
    stdout = StringIO()
    assert cli.command(["--query", " test ", "--accept-search-cost"], stdout=stdout) == 0
    assert json.loads(stdout.getvalue()) == {"query": "test", "posts": [], "receipt": receipt,
                                            "more_available": False, "message": "No public posts matched."}
    client.graphql.assert_called_once_with(cli.DOCUMENT, {"input": json.dumps({"query": "test", "maxResults": 10})})


def test_cli_never_prints_raw_error_or_retries_uncertain_search(client):
    client.graphql.side_effect = GraphQLRequestError("sensitive provider body")
    with pytest.raises(OperatorError, match="did not confirm") as error:
        cli.command(["--query", "test", "--accept-search-cost"])
    assert "sensitive provider body" not in str(error.value)
    client.graphql.assert_called_once()
