"""Server-side renewal of a connected staff member's upstream credentials: fencing, current permissions and fail-closed behaviour.

Everything is local: an in-memory store with the real compare-and-swap semantics, a fake Cognito token endpoint that really rotates its refresh token,
a fake user directory and a controllable clock. No network, AWS or secrets.
"""
import copy
import threading

import pytest

import grants as g
from staff_provider import StaffProvider
from staff_upstream import DirectoryUnavailable, ProviderAmbiguous, ProviderNotConsumed, StaffUpstream
from test_staff_provider import CLIENT, ISS, PROVIDER, jwks, sign

ORIGIN = "https://newsroom.example.test"
RESOURCE = ORIGIN + "/api/mcp"
HOST = {"client": "host", "redirect": "https://host.example/cb"}
DAY = 86400
START = 1_800_000_000


class Store:
    def __init__(self):
        self.items, self.spent, self.lock = {}, set(), threading.Lock()
        self.fail_rotate = False
        self.fail_replace_after = None   # raise on the Nth replace from now (None = never)
    def create(self, key, value):
        if key in self.items: return False
        self.items[key] = copy.deepcopy(value)
        return True
    def get(self, key): return copy.deepcopy(self.items.get(key))
    def is_spent(self, key, spent): return (key, spent) in self.spent
    def replace(self, key, version, value):
        if self.fail_replace_after is not None:
            self.fail_replace_after -= 1
            if self.fail_replace_after < 0: raise OSError("storage failed")
        if self.items[key]["version"] != version: return False
        self.items[key] = copy.deepcopy(value)
        return True
    def rotate(self, key, version, value, spent):
        if self.fail_rotate: raise OSError("storage failed")
        if self.items[key]["version"] != version or (key, spent) in self.spent: return False
        self.items[key] = copy.deepcopy(value)
        self.spent.add((key, spent))
        return True


class Cognito:
    """A token endpoint whose refresh tokens rotate with no grace, plus a revoke endpoint."""
    def __init__(self, clock):
        self.clock, self.live, self.revoked, self.calls, self.counter = clock, set(), [], [], 0
        self.mode, self.during = None, None
        self.nonce = "nonce-1"
        self.sub, self.username, self.auth_time = "sub-1", "google_1", START - 10
    def _issue(self):
        now = self.clock[0]
        self.counter += 1
        refresh = f"provider-refresh-{self.counter}"
        self.live.add(refresh)
        id_claims = {"iss": ISS, "token_use": "id", "aud": CLIENT, "sub": self.sub, "cognito:username": self.username, "auth_time": self.auth_time,
                     "exp": now + 900, "nonce": self.nonce, "cognito:groups": ["editor"]}
        access = {"iss": ISS, "token_use": "access", "client_id": CLIENT, "sub": self.sub, "username": self.username, "auth_time": self.auth_time, "exp": now + 900}
        return {"id_token": sign(id_claims), "access_token": sign(access), "refresh_token": refresh}
    def post(self, url, fields, timeout):
        self.calls.append((url.rsplit("/", 1)[1], dict(fields)))
        if url.endswith("/revoke"):
            self.revoked.append(fields["token"]); self.live.discard(fields["token"]); return 200, {}
        if fields["grant_type"] == "authorization_code": return 200, self._issue()
        if self.mode == "unavailable": raise ProviderNotConsumed()
        if self.mode == "throttled": return 429, {}
        if fields["refresh_token"] not in self.live: return 400, {"error": "invalid_grant"}
        self.live.discard(fields["refresh_token"])   # rotation: the submitted token is spent the moment the provider accepts it
        if self.during: self.during()
        if self.mode == "lost": raise ProviderAmbiguous()
        return 200, self._issue()
    def refreshes(self): return sum(1 for name, f in self.calls if name == "token" and f["grant_type"] == "refresh_token")


class Directory:
    def __init__(self):
        self.user = {"enabled": True, "username": "google_1", "sub": "sub-1", "groups": ["editor"]}
        self.outage = False
    def current(self, username):
        if self.outage: raise DirectoryUnavailable()
        return copy.deepcopy(self.user) if self.user else None


class World:
    def __init__(self):
        self.clock = [START]
        self.store, self.cognito, self.directory = Store(), Cognito(self.clock), Directory()
        self.upstream = StaffUpstream(PROVIDER, post=self.cognito.post, jwks=jwks, directory=self.directory)
        self.grants = g.Grants(self.store, ORIGIN, clock=lambda: self.clock[0], staff=self.upstream)
        self.verifier = "v" * 43
    def connect(self):
        code = self.grants.issue_staff_code(**HOST, resource=RESOURCE, challenge=g.pkce(self.verifier), transaction_id=g.token(),
                                            upstream_code="upstream-code", upstream_verifier="u" * 43, nonce="nonce-1")
        self.key = code.split(".")[0]
        self.tokens = self.grants.exchange(code, **HOST, resource=RESOURCE, verifier=self.verifier)
        return self.tokens
    def refresh(self):
        self.tokens = self.grants.refresh(self.tokens["refresh_token"], client=HOST["client"], resource=RESOURCE)
        return self.tokens
    def verify(self, tokens=None): return self.grants.verify((tokens or self.tokens)["access_token"], resource=RESOURCE)
    def row(self): return self.store.items[self.key]
    def advance(self, seconds): self.clock[0] += seconds


def test_a_connection_is_one_exchange_and_the_host_gets_only_the_mcp_pair():
    w = World()
    tokens = w.connect()
    assert set(tokens) == {"access_token", "refresh_token", "token_type", "expires_in"}
    principal = w.verify()
    assert set(principal) == {"kind", "subject", "idToken", "expiresAt"} and principal["subject"] == "sub-1"
    assert "refresh" not in str(principal) and "provider-refresh" not in str(tokens)
    assert w.row()["staff"]["deadline"] == START + 7 * DAY and w.row()["expires"] == START + 7 * DAY, "bound to the first exchange, recorded once"
    assert [name for name, _ in w.cognito.calls] == ["token"] and w.cognito.refreshes() == 0


def test_the_original_jwt_expires_and_a_refresh_uses_a_fresh_one_for_the_same_editor():
    w = World()
    w.connect()
    first = w.verify()["idToken"]
    w.advance(14 * 60)
    tokens = w.refresh()
    assert set(tokens) == {"access_token", "refresh_token", "token_type", "expires_in"}
    second = w.verify()
    assert second["subject"] == "sub-1" and second["idToken"] != first
    assert w.cognito.refreshes() == 1
    w.advance(2 * 60)   # the first ID token is now past its own expiry
    assert w.verify()["idToken"] == second["idToken"]


def test_renewal_holds_through_seven_days_then_stops_and_a_reconnect_needs_a_fresh_sign_in():
    w = World()
    w.connect()
    cadence_cleared = False
    while w.clock[0] + 14 * 60 < START + 7 * DAY:
        w.advance(14 * 60)
        w.refresh()
        assert w.verify() is not None
        if w.clock[0] - START > 33 * 3600: cadence_cleared = True
    assert cadence_cleared, "refreshed well past the 32 hour mark"
    assert w.cognito.refreshes() > 700 and START + 7 * DAY - w.clock[0] <= 14 * 60
    w.clock[0] = START + 7 * DAY
    with pytest.raises(g.InvalidGrant): w.refresh()
    assert w.verify() is None
    stale = World()   # a reconnect after the hard deadline presents the same old sign-in: not fresh
    stale.clock[0] = START + 7 * DAY
    with pytest.raises(g.InvalidGrant): stale.connect()
    assert stale.cognito.revoked, "the refused connection's provider token is retired"
    stale.cognito.auth_time = stale.clock[0] - 5
    assert stale.connect() is not None


def test_concurrent_renewal_calls_the_provider_once_and_the_loser_is_told_to_retry():
    w = World()
    w.connect()
    w.advance(14 * 60)
    seen = {}
    def second_request():
        try: w.grants.refresh(w.tokens["refresh_token"], client=HOST["client"], resource=RESOURCE)
        except g.UpstreamBusy as error: seen["busy"] = error
    w.cognito.during = second_request
    w.refresh()
    assert "busy" in seen and isinstance(seen["busy"], g.GrantUnavailable)
    assert w.cognito.refreshes() == 1, "the rotating secret is never sent twice"


def test_verify_during_an_active_reservation_is_a_retryable_service_response():
    w = World()
    w.connect()
    w.advance(14 * 60)
    outcome = {}
    def during():
        try: w.grants.verify(w.tokens["access_token"], resource=RESOURCE)
        except g.UpstreamBusy: outcome["busy"] = True
    w.cognito.during = during
    w.refresh()
    assert outcome == {"busy": True}


def test_a_lost_provider_response_fails_closed_and_the_member_must_reconnect():
    w = World()
    w.connect()
    old = w.tokens
    w.advance(14 * 60)
    w.cognito.mode = "lost"
    with pytest.raises(g.InvalidGrant): w.refresh()
    assert w.row()["state"] == "revoked" and "staff" not in w.row() and w.row()["principal"] is None
    with pytest.raises(g.InvalidGrant): w.grants.refresh(old["refresh_token"], client="host", resource=RESOURCE)
    assert w.verify(old) is None
    assert w.cognito.refreshes() == 1


def test_an_ambiguous_outcome_that_cannot_even_be_recorded_still_ends_in_reconnect():
    w = World()
    w.connect()
    old = w.tokens
    w.advance(14 * 60)
    w.cognito.mode = "lost"
    w.store.fail_replace_after = 1   # the reservation is written, then the revoke after the lost response fails
    with pytest.raises(OSError): w.refresh()
    w.store.fail_replace_after = None
    assert w.row().get("reservation"), "the reservation stays as the record that the outcome is unknown"
    with pytest.raises(g.UpstreamBusy): w.grants.refresh(old["refresh_token"], client="host", resource=RESOURCE)   # cannot mint another pair
    with pytest.raises(g.UpstreamBusy): w.verify(old)   # and no tool runs
    w.advance(g.RESERVATION_TTL)
    with pytest.raises(g.InvalidGrant): w.grants.refresh(old["refresh_token"], client="host", resource=RESOURCE)
    assert w.verify(old) is None and w.row()["state"] == "revoked"
    assert w.cognito.refreshes() == 1


def test_provider_success_without_durable_storage_fails_closed_and_retires_the_orphan():
    w = World()
    w.connect()
    old = w.tokens
    w.advance(14 * 60)
    w.store.fail_rotate = True
    with pytest.raises(OSError): w.refresh()
    w.store.fail_rotate = False
    assert w.cognito.revoked == ["provider-refresh-2"], "the replacement the provider issued is revoked where possible"
    with pytest.raises(g.UpstreamBusy): w.grants.refresh(old["refresh_token"], client="host", resource=RESOURCE)
    w.advance(g.RESERVATION_TTL)
    with pytest.raises(g.InvalidGrant): w.grants.refresh(old["refresh_token"], client="host", resource=RESOURCE)
    assert w.cognito.refreshes() == 1, "the spent provider secret is never sent again"


def test_a_revoke_during_renewal_wins_and_a_late_provider_response_cannot_reopen_the_grant():
    w = World()
    w.connect()
    old = w.tokens
    w.advance(14 * 60)
    w.cognito.during = lambda: w.grants.revoke(old["access_token"], client="host")
    with pytest.raises(g.InvalidGrant): w.refresh()
    assert w.row()["state"] == "revoked" and w.verify(old) is None
    assert "provider-refresh-2" in w.cognito.revoked, "the orphaned replacement is revoked"
    with pytest.raises(g.InvalidGrant): w.grants.refresh(old["refresh_token"], client="host", resource=RESOURCE)


def test_a_provider_failure_that_did_not_consume_the_credential_clears_the_reservation():
    w = World()
    w.connect()
    w.advance(14 * 60)
    for mode in ("unavailable", "throttled"):
        w.cognito.mode = mode
        with pytest.raises(g.GrantUnavailable): w.refresh()
        assert not w.row().get("reservation") and w.row()["state"] == "active"
        w.advance(g.MIN_REFRESH_INTERVAL)
    w.cognito.mode = None
    assert w.refresh() and w.verify()


def test_invalid_grant_from_the_provider_revokes_the_connection():
    w = World()
    w.connect()
    w.advance(14 * 60)
    w.cognito.live.clear()
    with pytest.raises(g.InvalidGrant): w.refresh()
    assert w.row()["state"] == "revoked"


def test_a_replacement_for_another_person_or_login_revokes_the_connection():
    for change in ({"sub": "sub-2"}, {"auth_time": START + 5}):
        w = World()
        w.connect()
        w.advance(14 * 60)
        for name, value in change.items(): setattr(w.cognito, name, value)
        with pytest.raises(g.InvalidGrant): w.refresh()
        assert w.row()["state"] == "revoked"


@pytest.mark.parametrize("change", [{"groups": ["reader"]}, {"groups": []}, {"enabled": False}, {"sub": "sub-other"}])
def test_removal_or_a_changed_subject_refuses_without_touching_data_and_restoring_never_reactivates(change):
    w = World()
    w.connect()
    old = w.tokens
    w.directory.user.update(change)
    assert w.verify() is None and w.row()["state"] == "revoked"
    w.directory.user = {"enabled": True, "username": "google_1", "sub": "sub-1", "groups": ["editor"]}
    assert w.verify(old) is None
    with pytest.raises(g.InvalidGrant): w.grants.refresh(old["refresh_token"], client="host", resource=RESOURCE)
    assert w.cognito.refreshes() == 0 and w.cognito.revoked, "no renewal, and the provider token is retired"


def test_a_deleted_user_is_denied_at_refresh_too():
    w = World()
    w.connect()
    w.advance(14 * 60)
    w.directory.user = None
    with pytest.raises(g.InvalidGrant): w.refresh()
    assert w.cognito.refreshes() == 0


def test_a_directory_outage_is_unavailable_and_never_elevates_or_revokes():
    w = World()
    w.connect()
    w.directory.outage = True
    with pytest.raises(g.GrantUnavailable): w.verify()
    w.advance(14 * 60)
    with pytest.raises(g.GrantUnavailable): w.refresh()
    assert w.row()["state"] == "active" and w.cognito.refreshes() == 0
    w.directory.outage = False
    assert w.refresh() and w.verify()


def test_connecting_is_refused_without_fresh_nonce_matching_staff_or_a_refresh_token():
    for change, expectation in (({"auth_time": START - 3 * 3600}, g.InvalidGrant),):
        w = World()
        for name, value in change.items(): setattr(w.cognito, name, value)
        with pytest.raises(expectation): w.connect()
        assert w.cognito.revoked, "the provider credential of a refused connection is retired"
    w = World()
    with pytest.raises(g.InvalidGrant):
        w.grants.issue_staff_code(**HOST, resource=RESOURCE, challenge=g.pkce("v" * 43), transaction_id=g.token(), upstream_code="c", upstream_verifier="u" * 43, nonce="wrong")
    w = World()
    w.directory.user["groups"] = ["reader"]
    with pytest.raises(g.InvalidGrant): w.connect()
    assert w.cognito.revoked and not w.store.items
    w = World()
    w.directory.outage = True
    with pytest.raises(g.GrantUnavailable): w.connect()
    w = World()
    original = w.cognito._issue
    w.cognito._issue = lambda: {k: v for k, v in original().items() if k != "refresh_token"}
    with pytest.raises(g.InvalidGrant): w.connect()


def test_a_connection_that_cannot_be_stored_retires_its_provider_token():
    w = World()
    w.store.create = lambda key, value: (_ for _ in ()).throw(OSError("storage failed"))
    with pytest.raises(OSError): w.connect()
    assert w.cognito.revoked == ["provider-refresh-1"]


def test_the_spent_host_refresh_token_still_revokes_the_family_and_the_provider_token():
    w = World()
    w.connect()
    spent = w.tokens["refresh_token"]
    w.advance(14 * 60)
    w.refresh()
    w.advance(g.MIN_REFRESH_INTERVAL)
    with pytest.raises(g.InvalidGrant): w.grants.refresh(spent, client="host", resource=RESOURCE)
    assert w.row()["state"] == "revoked" and w.cognito.revoked
    assert w.verify() is None


def test_a_site_without_a_staff_provider_keeps_the_existing_shorter_grant():
    store = Store()
    grants = g.Grants(store, ORIGIN, clock=lambda: START)
    with pytest.raises(g.InvalidGrant):
        grants.issue_staff_code(**HOST, resource=RESOURCE, challenge=g.pkce("v" * 43), transaction_id=g.token(), upstream_code="c", upstream_verifier="u" * 43, nonce="n")
    code = grants.issue_code(**HOST, resource=RESOURCE, challenge=g.pkce("v" * 43), principal={"kind": "staff", "subject": "s", "accessToken": "a", "idToken": "i"},
                             upstream_expiry=START + 3600, transaction_id=g.token())
    tokens = grants.exchange(code, **HOST, resource=RESOURCE, verifier="v" * 43)
    assert grants.verify(tokens["access_token"], resource=RESOURCE)["accessToken"] == "a"
    assert grants.store.items[code.split(".")[0]]["expires"] == START + 3600


def test_the_owner_lists_and_disconnects_a_renewable_connection_and_its_provider_token_is_retired():
    w = World()
    w.connect()
    w.store.query_owner = lambda owner, limit, cursor: ([(k, copy.deepcopy(v)) for k, v in w.store.items.items() if v.get("owner") == owner], None)
    listed = w.grants.list_owned("staff", "sub-1")["connections"]
    assert [item["id"] for item in listed] == [w.key] and "staff" not in str(listed) and "provider-refresh" not in str(listed)
    assert w.grants.disconnect("staff", "sub-1", w.key) is True
    assert w.row()["state"] == "revoked" and "staff" not in w.row()
    assert w.cognito.revoked == ["provider-refresh-1"]
    assert w.verify() is None
