from __future__ import annotations

import json

import boto3
import pytest

from papyrus_content import openai_sign_in as sign_in

SETTING = {"identityProviderId": "idp_example", "serviceAccountId": "sa_example", "procedureKeys": ["site.story-localize"]}


@pytest.mark.parametrize("malformed", ["not json", "[]", json.dumps({**SETTING, "extra": 1}), json.dumps({**SETTING, "serviceAccountId": " "}),
                                       json.dumps({**SETTING, "procedureKeys": "site.story-localize"}), json.dumps({**SETTING, "procedureKeys": [""]})])
def test_a_setting_that_is_not_exactly_the_expected_shape_is_malformed(malformed):
    with pytest.raises(sign_in.FederationSettingMalformed):
        sign_in.Federation.from_text(malformed)


def test_the_setting_is_read_at_most_once_a_minute_and_a_change_is_then_seen():
    clock, stored, reads = [0.0], [json.dumps(SETTING)], []
    setting = sign_in.FederationSetting(read=lambda: (reads.append(1), stored[0])[1], now=lambda: clock[0])
    assert setting.for_procedure("site.story-localize") and setting.for_procedure("site.other") is None and len(reads) == 1
    stored[0] = None
    clock[0] = sign_in.SECONDS_THE_SETTING_IS_KEPT
    assert setting.for_procedure("site.story-localize") is None and len(reads) == 2


@pytest.mark.parametrize("answer", [{}, {"access_token": ""}, {"access_token": 5}, []])
def test_an_exchange_answered_without_an_access_token_fails(answer):
    with pytest.raises(sign_in.FederatedSignInFailed, match="no access token"):
        sign_in.federated_access_token(sign_in.Federation.from_text(json.dumps(SETTING)), identity_token=lambda: "aws", exchange=lambda body: answer)


def test_the_aws_token_is_asked_of_the_regional_endpoint_for_openai_only(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    asked = {}

    class RegionalSts:
        def get_web_identity_token(self, **parameters):
            asked.update(parameters)
            return {"WebIdentityToken": "aws"}

    def client(service, **options):
        asked.update(service=service, **options)
        return RegionalSts()

    monkeypatch.setattr(boto3, "client", client)
    assert sign_in.aws_identity_token() == "aws"
    assert asked == {"service": "sts", "region_name": "us-east-1", "endpoint_url": "https://sts.us-east-1.amazonaws.com",
                     "Audience": [sign_in.OPENAI_AUDIENCE], "SigningAlgorithm": "ES384", "DurationSeconds": 300}


def test_the_locked_aws_sdk_knows_the_identity_token_operation():
    assert hasattr(boto3.client("sts", region_name="us-east-1"), "get_web_identity_token")
