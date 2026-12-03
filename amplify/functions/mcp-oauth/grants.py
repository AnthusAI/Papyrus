"""Site-bound OAuth grant state. Storage implements atomic compare-and-swap."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from typing import Any, Protocol

MAX_LIFETIME = 7 * 24 * 60 * 60
CODE_LIFETIME = 300
ACCESS_LIFETIME = 15 * 60
# Records written before renewable grants carry no schema. They are bounded by their original deadline and are never
# upgraded by inference: verify, exchange and refresh refuse them, so the person authorizes again on the same connection.
SCHEMA = 2
# A grant refreshes at most once per interval; a legitimate client needs one rotation per access lifetime.
MIN_REFRESH_INTERVAL = 5

audit_log = logging.getLogger("mcp-oauth.audit")


class InvalidGrant(Exception):
    pass


class GrantUnavailable(Exception):
    """Grant state could not be committed after concurrent changes."""


class RateLimited(GrantUnavailable):
    """Refresh arrived faster than the per-grant bound; retryable, and changes nothing."""


class Store(Protocol):
    def create(self, key: str, value: dict[str, Any]) -> bool: ...
    def get(self, key: str) -> dict[str, Any] | None: ...
    def replace(self, key: str, version: int, value: dict[str, Any]) -> bool: ...
    def rotate(self, key: str, version: int, value: dict[str, Any], spent: str) -> bool: ...
    def is_spent(self, key: str, spent: str) -> bool: ...


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def pkce(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def token() -> str:
    return secrets.token_urlsafe(32)


def split(value: str) -> tuple[str, str]:
    parts = value.split(".")
    if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_-]{43}", part) for part in parts):
        raise InvalidGrant()
    return parts[0], parts[1]


class Grants:
    def __init__(self, store: Store, origin: str, *, clock=time.time, audit=None):
        self.store, self.origin, self.clock = store, origin, clock
        self._audit = audit or (lambda event: audit_log.info(json.dumps(event, sort_keys=True, separators=(",", ":"))))

    def audit(self, stage: str, outcome: str, key: str | None = None) -> None:
        """Stage, outcome and a one-way grant identifier only: never a token, code, verifier or upstream credential."""
        self._audit({"stage": stage, "outcome": outcome, "grant": digest(key)[:16] if key else "-"})

    @staticmethod
    def renewable(row: dict[str, Any] | None) -> bool:
        return bool(row) and row.get("schema") == SCHEMA

    def issue_code(self, *, client: str, redirect: str, resource: str, challenge: str,
                   principal: dict[str, Any], upstream_expiry: int, transaction_id: str) -> str:
        now = int(self.clock())
        if resource != self.origin + "/api/mcp" or not client or not redirect or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", transaction_id):
            raise InvalidGrant()
        if principal.get("kind") == "reader":
            subject = principal.get("siteSubject", "")
            if not isinstance(subject, str) or not re.fullmatch(r"ss1_[A-Za-z0-9_-]{43}", subject):
                raise InvalidGrant()
        elif principal.get("kind") == "staff":
            if not all(isinstance(principal.get(key), str) and principal[key] for key in ("subject", "accessToken", "idToken")):
                raise InvalidGrant()
        else:
            raise InvalidGrant()
        expires = min(now + MAX_LIFETIME, upstream_expiry)
        if expires <= now:
            raise InvalidGrant()
        key, secret = transaction_id, token()
        row = {"schema": SCHEMA, "version": 0, "client": client, "redirect": redirect, "resource": resource,
               "challenge": challenge, "principal": principal, "expires": expires, "storage_expiry": max(expires, now + CODE_LIFETIME),
               "code_expires": min(now + CODE_LIFETIME, expires), "code": digest(secret),
               "state": "code"}
        if not self.store.create(key, row):
            self.audit("issue", "refused", key)
            raise InvalidGrant()
        self.audit("issue", "ok", key)
        return key + "." + secret

    def exchange(self, code: str, *, client: str, redirect: str, resource: str, verifier: str) -> dict[str, Any]:
        try:
            key, secret = split(code)
        except InvalidGrant:
            self.audit("exchange", "refused")
            raise
        row = self.store.get(key)
        now = int(self.clock())
        try:
            valid = (row is not None and self.renewable(row) and row["state"] == "code" and now < row["code_expires"]
                     and row["client"] == client and row["redirect"] == redirect and row["resource"] == resource == self.origin + "/api/mcp"
                     and re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier) is not None and hmac.compare_digest(row["code"], digest(secret))
                     and hmac.compare_digest(row["challenge"], pkce(verifier)))
        except (UnicodeError, ValueError):
            valid = False
        if not valid or row is None:
            self.audit("exchange", "refused", key)
            raise InvalidGrant()
        try:
            tokens = self._rotate(key, row, now)
        except InvalidGrant:
            self.audit("exchange", "refused", key)
            raise
        self.audit("exchange", "ok", key)
        return tokens

    def _rotate(self, key: str, row: dict[str, Any], now: int, *, spent: str | None = None) -> dict[str, Any]:
        access, refresh = token(), token()
        updated = dict(row, state="active", access=digest(access), refresh=digest(refresh),
                       **({} if spent is None else {"refreshed_at": now}),
                       access_expires=min(now + ACCESS_LIFETIME, row["expires"]), version=row["version"] + 1)
        committed = (self.store.replace(key, row["version"], updated) if spent is None
                     else self.store.rotate(key, row["version"], updated, spent))
        if not committed:
            raise InvalidGrant()
        return {"access_token": key + "." + access, "refresh_token": key + "." + refresh,
                "token_type": "Bearer", "expires_in": updated["access_expires"] - now}

    def refresh(self, value: str, *, client: str, resource: str) -> dict[str, Any]:
        try:
            key, secret = split(value)
        except InvalidGrant:
            self.audit("refresh", "refused")
            raise
        secret_hash = digest(secret)
        for _ in range(4):
            row = self.store.get(key)
            now = int(self.clock())
            if (not row or not self.renewable(row) or row["state"] != "active" or now >= row["expires"] or row["client"] != client
                    or row["resource"] != resource or resource != self.origin + "/api/mcp"):
                self.audit("refresh", "refused", key)
                raise InvalidGrant()
            if hmac.compare_digest(secret_hash, row["refresh"]):
                if now - row.get("refreshed_at", -MIN_REFRESH_INTERVAL) < MIN_REFRESH_INTERVAL:
                    self.audit("refresh", "rate_limited", key)
                    raise RateLimited("Refresh too frequent")
                try:
                    tokens = self._rotate(key, row, now, spent=secret_hash)
                except InvalidGrant:
                    continue
                self.audit("refresh", "ok", key)
                return tokens
            if secret_hash in row.get("used_refresh", []) or self.store.is_spent(key, secret_hash):
                revoked = dict(row, state="revoked", principal=None, version=row["version"] + 1)
                if self.store.replace(key, row["version"], revoked):
                    self.audit("refresh", "replay_revoked", key)
                    raise InvalidGrant()
                continue
            self.audit("refresh", "refused", key)
            raise InvalidGrant()
        self.audit("refresh", "unavailable", key)
        raise GrantUnavailable("Refresh contention")

    def verify(self, value: str, *, resource: str) -> dict[str, Any] | None:
        try:
            key, secret = split(value)
        except (InvalidGrant, UnicodeError, ValueError):
            return None
        row = self.store.get(key)
        now = int(self.clock())
        if (row and self.renewable(row) and row["state"] == "active" and row["resource"] == resource == self.origin + "/api/mcp"
                and now < row["expires"] and now < row["access_expires"]
                and hmac.compare_digest(row["access"], digest(secret))):
            return row["principal"]
        return None

    def revoke(self, value: str, *, client: str) -> None:
        try:
            key, secret = split(value)
        except (InvalidGrant, UnicodeError, ValueError):
            return
        secret_hash = digest(secret)
        authorized = False
        for _ in range(4):
            row = self.store.get(key)
            if not row or row["state"] == "revoked" or row["client"] != client or row["resource"] != self.origin + "/api/mcp":
                self.audit("revoke", "refused", key)
                return
            if not authorized:
                authorized = secret_hash in [row.get("access"), row.get("refresh"), *row.get("used_refresh", [])] or self.store.is_spent(key, secret_hash)
                if not authorized:
                    self.audit("revoke", "refused", key)
                    return
            if self.store.replace(key, row["version"], dict(row, state="revoked", principal=None, version=row["version"] + 1)):
                self.audit("revoke", "ok", key)
                return
        self.audit("revoke", "unavailable", key)
        raise GrantUnavailable("Revocation contention")
