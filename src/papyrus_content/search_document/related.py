"""Entries that share the most distinctive words with a lead's text (PPY-1ef7bb). Pure: it reads nothing but the entries it is given.

``query.discover`` needs every word of a query to appear, which is right for a person typing two words and useless for a lead (a paragraph of a report): no Story holds all
of its words. Here each word of the lead is weighted by how rare it is among the entries that can be listed (``ln(1 + N / df)``, the entries' own document frequency, no
fixed list), a word in a title, dek, blurb or address counts double, and an entry's score is the share of the lead's weighted vocabulary it holds. A word no entry holds does
not count against anyone. Nothing is dropped by a threshold: the caller takes the top of the ranking."""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

from .query import _matches_term

FIELD_WEIGHT = 2.0   # a word in the title, dek, blurb or address, against one in the body text


def rank_by_words(entries: Sequence[Mapping[str, Any]], terms: Sequence[str], passes: Callable[[Mapping[str, Any]], bool]) -> list[dict[str, Any]]:
    """``[{"entry", "score", "matched", "inFields"}]`` best first, for the entries ``passes`` allows that hold at least one of the terms.

    ``matched`` lists the terms held, rarest first; ``inFields`` is true when any of them is in a title, dek, blurb or address. Ties are broken by lineage id so the order is stable."""
    pool = [entry for entry in entries if passes(entry)]
    if not pool or not terms:
        return []
    weights: dict[str, float] = {}
    for term in terms:
        frequency = sum(1 for entry in pool if _matches_term(term, entry.get("fieldTokens") or "") or _matches_term(term, entry.get("textTokens") or ""))
        if frequency:
            weights[term] = math.log(1 + len(pool) / frequency)
    total = sum(weights.values())
    if not total:
        return []
    ranked = []
    for entry in pool:
        held, mass, in_fields = [], 0.0, False
        for term, weight in weights.items():
            if _matches_term(term, entry.get("fieldTokens") or ""):
                held.append(term)
                mass += weight * FIELD_WEIGHT
                in_fields = True
            elif _matches_term(term, entry.get("textTokens") or ""):
                held.append(term)
                mass += weight
        if held:
            held.sort(key=lambda term: (-weights[term], term))
            ranked.append({"entry": entry, "score": mass / (total * FIELD_WEIGHT), "matched": held, "inFields": in_fields})
    ranked.sort(key=lambda row: (-row["score"], str(row["entry"].get("lineageId"))))
    return ranked
