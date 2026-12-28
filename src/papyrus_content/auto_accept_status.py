"""What a person reads about a site's automatic acceptance: the bar now, the votes behind it, and what would move it (PPY-3b3637).

Standard library only, because the Monitoring view Lambda imports it. The router's auto-accept pass (``auto_accept.py``) keeps one row per
publication, ``AUTOACCEPTSTATUS#<publicationId>`` in the monitoring table, overwritten on each real run; the view reads it with one point
read per publication (nothing is scanned) and turns it into the plain-language row the console, ``papyrus monitors list`` and MCP show.

The bar's formula lives here once (``bar_for``) and ``auto_accept.bar_for`` calls it, so what the pass applies and what a person is told cannot differ.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

STATUS_SK_PREFIX = "AUTOACCEPTSTATUS#"


def status_sk(publication_id: str) -> str:
    return STATUS_SK_PREFIX + publication_id


def bar_for(votes: int, *, start_bar: float, floor_bar: float, half_life_votes: float) -> float:
    """The confidence bar after ``votes`` human votes: ``start_bar`` with none, sliding down to ``floor_bar``, the gap halving every ``half_life_votes``.

    It depends only on how many votes there are, never on whether they accepted or rejected, so it never rises."""
    return floor_bar + (start_bar - floor_bar) * 0.5 ** (max(votes, 0) / half_life_votes)


def votes_to_reach(target: float, *, start_bar: float, floor_bar: float, half_life_votes: float) -> int | None:
    """The fewest human votes after which the bar is at or below ``target``; None when ``target`` is at or below the floor (never reached) or above the start."""
    if target <= floor_bar or target > start_bar:
        return None
    return math.ceil(half_life_votes * math.log2((start_bar - floor_bar) / (target - floor_bar)))


def next_step(votes: int, *, start_bar: float, floor_bar: float, half_life_votes: float) -> dict[str, Any]:
    """What would move the bar: the next whole percent below it and the vote count at which it gets there, or that the bar has settled at its floor.

    ``{"target", "atVotes", "moreVotes"}``, or ``{"floor"}`` when no whole percent between the bar and the floor is left to reach."""
    bar = bar_for(votes, start_bar=start_bar, floor_bar=floor_bar, half_life_votes=half_life_votes)
    target = (math.ceil(bar * 100 - 1e-9) - 1) / 100
    needed = votes_to_reach(target, start_bar=start_bar, floor_bar=floor_bar, half_life_votes=half_life_votes)
    if needed is None:
        return {"floor": floor_bar}
    needed = max(needed, votes + 1)
    return {"target": target, "atVotes": needed, "moreVotes": needed - votes}


def _percent(value: float) -> str:
    return f"{value * 100:.1f}%".replace(".0%", "%")


def _span(seconds: float) -> str:
    days = seconds / 86400
    return f"{days:.1f} days" if days >= 1 else f"{seconds / 3600:.1f} hours"


def status_row_fields(result: Mapping[str, Any], prior: Mapping[str, Any] | None, *, checked_at: str) -> dict[str, Any]:
    """The fields of a publication's status row after a real pass (``result`` is ``run_auto_accept``'s record; ``prior`` the row it replaces).

    ``acceptedTotal`` is the running sum of what the pass accepted since the first status row (``trackedSince``): the References accepted before the
    row existed are not counted, and the row says since when it counts."""
    prior = prior or {}
    return {
        "publicationId": result["publicationId"], "checkedAt": checked_at, "since": result.get("since"), "votes": result["votes"], "bar": result["threshold"],
        "startBar": result["startBar"], "floorBar": result["floorBar"], "halfLifeVotes": result["halfLifeVotes"], "latencyQuantile": result["latencyQuantile"],
        "delaySeconds": result["delaySeconds"], "delayLearned": result.get("delayLearned", True), "latencySamples": result["latencySamples"], "candidates": result["candidates"], "accepted": result["accepted"],
        "acceptedTotal": int(prior.get("acceptedTotal") or 0) + int(result["accepted"]), "trackedSince": prior.get("trackedSince") or checked_at,
        "olderPending": result["olderPending"], "unclassifiedVotes": result["unclassifiedVotes"], "reason": result.get("reason"),
        "held": bool(result.get("held")), "holdReason": result.get("holdReason"), "holdLiftedBy": result.get("holdLiftedBy"),
        "agreementAtBar": result.get("agreementAtBar"), "votesAtBar": result.get("votesAtBar"), "minimumAgreement": result.get("minimumAgreement"),
    }


def describe(row: Mapping[str, Any]) -> str:
    """One paragraph in plain words for a status row: the bar, what moves it, the wait, and what the pass has done."""
    votes, bar = int(row["votes"]), float(row["bar"])
    scale = {"start_bar": float(row["startBar"]), "floor_bar": float(row["floorBar"]), "half_life_votes": float(row["halfLifeVotes"])}
    step = next_step(votes, **scale)
    noun = "editor vote" if votes == 1 else "editor votes"
    if "target" in step:
        move = f"at {step['atVotes']} votes it reaches {step['target']:.0%} ({step['moreVotes']} more)"
    else:
        move = f"it has settled near its floor of {_percent(step['floor'])} and goes no lower"
    wait = ("No editor has voted yet, so there is no wait to learn." if row.get("delaySeconds") is None else
            f"A Reference waits {_span(float(row['delaySeconds']))} before it is accepted, the {float(row['latencyQuantile']):.0%} quantile of how long editors take to vote on newly arrived References.")
    counted = f"{int(row['acceptedTotal'])} accepted automatically since {row['trackedSince']} ({int(row['accepted'])} in the last run)"
    left = f"{int(row['olderPending'])} pending from before {row['since']} left to editors"
    unclassified = f"{int(row['unclassifiedVotes'])} votes with no recorded decider left out of the count"
    agreement = (f" Held: {row['holdReason'][len('held: '):]}." if row.get("held") and row.get("holdReason") else
                 f" The hold for low editor agreement was lifted by {row['holdLiftedBy']}." if row.get("holdLiftedBy") else "")
    return f"{votes} {noun}, bar {_percent(bar)}; {move}. {wait}{agreement} {counted}; {left}; {unclassified}."


def status_view(monitor_id: str, publication: Mapping[str, Any], row: Mapping[str, Any] | None, *, rule_monitor: bool) -> dict[str, Any]:
    """The row a person is shown for one publication of one monitor: its state and, when the pass has run, every number and the sentence that explains them.

    ``publication`` is the monitor's router entry (its ``autoAccept`` policy may be absent, which means on); ``rule_monitor`` is true when the monitor
    delivers by a fixed rule, which has no confidence and so no bar."""
    policy = publication.get("autoAccept")
    enabled = policy.get("enabled", True) if isinstance(policy, Mapping) else True
    base = {"monitorId": monitor_id, "publicationId": publication.get("publicationId")}
    if not enabled:
        return {**base, "state": "off", "summary": "Automatic acceptance is turned off for this publication: only editors accept References."}
    if rule_monitor:
        return {**base, "state": "rule", "summary": "This monitor delivers by a fixed rule: a delivery that matches is accepted on delivery by the rule, with no confidence bar."}
    if not row or row.get("publicationId") != publication.get("publicationId"):
        return {**base, "state": "waiting", "summary": "The sliding scale has not run yet. Its first run records when it started, and only References arriving after that are candidates."}
    fields = {key: row.get(key) for key in (
        "checkedAt", "since", "votes", "bar", "startBar", "floorBar", "halfLifeVotes", "latencyQuantile", "delaySeconds", "delayLearned", "latencySamples", "candidates",
        "accepted", "acceptedTotal", "trackedSince", "olderPending", "unclassifiedVotes", "reason")}
    return {**base, "state": "active", **fields, "next": next_step(int(row["votes"]), start_bar=float(row["startBar"]), floor_bar=float(row["floorBar"]),
                                                                    half_life_votes=float(row["halfLifeVotes"])), "summary": describe(row)}
