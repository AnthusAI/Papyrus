"""A staff sign-in that resumes through a pending authorization: the provider code is escrowed, then redeemed through `issue_staff` on approval.

Uses the fake Cognito, store, directory and clock of the renewal tests: no network or AWS.
"""
import pytest

import grants as g
from test_staff_renewal import HOST, RESOURCE, START, World


def pending(w):
    created = w.grants.pending_create(**HOST, resource=RESOURCE, challenge=g.pkce(w.verifier), host_state="host-state", client_name="App")
    handle = created["handle"]
    started = w.grants.pending_provider_start(handle)
    w.cognito.nonce = started["nonce"]
    return handle, started


def row(w, handle): return w.store.items[g.PENDING_PREFIX + handle.split(".")[0]]


def test_the_provider_code_is_escrowed_and_exchanged_only_when_the_person_approves():
    w = World()
    handle, started = pending(w)
    view = w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    assert view["status"] == "signed_in" and view["identity"] == {"kind": "staff", "subject": "newsroom account"}
    assert w.cognito.calls == [], "nothing is exchanged before consent"
    code = w.grants.pending_approve(handle, kind="staff")["code"]
    (name, fields), = w.cognito.calls
    assert name == "token" and fields["code"] == "upstream-code" and g.pkce(fields["code_verifier"]) == started["code_challenge"]
    tokens = w.grants.exchange(code, **HOST, resource=RESOURCE, verifier=w.verifier)
    principal = w.grants.verify(tokens["access_token"], resource=RESOURCE)
    assert principal["kind"] == "staff" and principal["subject"] == "sub-1"
    stored = row(w, handle)
    assert stored["status"] == "consumed" and stored["staff_upstream"] is None and "upstream-code" not in repr(stored)
    with pytest.raises(g.InvalidGrant): w.grants.pending_approve(handle, kind="staff")


def test_the_second_completion_and_another_state_are_refused_and_spend_nothing():
    w = World()
    handle, started = pending(w)
    with pytest.raises(g.InvalidGrant): w.grants.pending_provider_complete(handle, g.token(), "upstream-code")
    with pytest.raises(g.InvalidGrant): w.grants.pending_provider_complete(handle, started["provider_state"], "")
    w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    with pytest.raises(g.InvalidGrant): w.grants.pending_provider_complete(handle, started["provider_state"], "other-code")
    assert w.cognito.calls == []


def test_denial_discards_the_unredeemed_code_and_no_grant_exists():
    w = World()
    handle, started = pending(w)
    w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    assert w.grants.pending_deny(handle) == {}
    assert "upstream-code" not in repr(row(w, handle)) and row(w, handle)["staff_upstream"] is None
    with pytest.raises(g.InvalidGrant): w.grants.pending_approve(handle, kind="staff")
    assert [k for k in w.store.items if not k.startswith(g.PENDING_PREFIX)] == [] and w.cognito.calls == []


def test_approving_staff_without_a_provider_sign_in_is_refused_and_a_chosen_identity_discards_the_escrow():
    w = World()
    handle, started = pending(w)
    with pytest.raises(g.InvalidGrant): w.grants.pending_approve(handle, kind="staff")
    with pytest.raises(g.InvalidGrant): w.grants.pending_approve(handle, kind="reader")
    w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    reader = {"kind": "reader", "siteSubject": "ss1_" + "A" * 43}
    code = w.grants.pending_approve(handle, kind="reader", principal=reader, upstream_expiry=START + 1000)["code"]
    assert w.cognito.calls == [] and "upstream-code" not in repr(row(w, handle))
    assert w.grants.verify(w.grants.exchange(code, **HOST, resource=RESOURCE, verifier=w.verifier)["access_token"], resource=RESOURCE) == reader


def test_an_ineligible_person_gets_no_code_and_the_pending_request_is_spent():
    w = World()
    handle, started = pending(w)
    w.cognito.nonce = "different-nonce"
    w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    with pytest.raises(g.SignInRefused): w.grants.pending_approve(handle, kind="staff")
    assert w.cognito.revoked, "the provider credential obtained is retired"
    assert row(w, handle)["status"] == "open" and row(w, handle)["staff_upstream"] is None, "the same browser may sign in again"
    w.cognito.nonce = w.grants.pending_provider_start(handle)["nonce"]
    w.grants.pending_provider_complete(handle, row(w, handle)["provider"]["state"], "upstream-code")
    assert w.grants.pending_approve(handle, kind="staff")["code"], "the second sign-in on the same pending request succeeds"


def test_an_account_that_is_not_staff_is_not_permitted_and_cannot_retry():
    w = World()
    handle, started = pending(w)
    w.directory.user["groups"] = ["reader"]
    w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    with pytest.raises(g.NotPermitted): w.grants.pending_approve(handle, kind="staff")
    assert row(w, handle)["status"] == "consumed"


def test_a_reused_provider_session_within_its_hour_is_approved_and_a_session_older_than_that_is_not():
    for age, approved in ((19 * 60, True), (59 * 60, True), (3 * 3600, False)):
        w = World()
        handle, started = pending(w)
        w.cognito.auth_time = START - age   # Cognito skipped the sign-in and returned the earlier login
        w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
        if approved: assert w.grants.pending_approve(handle, kind="staff")["code"]
        else:
            with pytest.raises(g.SignInRefused): w.grants.pending_approve(handle, kind="staff")


def test_a_one_second_clock_difference_does_not_refuse_a_good_sign_in():
    w = World()
    handle, started = pending(w)
    w.cognito.auth_time = START + 1   # the provider's clock is a second ahead of ours
    w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    assert w.grants.pending_approve(handle, kind="staff")["code"]


def test_the_audit_names_why_a_staff_approval_was_refused_and_never_a_token():
    for change, reason in (({"auth_time": START - 3 * 3600}, "authentication_is_not_fresh"), ({"nonce": "other"}, "nonce"), ({"auth_time": START + 600}, "login_mismatch")):
        w = World()
        lines = []
        w.grants = g.Grants(w.store, w.grants.origin, audit=lines.append, staff=w.upstream, clock=w.grants.clock)
        handle, started = pending(w)
        for name, value in change.items(): setattr(w.cognito, name, value)
        w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
        with pytest.raises(g.SignInRefused): w.grants.pending_approve(handle, kind="staff")
        refused = next(line for line in lines if line["stage"] == "issue_staff")
        assert refused["outcome"] == "refused" and refused["reason"] == reason
        assert "upstream-code" not in repr(lines) and "provider-refresh" not in repr(lines)


def test_an_approval_without_the_staff_provider_is_refused_and_logged():
    w = World()
    handle, started = pending(w)
    w.grants.pending_provider_complete(handle, started["provider_state"], "upstream-code")
    lines = []
    bare = g.Grants(w.store, w.grants.origin, audit=lines.append, staff=None, clock=w.grants.clock)
    with pytest.raises(g.InvalidGrant):
        bare.pending_approve(handle, kind="staff")
    assert {"stage": "issue_staff", "outcome": "unavailable"}.items() <= next(line for line in lines if line["stage"] == "issue_staff").items()
