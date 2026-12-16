"""The hard floors, in the gate (architecture section 5.5, slice E4, PPY-36e7c9).

A floor holds at every rung, including ``publish_auto``, and it is the gate's, not each agent's. This module is the one place the floors are listed, in words,
with the place that enforces each. ``FLOORS`` is what the generated runbook and the suite ``hard-floors.feature`` read, so a floor cannot be lowered without a
scenario failing.

The floors that bear on the *call* are decided here, by ``GateRun.ask``/``decide``:

* **An unattended run never rates.** A gated run's rating is three or four, or a suggestion (``ratings_suggest``) that lists a five-star candidate. No operation lets a
  gated run set a rating (``ratings_set`` and ``ratings_confirm`` need a signed-in session: ``Caller.has_session_authority``), and ``five_star_refusal`` refuses a five any
  gated run's operation carries in its arguments. An agent working in an editor's signed-in session has no gate and rates as that editor may (Ryan, 2026-12-14).
* **Doubt stops automatic publishing.** An operation that publishes (the table says ``publish_soft`` or ``publish_auto``) is answered ``human_required``, the hard
  gate, when the call carries doubt: an error-level finding, a contradicted claim, a legal-screen hit or the loop limit (``Doubt``). At any rung, on any site.
* **Policy, budget, accounts, a person's pinned block, a decided Reference, an existing concept and every Message are a person's.** The operation table says so
  (``agent_rung`` is ``person``), and ``decide`` answers an agent ``blocked`` or ``human_required`` whatever the rung; nothing here lowers that.

The floors that bear on a record are enforced where the record is written or read, and ``FLOORS`` names the place: the three-star floor on announcements
(``announcements/intake.py``) and on public pages (``quality-floor``), credit on images, the spend stop, and the loop limit (``wake_gate.py``).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from papyrus_content.agent_rungs import RUNGS

ERROR_FINDING, CONTRADICTED_CLAIM, LEGAL_HIT, LOOP_LIMIT = "error_finding", "contradicted_claim", "legal_hit", "loop_limit"
DOUBT_KINDS = (ERROR_FINDING, CONTRADICTED_CLAIM, LEGAL_HIT, LOOP_LIMIT)

#: The lowest rung at which an operation goes through the door without a person: from here on, doubt stops it.
PUBLISHING_FROM = "publish_soft"


@dataclass(frozen=True)
class Doubt:
    """One reason to doubt what is about to go out. ``says`` is plain words naming the thing, never the text it is about."""

    kind: str
    says: str

    def __post_init__(self) -> None:
        if self.kind not in DOUBT_KINDS:
            raise ValueError(f"A doubt is one of: {', '.join(DOUBT_KINDS)}.")

    def as_record(self) -> dict[str, str]:
        return {"kind": self.kind, "says": self.says}


def error_finding_doubts(findings: Iterable[Mapping[str, Any]]) -> list[Doubt]:
    """An error-level violation among a version's stored editorial findings (``editorial_checks``: severity ``error``, status ``violation``) is doubt: a bot cannot fix it."""
    errors = [finding for finding in findings if finding.get("severity") == "error" and finding.get("status") == "violation"]
    return [Doubt(ERROR_FINDING, f"the version has {len(errors)} error-level finding{'s' if len(errors) != 1 else ''} nobody has resolved")] if errors else []


def story_doubts(findings: Iterable[Mapping[str, Any]], contradicted_claims: int = 0, legal_hits: Sequence[str] = ()) -> list[Doubt]:
    """Every doubt about one Story's current text, from what is recorded about it. The editorial check's findings are recorded on every checked version. A contradicted claim and a
    legal-screen hit have no stored source on a Story yet, so a caller passes the count or the hits it knows (the fact-check packet's ``contradicted`` count; a legal screen's report)
    and the gate honours them; none does today (the follow-up story named in ``agent_policy/floors.py``)."""
    claims = [Doubt(CONTRADICTED_CLAIM, f"{contradicted_claims} claim{'s' if contradicted_claims != 1 else ''} a source contradicts")] if contradicted_claims else []
    return [*error_finding_doubts(findings), *claims, *(Doubt(LEGAL_HIT, str(hit)) for hit in legal_hits)]


def publishes(operation: Any) -> bool:
    """Whether the table lets an agent do this operation without a person, from the rung where doubt applies."""
    return operation.agent_allowed and RUNGS.index(operation.agent_rung) >= RUNGS.index(PUBLISHING_FROM)


def doubt_words(doubts: Sequence[Doubt]) -> str:
    return "; ".join(f"{doubt.kind.replace('_', ' ')}: {doubt.says}" for doubt in doubts)


def doubt_refusal(operation: Any, doubts: Sequence[Doubt]) -> str | None:
    """The reason a publishing operation is a hard gate, or None when nothing about the call raises doubt."""
    if doubts and publishes(operation):
        return f"{operation.name} publishes, and there is doubt ({doubt_words(doubts)}). Doubt stops automatic publishing at every rung, so a person must decide."
    return None


def five_star_refusal(operation: str, arguments: Mapping[str, Any] | None) -> str | None:
    """A rating of five stars in the arguments of an agent's call. An unattended run never supplies a five: it lists a candidate (``ratings_suggest``, stars 5 marks one) for a signed-in editor."""
    if operation == "ratings_suggest" or not arguments:
        return None
    for field in ("stars", "rating", "starRating"):
        value = arguments.get(field)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 5:
            return f"{operation} carries five stars. An unattended run never supplies a five; it lists a candidate with ratings_suggest and a signed-in editor rates."
    return None


@dataclass(frozen=True)
class Floor:
    id: str
    says: str
    enforced_in: str
    proof: tuple[str, ...]   # the feature files (under features_backend/) whose scenarios fail when the floor is lowered


FLOORS: tuple[Floor, ...] = (
    Floor("five_stars", "An unattended run never sets stars, five least of all; it lists five-star candidates for a signed-in editor.",
          "the gate: ratings_set and ratings_confirm need a signed-in session, five_star_refusal refuses a five in any agent call, ratings_suggest lists the candidate; announcements/intake.py floor_refusal",
          ("agents/hard-floors.feature", "agents/rating-suggestions.feature", "announcements/announcement-review-floors.feature")),
    Floor("three_star_floor", "Nothing under three stars, unrated or only predicted reaches a public page or a notification.",
          "announcements/intake.py floor_refusal; the projection quality floor", ("agents/hard-floors.feature", "references/three-star-floor.feature", "announcements/announcement-review-floors.feature")),
    Floor("no_approved_by", "No 'Approved by' credit is ever written on an image, and a generated image carries no credit.", "the image operations", ("site/generated-image-credit.feature",)),
    Floor("third_party_credit", "A third-party image is always credited.", "the image operations: image_apply carries the credit", ("site/generated-image-credit.feature",)),
    Floor("holds", "A quotation hold stops that item; a translation is never held, its budget stop resumes it where it stopped.", "the fact check; localize/engine.py", ("stories/fact-check.feature", "translation/localize-flags-closed.feature")),
    Floor("doubt", "Doubt (an error-level finding, a contradicted claim, a legal-screen hit, the loop limit) stops automatic publishing and raises a hard gate.",
          "the gate: doubt_refusal; announcements/review_policy.py choose; the loop limit in wake_gate.py", ("agents/hard-floors.feature", "agents/agent-loop-guard.feature")),
    Floor("decided_by_a_person", "A machine never changes an existing concept, resets a Reference a person decided, or overwrites a block a person pinned.",
          "the operation table: those operations are person-only or blocked", ("agents/hard-floors.feature", "announcements/delivery-pinned-human-edits.feature")),
    Floor("no_machine_messages", "No Message is written by a machine.", "the operation table has no Message operation for an agent; the writers refuse a machine", ("agents/hard-floors.feature", "stories/messages-only-from-people-writers.feature")),
    Floor("spend", "Spend stops at the budget.", "the spend stop before a paid run", ("agents/spend-stop.feature",)),
    Floor("person_only_settings", "A machine never changes the budget, pauses, the announcement review or accounts, and never releases under prepare. Setting a rung and a list's settings are an editor's or an admin's, whoever the actor.", "the operation table: blocked or human_required", ("agents/hard-floors.feature", "agents/operation-gate.feature")),
)
