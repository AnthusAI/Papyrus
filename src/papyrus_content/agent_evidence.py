"""What a person sees before raising an agent's rung: how often people accepted, changed or rejected what it proposed (PPY-994ff6, slice E6).

A site starts quiet and is promoted by a person, on evidence. The evidence is the decisions people already recorded, never a fixed count:

* a person's answer to a review request the agent raised: approve or acknowledge is *accepted*, feedback is *changed*, reject is *rejected*
  (a request that timed out was decided by nobody and is not counted);
* a person's rating of a Story the rating agent suggested stars for (``rating_agreement.py``): the suggestion kept is *accepted*, any other
  rating is *changed*.

Agreement is the share accepted among the decided, with its Wilson 95% interval (``auto_accept.wilson_interval``, shared with automatic acceptance
and the suggestion cut). The system may say **ready to promote** when the interval's lower bound meets the target, the way automatic acceptance
learns its threshold. Too few decisions leave the interval wide, so the lower bound stays under the target and the verdict says so; no count is
hard-coded. Nothing here writes: the module never changes a rung, and a demotion is the one ``agents set-rung`` operation that the runner reads at
the agent's next wake.

Everything is read by index: the review requests by their state index, each Story by its lineage index, the policy's own version records for when
the current rung began.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from papyrus_content import review_requests
from papyrus_content.auto_accept import DEFAULT_PRECISION, wilson_interval

ACCEPTED, CHANGED, REJECTED = "accepted", "changed", "rejected"
OUTCOMES = (ACCEPTED, CHANGED, REJECTED)

NO_DECISIONS = "no decisions yet"
READY = "ready to promote"
TOO_LITTLE = "too little evidence"
BELOW_TARGET = "below target"

ANSWER_OUTCOMES = {"approve": ACCEPTED, "acknowledge": ACCEPTED, "feedback": CHANGED, "reject": REJECTED}
RATINGS_REVIEW_PREFIX = "rr-ratings-"   # rating_suggestions.DAILY_REVIEW_PREFIX: these are answered one Story at a time, so the Stories carry the decisions


@dataclass(frozen=True)
class Decision:
    """One thing a person decided about what an agent proposed. ``detail`` is the kind of change (raised, lowered, ...), ``section`` where known, ``story_type`` for a Story."""
    outcome: str
    at: str | None = None
    detail: str | None = None
    section: str | None = None
    story_type: str | None = None


@dataclass(frozen=True)
class Agreement:
    """``agreed`` of ``decided`` with the 95% interval, and what that says against ``target``."""
    agreed: int
    decided: int
    target: float
    rate: float | None = field(init=False)
    lower: float | None = field(init=False)
    upper: float | None = field(init=False)
    verdict: str = field(init=False)

    def __post_init__(self) -> None:
        low, high = wilson_interval(self.agreed, self.decided)
        known = self.decided > 0
        object.__setattr__(self, "rate", self.agreed / self.decided if known else None)
        object.__setattr__(self, "lower", round(low, 4) if known else None)
        object.__setattr__(self, "upper", round(high, 4) if known else None)
        if not known:
            verdict = NO_DECISIONS
        elif low >= self.target:
            verdict = READY
        elif high >= self.target:
            verdict = TOO_LITTLE   # the interval still reaches the target: more decisions could settle it
        else:
            verdict = BELOW_TARGET
        object.__setattr__(self, "verdict", verdict)

    def as_dict(self) -> dict[str, Any]:
        return {"agreed": self.agreed, "decided": self.decided, "rate": self.rate, "lower": self.lower, "upper": self.upper, "verdict": self.verdict}

    def says(self) -> str:
        if self.decided == 0:
            return "No decisions recorded yet."
        interval = f"{self.agreed} of {self.decided} agreed, 95% interval {self.lower:.0%} to {self.upper:.0%}"
        if self.verdict == READY:
            return f"{interval}: the lower bound meets the {self.target:.0%} target. Ready to promote."
        if self.verdict == TOO_LITTLE:
            return f"{interval}: the interval still reaches the {self.target:.0%} target but its lower bound does not. Too little evidence."
        return f"{interval}: even the upper bound is under the {self.target:.0%} target. Below target."


@dataclass(frozen=True)
class Evidence:
    agent: str
    rung: str
    since: str | None
    target: float
    accepted: int
    changed: int
    rejected: int
    agreement: Agreement
    ratings: Mapping[str, Any] | None = None   # the rating agent's breakdown (rating_agreement.report), None for an agent that suggests no ratings

    @property
    def ready_to_promote(self) -> bool:
        return self.agreement.verdict == READY

    def as_dict(self) -> dict[str, Any]:
        out = {"agent": self.agent, "rung": self.rung, "since": self.since, "target": self.target,
               "accepted": self.accepted, "changed": self.changed, "rejected": self.rejected, "decided": self.agreement.decided,
               "agreement": self.agreement.as_dict(), "readyToPromote": self.ready_to_promote, "says": self.agreement.says()}
        if self.ratings is not None:
            out["ratings"] = dict(self.ratings)
        return out


def agreement_of(decisions: Sequence[Decision], target: float = DEFAULT_PRECISION) -> Agreement:
    return Agreement(sum(1 for decision in decisions if decision.outcome == ACCEPTED), len(decisions), target)


def counts_of(decisions: Sequence[Decision]) -> dict[str, int]:
    return {outcome: sum(1 for decision in decisions if decision.outcome == outcome) for outcome in OUTCOMES}


def since(decision_at: str | None, start: str | None) -> bool:
    """Whether a decision made at ``decision_at`` belongs to the period starting at ``start`` (all of it when there is no start)."""
    return start is None or (decision_at is not None and decision_at >= start)


def review_decisions(client: Any, responsibility: str, start: str | None = None) -> list[Decision]:
    """The answers people gave to the review requests the agent raised: every state's own partition of the state index, nothing else.
    The rating agent's daily reviews are left to its Stories (``rating_agreement.py``), which hold each row's decision."""
    decisions = []
    for request in review_requests.list_reviews(client, state="answered", raised_by=f"agent:{responsibility}"):
        if str(request["id"]).startswith(RATINGS_REVIEW_PREFIX):
            continue
        answer = request.get("answer") or {}
        outcome = ANSWER_OUTCOMES.get(answer.get("decision"))
        at = answer.get("at") or request.get("updatedAt")
        if outcome and since(at, start):
            decisions.append(Decision(outcome, at, answer.get("decision")))
    return decisions


def rung_since(policy: Any, tenant_id: str, responsibility: str) -> tuple[str, str | None]:
    """The agent's rung now and when it began: the time of the oldest policy version in the unbroken run of versions that give it this rung.
    None when the policy has never named it (the whole history is the current rung's)."""
    state = policy.read(tenant_id)
    rung = (state.document["agents"].get(responsibility) or {}).get("rung", "off")
    began = None
    for version in range(state.version, 0, -1):
        document = state.document if version == state.version else policy.document_at(tenant_id, version)
        if ((document["agents"].get(responsibility) or {}).get("rung", "off")) != rung:
            break
        began = policy.version_record(tenant_id, version)["at"]
    return rung, began


def evidence(client: Any, policy: Any, tenant_id: str, responsibility: str, *, target: float = DEFAULT_PRECISION, all_rungs: bool = False) -> Evidence:
    """The evidence for one agent at its current rung (or over every rung with ``all_rungs``). Reads, never writes."""
    from papyrus_content import rating_agreement

    rung, began = rung_since(policy, tenant_id, responsibility)
    start = None if all_rungs else began
    read = rating_agreement.read(client, responsibility, start)
    decisions = [*review_decisions(client, responsibility, start), *read.decisions]
    counts = counts_of(decisions)
    return Evidence(responsibility, rung, start, target, counts[ACCEPTED], counts[CHANGED], counts[REJECTED], agreement_of(decisions, target),
                    rating_agreement.report(read, target) if read.suggested else None)
