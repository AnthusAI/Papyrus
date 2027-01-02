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

from staff_provider import InvalidProviderToken
from staff_upstream import DirectoryUnavailable, ProviderAmbiguous, ProviderNotConsumed, ProviderRejected

MAX_LIFETIME = 7 * 24 * 60 * 60
CODE_LIFETIME = 300
# A pending authorization (the request the host started, any provider credentials escrowed while the person signs in) lives
# ten minutes from creation and is never extended; approval consumes it once, denial and expiry discard it.
PENDING_LIFETIME = 600
PENDING_PREFIX = "pending#"
ACCESS_LIFETIME = 15 * 60
# Records written before renewable grants carry no schema. They are bounded by their original deadline and are never
# upgraded by inference: verify, exchange and refresh refuse them, so the person authorizes again on the same connection.
SCHEMA = 2
# A grant refreshes at most once per interval; a legitimate client needs one rotation per access lifetime.
MIN_REFRESH_INTERVAL = 5

# A staff connection renews its upstream credentials inside this service. The reservation outlives the function's own timeout, so an invocation
# that is still running when another arrives is always inside it, and one that has ended without committing is always past it.
RESERVATION_TTL = 30
# A new staff connection must come from a sign-in this recent, so a reconnect after the hard deadline is a fresh authentication and never a replay.
# The site pools use the classic Cognito hosted UI, which ignores prompt=login and max_age and reuses its browser session (one hour) when the
# person approves, so a sign-in as old as that session is a genuine sign-in by this person in this browser. The window is that session plus the
# ten-minute pending request, so an approval after a recent sign-in never fails; the seven-day deadline is far outside it.
FRESH_AUTH_WINDOW = 60 * 60 + 600
# The reviewed client's refresh token validity; the deadline is recorded once from the first successful exchange and never extended.
PROVIDER_REFRESH_LIFETIME = 7 * 24 * 60 * 60

audit_log = logging.getLogger("mcp-oauth.audit")


class InvalidGrant(Exception):
    pass


class SignInRefused(InvalidGrant):
    """The provider sign-in behind an approval was not usable (stale, mismatched, spent). Signing in again can fix it; `reason` is a fixed label."""
    def __init__(self, reason: str):
        super().__init__()
        self.reason = reason


class NotPermitted(InvalidGrant):
    """The sign-in was genuine but the person may not publish here, so signing in again changes nothing."""


class InvalidClient(InvalidGrant):
    """The presented client_id is not the one the grant was issued to; reported as invalid_client."""


class GrantUnavailable(Exception):
    """Grant state could not be committed after concurrent changes."""


class Contended(Exception):
    """A concurrent write won before any provider call was made; the caller re-reads and tries again."""


class UpstreamBusy(GrantUnavailable):
    """Another request holds the renewal reservation; retryable, and neither calls the provider nor changes anything."""


class RateLimited(GrantUnavailable):
    """Refresh arrived faster than the per-grant bound; retryable, and changes nothing."""


class Store(Protocol):
    def create(self, key: str, value: dict[str, Any]) -> bool: ...
    def get(self, key: str) -> dict[str, Any] | None: ...
    def replace(self, key: str, version: int, value: dict[str, Any]) -> bool: ...
    def rotate(self, key: str, version: int, value: dict[str, Any], spent: str) -> bool: ...
    def is_spent(self, key: str, spent: str) -> bool: ...
    def query_owner(self, owner: str, limit: int, cursor: str | None) -> tuple[list[tuple[str, dict[str, Any]]], str | None]: ...


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def owner_key(origin: str, kind: str, subject: str) -> str:
    """Partition key of the sparse owner index: an unambiguous (length-delimited JSON) encoding of site, identity kind and verified subject."""
    return hashlib.sha256(json.dumps(["papyrus-mcp-owner-v1", origin, kind, subject], separators=(",", ":")).encode()).hexdigest()


LIST_LIMIT = 50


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
    def __init__(self, store: Store, origin: str, *, clock=time.time, audit=None, upstream_revoke=None, staff=None):
        self.store, self.origin, self.clock, self.staff = store, origin, clock, staff
        # Optional provider revocation, called with the dropped credentials after local revocation is durable. A failure never restores access.
        self.upstream_revoke = upstream_revoke
        self._audit = audit or (lambda event: audit_log.info(json.dumps(event, sort_keys=True, separators=(",", ":"))))

    def audit(self, stage: str, outcome: str, key: str | None = None, **detail: Any) -> None:
        """Stage, outcome and a one-way grant identifier only: never a token, code, verifier or upstream credential.
        Issuing also records the grant kind and its expiry time, which are neither secret nor identifying."""
        self._audit({"stage": stage, "outcome": outcome, "grant": digest(key)[:16] if key else "-", **detail})

    @staticmethod
    def renewable(row: dict[str, Any] | None) -> bool:
        return bool(row) and row.get("schema") == SCHEMA

    @staticmethod
    def _check_principal(principal: Any) -> str:
        if not isinstance(principal, dict):
            raise InvalidGrant()
        if principal.get("kind") == "reader":
            subject = principal.get("siteSubject", "")
            if not isinstance(subject, str) or not re.fullmatch(r"ss1_[A-Za-z0-9_-]{43}", subject):
                raise InvalidGrant()
        elif principal.get("kind") == "staff":
            if not all(isinstance(principal.get(key), str) and principal[key] for key in ("subject", "accessToken", "idToken")):
                raise InvalidGrant()
            subject = principal["subject"]
        else:
            raise InvalidGrant()
        return subject

    def issue_code(self, *, client: str, redirect: str, resource: str, challenge: str,
                   principal: dict[str, Any], upstream_expiry: int, transaction_id: str) -> str:
        now = int(self.clock())
        if resource != self.origin + "/api/mcp" or not client or not redirect or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", transaction_id):
            raise InvalidGrant()
        subject = self._check_principal(principal)
        expires = min(now + MAX_LIFETIME, upstream_expiry)
        if expires <= now:
            raise InvalidGrant()
        key, secret = transaction_id, token()
        row = {"schema": SCHEMA, "version": 0, "client": client, "redirect": redirect, "resource": resource,
               "challenge": challenge, "principal": principal, "expires": expires, "storage_expiry": max(expires, now + CODE_LIFETIME),
               "code_expires": min(now + CODE_LIFETIME, expires), "code": digest(secret),
               "state": "code", "approved": now, "owner": owner_key(self.origin, principal["kind"], subject)}

        if not self.store.create(key, row):
            self.audit("issue", "refused", key)
            raise InvalidGrant()
        self.audit("issue", "ok", key, kind="short", expires=expires)
        return key + "." + secret

    def issue_staff_code(self, *, client: str, redirect: str, resource: str, challenge: str, transaction_id: str,
                         upstream_code: str, upstream_verifier: str, nonce: str) -> str:
        """Exchange the upstream authorization code here, so no upstream credential ever reaches the host or the CMS, and open a staff grant."""
        if self.staff is None:
            self.audit("issue_staff", "unavailable", transaction_id)   # this service was started without the staff provider
            raise InvalidGrant()
        now = int(self.clock())
        if (resource != self.origin + "/api/mcp" or not client or not redirect or not nonce or not upstream_code
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", transaction_id)
                or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", upstream_verifier)):
            raise InvalidGrant()
        try:
            tokens = self.staff.exchange_code(upstream_code, upstream_verifier)
        except ProviderNotConsumed:
            self.audit("issue_staff", "unavailable", transaction_id)
            raise GrantUnavailable("Provider unavailable") from None
        except (ProviderRejected, ProviderAmbiguous) as error:
            reason = "provider_rejected" if isinstance(error, ProviderRejected) else "provider_ambiguous"
            self.audit("issue_staff", "refused", transaction_id, reason=reason)
            raise SignInRefused(reason) from None
        if not tokens.refresh_token:
            self.audit("issue_staff", "refused", transaction_id, reason="no_refresh_token")
            raise SignInRefused("no_refresh_token")
        try:
            identity = self.staff.provider.verify_pair(tokens.id_token, tokens.access_token, jwks=self.staff.jwks, now=now,
                                                       nonce=nonce, newer_than=now - FRESH_AUTH_WINDOW - 1)
        except InvalidProviderToken as error:
            self.staff.revoke(tokens.refresh_token)
            reason = re.sub(r"[^a-z0-9]+", "_", str(error).lower()).strip("_")[:40] or "invalid"   # a fixed label from the verifier, never token text
            self.audit("issue_staff", "refused", transaction_id, reason=reason)
            if reason == "not_staff":
                raise NotPermitted() from None
            raise SignInRefused(reason) from None
        try:
            allowed = self.staff.permitted(identity.username, identity.subject)
        except DirectoryUnavailable:
            self.staff.revoke(tokens.refresh_token)
            raise GrantUnavailable("Directory unavailable") from None
        if not allowed:
            self.staff.revoke(tokens.refresh_token)
            self.audit("issue_staff", "refused", transaction_id, reason="not_permitted")
            raise NotPermitted()
        deadline = now + PROVIDER_REFRESH_LIFETIME
        expires = min(now + MAX_LIFETIME, deadline)
        key, secret = transaction_id, token()
        row = {"schema": SCHEMA, "version": 0, "client": client, "redirect": redirect, "resource": resource,
               "challenge": challenge, "expires": expires, "storage_expiry": max(expires, now + CODE_LIFETIME),
               "code_expires": min(now + CODE_LIFETIME, expires), "code": digest(secret), "state": "code",
               "approved": now, "owner": owner_key(self.origin, "staff", identity.subject),
               "principal": {"kind": "staff", "subject": identity.subject, "idToken": tokens.id_token, "expiresAt": identity.expires_at},
               "staff": {"refresh": tokens.refresh_token, "id_exp": identity.expires_at, "username": identity.username,
                         "auth_time": identity.auth_time, "deadline": deadline}}
        try:
            created = self.store.create(key, row)
        except Exception:
            self.staff.revoke(tokens.refresh_token)   # confirmed provider success without durable storage: retire what we cannot keep
            raise
        if not created:
            self.staff.revoke(tokens.refresh_token)
            self.audit("issue_staff", "refused", key, reason="duplicate")
            raise InvalidGrant()
        self.audit("issue_staff", "ok", key, kind="renewable_staff", expires=expires)
        return key + "." + secret

    # --- Pending authorization: the request survives sign-in, in one browser, for ten minutes -----------------------

    def pending_create(self, *, client: str, redirect: str, resource: str, challenge: str, host_state: str, client_name: str) -> dict[str, str]:
        now = int(self.clock())
        if (resource != self.origin + "/api/mcp" or not client or not redirect or len(host_state) > 1024 or not client_name or len(client_name) > 200
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge)):
            self.audit("pending_create", "refused")
            raise InvalidGrant()
        key, secret = token(), token()
        # The browser holds `key.secret`; the record holds only a digest of the secret. The CSRF value, and later the provider
        # state, nonce and PKCE verifier, are independent random values and never derive from one another.
        row = {"schema": SCHEMA, "version": 0, "kind": "pending", "status": "open", "client": client, "client_name": client_name, "redirect": redirect,
               "resource": resource, "challenge": challenge, "host_state": host_state, "csrf": token(),
               "binding": digest(secret), "expires": now + PENDING_LIFETIME, "storage_expiry": now + PENDING_LIFETIME,
               "provider": None, "staff_upstream": None}
        if not self.store.create(PENDING_PREFIX + key, row):
            self.audit("pending_create", "refused", key)
            raise InvalidGrant()
        self.audit("pending_create", "ok", key)
        return {"handle": key + "." + secret}

    def _pending(self, handle: str, stage: str, *, allow: tuple[str, ...] = ("open", "signed_in")) -> tuple[str, dict[str, Any]]:
        try:
            key, secret = split(handle)
        except (InvalidGrant, UnicodeError, ValueError):
            self.audit(stage, "refused")
            raise InvalidGrant()
        row = self.store.get(PENDING_PREFIX + key)
        now = int(self.clock())
        if (not row or row.get("kind") != "pending" or row["status"] not in allow or now >= row["expires"]
                or row["resource"] != self.origin + "/api/mcp" or not hmac.compare_digest(row["binding"], digest(secret))):
            self.audit(stage, "refused", key)
            raise InvalidGrant()
        return key, row

    def _pending_write(self, key: str, row: dict[str, Any], stage: str, **changes: Any) -> dict[str, Any]:
        updated = dict(row, version=row["version"] + 1, **changes)
        if not self.store.replace(PENDING_PREFIX + key, row["version"], updated):
            self.audit(stage, "refused", key)
            raise InvalidGrant()
        return updated

    def pending_read(self, handle: str) -> dict[str, Any]:
        _key, row = self._pending(handle, "pending_read")
        # A staff identity is only verified when approval redeems the escrowed code, so the page names it generically.
        identity = {"kind": "staff", "subject": "newsroom account"} if row.get("staff_upstream") else None
        return {"client": row["client"], "client_name": row["client_name"], "redirect": row["redirect"], "resource": row["resource"], "host_state": row["host_state"],
                "csrf": row["csrf"], "status": row["status"], "identity": identity, "expires": row["expires"]}

    def pending_provider_start(self, handle: str) -> dict[str, str]:
        key, row = self._pending(handle, "pending_provider_start", allow=("open",))
        provider = {"state": token(), "nonce": token(), "verifier": token()}
        self._pending_write(key, row, "pending_provider_start", provider=provider)
        self.audit("pending_provider_start", "ok", key)
        return {"provider_state": provider["state"], "nonce": provider["nonce"], "code_challenge": pkce(provider["verifier"])}

    def pending_provider_complete(self, handle: str, provider_state: str, upstream_code: str) -> dict[str, Any]:
        """The upstream provider returned: escrow its single-use code with the verifier and nonce that never leave this service.

        Nothing is exchanged yet. Approval hands all three to `issue_staff_code`, so no upstream credential exists before consent.
        """
        key, row = self._pending(handle, "pending_provider_complete", allow=("open",))
        provider = row.get("provider")
        try:
            matches = bool(provider) and hmac.compare_digest(provider["state"], provider_state)
        except (UnicodeError, ValueError, TypeError):
            matches = False
        if not matches or not upstream_code:
            self.audit("pending_provider_complete", "refused", key)
            raise InvalidGrant()
        self._pending_write(key, row, "pending_provider_complete", status="signed_in", provider=None,
                            staff_upstream={"code": upstream_code, "verifier": provider["verifier"], "nonce": provider["nonce"]})
        self.audit("pending_provider_complete", "ok", key)
        return self.pending_read(handle)

    def pending_approve(self, handle: str, *, kind: str, principal: dict[str, Any] | None = None,
                        upstream_expiry: int | None = None) -> dict[str, str]:
        """Consume the pending request exactly once and issue the host's code for the chosen identity only."""
        key, row = self._pending(handle, "pending_approve")
        if principal is None:
            # The renewable staff path: only the escrowed provider code can stand behind a staff identity the browser did not supply.
            upstream = row.get("staff_upstream")
            if kind != "staff" or not upstream:
                self.audit("pending_approve", "refused", key)
                raise InvalidGrant()
            self._pending_write(key, row, "pending_approve", status="consumed", provider=None, staff_upstream=None)
            try:
                code = self.issue_staff_code(client=row["client"], redirect=row["redirect"], resource=row["resource"], challenge=row["challenge"],
                                             transaction_id=key, upstream_code=upstream["code"], upstream_verifier=upstream["verifier"], nonce=upstream["nonce"])
            except SignInRefused:
                self._reopen_pending(key)   # the single-use upstream code is spent; the same browser may sign in again for this connection
                raise
        else:
            # A verified browser-session identity, chosen explicitly. Any escrowed provider code is discarded unredeemed.
            if principal.get("kind") != kind or not isinstance(upstream_expiry, int) or isinstance(upstream_expiry, bool):
                self.audit("pending_approve", "refused", key)
                raise InvalidGrant()
            self._check_principal(principal)
            self._pending_write(key, row, "pending_approve", status="consumed", provider=None, staff_upstream=None)
            code = self.issue_code(client=row["client"], redirect=row["redirect"], resource=row["resource"], challenge=row["challenge"],
                                   principal=principal, upstream_expiry=upstream_expiry, transaction_id=key)
        self.audit("pending_approve", "ok", key)
        return {"code": code}

    def _reopen_pending(self, key: str) -> None:
        """After an unusable provider sign-in, let the person start the provider again on the same pending request. Best effort and bounded by its own expiry."""
        current = self.store.get(PENDING_PREFIX + key)
        if current and current.get("kind") == "pending" and current.get("status") == "consumed" and int(self.clock()) < current["expires"]:
            self.store.replace(PENDING_PREFIX + key, current["version"], dict(current, status="open", provider=None, staff_upstream=None, version=current["version"] + 1))

    def pending_deny(self, handle: str) -> dict[str, Any]:
        """Discard the pending request and the unredeemed upstream code escrowed with it."""
        key, row = self._pending(handle, "pending_deny")
        self._pending_write(key, row, "pending_deny", status="denied", principal=None, provider=None, staff_upstream=None)
        self.audit("pending_deny", "ok", key)
        return {}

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
                     and row["redirect"] == redirect and row["resource"] == resource == self.origin + "/api/mcp"
                     and re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier) is not None and hmac.compare_digest(row["code"], digest(secret))
                     and hmac.compare_digest(row["challenge"], pkce(verifier)))
        except (UnicodeError, ValueError):
            valid = False
        if not valid or row is None:
            self.audit("exchange", "refused", key)
            raise InvalidGrant()
        if row["client"] != client:
            self.audit("exchange", "refused", key)
            raise InvalidClient()
        try:
            tokens = self._rotate(key, row, now)
        except InvalidGrant:
            self.audit("exchange", "refused", key)
            raise
        self.audit("exchange", "ok", key)
        return tokens

    def _rotate(self, key: str, row: dict[str, Any], now: int, *, spent: str | None = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        access, refresh = token(), token()
        updated = dict(row, state="active", access=digest(access), refresh=digest(refresh),
                       **({} if spent is None else {"refreshed_at": now}), **(extra or {}),
                       access_expires=min(now + ACCESS_LIFETIME, row["expires"]), version=row["version"] + 1)
        if "staff" in updated:
            updated["access_expires"] = min(updated["access_expires"], updated["staff"]["id_exp"])
            if updated["access_expires"] <= now:
                raise InvalidGrant()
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
            if (not row or not self.renewable(row) or row["state"] != "active" or now >= row["expires"]
                    or row["resource"] != resource or resource != self.origin + "/api/mcp"):
                self.audit("refresh", "refused", key)
                raise InvalidGrant()
            current = hmac.compare_digest(secret_hash, row["refresh"])
            if row["client"] != client:
                self.audit("refresh", "refused", key)
                raise (InvalidClient if current else InvalidGrant)()
            if current:
                if now - row.get("refreshed_at", -MIN_REFRESH_INTERVAL) < MIN_REFRESH_INTERVAL:
                    self.audit("refresh", "rate_limited", key)
                    raise RateLimited("Refresh too frequent")
                if "staff" in row:
                    try:
                        tokens = self._refresh_staff(key, row, now, secret_hash)
                    except Contended:
                        continue
                else:
                    try:
                        tokens = self._rotate(key, row, now, spent=secret_hash)
                    except InvalidGrant:
                        continue
                self.audit("refresh", "ok", key)
                return tokens
            if secret_hash in row.get("used_refresh", []) or self.store.is_spent(key, secret_hash):
                if self._revoke_row(key, row, None):
                    self.audit("refresh", "replay_revoked", key)
                    raise InvalidGrant()
                continue
            self.audit("refresh", "refused", key)
            raise InvalidGrant()
        self.audit("refresh", "unavailable", key)
        raise GrantUnavailable("Refresh contention")

    def _revoke_row(self, key: str, row: dict[str, Any], outcome: str | None) -> bool:
        """Terminal and permanent: a revoked grant is never reopened, whatever a late provider response or a restored role says."""
        revoked = dict(row, state="revoked", principal=None, reservation=None, version=row["version"] + 1)
        retired = (row.get("staff") or {}).get("refresh")
        revoked.pop("staff", None)
        done = self.store.replace(key, row["version"], revoked)
        if done:
            if outcome:
                self.audit("staff", outcome, key)
            if retired and self.staff is not None:
                self.staff.revoke(retired)
        return done

    def _staff_allowed(self, key: str, row: dict[str, Any]) -> bool:
        """The verified subject's current publication permission. Removal or a changed subject revokes; an outage is GrantUnavailable."""
        staff = row["staff"]
        try:
            allowed = self.staff.permitted(staff["username"], row["principal"]["subject"])
        except DirectoryUnavailable:
            self.audit("staff", "directory_unavailable", key)
            raise GrantUnavailable("Directory unavailable") from None
        if not allowed:
            self._revoke_row(key, row, "permission_revoked")
        return allowed

    def _refresh_staff(self, key: str, row: dict[str, Any], now: int, spent: str) -> dict[str, Any]:
        if self.staff is None or not isinstance(row.get("principal"), dict):
            raise InvalidGrant()
        reservation = row.get("reservation")
        if reservation:
            if now < reservation["expires"]:
                self.audit("refresh", "upstream_busy", key)
                raise UpstreamBusy("Renewal in progress")
            # A reservation that expired uncommitted means the provider outcome is unknown: the credential may be spent. Fail closed.
            self._revoke_row(key, row, "reservation_expired")
            raise InvalidGrant()
        if not self._staff_allowed(key, row):
            raise InvalidGrant()
        window_end = min(now + ACCESS_LIFETIME, row["expires"])
        if row["staff"]["id_exp"] >= window_end:
            return self._rotate(key, row, now, spent=spent)
        # The stored ID token cannot cover the next access window: renew upstream, once, under a fenced reservation.
        reserved = dict(row, reservation={"id": token(), "expires": now + RESERVATION_TTL}, version=row["version"] + 1)
        if not self.store.replace(key, row["version"], reserved):
            raise Contended()
        try:
            fresh = self.staff.refresh(row["staff"]["refresh"])
        except ProviderNotConsumed:
            # Cognito did not touch the credential. Clear the reservation (if a revoke won meanwhile the clear loses, which is correct).
            self.store.replace(key, reserved["version"], dict(reserved, reservation=None, version=reserved["version"] + 1))
            self.audit("refresh", "provider_unavailable", key)
            raise GrantUnavailable("Provider unavailable") from None
        except (ProviderRejected, ProviderAmbiguous):
            self._revoke_row(key, reserved, "provider_refused")
            raise InvalidGrant() from None
        try:
            if not fresh.refresh_token:
                raise InvalidProviderToken("no replacement refresh token")
            identity = self.staff.provider.verify_pair(fresh.id_token, fresh.access_token, jwks=self.staff.jwks, now=now)
            held = row["staff"]
            if (identity.subject != row["principal"]["subject"] or identity.username != held["username"] or identity.auth_time != held["auth_time"]
                    or identity.expires_at < window_end):
                raise InvalidProviderToken("replacement does not match the connection")
        except InvalidProviderToken:
            if fresh.refresh_token:
                self.staff.revoke(fresh.refresh_token)
            self._revoke_row(key, reserved, "provider_mismatch")
            raise InvalidGrant() from None
        staff = dict(row["staff"], refresh=fresh.refresh_token, id_exp=identity.expires_at)
        principal = dict(row["principal"], idToken=fresh.id_token, expiresAt=identity.expires_at)
        try:
            # One atomic write: the encrypted replacement credentials, the spent MCP refresh hash and the replacement host pair, on the reserved version.
            return self._rotate(key, reserved, now, spent=spent, extra={"staff": staff, "principal": principal, "reservation": None})
        except InvalidGrant:
            # A concurrent revoke (or any other write) took the version: the late response cannot reopen the grant, and its credential is retired.
            self.staff.revoke(fresh.refresh_token)
            self.audit("refresh", "commit_lost", key)
            raise
        except Exception:
            self.staff.revoke(fresh.refresh_token)   # confirmed provider success without durable storage: the reservation expires and the member reconnects
            self.audit("refresh", "storage_failed", key)
            raise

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
            if "staff" not in row:
                return row["principal"]
            return self._verify_staff(key, row, now)
        return None

    def _verify_staff(self, key: str, row: dict[str, Any], now: int) -> dict[str, Any] | None:
        if self.staff is None or not isinstance(row.get("principal"), dict):
            return None
        reservation = row.get("reservation")
        if reservation:
            if now < reservation["expires"]:
                raise UpstreamBusy("Renewal in progress")   # retryable service response; no tool runs while the outcome is open
            self._revoke_row(key, row, "reservation_expired")   # the provider outcome is unknown: no tool runs, the member reconnects
            return None
        if row["staff"]["id_exp"] <= now or not self._staff_allowed(key, row):
            return None
        principal = row["principal"]
        return {"kind": "staff", "subject": principal["subject"], "idToken": principal["idToken"], "expiresAt": principal.get("expiresAt")}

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
            if self._revoke_row(key, row, None):
                self.audit("revoke", "ok", key)
                return
        self.audit("revoke", "unavailable", key)
        raise GrantUnavailable("Revocation contention")

    def _owner(self, kind: str, subject: str) -> str:
        if kind not in ("staff", "reader") or not isinstance(subject, str) or not subject:
            raise InvalidGrant()
        return owner_key(self.origin, kind, subject)

    def list_owned(self, kind: str, subject: str, cursor: str | None = None) -> dict[str, Any]:
        """One page of the owner's connections. Only display fields leave this method; every row is re-checked against the owner."""
        owner = self._owner(kind, subject)
        rows, next_cursor = self.store.query_owner(owner, LIST_LIMIT, cursor)
        now = int(self.clock())
        connections = []
        for key, row in rows:
            if row.get("owner") != owner or row.get("resource") != self.origin + "/api/mcp" or not self.renewable(row):
                continue
            state = "revoked" if row["state"] == "revoked" else "expired" if now >= row["expires"] else "pending" if row["state"] == "code" else "active"
            connections.append({"id": key, "client": row["client"], "approved": row["approved"], "expires": row["expires"], "state": state})
        return {"connections": connections, "next": next_cursor}

    def disconnect(self, kind: str, subject: str, key: str) -> bool:
        """Revoke one grant owned by this verified person. False means no such connection for this owner (never says why)."""
        owner = self._owner(kind, subject)
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", key):
            return False
        for _ in range(4):
            row = self.store.get(key)
            if not row or row.get("owner") != owner or row.get("resource") != self.origin + "/api/mcp":
                self.audit("disconnect", "refused", key)
                return False
            if row["state"] == "revoked":
                self.audit("disconnect", "repeat", key)
                return True
            if self._revoke_row(key, row, None):   # also drops a renewable grant's upstream credentials and retires them at the provider
                self.audit("disconnect", "ok", key)
                self._revoke_upstream(key, row.get("principal"))
                return True
        self.audit("disconnect", "unavailable", key)
        raise GrantUnavailable("Disconnect contention")

    def _revoke_upstream(self, key: str, principal: dict[str, Any] | None) -> None:
        if not self.upstream_revoke or not principal:
            return
        try:
            self.upstream_revoke(principal)
        except Exception:
            self.audit("disconnect", "upstream_revocation_failed", key)
