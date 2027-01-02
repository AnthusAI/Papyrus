import copy
import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

folder = Path(__file__).parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, folder / file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


g = load("grants", "grants.py")
store_module = load("mcp_store_connections", "store.py")
ORIGIN = "https://cms.example"
ARGS = dict(client="client", redirect="https://client.example/cb", resource=ORIGIN + "/api/mcp")


class Store:
    def __init__(self): self.rows, self.spent, self.before_replace = {}, set(), None
    def create(self, key, value):
        if key in self.rows: return False
        self.rows[key] = copy.deepcopy(value); return True
    def get(self, key): return copy.deepcopy(self.rows.get(key))
    def is_spent(self, key, spent): return (key, spent) in self.spent
    def rotate(self, key, version, value, spent):
        if self.rows[key]["version"] != version or (key, spent) in self.spent: return False
        self.rows[key] = copy.deepcopy(value); self.spent.add((key, spent)); return True
    def replace(self, key, version, value):
        if self.before_replace: hook, self.before_replace = self.before_replace, None; hook()
        if self.rows[key]["version"] != version: return False
        self.rows[key] = copy.deepcopy(value); return True
    def query_owner(self, owner, limit, cursor):
        rows = sorted(((k, copy.deepcopy(v)) for k, v in self.rows.items() if v.get("owner") == owner), key=lambda kv: -kv[1]["approved"])
        return rows[:limit], None


def person(kind="staff", subject="staff-1"):
    return ({"kind": "staff", "subject": subject, "accessToken": "access-secret", "idToken": "id-secret"} if kind == "staff"
            else {"kind": "reader", "siteSubject": subject})


def connect(grants, who, now_box=None):
    verifier = "v" * 43
    code = grants.issue_code(**ARGS, challenge=g.pkce(verifier), principal=who, upstream_expiry=100000, transaction_id=g.token())
    return grants.exchange(code, **ARGS, verifier=verifier)


def make(**kwargs):
    store, now = Store(), [1000]
    return store, now, g.Grants(store, ORIGIN, clock=lambda: now[0], **kwargs)


def key_of(tokens): return tokens["access_token"].split(".")[0]


def test_owner_key_separates_site_kind_and_subject_unambiguously():
    keys = {g.owner_key(o, k, s) for o, k, s in [("https://a", "staff", "x"), ("https://b", "staff", "x"), ("https://a", "reader", "x"),
            ("https://a", "staff", "y"), ("https://a", "staff", 'x","y'), ("https://a", "staff\x00x", "")]}
    assert len(keys) == 6


def test_disconnecting_one_of_two_leaves_the_other_active():
    _, now, grants = make()
    first, second = connect(grants, person()), connect(grants, person())
    assert grants.disconnect("staff", "staff-1", key_of(first)) is True
    assert grants.verify(first["access_token"], resource=ARGS["resource"]) is None
    with pytest.raises(g.InvalidGrant): grants.refresh(first["refresh_token"], client="client", resource=ARGS["resource"])
    assert grants.verify(second["access_token"], resource=ARGS["resource"])["subject"] == "staff-1"
    now[0] += 6
    assert grants.refresh(second["refresh_token"], client="client", resource=ARGS["resource"])["access_token"]


def test_listing_shows_only_display_fields_for_this_owner_kind_and_site():
    store, _, grants = make()
    mine = connect(grants, person())
    connect(grants, person(subject="staff-2"))
    connect(grants, person("reader", "ss1_" + "a" * 43))
    other_site = g.Grants(store, "https://other.example", clock=lambda: 1000)
    listing = grants.list_owned("staff", "staff-1")
    assert [c["id"] for c in listing["connections"]] == [key_of(mine)]
    assert set(listing["connections"][0]) == {"id", "client", "approved", "expires", "state"}
    assert "secret" not in str(listing)
    assert listing["connections"][0]["state"] == "active" and listing["connections"][0]["approved"] == 1000
    assert grants.list_owned("reader", "staff-1")["connections"] == []
    assert other_site.list_owned("staff", "staff-1")["connections"] == []


def test_a_foreign_grant_cannot_be_disconnected_and_nothing_is_revealed():
    _, _, grants = make()
    theirs = connect(grants, person(subject="staff-2"))
    assert grants.disconnect("staff", "staff-1", key_of(theirs)) is False
    assert grants.disconnect("reader", "staff-2", key_of(theirs)) is False
    assert grants.disconnect("staff", "staff-1", "z" * 43) is False
    assert grants.verify(theirs["access_token"], resource=ARGS["resource"])


def test_disconnect_is_idempotent_and_drops_upstream_credentials():
    store, _, grants = make()
    tokens = connect(grants, person())
    key = key_of(tokens)
    assert grants.disconnect("staff", "staff-1", key) and grants.disconnect("staff", "staff-1", key)
    assert store.rows[key]["principal"] is None and store.rows[key]["state"] == "revoked"
    assert "access-secret" not in str(store.rows[key]) and "id-secret" not in str(store.rows[key])
    assert grants.list_owned("staff", "staff-1")["connections"][0]["state"] == "revoked"


def test_expired_and_pending_states_are_reported():
    _, now, grants = make()
    connect(grants, person())
    grants.issue_code(**ARGS, challenge=g.pkce("v" * 43), principal=person(), upstream_expiry=100000, transaction_id=g.token())
    assert sorted(c["state"] for c in grants.list_owned("staff", "staff-1")["connections"]) == ["active", "pending"]
    now[0] += 8 * 24 * 3600
    assert {c["state"] for c in grants.list_owned("staff", "staff-1")["connections"]} == {"expired"}


def test_refresh_racing_a_disconnect_cannot_resurrect_the_grant():
    store, now, grants = make()
    tokens = connect(grants, person())
    key = key_of(tokens)
    now[0] += 6
    # Disconnect commits between the refresh's read and its rotation.
    original = store.rotate
    def rotate(*args):
        store.before_replace = None
        grants.disconnect("staff", "staff-1", key)
        return original(*args)
    store.rotate = rotate
    with pytest.raises(g.InvalidGrant): grants.refresh(tokens["refresh_token"], client="client", resource=ARGS["resource"])
    assert grants.verify(tokens["access_token"], resource=ARGS["resource"]) is None


def test_disconnect_racing_a_refresh_retries_against_the_new_version():
    store, now, grants = make()
    tokens = connect(grants, person())
    key = key_of(tokens)
    now[0] += 6
    store.before_replace = lambda: grants.refresh(tokens["refresh_token"], client="client", resource=ARGS["resource"])
    assert grants.disconnect("staff", "staff-1", key) is True
    assert store.rows[key]["state"] == "revoked"


def test_unavailable_when_disconnect_cannot_commit():
    store, _, grants = make()
    key = key_of(connect(grants, person()))
    store.replace = lambda *args: False
    with pytest.raises(g.GrantUnavailable): grants.disconnect("staff", "staff-1", key)


def test_failed_provider_revocation_is_redacted_and_does_not_restore_access():
    events = []
    calls = []
    def upstream(principal): calls.append(principal["subject"]); raise RuntimeError("provider said access-secret")
    store, _, grants = make(audit=events.append, upstream_revoke=upstream)
    tokens = connect(grants, person())
    assert grants.disconnect("staff", "staff-1", key_of(tokens)) is True
    assert calls == ["staff-1"] and grants.verify(tokens["access_token"], resource=ARGS["resource"]) is None
    assert events[-1]["outcome"] == "upstream_revocation_failed" and "secret" not in str(events)


def test_malformed_owner_is_refused():
    _, _, grants = make()
    for kind, subject in (("admin", "x"), ("staff", ""), ("staff", None)):
        with pytest.raises(g.InvalidGrant): grants.list_owned(kind, subject)
        with pytest.raises(g.InvalidGrant): grants.disconnect(kind, subject, "a" * 43)


class Kms:
    def __init__(self): self.keys = {}
    def generate_data_key(self, *, EncryptionContext, **kwargs):
        data_key, blob = os.urandom(32), os.urandom(32)
        self.keys[blob] = (data_key, EncryptionContext.copy())
        return {"Plaintext": data_key, "CiphertextBlob": blob}
    def decrypt(self, *, CiphertextBlob, EncryptionContext, **kwargs): return {"Plaintext": self.keys[CiphertextBlob][0]}


def test_owner_index_is_sparse_and_queried_for_one_owner_with_opaque_cursor():
    dynamo = Mock()
    store = store_module.DynamoGrantStore(dynamo, Kms(), "table", "key", ORIGIN)
    owner = g.owner_key(ORIGIN, "staff", "staff-1")
    store.create("grant", {"version": 0, "expires": 10, "owner": owner, "approved": 5})
    store.rotate("grant", 0, {"version": 1, "expires": 10, "owner": owner, "approved": 5}, "digest")
    puts = [call.kwargs["Item"] for call in dynamo.put_item.call_args_list]
    assert puts[0]["owner"] == {"S": owner} and puts[0]["approved"] == {"N": "5"}
    tombstone = dynamo.transact_write_items.call_args.kwargs["TransactItems"][1]["Put"]["Item"]
    assert "owner" not in tombstone and "approved" not in tombstone
    store.create("legacy", {"version": 0, "expires": 10})
    assert "owner" not in dynamo.put_item.call_args.kwargs["Item"]
    item = puts[0]
    dynamo.query.return_value = {"Items": [item], "LastEvaluatedKey": {"pk": {"S": "grant"}, "owner": {"S": owner}, "approved": {"N": "5"}}}
    rows, cursor = store.query_owner(owner, 50, None)
    request = dynamo.query.call_args.kwargs
    assert request["IndexName"] == "owner-index" and request["Limit"] == 50 and request["ExpressionAttributeValues"] == {":o": {"S": owner}}
    assert rows[0][0] == "grant" and cursor
    store.query_owner(owner, 50, cursor)
    assert dynamo.query.call_args.kwargs["ExclusiveStartKey"]["pk"] == {"S": "grant"}
    with pytest.raises(ValueError): store.query_owner(g.owner_key(ORIGIN, "staff", "someone-else"), 50, cursor)
    with pytest.raises(ValueError): store.query_owner(owner, 50, "not-a-cursor")
