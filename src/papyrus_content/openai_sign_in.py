"""How a procedure run signs in to OpenAI: with a stored key, or with the runner's own AWS identity (PPY-c62354, PPY-617f75).

A stored key is the default. The procedures named in one SSM parameter (`FEDERATION_PARAMETER`) sign in by workload identity federation instead: AWS STS
vouches for the runner's role in a token that lives five minutes, OpenAI exchanges it for an access token that lives at most an hour, and nothing
long-lived is stored anywhere. The access token is a bearer token, so the run uses it exactly where it would use a key.

The two ways never stand in for each other. A procedure named in the parameter whose exchange fails does not run; it is not retried with the stored key.
The parameter holds identifiers, not secrets.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

FEDERATION_PARAMETER = "/papyrus/openai/federation"
OPENAI_AUDIENCE = "https://api.openai.com/v1"
TOKEN_EXCHANGE_URL = "https://auth.openai.com/oauth/token"
TOKEN_EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
JWT_SUBJECT_TOKEN = "urn:ietf:params:oauth:token-type:jwt"
AWS_IDENTITY_TOKEN_SECONDS = 300
TOKEN_EXCHANGE_TIMEOUT_SECONDS = 20
SECONDS_THE_SETTING_IS_KEPT = 60

STORED_KEY = "stored_key"
FEDERATION = "federation"


class FederatedSignInFailed(RuntimeError):
    """The run was to sign in by federation and could not. The message names the step that failed, never a token."""


class FederationSettingMalformed(ValueError):
    """The federation parameter does not say which procedures sign in with which OpenAI identity."""


@dataclass(frozen=True)
class Federation:
    identity_provider_id: str
    service_account_id: str
    procedure_keys: frozenset[str]

    @classmethod
    def from_text(cls, text: str) -> Federation:
        try:
            document = json.loads(text)
        except ValueError as invalid:
            raise FederationSettingMalformed("it is not JSON") from invalid
        if not isinstance(document, dict) or set(document) != {"identityProviderId", "serviceAccountId", "procedureKeys"}:
            raise FederationSettingMalformed("it must hold identityProviderId, serviceAccountId and procedureKeys, and nothing else")
        identifiers = [document["identityProviderId"], document["serviceAccountId"]]
        procedure_keys = document["procedureKeys"]
        if not all(isinstance(identifier, str) and identifier.strip() for identifier in identifiers):
            raise FederationSettingMalformed("identityProviderId and serviceAccountId must both be named")
        if not isinstance(procedure_keys, list) or not all(isinstance(key, str) and key.strip() for key in procedure_keys):
            raise FederationSettingMalformed("procedureKeys must be a list of procedure keys")
        return cls(*identifiers, frozenset(procedure_keys))


def read_federation_parameter() -> str | None:
    import boto3  # provided by the Lambda image

    client = boto3.client("ssm")
    try:
        return client.get_parameter(Name=FEDERATION_PARAMETER)["Parameter"]["Value"]
    except client.exceptions.ParameterNotFound:
        return None


class FederationSetting:
    """Which procedures sign in by federation, read at most once a minute. With no parameter none do. A parameter that cannot be read or is malformed names
    no procedure, so one bad edit does not stop every site's runs; the runner's log says so, and each run's log line says how it signed in."""

    def __init__(self, read: Callable[[], str | None] = read_federation_parameter, now: Callable[[], float] = time.time):
        self._read, self._now, self._kept, self._kept_at = read, now, None, None

    def for_procedure(self, procedure_key: str) -> Federation | None:
        if self._kept_at is None or self._now() - self._kept_at >= SECONDS_THE_SETTING_IS_KEPT:
            self._kept, self._kept_at = self._parsed(), self._now()
        return self._kept if self._kept and procedure_key in self._kept.procedure_keys else None

    def _parsed(self) -> Federation | None:
        try:
            text = self._read()
            return None if text is None else Federation.from_text(text)
        except Exception as unreadable:
            print(json.dumps({"level": "WARNING", "openaiFederationSetting": "unreadable", "parameter": FEDERATION_PARAMETER,
                              "error": f"{type(unreadable).__name__}: {unreadable}"}))
            return None


FEDERATION_SETTING = FederationSetting()


def aws_identity_token() -> str:
    import boto3  # provided by the Lambda image

    region = boto3.session.Session().region_name
    regional_sts = boto3.client("sts", region_name=region, endpoint_url=f"https://sts.{region}.amazonaws.com")   # the global endpoint does not issue these tokens
    return regional_sts.get_web_identity_token(Audience=[OPENAI_AUDIENCE], SigningAlgorithm="ES384", DurationSeconds=AWS_IDENTITY_TOKEN_SECONDS)["WebIdentityToken"]


def post_token_exchange(body: Mapping[str, str]) -> dict[str, Any]:
    request = urllib.request.Request(TOKEN_EXCHANGE_URL, data=json.dumps(body).encode("utf-8"), method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=TOKEN_EXCHANGE_TIMEOUT_SECONDS) as response:  # noqa: S310 - fixed https URL
        return json.loads(response.read().decode("utf-8"))


def refusal_code(refused: urllib.error.HTTPError) -> str:
    try:
        error = json.loads(refused.read().decode("utf-8"))["error"]
        code = error.get("code") if isinstance(error, dict) else error
        return str(code)[:100]
    except Exception:
        return "no error code"


def federated_access_token(federation: Federation, *, identity_token: Callable[[], str] = aws_identity_token,
                           exchange: Callable[[Mapping[str, str]], dict[str, Any]] = post_token_exchange) -> tuple[str, int | None]:
    """A short-lived OpenAI access token for the runner's role, and the seconds it lives."""
    try:
        subject_token = identity_token()
    except Exception as refused:
        raise FederatedSignInFailed(f"AWS did not issue an identity token for the runner's role ({type(refused).__name__})") from None
    try:
        answer = exchange({"grant_type": TOKEN_EXCHANGE_GRANT, "subject_token_type": JWT_SUBJECT_TOKEN, "subject_token": subject_token,
                           "identity_provider_id": federation.identity_provider_id, "service_account_id": federation.service_account_id})
    except urllib.error.HTTPError as refused:
        raise FederatedSignInFailed(f"OpenAI refused the token exchange with {refused.code} ({refusal_code(refused)})") from None
    except Exception as unreachable:
        raise FederatedSignInFailed(f"OpenAI's token exchange could not be completed ({type(unreachable).__name__})") from None
    access_token = answer.get("access_token") if isinstance(answer, dict) else None
    if not isinstance(access_token, str) or not access_token:
        raise FederatedSignInFailed("OpenAI answered the token exchange with no access token")
    return access_token, answer.get("expires_in")


def print_sign_in(mode: str, request: Mapping[str, Any], **details: Any) -> None:
    print(json.dumps({"openaiSignIn": mode, "site": request.get("publicationId"), "procedureKey": request.get("procedureKey"), **details}))


def openai_credential(request: Mapping[str, Any], read_stored_key: Callable[[], str], *, setting: FederationSetting | None = None,
                      sign_in: Callable[[Federation], tuple[str, int | None]] = federated_access_token) -> str:
    """What this run sends OpenAI as its bearer token: a federated access token when its procedure is named for one, otherwise the site's stored key."""
    federation = (setting or FEDERATION_SETTING).for_procedure(str(request.get("procedureKey") or ""))
    if federation is None:
        print_sign_in(STORED_KEY, request)
        return read_stored_key()
    started_at = time.monotonic()
    access_token, lifetime_seconds = sign_in(federation)
    print_sign_in(FEDERATION, request, tokenLifetimeSeconds=lifetime_seconds, signInMilliseconds=round((time.monotonic() - started_at) * 1000))
    return access_token
