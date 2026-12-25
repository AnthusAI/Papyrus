"""The site owner's LinkedIn author: a company page (default) or a member, connected with OAuth 2.0 Authorization Code, keys in SSM SecureString.

The owner brings their own LinkedIn developer app, approved for the Community Management API (a company page posts with ``w_organization_social``) or using Share on LinkedIn
(a member posts with ``w_member_social``). The client secret and the tokens live only in SSM SecureString, per site and author, and no operation here ever returns them.

Parameters, under ``/papyrus/<siteId>/announcements/linkedin``:

- ``client-secret``: the developer app's client secret (write only).
- ``<authorId>/access-token``: JSON ``{"token", "expiresAt"}``. LinkedIn's access token lasts sixty days.
- ``<authorId>/refresh-token``: kept only when LinkedIn issued one (it does so for approved partners); the refresh token lasts a year and a refresh does not extend it.

An author whose access token expired and who has no refresh token needs to sign in again: the connection is marked "needs reconnecting" and the site's announcements are paused,
as for X. ``status`` says how many days of access are left and warns before they run out, so a person signs in again while posts still go.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .x_account import (CONNECTED, NEEDS_RECONNECTING, NOT_CONNECTED, AnnouncementError, ConnectionStore, ParameterStore, PauseStore, utc_iso)

CONNECTION_ID = "linkedin"
ORGANIZATION = "organization"
PERSON = "person"
AUTHOR_TYPES = (ORGANIZATION, PERSON)
SCOPES_BY_AUTHOR_TYPE = {ORGANIZATION: ("w_organization_social",), PERSON: ("w_member_social", "openid", "profile")}
AUTHOR_URN_PREFIX = {ORGANIZATION: "urn:li:organization:", PERSON: "urn:li:person:"}
SECONDS_PER_DAY = 86400
WARN_WITHIN_DAYS = 10
CALLBACK_PATH = "/settings/announcements/linkedin/callback"


@dataclass(frozen=True)
class LinkedInEndpoints:
    authorize_url: str = "https://www.linkedin.com/oauth/v2/authorization"
    token_url: str = "https://www.linkedin.com/oauth/v2/accessToken"
    userinfo_url: str = "https://api.linkedin.com/v2/userinfo"


class LinkedInRefusedAnswer(Exception):
    """LinkedIn answered an error status. The body is LinkedIn's own message; it holds no secret of ours."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"LinkedIn answered {status}: {body}")
        self.status = status
        self.body = body

    @property
    def message(self) -> str:
        try:
            parsed = json.loads(self.body)
        except ValueError:
            return self.body
        return str(parsed.get("error_description") or parsed.get("message") or parsed.get("error") or self.body)


def secret_name(site_id: str) -> str:
    return f"/papyrus/{site_id}/announcements/linkedin/client-secret"


def sender_installed_name(site_id: str) -> str:
    """The parameter the site's notifications plugin creates when it installs the LinkedIn sender, so ``set_mode`` can tell a site that has one from a site that does not."""
    return f"/papyrus/{site_id}/announcements/linkedin/sender"


def access_token_name(site_id: str, author_id: str) -> str:
    return f"/papyrus/{site_id}/announcements/linkedin/{author_id}/access-token"


def refresh_token_name(site_id: str, author_id: str) -> str:
    return f"/papyrus/{site_id}/announcements/linkedin/{author_id}/refresh-token"


def author_urn(author_type: str, author_id: str) -> str:
    return AUTHOR_URN_PREFIX[author_type] + author_id


def callback_address(origin: str, newsroom_base_path: str = "/newsroom") -> str:
    return f"{origin.rstrip('/')}{newsroom_base_path.rstrip('/')}{CALLBACK_PATH}"


def _send(request: urllib.request.Request) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        raise LinkedInRefusedAnswer(error.code, error.read().decode(errors="replace")) from error
    except urllib.error.URLError as error:
        raise AnnouncementError("linkedin_unreachable", f"LinkedIn could not be reached: {error.reason}") from error
    return json.loads(body) if body else {}


def post_form(url: str, form: dict[str, str]) -> dict[str, Any]:
    request = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(), method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
    return _send(request)


def get_json(url: str, access_token: str) -> dict[str, Any]:
    return _send(urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"}))


MODES = ("off", "dry_run", "on")


class ConnectionRowPauses:
    """LinkedIn's own pause, kept on its connection row: LinkedIn running out of access must never pause X."""

    def __init__(self, connection: ConnectionStore) -> None:
        self.connection = connection

    def pause(self, reason: str, detail: str, by: str, at: str) -> None:
        self.connection.save({"pauseReason": reason, "pauseDetail": detail, "pausedBy": by, "pausedAt": at})

    def resume_if(self, reason: str) -> None:
        if (self.connection.get() or {}).get("pauseReason") == reason:
            self.connection.save({"pauseReason": None, "pauseDetail": None, "pausedBy": None, "pausedAt": None})


class LinkedInAccounts:
    def __init__(self, *, site_id: str, endpoints: LinkedInEndpoints, parameters: ParameterStore, connection: ConnectionStore, pauses: PauseStore,
                 lease_seconds: float, clock: Any = time.time, sleep: Any = time.sleep, post_form: Any = post_form, get_json: Any = get_json) -> None:
        self.site_id = site_id
        self.endpoints = endpoints
        self.parameters = parameters
        self.connection = connection
        self.pauses = pauses
        self.lease_seconds = lease_seconds
        self.clock = clock
        self.sleep = sleep
        self.post_form = post_form
        self.get_json = get_json

    def save_app(self, client_id: str, client_secret: str, by: str) -> dict[str, Any]:
        client_id, client_secret = client_id.strip(), client_secret.strip()
        if not client_id or not client_secret:
            raise AnnouncementError("app_keys_missing", "Enter both the client ID and the client secret from your LinkedIn developer app.")
        self.parameters.put(secret_name(self.site_id), client_secret)
        self.connection.save({"clientId": client_id, "secretSavedAt": utc_iso(self.clock()), "secretSavedBy": by})
        return self.status()

    def set_author(self, author_type: str, author_id: str | None, by: str) -> dict[str, Any]:
        """Choose who posts: ``organization`` (a company page, whose numeric id is given) or ``person`` (the member who signs in, whose id LinkedIn tells us)."""
        if author_type not in AUTHOR_TYPES:
            raise AnnouncementError("author_type_invalid", "Choose organization (a company page) or person (a member).")
        author_id = (author_id or "").strip()
        if author_type == ORGANIZATION and not author_id.isdigit():
            raise AnnouncementError("organization_id_invalid", "Give the company page's numeric id, the number in its admin address (linkedin.com/company/<number>/admin).")
        current = self.connection.get() or {}
        if current.get("authorType") not in (None, author_type) or (current.get("authorId") and author_id and current.get("authorId") != author_id):
            self._forget_tokens(current)
        self.connection.save({"authorType": author_type, "authorId": author_id or None, "authorChosenBy": by,
                              **({"status": NOT_CONNECTED, "statusReason": None, "accessExpiresAt": None} if current.get("authorType") not in (None, author_type) else {})})
        return self.status()

    def set_mode(self, mode: str, by: str) -> dict[str, Any]:
        """Off (the default, nothing is announced on LinkedIn), Dry run (drafts and checks, sends nothing) or On. A site's X mode is its own."""
        if mode not in MODES:
            raise AnnouncementError("mode_invalid", "Choose off, dry_run or on.")
        row = self.connection.get() or {}
        if mode != "off" and row.get("status") != CONNECTED:
            raise AnnouncementError("account_needed", "Connect LinkedIn before choosing Dry run or On.")
        if mode == "on" and not self.parameters.get(sender_installed_name(self.site_id)):
            raise AnnouncementError("sender_missing", "This site has no LinkedIn sender installed yet, so nothing could be posted and the posts would pile up. Use dry_run until the site's next release installs it.")
        changed = (row.get("mode") or "off") != mode
        self.connection.save({"mode": mode, "modeChosenBy": by, **({"modeSince": utc_iso(self.clock())} if changed else {})})
        return self.status()

    def _forget_tokens(self, row: dict[str, Any]) -> None:
        author_id = row.get("authorId")
        if author_id:
            self.parameters.delete(access_token_name(self.site_id, author_id))
            self.parameters.delete(refresh_token_name(self.site_id, author_id))

    def _app(self) -> tuple[str, str]:
        row = self.connection.get() or {}
        client_id = row.get("clientId")
        client_secret = self.parameters.get(secret_name(self.site_id))
        if not client_id or not client_secret:
            raise AnnouncementError("app_keys_missing", "Save your LinkedIn app's client ID and client secret first.")
        return client_id, client_secret

    def _author_type(self) -> str:
        return (self.connection.get() or {}).get("authorType") or ORGANIZATION

    def _state(self, client_secret: str, nonce: str) -> str:
        mac = hmac.new(client_secret.encode(), b"state:" + nonce.encode(), hashlib.sha256).hexdigest()
        return f"{nonce}.{mac}"

    def begin(self, redirect_uri: str) -> dict[str, str]:
        """The address to send the signed-in owner to at LinkedIn, and the state the browser must see again on the way back."""
        client_id, client_secret = self._app()
        author_type = self._author_type()
        if author_type == ORGANIZATION and not (self.connection.get() or {}).get("authorId"):
            raise AnnouncementError("organization_id_missing", "Give the company page's numeric id first (set the author).")
        state = self._state(client_secret, secrets.token_urlsafe(24))
        query = urllib.parse.urlencode({"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
                                        "scope": " ".join(SCOPES_BY_AUTHOR_TYPE[author_type]), "state": state}, quote_via=urllib.parse.quote)
        return {"authorizeUrl": f"{self.endpoints.authorize_url}?{query}", "state": state}

    def complete(self, code: str, state: str, redirect_uri: str, by: str) -> dict[str, Any]:
        client_id, client_secret = self._app()
        nonce, _, _ = state.partition(".")
        if not nonce or not hmac.compare_digest(self._state(client_secret, nonce), state):
            raise AnnouncementError("state_mismatch", "This connection did not start here. Choose Connect LinkedIn again.")
        try:
            tokens = self.post_form(self.endpoints.token_url, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                                                               "client_id": client_id, "client_secret": client_secret})
        except LinkedInRefusedAnswer as error:
            raise AnnouncementError("linkedin_refused", f"LinkedIn did not accept the connection: {error.message}") from error
        if not tokens.get("access_token") or not tokens.get("expires_in"):
            raise AnnouncementError("linkedin_no_token", "LinkedIn did not return an access token.")
        author_type = self._author_type()
        granted = set(str(tokens.get("scope", "")).replace(",", " ").split())
        lacking = [scope for scope in SCOPES_BY_AUTHOR_TYPE[author_type] if scope not in granted]
        if lacking:
            raise AnnouncementError("scopes_missing", f"LinkedIn did not grant: {', '.join(lacking)}. Check that the app has the product that offers this permission and was approved.")
        row = self.connection.get() or {}
        author_id = row.get("authorId")
        if author_type == PERSON:
            try:
                author_id = str(self.get_json(self.endpoints.userinfo_url, tokens["access_token"])["sub"])
            except LinkedInRefusedAnswer as error:
                raise AnnouncementError("linkedin_refused", f"LinkedIn would not show the member's profile: {error.message}") from error
        now = self.clock()
        self._store_tokens(author_id, tokens, now)
        self.connection.save({"authorType": author_type, "authorId": author_id, "scopes": sorted(granted), "status": CONNECTED, "statusReason": None,
                              "connectedAt": utc_iso(now), "connectedBy": by, "lastRefreshAt": utc_iso(now), "lastRefreshError": None,
                              "accessExpiresAt": utc_iso(now + float(tokens["expires_in"])),
                              "refreshExpiresAt": utc_iso(now + float(tokens["refresh_token_expires_in"])) if tokens.get("refresh_token_expires_in") else None})
        self.pauses.resume_if("disconnected")
        return self.status()

    def _store_tokens(self, author_id: str, tokens: dict[str, Any], now: float) -> None:
        self.parameters.put(access_token_name(self.site_id, author_id), json.dumps({"token": tokens["access_token"], "expiresAt": now + float(tokens["expires_in"])}))
        if tokens.get("refresh_token"):
            self.parameters.put(refresh_token_name(self.site_id, author_id), tokens["refresh_token"])

    def disconnect(self, by: str) -> dict[str, Any]:
        row = self.connection.get() or {}
        if not row.get("authorId") or row.get("status") in (None, NOT_CONNECTED):
            raise AnnouncementError("not_connected", "No LinkedIn author is connected.")
        self._forget_tokens(row)
        self.connection.save({"status": NOT_CONNECTED, "statusReason": None, "scopes": [], "connectedAt": None, "lastRefreshAt": None, "lastRefreshError": None,
                              "accessExpiresAt": None, "refreshExpiresAt": None})
        self.pauses.pause("disconnected", "The LinkedIn author was disconnected.", by, utc_iso(self.clock()))
        return self.status()

    def _live_access_token(self, author_id: str) -> str | None:
        raw = self.parameters.get(access_token_name(self.site_id, author_id))
        if not raw:
            return None
        stored = json.loads(raw)
        return stored["token"] if stored["expiresAt"] > self.clock() else None

    def access_token(self, *, expected_author_id: str | None = None) -> str:
        """A valid access token for the connected author, refreshed (once, under the lease) when it ran out and LinkedIn issued a refresh token; otherwise the author must sign in again."""
        holder = secrets.token_hex(8)
        while True:
            row = self.connection.get() or {}
            author_id = row.get("authorId")
            if not author_id or row.get("status") == NOT_CONNECTED:
                raise AnnouncementError("not_connected", "No LinkedIn author is connected.")
            if expected_author_id is not None and author_id != expected_author_id:
                raise AnnouncementError("linkedin_author_changed", "The connected LinkedIn author changed.")
            if row.get("status") == NEEDS_RECONNECTING:
                raise AnnouncementError("needs_reconnecting", row.get("statusReason") or "The LinkedIn connection needs to be made again.")
            token = self._live_access_token(author_id)
            if token:
                return token
            now = self.clock()
            if self.connection.acquire_lease(holder, now, now + self.lease_seconds):
                try:
                    token = self._live_access_token(author_id)
                    return token if token else self._refresh(author_id)
                finally:
                    self.connection.release_lease(holder)
            self.sleep(0.2)

    def _refresh(self, author_id: str) -> str:
        client_id, client_secret = self._app()
        refresh = self.parameters.get(refresh_token_name(self.site_id, author_id))
        if not refresh:
            self._break("The LinkedIn access has run out and LinkedIn issued no refresh token. Sign in to LinkedIn again.")
        try:
            tokens = self.post_form(self.endpoints.token_url, {"grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id, "client_secret": client_secret})
        except LinkedInRefusedAnswer as error:
            self._break(f"LinkedIn refused to refresh the token: {error.message}")
        if not tokens.get("access_token") or not tokens.get("expires_in"):
            self._break("LinkedIn did not return a new access token.")
        now = self.clock()
        self._store_tokens(author_id, tokens, now)
        self.connection.save({"lastRefreshAt": utc_iso(now), "lastRefreshError": None, "accessExpiresAt": utc_iso(now + float(tokens["expires_in"]))})
        return tokens["access_token"]

    def _break(self, reason: str) -> None:
        now = utc_iso(self.clock())
        self.connection.save({"status": NEEDS_RECONNECTING, "statusReason": reason, "lastRefreshError": reason})
        self.pauses.pause("disconnected", reason, "system", now)
        raise AnnouncementError("needs_reconnecting", reason)

    def status(self) -> dict[str, Any]:
        """Everything the console, the commands and the agents may show of the connection. Never a secret."""
        row = self.connection.get() or {}
        author_type = row.get("authorType") or ORGANIZATION
        expires_at = row.get("accessExpiresAt")
        days_left = None
        if expires_at and row.get("status") == CONNECTED:
            from datetime import datetime, timezone

            ends = datetime.strptime(expires_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
            days_left = max(0, int((ends - self.clock()) // SECONDS_PER_DAY))
        can_refresh = bool(row.get("refreshExpiresAt"))
        return {
            "clientId": row.get("clientId"),
            "secretSaved": bool(row.get("secretSavedAt")),
            "secretSavedAt": row.get("secretSavedAt"),
            "authorType": author_type,
            "authorId": row.get("authorId"),
            "authorUrn": author_urn(author_type, row["authorId"]) if row.get("authorId") else None,
            "connection": row.get("status") or NOT_CONNECTED,
            "scopes": row.get("scopes") or [],
            "connectedAt": row.get("connectedAt"),
            "accessExpiresAt": expires_at,
            "accessDaysLeft": days_left,
            "refreshesItself": can_refresh,
            "signInAgainBy": None if can_refresh else expires_at,
            "warning": (f"LinkedIn access ends in {days_left} days; sign in to LinkedIn again before then."
                        if days_left is not None and not can_refresh and days_left <= WARN_WITHIN_DAYS else None),
            "mode": row.get("mode") or "off",
            "modeSince": row.get("modeSince"),
            "paused": bool(row.get("pauseReason")),
            "pauseReason": row.get("pauseReason"),
            "pauseDetail": row.get("pauseDetail"),
            "refreshHealth": {"healthy": row.get("status") == CONNECTED, "error": row.get("lastRefreshError")},
        }
