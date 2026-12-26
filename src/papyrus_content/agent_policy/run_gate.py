"""The runner reads the policy before it starts a run (PPY-c8175e, slice E1 follow-up).

``PolicyGate.decide`` answers one wake: may a run start, and under which policy version and rung. Four things hold:

* **An automation is adopted before it is enforced.** Its ``Automation`` record names a ``responsibility``, set by a person with
  ``papyrus procedures adopt``; nothing here infers one. An automation with none is ``not_adopted``: nothing starts.
* **A disabled automation starts nothing**, whatever woke it: the router, a change feed, Wake now, a resume or a budget release. Every
  agent wake arrives here, so this is the one place its ``enabled`` is honored. It is ``disabled``, recorded like a pause.
* **A responsibility the site's policy does not name is ``off``** (E1), and an ``off`` or paused one starts nothing. There is no
  default that starts a run when the policy says nothing.
* **The policy is read at the start of every run**, the live version only: one get of the catalogue row, one get of the version
  row, one read of the body from S3 (``SiteStore``). A policy that cannot be read raises ``PolicyUnreadable``; the runner records the
  run as failed. Nothing starts as before.
* **The engine's own follow-ups are not an agent's wake** (``engine_follow_ups.py``): a soft review's deadline wake starts with no adopted
  automation and no rung; only the site's pause stops it.
* **A person's own command is not an agent's wake.** ``PersonStart`` is the gate for a run a person starts in their own session
  (``papyrus stories localizations create``): a person's action is never limited by an agent's rung (architecture section 5.4). It records no
  responsibility, rung or policy version, because none applied.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from .resolve import decide_start
from .store import AgentPolicyStore

SITE_DOCUMENT_FIELDS = "id tenantId kind currentVersion s3Key sha256 schemaVersion updatedBy updatedAt"
SITE_DOCUMENT_VERSION_FIELDS = "id tenantId documentId version s3Key sha256 createdBy createdAt note"

NOT_ADOPTED, RUNG_OFF, PAUSED, DISABLED = "not_adopted", "rung_off", "paused", "disabled"


class PolicyUnreadable(Exception):
    """The site's policy could not be read, so no decision can be made. The run does not start."""


class PolicyNotLocated(PolicyUnreadable):
    """The request names no site policy (no tenant id or no site bucket), so there is nowhere to read one."""


@dataclass(frozen=True)
class RunDecision:
    start: bool
    responsibility: str | None = None
    rung: str | None = None
    policy_version: int | None = None
    reason_code: str | None = None     # not_adopted, disabled, rung_off or paused when nothing starts
    reason: str | None = None          # the same in words, for the run record and the person reading it
    state: Any = field(default=None, compare=False, repr=False)   # the policy as read for this run: the run's gate answers come from it
    paid: bool | None = None           # the registered definition's `paid`, with a free one confirmed (``paid_of``); None when nothing says, which the spend brake counts as paid (PPY-9376f8)
    definition: Any = field(default=None, compare=False, repr=False)   # the registered copy of the agent's definition (``registered_definition``), for the context the run loads (PPY-dd0653)

    def run_fields(self) -> dict[str, Any]:
        """What the run's record carries, started or skipped. Absent for a person's own run."""
        if self.responsibility is None and self.rung is None:
            return {}
        return {"responsibility": self.responsibility, "rung": self.rung, "policyVersion": self.policy_version}


def registered_paid(row: dict[str, Any]) -> bool | None:
    """Whether the automation's registered definition calls a paid model (``paid`` in agent_definitions), or None when it has no registered definition."""
    definition = row.get("definition")
    if isinstance(definition, str):
        try:
            definition = json.loads(definition)
        except ValueError:
            return None
    paid = definition.get("paid") if isinstance(definition, dict) else None
    return paid if isinstance(paid, bool) else None


def paid_of(client, row: dict[str, Any], request: dict[str, Any]) -> bool | None:
    """Whether this run is paid work. ``paid: false`` counts when it is confirmed for the automation as it stands and the run is of its own procedure
    (``free_work.py``); otherwise the answer is None, which the spend brake counts as paid."""
    paid = registered_paid(row)
    if paid is not False:
        return paid
    from .free_work import confirmed_by

    return False if request.get("procedureKey") == row.get("procedureKey") and confirmed_by(client, row) else None


def registered_definition(row: dict[str, Any]) -> dict[str, Any] | None:
    """The definition registered on the automation as ``{id, version, digest, data}``, or None when it has none (``agent_definitions/registered.py``)."""
    definition = row.get("definition")
    if isinstance(definition, str):
        try:
            definition = json.loads(definition)
        except ValueError:
            return None
    if not isinstance(definition, dict):
        return None
    return {"id": row.get("definitionId") or definition.get("id"), "version": row.get("definitionVersion"), "digest": row.get("definitionDigest"), "data": definition}


class Gate(Protocol):
    def decide(self, request: dict) -> RunDecision: ...


class UnlocatedPolicy:
    """The gate for a request that does not say where the site's policy is: it refuses, so the runner records the refusal on the run."""

    def decide(self, request: dict) -> RunDecision:
        raise PolicyNotLocated("the request names no site policy: tenantId and siteBucket are required, so no run starts without one")


class PersonStart:
    """A run a person started in their own session. Never limited by an agent's rung."""

    def decide(self, request: dict) -> RunDecision:
        return RunDecision(True)


class SiteCatalogue:
    """The read side of the site store's catalogue over the site's API: ``get(model, id)`` for ``SiteDocument`` and ``SiteDocumentVersion``."""

    QUERIES = {"SiteDocument": ("getSiteDocument", SITE_DOCUMENT_FIELDS), "SiteDocumentVersion": ("getSiteDocumentVersion", SITE_DOCUMENT_VERSION_FIELDS)}

    def __init__(self, client):
        self._client = client

    def get(self, model: str, row_id: str) -> dict[str, Any] | None:
        field, fields = self.QUERIES[model]
        query = f"query {field[0].upper() + field[1:]}($id: ID!) {{ {field}(id: $id) {{ {fields} }} }}"
        return (self._client.graphql(query, {"id": row_id}) or {}).get(field)


class PolicyGate:
    """Decides from the site's own records. ``client`` is the site's GraphQL client, ``s3`` an S3 client, ``bucket`` the site's bucket."""

    def __init__(self, client, *, policy: AgentPolicyStore, tenant_id: str):
        self._client, self._policy, self._tenant_id = client, policy, tenant_id

    @classmethod
    def for_site(cls, client, *, s3, bucket: str, tenant_id: str) -> "PolicyGate":
        from papyrus_content.site_store import SiteStore

        return cls(client, policy=AgentPolicyStore(SiteStore(s3, bucket, SiteCatalogue(client))), tenant_id=tenant_id)

    def decide(self, request: dict) -> RunDecision:
        from ..engine_follow_ups import engine_follow_up_of

        if engine_follow_up_of(request):
            return self.decide_by_the_sites_pause(paid=False)
        automation_id = (request.get("trigger") or {}).get("automationId")
        if not automation_id:
            return RunDecision(False, reason_code=NOT_ADOPTED, reason="This run names no automation, so no responsibility is adopted for it.")
        row = self._client.get_record("Automation", automation_id)
        responsibility = (row or {}).get("responsibility")
        if row is not None and row.get("enabled") is False:
            return RunDecision(False, responsibility, reason_code=DISABLED,
                               reason=f"Automation {automation_id} is disabled. Enable it with: papyrus procedures update-automation --id {automation_id} --enabled true.")
        if not responsibility:
            what = "does not exist" if row is None else "has not been adopted onto a responsibility"
            return RunDecision(False, reason_code=NOT_ADOPTED, reason=f"Automation {automation_id} {what}. Adopt it with: papyrus procedures adopt.")
        try:
            state = self._policy.read(self._tenant_id)
        except Exception as error:
            raise PolicyUnreadable(f"The agent policy could not be read: {type(error).__name__}: {error}") from error
        decision = decide_start(state, responsibility, {})
        if decision.start:
            return RunDecision(True, responsibility, decision.rung, decision.policy_version, state=state, paid=paid_of(self._client, row, request), definition=registered_definition(row))
        code = PAUSED if decision.reason_code == "paused" else RUNG_OFF
        return RunDecision(False, responsibility, decision.rung, decision.policy_version, code, decision.reason)

    def decide_by_the_sites_pause(self, *, paid: bool) -> RunDecision:
        """Work no agent is adopted for, so no rung applies and only the site's pause stops it: one of the engine's own follow-ups (engine_follow_ups.py), or a job (``JobGate``).

        A follow-up is free work: it locks and hands a Delivery over, or records a review's deadline, and calls no model. It says ``paid=False`` so the spend brake never holds it at the AI
        budget (a registered definition is what usually says it, and the engine has none): held there, a scheduled send waits for the next cycle and its Delivery sits Overdue."""
        try:
            state = self._policy.read(self._tenant_id)
        except Exception as error:
            raise PolicyUnreadable(f"The agent policy could not be read: {type(error).__name__}: {error}") from error
        site = state.document.get("site", {})
        if site.get("paused"):
            return RunDecision(False, reason_code=PAUSED, reason=f"The site is paused: {site.get('pausedReason')}")
        return RunDecision(True, state=state, paid=paid)


class JobGate:
    """The gate for a job a person started through the staff door (``job_kinds``). It reads the site's policy for its pause and its budget. Whether the job is paid is its registered
    kind's to say, never the wake's."""

    def __init__(self, policy: Gate, *, paid: bool):
        self._policy, self._paid = policy, paid

    def decide(self, request: dict) -> RunDecision:
        if not isinstance(self._policy, PolicyGate):
            return self._policy.decide(request)
        return self._policy.decide_by_the_sites_pause(paid=self._paid)
