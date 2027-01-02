"""The grant service's own calls to Cognito for a connected staff member: token exchange, rotation, revocation and the current-permission read.

Upstream credentials never leave the grant service. The provider is the one configured in the function's environment (staff_provider.py); the
Cognito token endpoint is called without a secret because the MCP client is public. Every outcome is classified for the caller, which decides
whether the single-use credential may still be spent:

* ``ProviderRejected``: Cognito answered and refused (``invalid_grant`` and every other error). The credential is gone or was never valid.
* ``ProviderNotConsumed``: the request provably did not reach the provider's token logic (no connection, or an explicit throttle or 503). Retryable.
* ``ProviderAmbiguous``: anything else, such as a timeout or a 500. The provider may have rotated the credential; the caller must fail closed.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from staff_provider import STAFF_GROUPS, StaffProvider


class ProviderRejected(Exception):
    pass


class ProviderNotConsumed(Exception):
    pass


class ProviderAmbiguous(Exception):
    pass


class DirectoryUnavailable(Exception):
    """The site user pool could not be read. Never a reason to elevate or to convert the caller."""


Post = Callable[[str, Mapping[str, str], float], tuple[int, Mapping[str, Any]]]


def post_form(url: str, fields: Mapping[str, str], timeout: float) -> tuple[int, Mapping[str, Any]]:
    """POST a form and return (status, JSON body). Pre-connection failures are NotConsumed; any other transport failure is Ambiguous."""
    request = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - the URL is the validated Cognito token endpoint
            return response.status, _json(response.read())
    except urllib.error.HTTPError as error:
        return error.code, _json(error.read())
    except urllib.error.URLError as error:
        if isinstance(error.reason, (socket.gaierror, ConnectionRefusedError)):
            raise ProviderNotConsumed() from None
        raise ProviderAmbiguous() from None
    except (TimeoutError, OSError):
        raise ProviderAmbiguous() from None


def _json(raw: bytes) -> Mapping[str, Any]:
    try:
        value = json.loads(raw or b"{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True)
class Tokens:
    id_token: str
    access_token: str
    refresh_token: str | None


class CognitoDirectory:
    """Current enabled state and groups of one user, read with the grant service's own role on this site's pool only."""

    def __init__(self, client: Any, user_pool_id: str):
        self.client, self.user_pool_id = client, user_pool_id

    @staticmethod
    def _code(error: Exception) -> str:
        return getattr(error, "response", {}).get("Error", {}).get("Code", "")

    def current(self, username: str) -> dict[str, Any] | None:
        """None when the user no longer exists. Raises DirectoryUnavailable for every other failure."""
        try:
            user = self.client.admin_get_user(UserPoolId=self.user_pool_id, Username=username)
            groups: list[str] = []
            token: str | None = None
            while True:
                page = self.client.admin_list_groups_for_user(UserPoolId=self.user_pool_id, Username=username, **({"NextToken": token} if token else {}))
                groups.extend(group["GroupName"] for group in page.get("Groups", []))
                token = page.get("NextToken")
                if not token:
                    break
        except Exception as error:  # noqa: BLE001
            if self._code(error) == "UserNotFoundException":
                return None
            raise DirectoryUnavailable() from None
        attributes = {item["Name"]: item["Value"] for item in user.get("UserAttributes", [])}
        return {"enabled": bool(user.get("Enabled")), "username": user.get("Username"), "sub": attributes.get("sub"), "groups": groups}


class StaffUpstream:
    def __init__(self, provider: StaffProvider, *, post: Post = post_form, jwks: Callable[[str], Mapping[str, Any]], directory: Any,
                 timeout: float = 5.0):
        self.provider, self.post, self.jwks, self.directory, self.timeout = provider, post, jwks, directory, timeout

    def _tokens(self, fields: Mapping[str, str]) -> Tokens:
        status, body = self.post(self.provider.token_endpoint, {"client_id": self.provider.client_id, **fields}, self.timeout)
        if status == 200:
            id_token, access = body.get("id_token"), body.get("access_token")
            if not isinstance(id_token, str) or not isinstance(access, str) or not id_token or not access:
                raise ProviderAmbiguous()
            refresh = body.get("refresh_token")
            return Tokens(id_token, access, refresh if isinstance(refresh, str) and refresh else None)
        if status in (429, 503):
            raise ProviderNotConsumed()
        if 400 <= status < 500:
            raise ProviderRejected()
        raise ProviderAmbiguous()

    def exchange_code(self, code: str, verifier: str) -> Tokens:
        """The upstream authorization code, with the redirect and PKCE verifier the broker used. Only the configured redirect is ever sent."""
        return self._tokens({"grant_type": "authorization_code", "code": code, "redirect_uri": self.provider.redirect_uri, "code_verifier": verifier})

    def refresh(self, refresh_token: str) -> Tokens:
        return self._tokens({"grant_type": "refresh_token", "refresh_token": refresh_token})

    def revoke(self, refresh_token: str) -> None:
        """Best effort: an orphaned or retired refresh token is revoked where the provider lets us; failure changes nothing."""
        try:
            self.post(self.provider.token_endpoint.removesuffix("/token") + "/revoke", {"client_id": self.provider.client_id, "token": refresh_token}, self.timeout)
        except Exception:  # noqa: BLE001
            return

    def permitted(self, username: str, subject: str) -> bool:
        """True when the signed username still exists, is enabled, has the signed subject and is in a staff group. False means removed or changed.
        DirectoryUnavailable is not caught here: an outage must reach the caller as unavailable, never as allowed or denied."""
        current = self.directory.current(username)
        return bool(current and current["enabled"] and current["username"] == username and current["sub"] == subject
                    and any(group.strip().lower() in STAFF_GROUPS for group in current["groups"]))
