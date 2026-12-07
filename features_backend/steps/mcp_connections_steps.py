import copy
import importlib.util
import sys
from pathlib import Path

from behave import given, when, then

# grants.py imports its sibling modules, as it does when deployed.
sys.path.append(str(Path(__file__).resolve().parents[2] / "amplify/functions/mcp-oauth"))
path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-oauth/grants.py"
spec = importlib.util.spec_from_file_location("mcp_grants_connections", path)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

ORIGIN = "https://cms.example"
ARGS = dict(client="client", redirect="https://client.example/callback", resource=ORIGIN + "/api/mcp")


class MemoryStore:
    def __init__(self): self.rows, self.spent, self.during_rotation = {}, set(), None
    def create(self, key, value):
        if key in self.rows: return False
        self.rows[key] = copy.deepcopy(value); return True
    def get(self, key): return copy.deepcopy(self.rows.get(key))
    def is_spent(self, key, spent): return (key, spent) in self.spent
    def rotate(self, key, version, value, spent):
        if self.during_rotation: hook, self.during_rotation = self.during_rotation, None; hook()
        if self.rows[key]["version"] != version or (key, spent) in self.spent: return False
        self.rows[key] = copy.deepcopy(value); self.spent.add((key, spent)); return True
    def replace(self, key, version, value):
        if self.rows[key]["version"] != version: return False
        self.rows[key] = copy.deepcopy(value); return True
    def query_owner(self, owner, limit, cursor):
        return [(k, copy.deepcopy(v)) for k, v in self.rows.items() if v.get("owner") == owner][:limit], None


def staff(subject): return {"kind": "staff", "subject": subject, "accessToken": "user-access-secret", "idToken": "user-id-secret"}


def start(context, **kwargs):
    context.now = [1000]
    context.store = MemoryStore()
    context.events = []
    context.grants = g.Grants(context.store, ORIGIN, clock=lambda: context.now[0], audit=context.events.append, **kwargs)


def connect(context, principal, grants=None):
    verifier = "v" * 43
    code = (grants or context.grants).issue_code(**ARGS, challenge=g.pkce(verifier), principal=principal, upstream_expiry=100000, transaction_id=g.token())
    return (grants or context.grants).exchange(code, **ARGS, verifier=verifier)


def alive(context, tokens): return context.grants.verify(tokens["access_token"], resource=ARGS["resource"]) is not None


def key(tokens): return tokens["access_token"].split(".")[0]


def refused_refresh(context, tokens):
    try: context.grants.refresh(tokens["refresh_token"], client="client", resource=ARGS["resource"])
    except g.InvalidGrant: return True
    return False


@given('two active connections owned by the same verified person')
def step(context):
    start(context)
    context.first, context.second = connect(context, staff("staff-1")), connect(context, staff("staff-1"))


@when('the person disconnects the first')
def step(context): assert context.grants.disconnect("staff", "staff-1", key(context.first))


@then('its next access and refresh fail')
def step(context):
    context.now[0] += 6
    assert not alive(context, context.first) and refused_refresh(context, context.first)


@then('the second connection remains active')
def step(context):
    assert alive(context, context.second)
    assert context.grants.refresh(context.second["refresh_token"], client="client", resource=ARGS["resource"])["access_token"]


@given("a member knows another connection's public identifier")
def step(context):
    start(context)
    context.theirs = connect(context, staff("staff-2"))


@when('the member submits Disconnect')
def step(context): context.answer = context.grants.disconnect("staff", "staff-1", key(context.theirs))


@then('the other connection remains active')
def step(context): assert alive(context, context.theirs)


@then('no private connection information is returned')
def step(context): assert context.answer is False


@given('connections owned by a staff member, a reader and another site')
def step(context):
    start(context)
    context.mine = connect(context, staff("staff-1"))
    connect(context, {"kind": "reader", "siteSubject": "ss1_" + "a" * 43})
    other = g.Grants(context.store, "https://other.example", clock=lambda: context.now[0])
    verifier = "v" * 43
    other_args = dict(ARGS, resource="https://other.example/api/mcp")
    code = other.issue_code(**other_args, challenge=g.pkce(verifier), principal=staff("staff-1"), upstream_expiry=100000, transaction_id=g.token())
    other.exchange(code, **other_args, verifier=verifier)


@when('the staff member lists their connections')
def step(context): context.listing = context.grants.list_owned("staff", "staff-1")


@then("only the staff member's connections on this site are shown")
def step(context): assert [c["id"] for c in context.listing["connections"]] == [key(context.mine)]


@then('each shows the client, approval time, deadline and state without any token')
def step(context):
    entry = context.listing["connections"][0]
    assert set(entry) == {"id", "client", "approved", "expires", "state"} and entry["state"] == "active"
    assert "secret" not in str(context.listing)


@when('the person disconnects the first twice')
def step(context): context.results = [context.grants.disconnect("staff", "staff-1", key(context.first)) for _ in range(2)]


@then('both requests succeed')
def step(context): assert context.results == [True, True]


@then('the stored record keeps no upstream credential')
def step(context):
    record = context.store.rows[key(context.first)]
    assert record["principal"] is None and "secret" not in str(record)


@when('the first connection refreshes while the person disconnects it')
def step(context):
    context.now[0] += 6
    context.store.during_rotation = lambda: context.grants.disconnect("staff", "staff-1", key(context.first))
    context.refused = refused_refresh(context, context.first)


@then('the refresh is refused and the connection stays disconnected')
def step(context):
    assert context.refused and not alive(context, context.first)
    assert context.store.rows[key(context.first)]["state"] == "revoked"


@given('a provider that fails to revoke upstream credentials')
def step(context):
    def fail(principal): raise RuntimeError("provider rejected " + principal["accessToken"])
    start(context, upstream_revoke=fail)
    context.first = connect(context, staff("staff-1"))


@when('the person disconnects their connection')
def step(context): context.answer = context.grants.disconnect("staff", "staff-1", key(context.first))


@then('the disconnect succeeds and the connection is unusable')
def step(context): assert context.answer is True and not alive(context, context.first)


@then('the audit event records the failure without any credential')
def step(context):
    assert context.events[-1]["outcome"] == "upstream_revocation_failed" and "secret" not in str(context.events)
