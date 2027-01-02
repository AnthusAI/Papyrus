"""Neighbour evidence: what the closest References in the site's vector index say about a Reference (docs/reference-auto-section.md, PPY-f41e27).

One module, used by every site and every caller, for two questions:

* **Which Section would editors give it?** (``section_neighbours``) The site's S3 Vectors index is asked for the References nearest to this one's summary vector,
  and the nearest accepted ones whose Section a person set (``person_filed_section``: actor kind ``human``, or none recorded on a Section filed before the kind
  existed) vote, weighted by similarity. A Section a machine set (cyclotron, agent, rule) never votes, so the selector never learns from itself.
* **What did the neighbourhood look like when a person voted?** (``vote_neighbour_numbers``) Recorded once on the vote, so that whether neighbours predict an editor's
  accept or reject can be backtested later without leakage.

Where the evidence cannot be had, the answer says so and why (``available: false`` with a ``reason``); it is never an empty result that reads as "no neighbours agree".

**Where the numbers come from.** ``SECTION_NEIGHBOUR_COUNT`` and ``SECTION_AGREEMENT_SHARE`` are the measurements of the read-only backtest on Machines on Machines
(Kanbus PPY-f41e27, 2026-12-13, 403 editor-filed References with a vector): the 10 nearest editor-filed References' similarity-weighted majority Section matched the
editor 84.6% leave-one-out; when at least 70% of the weight agreed it matched 96.0% (247 of the 403), when all 10 agreed 100% (81), and below 70% about 50%. Nothing
here is tuned to those numbers beyond using them; the Section proof reports the agreement the site measures for itself at the same cut (``section_proof.py``).

**What the index can and cannot filter.** The index's metadata holds a Reference's status but not who set its Section, so the Section voters are found by asking for
the ``CANDIDATE_POOL`` nearest accepted References (the most one S3 Vectors query returns) and reading their rows one at a time, nearest first, until ``k`` have a
person's Section. That is a bounded number of point reads, never a scan. A Reference whose neighbourhood has fewer than ``k`` editor-filed References among those is
"not available", with the count.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Protocol, Sequence

from papyrus_knowledge_query.vector_index import reference_summary_vector_key

from .operator_errors import GraphQLRequestError
from .reference_suggestions import (NEIGHBOUR_STATUS, REFERENCE_SUMMARY_VECTOR_KIND, S3_VECTORS_MAX_TOP_K, _reference_lineage, _similarity)

SECTION_NEIGHBOUR_COUNT = 10        # k: the number of nearest editor-filed References that vote (PPY-f41e27)
SECTION_AGREEMENT_SHARE = 0.7       # the similarity-weighted share of one Section at which neighbours agreed with the editor 96.0% (PPY-f41e27)
CANDIDATE_POOL = S3_VECTORS_MAX_TOP_K   # the most nearest accepted References one query returns; the editor-filed ones are found among them
SECTION_EVIDENCE_SCHEMA = "section-neighbours/v1"
VOTE_NUMBERS_SCHEMA = "reference-vote-neighbours/v1"
REJECTED_STATUS = "rejected"
VOTE_NEIGHBOUR_COUNT = SECTION_NEIGHBOUR_COUNT   # the kNN of the relevance backtest used the same k (PPY-f41e27)
VOTE_SCOPE = ("References the index holds as accepted or rejected, whoever decided them; a vote's neighbourhood is read from the vectors only, "
              "so it cannot tell a person's decision from a machine's")

# Why evidence is not available: the codes callers and records carry (the reason text follows).
NO_VECTOR = "no_vector"
TOO_FEW_EDITOR_FILED = "too_few_editor_filed"
NO_SIMILARITY = "no_similarity"
NO_INDEX = "no_index"
LOOKUP_FAILED = "lookup_failed"


class VectorProvider(Protocol):
    def get_vector(self, key: str) -> list[float] | None: ...

    def query_by_vector(self, vector: list[float], top_k: int, metadata_filter: dict[str, Any] | None) -> list[dict[str, Any]]: ...


def not_available(code: str, reason: str) -> dict[str, Any]:
    return {"schema": SECTION_EVIDENCE_SCHEMA, "available": False, "code": code, "reason": reason}


def person_filed_section(reference: Mapping[str, Any] | None) -> str | None:
    """The Section a person filed this accepted, current Reference in, or None.

    A person's Section records actor kind ``human``; one recorded with an accept before the kind existed has a Section and no kind and counts as a person's too
    (docs/reference-auto-section.md). ``cyclotron``, ``agent`` and every other kind never count."""
    if not reference or reference.get("versionState", "current") != "current" or reference.get("curationStatus") != "accepted":
        return None
    section = str(reference.get("curationSectionId") or "").strip()
    kind = str(reference.get("curationSectionActorKind") or "").strip()
    return section if section and kind in ("", "human") else None


def _current_row(client, match: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The current version of the Reference a vector belongs to: its row by the id the vector carries, else through the lineage index."""
    from .story_reporting import current_reference

    metadata = match.get("metadata") or {}
    row = current_reference(client, str(metadata.get("referenceId") or metadata.get("id") or match["lineageId"]))
    if row is not None and row.get("versionState", "current") != "current":
        row = current_reference(client, match["lineageId"])
    return row


def _best_by_lineage(matches: Sequence[Mapping[str, Any]], excluded: set[str]) -> list[dict[str, Any]]:
    best: dict[str, dict[str, Any]] = {}
    for match in matches:
        similarity, lineage = _similarity(dict(match)), _reference_lineage(match.get("metadata") or {})
        if similarity is None or not lineage or lineage in excluded:
            continue
        if lineage not in best or similarity > best[lineage]["similarity"]:
            best[lineage] = {"lineageId": lineage, "similarity": similarity, "metadata": match.get("metadata") or {}}
    return sorted(best.values(), key=lambda candidate: candidate["similarity"], reverse=True)


def _clauses(corpus_id: str | None, status: str) -> dict[str, Any]:
    clauses: list[dict[str, Any]] = [{"vectorKind": {"$eq": REFERENCE_SUMMARY_VECTOR_KIND}}, {"curationStatus": {"$eq": status}}]
    if corpus_id:
        clauses.append({"corpusId": {"$eq": corpus_id}})
    return {"$and": clauses}


def weighted_shares(neighbours: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    """Each Section's share of the neighbours' similarity weight (a negative similarity weighs nothing), in order of first appearance. Empty when nothing weighs."""
    weight: dict[str, float] = {}
    for neighbour in neighbours:
        weight[neighbour["sectionId"]] = weight.get(neighbour["sectionId"], 0.0) + max(float(neighbour["similarity"]), 0.0)
    total = sum(weight.values())
    return {section: round(value / total, 4) for section, value in weight.items()} if total > 0 else {}


def section_neighbours(client, provider: VectorProvider, reference: Mapping[str, Any], *, k: int = SECTION_NEIGHBOUR_COUNT,
                       pool: int = CANDIDATE_POOL) -> dict[str, Any]:
    """The Sections the ``k`` nearest editor-filed References are in, and the similarity-weighted share of each, or why that cannot be said."""
    lineage = str(reference.get("lineageId") or reference.get("id"))
    vector = provider.get_vector(reference_summary_vector_key(lineage))
    if not vector:
        return not_available(NO_VECTOR, "this Reference has no summary vector in the site's index yet")
    matches = provider.query_by_vector(vector, pool, _clauses(str(reference.get("corpusId") or "") or None, NEIGHBOUR_STATUS))
    candidates = _best_by_lineage(matches, {lineage})
    voters: list[dict[str, Any]] = []
    for examined, candidate in enumerate(candidates, start=1):
        section = person_filed_section(_current_row(client, candidate))
        if section:
            voters.append({"lineageId": candidate["lineageId"], "sectionId": section, "similarity": round(candidate["similarity"], 4)})
        if len(voters) == k:
            break
    if len(voters) < k:
        return not_available(TOO_FEW_EDITOR_FILED, f"only {len(voters)} of the {len(candidates)} nearest accepted References were filed in a Section by an editor; {k} are needed")
    shares = weighted_shares(voters)
    if not shares:
        return not_available(NO_SIMILARITY, "none of the nearest editor-filed References has a positive similarity")
    counts: dict[str, int] = {}
    for voter in voters:
        counts[voter["sectionId"]] = counts.get(voter["sectionId"], 0) + 1
    majority = max(shares, key=lambda section: shares[section])
    return {"schema": SECTION_EVIDENCE_SCHEMA, "available": True, "k": k, "examined": examined, "neighbours": voters, "counts": counts, "shares": shares,
            "majority": {"sectionId": majority, "share": shares[majority], "count": counts[majority]}}


def evidence_sentence(evidence: Mapping[str, Any], titles: Mapping[str, str]) -> str:
    """The plain sentence the Section decision is given: "8 of the 10 closest editor-filed References are in Security, 1 in Music, 1 in Art"."""
    k = int(evidence["k"])
    ordered = sorted(evidence["counts"].items(), key=lambda item: (-item[1], -evidence["shares"].get(item[0], 0.0)))
    name = lambda section: titles.get(section) or section.rsplit("#", 1)[-1]   # noqa: E731 - a Section the site no longer lists is named by its id
    first, rest = ordered[0], ordered[1:]
    if first[1] == k:
        return f"All {k} of the closest editor-filed References are in {name(first[0])}."
    others = ", ".join(f"{count} in {name(section)}" for section, count in rest)
    return f"{first[1]} of the {k} closest editor-filed References are in {name(first[0])}, {others}."


def neighbour_gate(evidence: Mapping[str, Any] | None, section_id: str, titles: Mapping[str, str]) -> dict[str, Any]:
    """Whether the neighbours let the selector's choice stand: ``{"available", "passes", "reason"}``.

    Evidence that is not available does not block (the selector's own threshold decides, as before) and says so. Available evidence passes only when the selector's
    Section is the neighbours' weighted majority and its share is at least ``SECTION_AGREEMENT_SHARE``."""
    if not evidence or not evidence.get("available"):
        why = (evidence or {}).get("reason") or "no neighbour lookup was asked"
        return {"available": False, "passes": True, "reason": f"not available, {why}."}
    majority = evidence["majority"]
    name = lambda section: titles.get(section) or section.rsplit("#", 1)[-1]   # noqa: E731
    cut = f"{SECTION_AGREEMENT_SHARE:.0%}"
    if majority["sectionId"] != section_id:
        return {"available": True, "passes": False,
                "reason": f"the closest editor-filed References favour {name(majority['sectionId'])} ({majority['share']:.0%} of their similarity-weighted vote), not {name(section_id)}"}
    if majority["share"] < SECTION_AGREEMENT_SHARE:
        return {"available": True, "passes": False,
                "reason": f"the closest editor-filed References agree on {name(section_id)} with {majority['share']:.0%} of their similarity-weighted vote, below the {cut} cut"}
    return {"available": True, "passes": True,
            "reason": f"{evidence_sentence(evidence, titles)} {majority['share']:.0%} of their similarity-weighted vote is for {name(section_id)}, at or above the {cut} cut "
                      "where neighbours agreed with editors 96% of the time in the backtest (PPY-f41e27)."}


def agreement_with_editors(rows: Sequence[tuple[Mapping[str, Any] | None, str]]) -> dict[str, Any]:
    """How often the neighbours' majority Section matched the editor's, from (evidence, the editor's Section) pairs: the numbers the Section proof reports.

    Evidence that is not available is counted apart, never as agreement or disagreement. ``atOrAboveCut`` is the same count for the cases the gate lets through."""
    def tally(pairs: list[tuple[Mapping[str, Any], str]]) -> dict[str, Any]:
        agreed = sum(1 for evidence, section in pairs if evidence["majority"]["sectionId"] == section)
        return {"n": len(pairs), "agreed": agreed, "rate": round(agreed / len(pairs), 4) if pairs else None}
    available = [(evidence, section) for evidence, section in rows if evidence and evidence.get("available")]
    unavailable: dict[str, int] = {}
    for evidence, _section in rows:
        if not evidence or not evidence.get("available"):
            code = (evidence or {}).get("code") or LOOKUP_FAILED
            unavailable[code] = unavailable.get(code, 0) + 1
    return {"k": SECTION_NEIGHBOUR_COUNT, "cut": SECTION_AGREEMENT_SHARE, "candidatePool": CANDIDATE_POOL, "held": len(rows), "notAvailable": unavailable,
            "overall": tally(available), "atOrAboveCut": tally([pair for pair in available if pair[0]["majority"]["share"] >= SECTION_AGREEMENT_SHARE]),
            "belowCut": tally([pair for pair in available if pair[0]["majority"]["share"] < SECTION_AGREEMENT_SHARE]),
            "unanimous": tally([pair for pair in available if len(pair[0]["counts"]) == 1])}


# --- the answer over the site's GraphQL API, for callers that are not in the site's backend (the section agent, the command line) ---------------------------------

NEIGHBOURS_MUTATION = "mutation ReferenceNeighbours($input: AWSJSON!) { referenceNeighbours(input: $input) }"


def remote_section_neighbours(client) -> Callable[[Mapping[str, Any]], dict[str, Any]]:
    """A lookup that asks the site's own function (it holds the index and its grants), so no caller needs the index or its permissions.

    A site whose backend cannot answer yet, or an answer that fails, is "not available" with the reason: the caller records it and carries on as it did before."""
    def lookup(reference: Mapping[str, Any]) -> dict[str, Any]:
        lineage = str(reference.get("lineageId") or reference.get("id"))
        try:
            raw = client.graphql(NEIGHBOURS_MUTATION, {"input": json.dumps({"kind": "section", "referenceId": lineage})}).get("referenceNeighbours")
            answer = json.loads(raw) if isinstance(raw, str) else raw
        except (GraphQLRequestError, ValueError) as error:
            return not_available(LOOKUP_FAILED, f"the site could not answer the neighbour question ({str(error)[:200]})")
        if not isinstance(answer, Mapping) or not answer.get("ok"):
            problem = ((answer or {}).get("errors") or [{}])[0].get("message") if isinstance(answer, Mapping) else None
            return not_available(NO_INDEX if isinstance(answer, Mapping) and answer.get("errors") else LOOKUP_FAILED, problem or "the site gave no answer")
        return dict(answer["evidence"])
    return lookup


# --- the neighbourhood of a vote ---------------------------------------------------------------------------------------------------------------------------


def vote_neighbour_numbers(provider: VectorProvider, *, lineage_id: str, corpus_id: str | None, now: str | None = None) -> dict[str, Any]:
    """The neighbourhood of a Reference at the moment a person votes on it, from the vectors alone: the numbers the vote records.

    ``maxSimilarityAccepted`` and ``maxSimilarityRejected`` are the highest similarity to a Reference the index holds as accepted, and as rejected (None when it
    holds none). ``knnAcceptedShare`` is the similarity-weighted share of accepted among the ``VOTE_NEIGHBOUR_COUNT`` nearest decided References, None when fewer than
    that many are decided. The Reference itself is never its own neighbour. Computed once, at the vote."""
    stamp = now or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    vector = provider.get_vector(reference_summary_vector_key(lineage_id))
    if not vector:
        return {"schema": VOTE_NUMBERS_SCHEMA, "available": False, "code": NO_VECTOR, "reason": "this Reference has no summary vector in the site's index", "computedAt": stamp}
    asked = VOTE_NEIGHBOUR_COUNT + 1   # one more than needed: the Reference may be in the index under its earlier status
    accepted = _best_by_lineage(provider.query_by_vector(vector, asked, _clauses(corpus_id, NEIGHBOUR_STATUS)), {lineage_id})
    rejected = _best_by_lineage(provider.query_by_vector(vector, asked, _clauses(corpus_id, REJECTED_STATUS)), {lineage_id})
    decided = sorted([(item["similarity"], 1.0) for item in accepted] + [(item["similarity"], 0.0) for item in rejected], key=lambda pair: pair[0], reverse=True)[:VOTE_NEIGHBOUR_COUNT]
    weight = sum(max(similarity, 0.0) for similarity, _accepted in decided)
    knn = (sum(max(similarity, 0.0) * was_accepted for similarity, was_accepted in decided) / weight
           if len(decided) == VOTE_NEIGHBOUR_COUNT and weight > 0 else None)
    return {"schema": VOTE_NUMBERS_SCHEMA, "available": True, "scope": VOTE_SCOPE, "k": VOTE_NEIGHBOUR_COUNT,
            "maxSimilarityAccepted": round(accepted[0]["similarity"], 4) if accepted else None,
            "maxSimilarityRejected": round(rejected[0]["similarity"], 4) if rejected else None,
            "knnAcceptedShare": round(knn, 4) if knn is not None else None, "knnCount": len(decided), "computedAt": stamp}
