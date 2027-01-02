"""The wake that hands a recorded round to the site's runner, and the runner's reading of it (PPY-8ea845). The behaviour of a whole request is in features_backend/mcp/mcp-images-generate.feature."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from .. import agent_wakes
from . import round_wake
from .generation import ROUND_STALE_AFTER_SECONDS

ENVIRONMENT = {"PAPYRUS_IMAGE_ROUNDS_ENABLED": "true", "PAPYRUS_AGENT_PUBLICATION_ID": "news", "PAPYRUS_TENANT_ID": "t1",
               "PAPYRUS_GRAPHQL_ENDPOINT": "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql", "PAPYRUS_IMAGE_KEY_PARAMETERS": json.dumps({"openai": "/amplify/shared/app/OPENAI_API_KEY"})}
ROUND = {"roundId": "round-1", "createdBy": "an-agent", "provider": "openai"}


def test_a_round_is_stale_after_twice_what_the_queue_hides_a_message():
    text = (Path(__file__).resolve().parents[3] / "amplify/agents/wake-queue.ts").read_text()
    runner, margin = (int(re.search(rf"{name} = (\d+)", text).group(1)) for name in ("RUNNER_TIMEOUT_SECONDS", "RUNNER_RECORDING_MARGIN_SECONDS"))
    assert ROUND_STALE_AFTER_SECONDS == 2 * (runner + margin)


def test_the_wake_is_a_well_formed_wake_for_the_round_and_carries_no_key():
    request = round_wake.wake_request(ROUND, ENVIRONMENT)
    wake = agent_wakes.wake_of(request)
    assert wake["subject"] == "round-1" and wake["key"] == "procedure:image-round|manual|round-1"
    assert request["providerKeyParameter"] == "/amplify/shared/app/OPENAI_API_KEY" and request["tenantId"] == "t1" and "procedureKey" not in request
    assert agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": agent_wakes.message_body(request)}]})[round_wake.IMAGE_ROUND] == {"roundId": "round-1", "provider": "openai"}


def test_a_provider_with_no_key_has_no_wake_and_is_not_provided():
    queue = round_wake.queue_from_environment(ENVIRONMENT, send=lambda request: None)
    assert queue.provides("openai") and not queue.provides("gemini")
    with pytest.raises(ValueError):
        round_wake.wake_request({**ROUND, "provider": "gemini"}, ENVIRONMENT)


@pytest.mark.parametrize("missing", ["PAPYRUS_IMAGE_ROUNDS_ENABLED", "PAPYRUS_AGENT_PUBLICATION_ID", "PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_IMAGE_KEY_PARAMETERS"])
def test_a_function_that_is_not_fully_named_cannot_send_rounds(missing):
    assert round_wake.wiring_problem({**ENVIRONMENT, missing: ""})
    with pytest.raises(ValueError):
        round_wake.queue_from_environment({**ENVIRONMENT, missing: ""})


def test_the_runner_refuses_a_wake_it_cannot_make_pictures_for():
    request = round_wake.wake_request(ROUND, ENVIRONMENT)
    assert round_wake.validate(request)["provider"] == "openai"
    for broken in ({**request, round_wake.IMAGE_ROUND: {"roundId": "round-1", "provider": "gemini"}}, {**request, "providerKeyParameter": "not a parameter"},
                   {**request, round_wake.IMAGE_ROUND: {}}, {**request, "appsyncEndpoint": "http://elsewhere"}):
        with pytest.raises(round_wake.RoundNotMade):
            round_wake.validate(broken)
