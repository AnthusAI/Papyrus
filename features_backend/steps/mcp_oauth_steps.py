import copy
import importlib.util
import sys
from pathlib import Path

from behave import given, when, then

# grants.py imports its sibling modules, as it does when deployed.
sys.path.append(str(Path(__file__).resolve().parents[2] / "amplify/functions/mcp-oauth"))
path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-oauth/grants.py"
spec = importlib.util.spec_from_file_location("mcp_grants", path)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class MemoryStore:
    def __init__(self): self.rows, self.spent = {}, set()
    def create(self, key, value):
        if key in self.rows: return False
        self.rows[key] = copy.deepcopy(value)
        return True
    def get(self, key): return copy.deepcopy(self.rows.get(key))
    def is_spent(self, key, spent): return (key, spent) in self.spent
    def rotate(self, key, version, value, spent):
        if self.rows[key]["version"] != version or (key, spent) in self.spent: return False
        self.rows[key] = copy.deepcopy(value)
        self.spent.add((key, spent))
        return True
    def replace(self, key, version, value):
        if self.rows[key]["version"] != version: return False
        self.rows[key] = copy.deepcopy(value)
        return True


def setup(context):
    context.now = 1000
    context.store = MemoryStore()
    context.grants = g.Grants(context.store, "https://cms.example", clock=lambda: context.now)
    context.verifier = "v" * 43
    context.args = dict(client="client", redirect="https://client.example/callback", resource="https://cms.example/api/mcp")
    context.person = dict(kind="staff", subject="staff-subject", accessToken="user-token", idToken="id-token")


def issue(context, expiry=4600):
    return context.grants.issue_code(**context.args, challenge=g.pkce(context.verifier), principal=context.person, upstream_expiry=expiry, transaction_id=g.token())


def exchange(context, code):
    return context.grants.exchange(code, **context.args, verifier=context.verifier)


def refused(fn):
    try: fn()
    except g.InvalidGrant: return
    raise AssertionError("Grant was accepted")


@given('a signed-in person authorizes a registered client for a publication')
def step(context):
    setup(context)
    context.code = issue(context)

@when('the client exchanges the code with a different redirect, resource or verifier')
def step(context):
    for change in ({"redirect": "https://other.example/callback"}, {"resource": "https://other.example/api/mcp"}, {"verifier": "x" * 43}):
        args = dict(context.args, verifier=context.verifier, **change) if "verifier" not in change else dict(context.args, **change)
        refused(lambda: context.grants.exchange(context.code, **args))

@then('the exchange is refused and the code remains unusable by that request')
def step(context):
    assert exchange(context, context.code)["access_token"]
    refused(lambda: exchange(context, context.code))

@given('a person has signed in through Prospectus')
def step(context):
    setup(context)
    context.person = dict(kind="reader")

@when('Prospectus has not returned a verified site subject')
def step(context):
    refused(lambda: issue(context))

@then('reader authorization is unavailable')
def step(context):
    assert not context.store.rows

@given('an authenticated newsroom staff member')
def step(context): setup(context)

@when('the member authorizes a client')
def step(context): context.tokens = exchange(context, issue(context))

@then("the grant carries that member's user-scoped credentials")
def step(context):
    assert context.grants.verify(context.tokens["access_token"], resource=context.args["resource"]) == context.person

@then('no operator credentials are substituted')
def step(context): assert context.person["accessToken"] == "user-token"

@given('a client holds a valid refresh token')
def step(context):
    setup(context)
    context.tokens = exchange(context, issue(context))

@when('it refreshes and then replays the old token')
def step(context):
    context.new = context.grants.refresh(context.tokens["refresh_token"], client="client", resource=context.args["resource"])
    refused(lambda: context.grants.refresh(context.tokens["refresh_token"], client="client", resource=context.args["resource"]))

@then('the replay is refused and the grant is revoked')
def step(context): assert context.grants.verify(context.new["access_token"], resource=context.args["resource"]) is None

@given('upstream authorization expires in one hour')
def step(context): setup(context)

@when('the person authorizes a client')
def step(context): context.code = issue(context)

@then('the grant expires no later than that upstream authorization')
def step(context):
    context.now = 4600
    refused(lambda: exchange(context, context.code))

@then('no grant lasts more than seven days')
def step(context):
    context.now = 1000
    code = issue(context, expiry=1000 + 10 * 86400)
    row = context.store.get(code.split('.')[0])
    assert row["expires"] == 1000 + 7 * 86400

@given('a client holds a grant for one publication')
def step(context):
    setup(context)
    context.tokens = exchange(context, issue(context))

@when('the grant is revoked or presented to another publication')
def step(context):
    assert context.grants.verify(context.tokens["access_token"], resource="https://other.example/api/mcp") is None
    context.grants.revoke(context.tokens["refresh_token"], client="client")

@then('the grant cannot authorize access')
def step(context): assert context.grants.verify(context.tokens["access_token"], resource=context.args["resource"]) is None

@when('malformed tokens are presented')
def step(context):
    context.store.rows.clear()
    context.lookups = []
    context.store.get = lambda key: context.lookups.append(key)
    refused(lambda: context.grants.refresh('unicode.☃', client='client', resource=context.args['resource']))
    assert context.grants.verify('bad.value', resource=context.args['resource']) is None
    context.grants.revoke('bad.value', client='client')

@then('they are refused without looking them up')
def step(context): assert not context.lookups

@given('a client holds a grant with a seven-day deadline')
def step(context):
    setup(context)
    context.deadline = context.now + 7 * 86400
    context.tokens = exchange(context, issue(context, expiry=context.deadline))
    context.old_access_invalid = True

@when('it refreshes every fifteen minutes until the deadline')
def step(context):
    while context.now + 900 < context.deadline:
        context.now += 900
        previous = context.tokens['access_token']
        context.tokens = context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource'])
        context.old_access_invalid &= context.grants.verify(previous, resource=context.args['resource']) is None
        assert context.store.get(context.tokens['access_token'].split('.')[0])['expires'] == context.deadline

@then('each previous access token fails immediately after rotation')
def step(context): assert context.old_access_invalid

@then('the deadline never moves and the grant fails at the deadline')
def step(context):
    context.now = context.deadline
    assert context.grants.verify(context.tokens['access_token'], resource=context.args['resource']) is None
    refused(lambda: context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource']))

@when('the token is rotated and an unrelated client or publication replays it')
def step(context):
    old = context.tokens['refresh_token']
    context.new = context.grants.refresh(old, client='client', resource=context.args['resource'])
    refused(lambda: context.grants.refresh(old, client='other', resource=context.args['resource']))
    refused(lambda: context.grants.refresh(old, client='client', resource='https://other.example/api/mcp'))
    context.old = old

@then('the successor remains usable until a real replay revokes it')
def step(context):
    assert context.grants.verify(context.new['access_token'], resource=context.args['resource']) == context.person
    refused(lambda: context.grants.refresh(context.old, client='client', resource=context.args['resource']))
    assert context.grants.verify(context.new['access_token'], resource=context.args['resource']) is None

@when("the member's ID credential is absent")
def step(context):
    context.person.pop("idToken")

@then("no staff grant is issued")
def step(context):
    refused(lambda: issue(context))
    assert not context.store.rows


@given("a client holds a grant backed by a one-hour browser session")
def step(context):
    setup(context)
    context.deadline = context.now + 3600
    context.tokens = exchange(context, issue(context, expiry=context.deadline))
    context.initial_access = context.tokens["access_token"]

@when("access expires and the client refreshes it until that session expires")
def step(context):
    context.now += 900
    assert context.grants.verify(context.initial_access, resource=context.args["resource"]) is None
    for now in (1900, 2800, 3700, 4599):
        context.now = now
        context.tokens = context.grants.refresh(context.tokens["refresh_token"], client=context.args["client"], resource=context.args["resource"])
        assert context.grants.verify(context.tokens["access_token"], resource=context.args["resource"]) == context.person

@then("access works after rotation but no refresh extends the original deadline")
def step(context):
    assert context.tokens["expires_in"] == 1
    context.now = context.deadline
    assert context.grants.verify(context.tokens["access_token"], resource=context.args["resource"]) is None
    refused(lambda: context.grants.refresh(context.tokens["refresh_token"], client=context.args["client"], resource=context.args["resource"]))


@when('the refresh token is submitted twice at the same moment')
def step(context):
    context.results = []
    for _ in range(2):
        try:
            context.results.append(context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource']))
        except (g.InvalidGrant, g.GrantUnavailable):
            context.results.append(None)

@then('at most one successor is issued')
def step(context):
    assert sum(result is not None for result in context.results) == 1

@then('detected replay makes every successor unusable')
def step(context):
    successor = next(result for result in context.results if result)
    assert context.grants.verify(successor['access_token'], resource=context.args['resource']) is None


@given('a client holds a grant recorded before renewable sessions')
def step(context):
    setup(context)
    context.tokens = exchange(context, issue(context))
    del context.store.rows[context.tokens['access_token'].split('.')[0]]['schema']

@when('it verifies, refreshes or exchanges using that grant')
def step(context):
    context.version = context.store.rows[context.tokens['access_token'].split('.')[0]]['version']
    assert context.grants.verify(context.tokens['access_token'], resource=context.args['resource']) is None
    refused(lambda: context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource']))
    refused(lambda: exchange(context, context.tokens['access_token']))

@then('none of them succeeds and the grant is never upgraded')
def step(context):
    row = context.store.rows[context.tokens['access_token'].split('.')[0]]
    assert row['version'] == context.version and 'schema' not in row and not context.store.spent

@then('the person can still revoke it')
def step(context):
    context.grants.revoke(context.tokens['refresh_token'], client='client')
    assert context.store.rows[context.tokens['access_token'].split('.')[0]]['state'] == 'revoked'


@when('it refreshes again within seconds of its last refresh')
def step(context):
    context.now += 1
    context.second = context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource'])
    context.version = context.store.rows[context.second['access_token'].split('.')[0]]['version']
    try:
        context.grants.refresh(context.second['refresh_token'], client='client', resource=context.args['resource'])
    except g.RateLimited:
        return
    raise AssertionError('Refresh was not rate limited')

@then('the request is retryable and changes nothing')
def step(context):
    assert context.store.rows[context.second['access_token'].split('.')[0]]['version'] == context.version
    assert context.grants.verify(context.second['access_token'], resource=context.args['resource']) == context.person


@when('it exchanges, refreshes and replays a spent token')
def step(context):
    import json
    context.events = []
    context.grants = g.Grants(context.store, 'https://cms.example', clock=lambda: context.now, audit=context.events.append)
    context.now += 10
    context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource'])
    refused(lambda: context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource']))
    context.audit_text = json.dumps(context.events)

@then('the audit events record only stage, outcome and an opaque grant identifier')
def step(context):
    recorded_stages_and_outcomes = [(e['stage'], e['outcome']) for e in context.events]
    assert recorded_stages_and_outcomes == [('refresh', 'ok'), ('refresh', 'replay_revoked')], f"unexpected audit stages and outcomes: {recorded_stages_and_outcomes}"
    unexpected_fields = [sorted(set(e) - {'stage', 'outcome', 'grant', 'kind', 'expires'}) for e in context.events if not {'stage', 'outcome', 'grant'} <= set(e) <= {'stage', 'outcome', 'grant', 'kind', 'expires'}]
    assert not unexpected_fields, f"audit events have unexpected or missing fields: {unexpected_fields}"
    secrets_by_field = {
        'access_token': context.tokens['access_token'],
        'refresh_token': context.tokens['refresh_token'],
        'person accessToken': context.person['accessToken'],
        'person idToken': context.person['idToken'],
    }
    leaked_fields = [field for field, secret in secrets_by_field.items() if secret in context.audit_text]
    assert not leaked_fields, f"the audit events contain the value of: {', '.join(leaked_fields)}"


# --- Pending authorization ---------------------------------------------------------------------------------------

def pending_setup(context):
    setup(context)
    context.created = context.grants.pending_create(**context.args, challenge=g.pkce(context.verifier), host_state="host-state", client_name="App")
    context.handle = context.created["handle"]
    context.reader = dict(kind="reader", siteSubject="ss1_" + "A" * 43)


def pending_row(context):
    return context.store.rows[g.PENDING_PREFIX + context.handle.split(".")[0]]


@given('a host has started an authorization request in one browser')
def step(context): pending_setup(context)

@given('staff sign-in escrowed a provider authorization code')
def step(context):
    context.started = context.grants.pending_provider_start(context.handle)
    context.grants.pending_provider_complete(context.handle, context.started["provider_state"], "provider-code")

@when('the person signs in as a reader and approves it from that browser')
def step(context):
    context.code = context.grants.pending_approve(context.handle, kind="reader", principal=context.reader, upstream_expiry=context.now + 3000)["code"]

@then('the host receives one code that only the original verifier can redeem')
def step(context):
    refused(lambda: context.grants.exchange(context.code, **context.args, verifier="w" * 43))
    assert context.grants.exchange(context.code, **context.args, verifier=context.verifier)["access_token"]

@then('the same pending request cannot be approved again')
def step(context): refused(lambda: context.grants.pending_approve(context.handle, kind="reader", principal=context.reader, upstream_expiry=context.now + 3000))

@when('another browser, a forged handle or an expired handle tries to use it')
def step(context):
    key, secret = context.handle.split(".")
    context.attempts = [lambda: context.grants.pending_read(key + "." + g.token()), lambda: context.grants.pending_read(g.token() + "." + secret),
                        lambda: context.grants.pending_approve(key + "." + g.token(), kind="reader", principal=context.reader, upstream_expiry=context.now + 3000),
                        lambda: context.grants.pending_read("not-a-handle")]
    for attempt in context.attempts: refused(attempt)
    context.now += g.PENDING_LIFETIME
    refused(lambda: context.grants.pending_read(context.handle))
    refused(lambda: context.grants.pending_approve(context.handle, kind="reader", principal=context.reader, upstream_expiry=context.now + 3000))

@then('every attempt is refused and no code or grant exists')
def step(context):
    assert [key for key in context.store.rows if not key.startswith(g.PENDING_PREFIX)] == []

@when('the staff provider sign-in is started and completed twice')
def step(context):
    context.started = context.grants.pending_provider_start(context.handle)
    context.completed = context.grants.pending_provider_complete(context.handle, context.started["provider_state"], "provider-code")

@then('the state, nonce, challenge and consent check value are all different')
def step(context):
    escrow = pending_row(context)["staff_upstream"]
    values = [context.started["provider_state"], context.started["nonce"], context.started["code_challenge"],
              context.grants.pending_read(context.handle)["csrf"], escrow["verifier"], context.created["handle"].split(".")[1]]
    assert len(set(values)) == len(values)
    assert g.pkce(escrow["verifier"]) == context.started["code_challenge"] and escrow["nonce"] == context.started["nonce"]
    assert context.completed["identity"] == {"kind": "staff", "subject": "newsroom account"}

@then('the second completion and a completion with another state are refused')
def step(context):
    refused(lambda: context.grants.pending_provider_complete(context.handle, context.started["provider_state"], "other-code"))
    refused(lambda: context.grants.pending_provider_complete(context.handle, g.token(), "other-code"))

@when('the person denies the pending request')
def step(context): context.denied = context.grants.pending_deny(context.handle)

@then('the unredeemed code is discarded and no copy remains')
def step(context):
    assert context.denied == {}
    text = repr(pending_row(context))
    assert "provider-code" not in text and "user-token" not in text

@then('no grant exists and the request cannot be approved')
def step(context):
    refused(lambda: context.grants.pending_approve(context.handle, kind="reader", principal=context.reader, upstream_expiry=context.now + 3000))
    assert [key for key in context.store.rows if not key.startswith(g.PENDING_PREFIX)] == []

@when('the person chooses the reader identity instead')
def step(context):
    context.code = context.grants.pending_approve(context.handle, kind="reader", principal=context.reader, upstream_expiry=context.now + 3000)["code"]
    context.tokens = exchange(context, context.code)

@then('the grant carries the reader identity and none of the staff credentials')
def step(context):
    assert context.grants.verify(context.tokens["access_token"], resource=context.args["resource"]) == context.reader
    row = context.store.get(context.code.split(".")[0])
    assert "user-token" not in repr(row) and "provider-code" not in repr(row)

@then('approving staff without a staff sign-in is refused')
def step(context):
    pending_setup(context)
    refused(lambda: context.grants.pending_approve(context.handle, kind="staff"))

def run_pending_staff(context, expression):
    import subprocess
    function = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-oauth"
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-k", expression, "test_pending_staff.py"], cwd=function, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0 and "passed" in done.stdout and "no tests ran" not in done.stdout, done.stdout + done.stderr

# The staff exchange needs a fake Cognito, directory and token verification, so these run the grant function's own pytest file.
@when('the person approves the staff identity')
def step(context): run_pending_staff(context, "escrowed_and_exchanged_only_when")

@then('the code is exchanged only now and the grant carries the verified staff identity')
def step(context): run_pending_staff(context, "escrowed_and_exchanged_only_when")

@then('the pending record no longer holds the code')
def step(context): run_pending_staff(context, "escrowed_and_exchanged_only_when")


# --- Grant decision logging through the function handler ---------------------------------------------------------

def run_handler_logging_test(context):
    if not hasattr(context, 'handler_logging_run'):
        import subprocess
        folder = Path(__file__).resolve().parents[2] / 'amplify/functions/mcp-oauth'
        done = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-k', 'grant_decisions_are_logged', 'test_handler.py'], cwd=folder, capture_output=True, text=True, timeout=300)
        assert done.returncode == 0 and 'passed' in done.stdout, done.stdout + done.stderr
        context.handler_logging_run = done


@given('the grant function receives a pending authorization and an approval')
def step(context):
    pass


@when('each decision is logged')
def step(context):
    run_handler_logging_test(context)


@then('every line is JSON with only the stage, outcome, opaque grant identifier, grant kind and expiry')
def step(context):
    run_handler_logging_test(context)


@then('no code, token or upstream credential appears in it')
def step(context):
    run_handler_logging_test(context)


# --- A grant is bound to its client -----------------------------------------------------------------------------

@when('another client presents the code, or later the refresh token')
def step(context):
    try: context.grants.exchange(context.code, **dict(context.args, client='other'), verifier=context.verifier)
    except g.InvalidClient: pass
    else: raise AssertionError("The code was accepted for another client")
    context.tokens = exchange(context, context.code)
    try: context.grants.refresh(context.tokens['refresh_token'], client='other', resource=context.args['resource'])
    except g.InvalidClient: pass
    else: raise AssertionError("The refresh token was accepted for another client")

@then('each is refused as the wrong client and the right client still succeeds')
def step(context):
    context.now += g.MIN_REFRESH_INTERVAL
    assert context.grants.refresh(context.tokens['refresh_token'], client='client', resource=context.args['resource'])['access_token']
