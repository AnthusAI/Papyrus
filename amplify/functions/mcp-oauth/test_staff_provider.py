import base64
import json

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from staff_provider import InvalidProviderToken, ProviderConfigError, StaffProvider

NOW = 1_800_000_000
POOL, REGION, CLIENT = "us-east-1_Fixture", "us-east-1", "mcpclient0123456789"
ORIGIN = "https://newsroom.example.test"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def number(value: int) -> str:
    return b64(value.to_bytes((value.bit_length() + 7) // 8, "big"))


def jwks(_issuer):
    numbers = KEY.public_key().public_numbers()
    return {"keys": [{"kty": "RSA", "kid": "k1", "n": number(numbers.n), "e": number(numbers.e)}]}


def sign(claims, key=KEY, alg="RS256", kid="k1"):
    header = b64(json.dumps({"alg": alg, "kid": kid}).encode())
    payload = b64(json.dumps(claims).encode())
    signature = key.sign(f"{header}.{payload}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{payload}.{b64(signature)}"


PROVIDER = StaffProvider(POOL, REGION, CLIENT, ORIGIN + "/mcp/callback", "https://site.auth.us-east-1.amazoncognito.com/oauth2/token")
ISS = PROVIDER.issuer


def id_claims(**change):
    return {"iss": ISS, "token_use": "id", "aud": CLIENT, "sub": "sub-1", "cognito:username": "google_1", "auth_time": NOW - 10, "exp": NOW + 900,
            "nonce": "n-1", "cognito:groups": ["editor"], **change}


def access_claims(**change):
    return {"iss": ISS, "token_use": "access", "client_id": CLIENT, "sub": "sub-1", "username": "google_1", "auth_time": NOW - 10, "exp": NOW + 900, **change}


def pair(id_change=None, access_change=None, **kwargs):
    return PROVIDER.verify_pair(sign(id_claims(**(id_change or {}))), sign(access_claims(**(access_change or {}))), jwks=jwks, now=NOW, **kwargs)


def test_a_matching_pair_is_one_verified_staff_identity():
    identity = pair(nonce="n-1")
    assert (identity.subject, identity.username, identity.auth_time, identity.expires_at) == ("sub-1", "google_1", NOW - 10, NOW + 900)


@pytest.mark.parametrize("id_change,access_change,kwargs", [
    ({"iss": "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Other"}, None, {}),
    ({"aud": "web-client"}, None, {}),
    (None, {"client_id": "web-client"}, {}),
    ({"token_use": "access"}, None, {}),
    (None, {"token_use": "id"}, {}),
    ({"exp": NOW}, None, {}),
    (None, {"exp": NOW - 1}, {}),
    ({"nonce": "other"}, None, {"nonce": "n-1"}),
    ({"nonce": None}, None, {"nonce": "n-1"}),
    ({"sub": "sub-2"}, None, {}),
    ({"auth_time": NOW - 20}, None, {}),
    ({"auth_time": "x"}, {"auth_time": "x"}, {}),
    ({"auth_time": NOW + 61}, {"auth_time": NOW + 61}, {}),
    ({"cognito:username": "google_2"}, None, {}),
    ({"cognito:groups": ["reader"]}, None, {}),
    ({"cognito:groups": []}, None, {}),
    (None, None, {"newer_than": NOW - 10}),
])
def test_anything_else_is_refused(id_change, access_change, kwargs):
    with pytest.raises(InvalidProviderToken):
        pair(id_change, access_change, **kwargs)


def test_the_nonce_is_only_demanded_on_the_initial_login_and_freshness_is_a_strict_improvement():
    pair({"nonce": None})
    assert pair(newer_than=NOW - 11).auth_time == NOW - 10


def test_a_sign_in_stamped_within_the_clock_leeway_is_accepted():
    assert pair({"auth_time": NOW + 1}, {"auth_time": NOW + 1}).auth_time == NOW + 1
    assert pair({"auth_time": NOW + 60}, {"auth_time": NOW + 60}).auth_time == NOW + 60


def test_signature_algorithm_and_key_are_pinned():
    good = access_claims()
    for token in (sign(good, key=OTHER), sign(good, kid="unknown"), sign(good, alg="none"), sign(good, alg="HS256")):
        with pytest.raises(InvalidProviderToken):
            PROVIDER.verify_token(token, "access", jwks=jwks, now=NOW)
    tampered = sign(good).rsplit(".", 2)
    forged = f"{tampered[0]}.{b64(json.dumps(access_claims(sub='sub-2')).encode())}.{tampered[2]}"
    with pytest.raises(InvalidProviderToken):
        PROVIDER.verify_token(forged, "access", jwks=jwks, now=NOW)
    with pytest.raises(InvalidProviderToken):
        PROVIDER.verify_token("not.a.jwt", "access", jwks=jwks, now=NOW)


ENVIRONMENT = {"MCP_ORIGIN": ORIGIN, "MCP_STAFF_USER_POOL_ID": POOL, "MCP_STAFF_REGION": REGION, "MCP_STAFF_CLIENT_ID": CLIENT,
               "MCP_STAFF_REDIRECT_URI": ORIGIN + "/mcp/callback", "MCP_STAFF_TOKEN_ENDPOINT": PROVIDER.token_endpoint}


def test_configuration_comes_from_the_environment_and_incomplete_or_mismatched_settings_fail():
    assert StaffProvider.from_environment(ENVIRONMENT) == PROVIDER
    assert PROVIDER.issuer == f"https://cognito-idp.{REGION}.amazonaws.com/{POOL}"
    for name, value in [("MCP_STAFF_USER_POOL_ID", ""), ("MCP_STAFF_CLIENT_ID", ""), ("MCP_STAFF_REGION", "eu-west-1"),
                        ("MCP_STAFF_REDIRECT_URI", "http://newsroom.example.test/mcp/callback"),
                        ("MCP_STAFF_REDIRECT_URI", "https://other.example.test/mcp/callback"),
                        ("MCP_STAFF_REDIRECT_URI", ORIGIN + "/mcp/callback?x=1"),
                        ("MCP_STAFF_TOKEN_ENDPOINT", "https://evil.example/oauth2/token")]:
        with pytest.raises(ProviderConfigError):
            StaffProvider.from_environment({**ENVIRONMENT, name: value})
