"""The reviewed upstream staff provider: one Cognito user pool, one MCP app client, one exact callback.

The configuration is read from the grant function's own environment, which the site backend sets from the pool it owns. Nothing in a
request can name another pool, client, issuer or redirect. Token checks are local: signature against the pool's JWKS, issuer, token use,
exact app client, expiry, matching subject, username and authentication time, the initial nonce, and a staff group.
"""
from __future__ import annotations

import base64
import json
import re
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

STAFF_GROUPS = ("editor", "admin")
CALLBACK_PATH = "/mcp/callback"
# Cognito and this service keep separate clocks: a sign-in stamped a moment ahead of our `now` is still a good sign-in.
CLOCK_LEEWAY = 60


class ProviderConfigError(Exception):
    """The provider settings are missing or malformed: the staff lane stays closed."""


class InvalidProviderToken(Exception):
    pass


def _b64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@dataclass(frozen=True)
class StaffIdentity:
    subject: str
    username: str
    auth_time: int
    groups: tuple[str, ...]
    expires_at: int


@dataclass(frozen=True)
class StaffProvider:
    user_pool_id: str
    region: str
    client_id: str
    redirect_uri: str
    token_endpoint: str

    @property
    def issuer(self) -> str:
        return f"https://cognito-idp.{self.region}.amazonaws.com/{self.user_pool_id}"

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> "StaffProvider":
        read = lambda name: (environ.get(name) or "").strip()  # noqa: E731
        provider = cls(read("MCP_STAFF_USER_POOL_ID"), read("MCP_STAFF_REGION"), read("MCP_STAFF_CLIENT_ID"),
                       read("MCP_STAFF_REDIRECT_URI"), read("MCP_STAFF_TOKEN_ENDPOINT"))
        provider.validate(read("MCP_ORIGIN"))
        return provider

    def validate(self, origin: str = "") -> None:
        if not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d_[A-Za-z0-9]+", self.user_pool_id) or self.user_pool_id.split("_")[0] != self.region:
            raise ProviderConfigError("user pool and region are not a matching Cognito pool")
        if not re.fullmatch(r"[a-z0-9]{10,64}", self.client_id):
            raise ProviderConfigError("client id is not a Cognito app client id")
        expected = origin + CALLBACK_PATH if origin else None
        if not re.fullmatch(r"https://[a-z0-9.-]+(?::\d+)?" + re.escape(CALLBACK_PATH), self.redirect_uri) or (expected and self.redirect_uri != expected):
            raise ProviderConfigError("redirect is not the exact HTTPS /mcp/callback of the configured origin")
        if not re.fullmatch(r"https://[a-z0-9-]+\.auth\.[a-z0-9-]+\.amazoncognito\.com/oauth2/token", self.token_endpoint):
            raise ProviderConfigError("token endpoint is not a Cognito hosted domain /oauth2/token")

    def verify_token(self, token: str, use: str, *, jwks: Callable[[str], Mapping[str, Any]], now: int) -> dict[str, Any]:
        """Verify one Cognito token for this pool and client. Raises InvalidProviderToken; never returns unverified claims."""
        try:
            header_part, payload_part, signature_part = token.split(".")
            header = json.loads(_b64(header_part))
            claims = json.loads(_b64(payload_part))
            signature = _b64(signature_part)
        except (ValueError, UnicodeError):
            raise InvalidProviderToken("malformed") from None
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not isinstance(claims, dict):
            raise InvalidProviderToken("algorithm")
        key = next((entry for entry in jwks(self.issuer).get("keys", []) if entry.get("kid") == header["kid"] and entry.get("kty") == "RSA"), None)
        if key is None:
            raise InvalidProviderToken("unknown key")
        try:
            public = rsa.RSAPublicNumbers(int.from_bytes(_b64(key["e"]), "big"), int.from_bytes(_b64(key["n"]), "big")).public_key()
            public.verify(signature, f"{header_part}.{payload_part}".encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
        except (InvalidSignature, KeyError, ValueError):
            raise InvalidProviderToken("signature") from None
        audience = claims.get("aud") if use == "id" else claims.get("client_id")
        expiry = claims.get("exp")
        if (claims.get("iss") != self.issuer or claims.get("token_use") != use or audience != self.client_id
                or isinstance(expiry, bool) or not isinstance(expiry, int) or expiry <= now
                or not isinstance(claims.get("sub"), str) or not claims["sub"]):
            raise InvalidProviderToken("claims")
        return claims

    def verify_pair(self, id_token: str, access_token: str, *, jwks: Callable[[str], Mapping[str, Any]], now: int,
                    nonce: str | None = None, newer_than: int | None = None) -> StaffIdentity:
        """An ID token and access token from one login of one staff member.

        `nonce` is checked on the initial ID token only (a refresh response carries none). `newer_than` demands an authentication time after
        that instant, so a reconnect after the previous deadline must prove a fresh sign-in.
        """
        id_claims = self.verify_token(id_token, "id", jwks=jwks, now=now)
        access_claims = self.verify_token(access_token, "access", jwks=jwks, now=now)
        if nonce is not None and id_claims.get("nonce") != nonce:
            raise InvalidProviderToken("nonce")
        auth_time = id_claims.get("auth_time")
        if (id_claims["sub"] != access_claims["sub"] or isinstance(auth_time, bool) or not isinstance(auth_time, int)
                or access_claims.get("auth_time") != auth_time or auth_time > now + CLOCK_LEEWAY):
            raise InvalidProviderToken("login mismatch")
        username = access_claims.get("username")
        if not isinstance(username, str) or not username or id_claims.get("cognito:username") != username:
            raise InvalidProviderToken("username mismatch")
        if newer_than is not None and auth_time <= newer_than:
            raise InvalidProviderToken("authentication is not fresh")
        groups = tuple(group for group in id_claims.get("cognito:groups", []) if isinstance(group, str))
        if not any(group.strip().lower() in STAFF_GROUPS for group in groups):
            raise InvalidProviderToken("not staff")
        return StaffIdentity(id_claims["sub"], username, auth_time, groups, min(id_claims["exp"], access_claims["exp"]))


def fetch_jwks(issuer: str, *, opener: Callable[..., Any] = urllib.request.urlopen, timeout: float = 3.0) -> Mapping[str, Any]:
    """The pool's signing keys, fetched from the configured issuer only."""
    if not re.fullmatch(r"https://cognito-idp\.[a-z0-9-]+\.amazonaws\.com/[A-Za-z0-9_-]+", issuer):
        raise ProviderConfigError("issuer")
    with opener(issuer + "/.well-known/jwks.json", timeout=timeout) as response:
        return json.loads(response.read())


def now() -> int:
    return int(time.time())
