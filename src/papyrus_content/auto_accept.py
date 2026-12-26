"""Automatic acceptance of confident, unvoted References: on by default per publication (``autoAccept: {"enabled": false}`` turns it off), a sliding scale moved by the editors' own votes, audited and reversible.

A monitor delivers each Reference as ``pending`` with the Cyclotron's verdict (the ``relevance_decision_is`` relation: label and confidence).
Editors Accept or Reject. This pass accepts a pending Reference on its own when all three hold:

* **Positive verdict.** The Cyclotron's current verdict is the publication's positive label.
* **Confident enough: a bar on a sliding scale of how much the editors have curated.** The bar is a schedule, not a verdict on agreement. With no editor
  votes on the publication's positive verdicts it is ``startBar`` (default 0.98). Each human vote (accepted or rejected, it counts the same) slides it
  down, smoothly and never back up: ``bar = floorBar + (startBar - floorBar) * 0.5 ** (votes / halfLifeVotes)``, the gap to ``floorBar`` halving every
  ``halfLifeVotes`` votes. Rejections never raise it; they are how the Cyclotron gets more accurate (they go back to it as labels). Every site uses this rule;
  per site only ``startBar``, ``floorBar`` and ``halfLifeVotes`` are configured.
* **Nobody voted in the time editors normally take, learned per publication.** The delay is the ``q``-quantile (a policy setting, default 0.9)
  of the time from the moment a Reference first became visible in the curation queue (``queue_arrival``) to a human vote, over the publication's human
  votes; a candidate has waited when ``now - queue_arrival`` reaches it. Not from ``createdAt``: a backlog curated late would stretch the wait to days. For the same reason only a person's own votes set the wait (an agent labelling a backlog in one
  sitting would stretch it to weeks: Threat Intelligence's 1,758 labels of Dec 22 made it 48.9 days); the agent's votes still count for the bar (``agentVotesNotTimed``).
  Without any vote there is no learned wait: it is zero. A Reference with no recorded queue arrival is counted (``withoutQueueArrival`` for a pending one,
  ``votesWithoutQueueArrival`` for a vote), never measured from ``createdAt``, and is not a candidate.

* **Arrived after the sliding scale went live on the site.** The first run for a publication records when it started (``since``, one durable row in the
  monitoring table, written once by compare-and-set, never moved). Only References created at or after it are candidates; the pending pile that predates it
  is left to editors (or a bulk accept) and counted in the receipt as ``olderPending``. A dry run reports the ``since`` the first real run would record and writes nothing.

Nothing here is a fixed cap or window. The write is the same record shape an editor's accept leaves, except that ``curationStatusUpdatedBy`` is
``auto:cyclotron`` (not a person, so the router never sends it to the Cyclotron as an editor's label) and a vote whose
``curationActorKind`` is ``cyclotron`` (or ``rule``), recorded on the Reference itself: no Message. An editor can Reject or re-Accept it later; that is then an ordinary human vote. A Reference an editor
touched is never changed. A monitor that delivers by a fixed rule (``decisions: "direct"``) has no confidence: its delivery is accepted on delivery by ``auto:rule``. See docs/monitoring-cloud.md#automatic-acceptance.
"""
from __future__ import annotations

import json
import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .tenant_knowledge_keys import REFERENCE_REVIEWED_FEED_KEY, global_key
from .batched_reads import chunks, current_relations_of_many
from . import request_meter
from .auto_accept_status import bar_for as status_bar_for, status_row_fields, status_sk
from .reference_prediction_queue import has_real_prediction
from .ideas.digest import parse_time, relations_of, relevance_of
from .reference_feed_keys import feed_state_key, medium_key_patch, public_key_patch, topic_scope_patch
from .reference_vote import AUTO_ACTOR, CYCLOTRON, LINKED_ACTOR, RULE, RULE_ACTOR, is_person_vote, tally_votes, vote_fields

RULE_ACTOR_KIND = RULE
ACTOR_LABEL = "Cyclotron (automatic)"
RULE_ACTOR_LABEL = "Monitor rule (automatic)"
CYCLOTRON_CURATION_ACTOR_KIND = CYCLOTRON
DEFAULT_PRECISION = 0.9   # used by the other Wilson-bound calibrations (suggestions, auto section, duplicate cut, agent evidence); not by automatic acceptance
DEFAULT_START_BAR = 0.98   # the bar with no editor votes
DEFAULT_FLOOR_BAR = 0.85   # the bar of a fully curated site, approached as votes accumulate
DEFAULT_HALF_LIFE_VOTES = 75.0   # the gap between the bar and the floor halves every this many human votes
DEFAULT_LATENCY_QUANTILE = 0.9
MAXIMUM_ACCEPTS_PER_RUN = 50   # a backlog that qualifies at once is taken in over several runs, so an editor sees the first ones and can still reject before the rest
WILSON_Z = 1.96   # two-sided 95%
POLICY_KEYS = ("enabled", "latencyQuantile", "startBar", "floorBar", "halfLifeVotes", "minimumAgreement", "agreementOverride")
DEFAULT_MINIMUM_AGREEMENT = 0.9   # a site accepts automatically only while editors agree with the Cyclotron at least this often at the bar in use (Ryan, 2026-12-26)
MINIMUM_VOTES_AT_BAR = 20   # editors' votes on verdicts at or above the bar that it takes to know their agreement; fewer holds the site


def is_auto_actor(actor: Any) -> bool:
    return str(actor or "").strip() in (AUTO_ACTOR, RULE_ACTOR, LINKED_ACTOR)


def validate_auto_accept(publication_id: str, raw: Any) -> dict[str, Any] | None:
    """The normalized ``autoAccept`` policy of a router publication. Absent means ON with the defaults; ``{"enabled": false}`` turns it off."""
    defaults = {"enabled": True, "latencyQuantile": DEFAULT_LATENCY_QUANTILE, "startBar": DEFAULT_START_BAR, "floorBar": DEFAULT_FLOOR_BAR,
                "halfLifeVotes": DEFAULT_HALF_LIFE_VOTES, "minimumAgreement": DEFAULT_MINIMUM_AGREEMENT, "agreementOverride": None}
    if raw is None:
        return defaults
    if not isinstance(raw, dict):
        raise ValueError(f"router publication {publication_id} has an invalid autoAccept (an object is needed)")
    unknown = sorted(set(raw) - set(POLICY_KEYS))
    if unknown:
        raise ValueError(f"router publication {publication_id} autoAccept has unknown keys: {', '.join(unknown)}")
    policy = {**defaults, **raw}
    if not isinstance(policy["enabled"], bool):
        raise ValueError(f"router publication {publication_id} autoAccept.enabled must be true or false")
    for name in ("latencyQuantile", "startBar", "floorBar"):
        value = policy[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value < 1:
            raise ValueError(f"router publication {publication_id} autoAccept.{name} must be a number above 0 and below 1")
    value = policy["halfLifeVotes"]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"router publication {publication_id} autoAccept.halfLifeVotes must be a number above 0")
    if policy["floorBar"] > policy["startBar"]:
        raise ValueError(f"router publication {publication_id} autoAccept.floorBar must not be above startBar")
    agreement = policy["minimumAgreement"]
    if isinstance(agreement, bool) or not isinstance(agreement, (int, float)) or not math.isfinite(agreement) or not 0 < agreement <= 1:
        raise ValueError(f"router publication {publication_id} autoAccept.minimumAgreement must be a number above 0 and at most 1")
    return {"enabled": policy["enabled"], "latencyQuantile": float(policy["latencyQuantile"]), "startBar": float(policy["startBar"]),
            "floorBar": float(policy["floorBar"]), "halfLifeVotes": float(policy["halfLifeVotes"]), "minimumAgreement": float(agreement),
            "agreementOverride": validated_agreement_override(publication_id, policy["agreementOverride"])}


def validated_agreement_override(publication_id: str, raw: Any) -> dict[str, str] | None:
    """An admin's choice to let a site accept automatically although editors' agreement is below the minimum or not yet known: who chose it and why are required."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"by", "reason", "at", "account", "agent"} or not str(raw.get("by") or "").strip() or not str(raw.get("reason") or "").strip():
        raise ValueError(f"router publication {publication_id} autoAccept.agreementOverride needs the text keys by and reason (and may have at, account and agent, which the monitor settings function fills in)")
    return {key: str(value).strip() for key, value in raw.items() if str(value or "").strip()}


# --- what is learned -----------------------------------------------------------------------------------------------------------


def wilson_interval(successes: int, total: int, z: float = WILSON_Z) -> tuple[float, float]:
    """The Wilson score interval ``(lower, upper)`` for ``successes`` of ``total`` ((0.0, 1.0) when there are no trials)."""
    if total <= 0:
        return 0.0, 1.0
    share = successes / total
    denominator = 1 + z * z / total
    centre = share + z * z / (2 * total)
    margin = z * math.sqrt((share * (1 - share) + z * z / (4 * total)) / total)
    return max(0.0, (centre - margin) / denominator), min(1.0, (centre + margin) / denominator)


def wilson_lower_bound(successes: int, total: int, z: float = WILSON_Z) -> float:
    """The Wilson score interval's lower bound for ``successes`` of ``total`` (0 when there are no trials)."""
    return wilson_interval(successes, total, z)[0] if total > 0 else 0.0


def learn_threshold(votes: Sequence[tuple[float, bool]], precision: float) -> dict[str, Any]:
    """The smallest confidence ``t`` whose voted positives at or above it have a Wilson lower bound of the accept rate >= ``precision``.

    ``votes`` pairs a positive verdict's confidence with whether the editor accepted. Returns ``{"threshold", "votes", "accepted", "rate",
    "lowerBound"}`` (the evidence at that threshold), or ``{"threshold": None, "reason", "votes", "bestLowerBound"}`` when none qualifies.
    """
    ordered = sorted(votes, key=lambda vote: vote[0])
    total = len(ordered)
    if total == 0:
        return {"threshold": None, "reason": "no editor votes on positive verdicts yet", "votes": 0, "bestLowerBound": None}
    suffix_accepted = [0] * (total + 1)
    for index in range(total - 1, -1, -1):
        suffix_accepted[index] = suffix_accepted[index + 1] + (1 if ordered[index][1] else 0)
    best = 0.0
    for index, (confidence, _) in enumerate(ordered):
        if index and ordered[index - 1][0] == confidence:
            continue   # a threshold is a distinct confidence; its group starts at its first vote
        n, k = total - index, suffix_accepted[index]
        lower = wilson_lower_bound(k, n)
        best = max(best, lower)
        if lower >= precision:
            return {"threshold": confidence, "votes": n, "accepted": k, "rate": k / n, "lowerBound": lower}
    return {"threshold": None, "votes": total, "bestLowerBound": round(best, 4),
            "reason": f"no confidence reaches the target precision {precision:.0%}: {total} editor votes on positive verdicts, best 95% lower bound {best:.1%}"}


def bar_for(votes: int, *, start_bar: float = DEFAULT_START_BAR, floor_bar: float = DEFAULT_FLOOR_BAR, half_life_votes: float = DEFAULT_HALF_LIFE_VOTES) -> float:
    """The confidence bar after ``votes`` human votes: ``startBar`` with none, sliding down to ``floorBar``, the gap halving every ``half_life_votes``.

    It depends only on how many votes there are, never on whether they accepted or rejected, so it never rises."""
    return status_bar_for(votes, start_bar=start_bar, floor_bar=floor_bar, half_life_votes=half_life_votes)   # one formula, shared with what the status row tells a person


def quantile(values: Sequence[float], q: float) -> float | None:
    """The nearest-rank ``q``-quantile (the smallest value at least ``q`` of the values are at or below), None without values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))]


# --- reading a publication -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    positive: bool
    confidence: float | None


def verdict_of(client: Any, reference: Mapping[str, Any], positive_label: str) -> Verdict | None:
    """The Cyclotron's current verdict on a Reference: whether it is the positive label and how sure. None when it has none."""
    return verdict_from_relations(relations_of(client, dict(reference)), positive_label)


def verdict_from_relations(relations: Sequence[Mapping[str, Any]], positive_label: str) -> Verdict | None:
    """`verdict_of` for relations already read (several References' relations come in one batched read)."""
    decision = relevance_of(relations)
    if decision is None:
        return None
    confidence = decision.get("confidence")
    if confidence is None:
        confidence = decision.get("score")   # for a positive label the score is the positive probability
    return Verdict(decision.get("label") == (decision.get("positiveLabel") or positive_label), confidence)


def current_references(client: Any, corpus_id: str, status: str) -> list[dict[str, Any]]:
    rows = client.list_by_index("referencesByCurationStatusKey", f"{corpus_id}#{status}")
    return [row for row in rows if row and row.get("versionState", "current") == "current"]


def queue_arrival(row: Mapping[str, Any]) -> datetime | None:
    """When a Reference first became visible in the curation queue: ``predictionDecidedAt``, written once with the first real prediction
    (``reference_feed_keys.original_prediction_fields``) and never moved. A Reference with no prediction is hidden from the queue, so it has no arrival (None)."""
    if not has_real_prediction(dict(row)):
        return None
    return parse_time(str(row.get("predictionDecidedAt") or ""))


def reason_text(*, confidence: float, bar: float, votes: int, policy: Mapping[str, Any], delay_seconds: float | None, override: Mapping[str, str] | None = None) -> str:
    if delay_seconds is None:
        wait = "No editor has voted yet, so there is no wait to learn."
    else:
        days = delay_seconds / 86400
        span = f"{days:.1f} days" if days >= 1 else f"{delay_seconds / 3600:.1f} hours"
        wait = f"Nobody voted within {span}, the {policy['latencyQuantile']:.0%} quantile of how long editors take."
    return (f"Accepted automatically by the Cyclotron: it was {confidence:.1%} sure this is relevant, at or above the bar of {bar:.1%}. "
            f"The bar starts at {policy['startBar']:.1%} and slides toward {policy['floorBar']:.1%} as editors curate (halving the gap every "
            f"{policy['halfLifeVotes']:g} votes); editors have cast {votes} votes on positive verdicts. {wait}"
            f"{override_sentence(override)} An editor can still Reject it.")


def override_sentence(override: Mapping[str, str] | None) -> str:
    return f" The hold for low editor agreement was lifted by {override['by']}: {override['reason']}." if override else ""


def record_summary_after_accepts(client: Any, corpus_id: str, accepted: int, *, reason: str) -> bool:
    """Move ``accepted`` References from pending to accepted in the incremental NewsroomSummary, as an editor's Accept does (reviewReferenceCuration).

    Without this the Newsroom's reference counts drift until the next rebuild. One delta per pass, not one per Reference. A failure never
    undoes the acceptances (the summary is a count, and a rebuild repairs it); it is reported and False is returned.
    """
    if accepted <= 0:
        return True
    try:
        client.update_newsroom_summary(
            {"source": "incremental",
             "referenceStatusDeltas": {"pending": -accepted, "accepted": accepted},
             "facetDeltas": {"references": {"statusByCorpus": {corpus_id: {"pending": -accepted, "accepted": accepted}}}}},
            actor_label=ACTOR_LABEL, reason=reason)
        return True
    except Exception as error:  # noqa: BLE001 - the References are already accepted
        print(json.dumps({"autoAccept": "summary-failed", "corpusId": corpus_id, "accepted": accepted, "reason": str(error)[:200]}))
        return False


def accept_reference_automatically(client: Any, reference: Mapping[str, Any], *, reason: str, evidence: Mapping[str, Any], now: str,
                                   actor: str = AUTO_ACTOR, actor_kind: str | None = None) -> bool:
    """Accept one still-pending Reference, recording the vote on it. False when it is no longer pending or an editor touched it."""
    current = client.get_record("Reference", reference["id"])
    if not current or current.get("versionState") != "current" or current.get("curationStatus") != "pending":
        return False
    if is_person_vote(current):
        return False
    recorded_actor_kind = actor_kind or (RULE_ACTOR_KIND if actor == RULE_ACTOR else CYCLOTRON_CURATION_ACTOR_KIND)
    # The vote is recorded on the Reference itself; Messages come only from people.
    client.update_record("Reference", {
        "id": reference["id"], "curationStatus": "accepted", "curationStatusKey": f"{current['corpusId']}#accepted",
        "curationStatusUpdatedAt": now, "curationStatusUpdatedBy": actor, "curationStatusReason": reason,
        **vote_fields(recorded_actor_kind),
        "reviewedFeedKey": global_key(REFERENCE_REVIEWED_FEED_KEY), "feedStateKey": feed_state_key({**current, "curationStatus": "accepted"}),   # a vote moves it to the rated feed; its prediction stays
        **medium_key_patch(current, curationStatus="accepted"), **public_key_patch(current, curationStatus="accepted"), **topic_scope_patch(current, curationStatus="accepted"), "updatedAt": now})
    return True


def automatic_acceptances_since(client: Any, corpus_id: str, since: datetime) -> list[dict[str, Any]]:
    """The accepted References whose latest decision is still the automatic acceptance's own, made at or after ``since``. A Reference a person (or an agent for a person) decided
    since has another decider and is not listed, so an undo can never overwrite an editor."""
    found = []
    for row in current_references(client, corpus_id, "accepted"):
        decided_at = parse_time(str(row.get("curationStatusUpdatedAt") or ""))
        if (str(row.get("curationStatusUpdatedBy") or "") == AUTO_ACTOR and not is_person_vote(row) and decided_at is not None and decided_at >= since):
            found.append(row)
    return sorted(found, key=lambda row: str(row.get("curationStatusUpdatedAt") or ""))


SINCE_SK_PREFIX = "STATE#autoAcceptSince#"


class SinceRow:
    """When a publication's sliding scale first ran: one row in the monitoring table, ``STATE#autoAcceptSince#<publicationId>``, written once and never moved."""

    def __init__(self, store: Any, monitor_id: str):
        self.store, self.monitor_id = store, monitor_id

    def read(self, publication_id: str) -> str | None:
        row = self.store.get_any(self.monitor_id, SINCE_SK_PREFIX + publication_id)
        return str(row["since"]) if row and row.get("since") else None

    def record(self, publication_id: str, moment: str) -> str:
        """Records ``moment`` unless a row exists (compare-and-set); returns the ``since`` that stands."""
        from .monitoring_cloud import pk
        self.store.put_new(self.monitor_id, {"pk": pk(self.monitor_id), "sk": SINCE_SK_PREFIX + publication_id, "publicationId": publication_id, "since": moment})
        return self.read(publication_id) or moment


class StatusRow:
    """A publication's latest auto-accept status for people: one row in the monitoring table, ``AUTOACCEPTSTATUS#<publicationId>``, overwritten by each real
    pass (the Monitoring view and ``papyrus monitors list`` read it by key; see ``auto_accept_status.py``)."""

    def __init__(self, store: Any, monitor_id: str):
        self.store, self.monitor_id = store, monitor_id

    def record(self, result: Mapping[str, Any], *, checked_at: str) -> None:
        from .monitoring_cloud import pk
        key = status_sk(result["publicationId"])
        prior = self.store.get_any(self.monitor_id, key)
        self.store.put_any(self.monitor_id, {"pk": pk(self.monitor_id), "sk": key, **status_row_fields(result, prior, checked_at=checked_at)})


def run_auto_accept(client: Any, publication: Mapping[str, Any], policy: Mapping[str, Any], *, now: datetime, dry_run: bool = False,
                    out_of_time: Callable[[], bool] = lambda: False, since_row: SinceRow | None = None,
                    status_row: StatusRow | None = None, assumed_since: str | None = None) -> dict[str, Any]:
    """One pass over one publication. Returns the log record: what was learned, how many candidates, how many accepted, or why it skipped.

    ``publication`` needs ``publicationId``, ``corpusId`` and ``positiveLabel``; ``policy`` is a validated ``autoAccept`` block.
    ``since_row`` keeps the moment the publication's sliding scale first ran; without it only a dry run is possible (a real run needs somewhere to record it).
    A dry run without a ``since_row`` may be told the ``assumed_since`` the site already has (its status row shows it), to preview what the next real run would accept;
    it lists up to ten of the would-be accepts with the lowest confidence under ``examples``.
    """
    now = now.astimezone(timezone.utc)
    moment = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    result: dict[str, Any] = {"publicationId": publication["publicationId"], "status": "skipped", "dryRun": dry_run,
                              "latencyQuantile": policy["latencyQuantile"], "startBar": policy["startBar"], "floorBar": policy["floorBar"],
                              "halfLifeVotes": policy["halfLifeVotes"], "threshold": None, "votes": 0, "since": None, "sinceRecorded": False, "olderPending": 0, "arrivedSinceStart": 0, "waitedLongEnough": 0, "belowBar": 0, "notPositiveVerdict": 0,
                              "delaySeconds": None, "latencySamples": 0, "votesWithoutQueueArrival": 0, "withoutQueueArrival": 0, "candidates": 0, "accepted": 0, "unclassifiedVotes": 0, "editorsAcceptedAtOrAboveBar": 0, "editorsRejectedAtOrAboveBar": 0, "votesAtBar": 0, "agreementAtBar": None, "minimumAgreement": None, "held": False, "holdReason": None, "holdLiftedBy": None, "reason": None}
    corpus_id, positive_label = publication["corpusId"], publication["positiveLabel"]
    if since_row is None and not dry_run:
        result["reason"] = "no place to record when the sliding scale started: run it from the router (the CLI only dry-runs it)"
        return result
    recorded = since_row.read(publication["publicationId"]) if since_row is not None else None
    since = recorded or (assumed_since if dry_run and assumed_since else None) or moment   # the first run starts the clock: what is pending now is not a candidate
    result.update(since=since, sinceRecorded=recorded is not None or bool(dry_run and assumed_since))

    voted, unclassified = tally_votes(row for status in ("accepted", "rejected") for row in current_references(client, corpus_id, status))
    result["unclassifiedVotes"] = unclassified   # accepted or rejected with no recorded actor kind: left out of the votes, and shown, never hidden
    latencies: list[float] = []
    since_arrival_floor = parse_time(since)
    result["agentVotesNotTimed"] = 0
    result["backlogVotesNotTimed"] = 0
    for row in voted:
        arrival, voted_at = queue_arrival(row), parse_time(str(row.get("curationStatusUpdatedAt") or ""))
        if arrival is None:
            result["votesWithoutQueueArrival"] += 1   # shown, never measured from createdAt
        elif row.get("curationActorKind") != "human":
            result["agentVotesNotTimed"] += 1   # an agent labelling a backlog in one sitting is not how long editors take; its vote still counts for the bar
        elif since_arrival_floor is not None and arrival < since_arrival_floor:
            result["backlogVotesNotTimed"] += 1   # a catch-up vote on a Reference that arrived before the scale went live is not the candidates' population
        elif voted_at is not None and (voted_at - arrival).total_seconds() > 0:
            latencies.append((voted_at - arrival).total_seconds())
    learned_delay = quantile(latencies, policy["latencyQuantile"])   # None without a timed editor vote on a newly arrived Reference: then there is no wait, so a site with no curation still accepts
    delay = 0.0 if learned_delay is None else learned_delay
    result.update(latencySamples=len(latencies), delaySeconds=None if learned_delay is None else round(learned_delay), delayLearned=learned_delay is not None)

    votes: list[tuple[float, bool]] = []
    request_meter.add_units(len(voted))
    for group in chunks(voted):   # the relations of 25 References per request, not one request per Reference
        if out_of_time():
            result["reason"] = "time budget reached while reading editor votes"
            return result
        relations = current_relations_of_many(client, group)
        for row in group:
            verdict = verdict_from_relations(relations.get(str(row.get("lineageId")), []), positive_label)
            if verdict is not None and verdict.positive and verdict.confidence is not None:
                votes.append((float(verdict.confidence), row.get("curationStatus") == "accepted"))
    bar = bar_for(len(votes), start_bar=policy["startBar"], floor_bar=policy["floorBar"], half_life_votes=policy["halfLifeVotes"])
    result.update(votes=len(votes), threshold=round(bar, 4))
    votes_at_or_above_bar = [accepted for confidence, accepted in votes if confidence >= bar]
    result["editorsAcceptedAtOrAboveBar"] = sum(votes_at_or_above_bar)
    result["editorsRejectedAtOrAboveBar"] = len(votes_at_or_above_bar) - sum(votes_at_or_above_bar)
    agreeing_at_bar, votes_at_bar = sum(votes_at_or_above_bar), len(votes_at_or_above_bar)
    minimum_agreement = float(policy.get("minimumAgreement", DEFAULT_MINIMUM_AGREEMENT))
    agreement_override = policy.get("agreementOverride")
    hold_reason = None
    if votes_at_bar < MINIMUM_VOTES_AT_BAR:
        hold_reason = (f"held: editors have cast {votes_at_bar} votes at or above the bar of {bar:.0%}, and {MINIMUM_VOTES_AT_BAR} are needed to know whether they agree "
                       f"with the Cyclotron {minimum_agreement:.0%} of the time")
    elif agreeing_at_bar / votes_at_bar < minimum_agreement:
        hold_reason = (f"held: editors agreed with the Cyclotron on {agreeing_at_bar} of {votes_at_bar} votes ({agreeing_at_bar / votes_at_bar:.0%}) at or above the bar of {bar:.0%}, "
                       f"below the {minimum_agreement:.0%} that automatic acceptance needs")
    held = hold_reason is not None and agreement_override is None
    result.update(votesAtBar=votes_at_bar, agreementAtBar=None if not votes_at_bar else round(agreeing_at_bar / votes_at_bar, 4), minimumAgreement=minimum_agreement,
                  held=held, holdReason=hold_reason, holdLiftedBy=agreement_override["by"] if hold_reason and agreement_override else None)
    if held:
        result["reason"] = hold_reason
    if not votes:
        left_out = f" ({unclassified} accepted or rejected with no recorded actor kind left out)" if unclassified else ""
        result["reason"] = f"no editor votes on positive verdicts yet{left_out}: the bar is the start bar {bar:.1%}"

    since_moment = parse_time(since)
    untouched = [row for row in current_references(client, corpus_id, "pending") if not is_person_vote(row)]
    created = {id(row): parse_time(str(row.get("createdAt") or "")) for row in untouched}
    arrived = [row for row in untouched if created[id(row)] is not None and since_moment is not None and created[id(row)] >= since_moment]
    result["olderPending"] = len(untouched) - len(arrived)
    result["arrivedSinceStart"] = len(arrived)
    visible = {id(row): queue_arrival(row) for row in arrived}
    result["withoutQueueArrival"] = sum(1 for row in arrived if visible[id(row)] is None)   # no prediction yet, so not in the queue: not a candidate, and shown
    waiting = [row for row in arrived if visible[id(row)] is not None and (now - visible[id(row)]).total_seconds() >= delay]
    if held and not dry_run:
        waiting = []   # nothing is accepted, and nothing is read for it
    if not dry_run and recorded is None:
        since = since_row.record(publication["publicationId"], moment)   # only now, and only once: a dry run writes nothing
        result.update(since=since, sinceRecorded=True)
    result["waitedLongEnough"] = len(waiting)
    result["status"] = "ran"
    examples: list[dict[str, Any]] = []
    request_meter.add_units(len(waiting))
    for group in chunks(waiting):   # as above: 25 References' relations per request
        if out_of_time():
            result["reason"] = "time budget reached while reading candidates"
            break
        if not dry_run and result["accepted"] >= MAXIMUM_ACCEPTS_PER_RUN:
            result["reason"] = f"stopped at {MAXIMUM_ACCEPTS_PER_RUN} accepted in this run: the rest wait for the next run"
            break
        relations = current_relations_of_many(client, group)
        for row in group:
            if not dry_run and result["accepted"] >= MAXIMUM_ACCEPTS_PER_RUN:
                result["reason"] = f"stopped at {MAXIMUM_ACCEPTS_PER_RUN} accepted in this run: the rest wait for the next run"
                break
            verdict = verdict_from_relations(relations.get(str(row.get("lineageId")), []), positive_label)
            if verdict is None or not verdict.positive or verdict.confidence is None:
                result["notPositiveVerdict"] += 1
                continue
            if verdict.confidence < bar:
                result["belowBar"] += 1
                continue
            result["candidates"] += 1
            if dry_run:
                examples.append({"referenceId": row.get("id"), "title": row.get("title"), "confidence": float(verdict.confidence),
                                 "link": row.get("canonicalUrl") or row.get("url") or row.get("sourceUrl"),
                                 "queuedAt": visible[id(row)].isoformat().replace("+00:00", "Z")})
                continue
            evidence = {"confidence": float(verdict.confidence), "bar": bar, "votes": len(votes), "startBar": policy["startBar"], "floorBar": policy["floorBar"],
                        "halfLifeVotes": policy["halfLifeVotes"], "delaySeconds": delay, "latencyQuantile": policy["latencyQuantile"],
                        "agreementAtBar": result["agreementAtBar"], "votesAtBar": votes_at_bar}
            if accept_reference_automatically(client, row, now=moment, evidence=evidence, reason=reason_text(
                    confidence=float(verdict.confidence), bar=bar, votes=len(votes), policy=policy, delay_seconds=None if learned_delay is None else delay,
                    override=agreement_override if hold_reason else None)):
                result["accepted"] += 1
    if not dry_run:
        result["summaryUpdated"] = record_summary_after_accepts(client, corpus_id, result["accepted"], reason="references auto-accept")
    if dry_run:
        result["status"] = "dry-run"
        result["examples"] = sorted(examples, key=lambda example: example["confidence"])[:10]
        result["randomExamples"] = random.Random(len(examples)).sample(examples, min(20, len(examples)))
    elif status_row is not None:
        status_row.record(result, checked_at=moment)   # what the console and `papyrus monitors list` show; a failure here fails the pass visibly, never silently
    return result


# --- monitors that deliver by a fixed rule ---------------------------------------------------------------------------------------


def rule_reason(monitor_id: str, rule_text: str) -> str:
    return (f"Accepted automatically by the {monitor_id} monitor's rule ({rule_text}): it delivers only items that match the rule, so there is no "
            f"relevance prediction and the match is the acceptance. An editor can still Reject it.")


def accept_by_rule(client: Any, reference: Mapping[str, Any], *, monitor_id: str, rule: Any, now: str, record_summary: bool = True) -> bool:
    """Accept one just-delivered (still pending) Reference of a ``decisions: "direct"`` monitor, naming the monitor and its rule."""
    from .monitoring_intake import _rule_text
    accepted = accept_reference_automatically(
        client, reference, now=now, actor=RULE_ACTOR, reason=rule_reason(monitor_id, _rule_text(rule)),
        evidence={"monitorId": monitor_id, "rule": rule if isinstance(rule, dict) else None})
    if accepted and record_summary:   # the backfill passes False and records one delta for the whole pass
        record_summary_after_accepts(client, str(reference.get("corpusId") or ""), 1, reason=f"{monitor_id} monitor rule")
    return accepted


def direct_monitors(client: Any, rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The monitors of a corpus that deliver by rule, with a delivered Reference of each: ``{monitorId: {"rule": ..., "deliveries": n}}``.

    A monitor is a rule monitor when a delivery's ``discoveryRule`` says ``system == "direct"`` (written since this feature),
    or when none of its deliveries in the corpus carries a Cyclotron verdict at all (a Cyclotron-decided delivery always does)."""
    from .knowledge_snapshot.monitor_records import discovery_monitor_id, discovery_rule
    seen: dict[str, dict[str, Any]] = {}
    delivered = [row for row in rows if discovery_monitor_id(row) is not None]
    request_meter.add_units(len(delivered))
    for group in chunks(delivered):   # 25 deliveries' relations per request
        relations = current_relations_of_many(client, group)
        for row in group:
            monitor = discovery_monitor_id(row)
            entry = seen.setdefault(monitor, {"rule": None, "flagged": False, "verdicts": 0, "deliveries": 0})
            entry["deliveries"] += 1
            decision = discovery_rule(row)
            if decision is not None:
                entry["flagged"], entry["rule"] = True, decision.get("rule")
            if relevance_of(relations.get(str(row.get("lineageId")), [])) is not None:
                entry["verdicts"] += 1
    return {monitor: {"rule": entry["rule"], "deliveries": entry["deliveries"]} for monitor, entry in seen.items()
            if entry["flagged"] or entry["verdicts"] == 0}


def run_rule_backfill(client: Any, publication: Mapping[str, Any], *, now: datetime, dry_run: bool = False) -> dict[str, Any]:
    """Accept the pending deliveries of the publication's rule monitors that no editor touched (the CLI's backfill for deliveries made before this existed)."""
    from .knowledge_snapshot.monitor_records import discovery_monitor_id
    moment = now.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    corpus_id = publication["corpusId"]
    everything = [row for status in ("pending", "accepted", "rejected") for row in current_references(client, corpus_id, status)]
    monitors = direct_monitors(client, everything)
    result: dict[str, Any] = {"publicationId": publication["publicationId"], "status": "dry-run" if dry_run else "ran", "dryRun": dry_run,
                              "mode": "rule", "monitors": sorted(monitors), "candidates": 0, "accepted": 0, "references": []}
    for row in current_references(client, corpus_id, "pending"):
        if is_person_vote(row):
            continue
        monitor = discovery_monitor_id(row)
        if monitor not in monitors:
            continue
        result["candidates"] += 1
        result["references"].append({"referenceId": row["id"], "title": row.get("title"), "monitorId": monitor})
        if not dry_run and accept_by_rule(client, row, monitor_id=monitor, rule=monitors[monitor]["rule"], now=moment, record_summary=False):
            result["accepted"] += 1
    if not dry_run:
        result["summaryUpdated"] = record_summary_after_accepts(client, corpus_id, result["accepted"], reason="references auto-accept rule backfill")
    return result
