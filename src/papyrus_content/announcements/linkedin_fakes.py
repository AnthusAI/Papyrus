"""In-memory stand-ins for the LinkedIn connection's stores and for LinkedIn's sign-in answers, for the specs and tests. No network, no AWS, no real account."""
from __future__ import annotations

SIXTY_DAYS = 60 * 86400


class MemoryParameters:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def put(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


class MemoryConnection:
    def __init__(self):
        self.row = {}
        self.holder = None

    def get(self):
        return dict(self.row)

    def save(self, fields):
        self.row.update(fields)

    def acquire_lease(self, holder, now, until):
        if self.holder in (None, holder):
            self.holder = holder
            return True
        return False

    def release_lease(self, holder):
        self.holder = None


class MemoryPauses:
    def __init__(self):
        self.reasons = []

    def pause(self, reason, detail, by, at):
        self.reasons.append(reason)

    def resume_if(self, reason):
        self.reasons = [kept for kept in self.reasons if kept != reason]


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class FakeLinkedIn:
    def __init__(self):
        self.form_calls = []
        self.tokens = {"access_token": "access-1", "expires_in": SIXTY_DAYS, "scope": "w_organization_social"}
        self.refusal = None
        self.profile = {"sub": "member-77"}

    def post_form(self, url, form):
        self.form_calls.append(dict(form))
        if self.refusal:
            raise self.refusal
        return dict(self.tokens)

    def get_json(self, url, access_token):
        return dict(self.profile)


class LinkedInWorld:
    def __init__(self, site_id: str = "mom") -> None:
        from .linkedin_account import LinkedInAccounts, LinkedInEndpoints

        self.parameters, self.connection, self.pauses, self.clock, self.linkedin = MemoryParameters(), MemoryConnection(), MemoryPauses(), Clock(), FakeLinkedIn()
        self.accounts = LinkedInAccounts(site_id=site_id, endpoints=LinkedInEndpoints(), parameters=self.parameters, connection=self.connection, pauses=self.pauses,
                                         lease_seconds=5, clock=self.clock, sleep=lambda seconds: None, post_form=self.linkedin.post_form, get_json=self.linkedin.get_json)
