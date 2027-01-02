"""How often each check is dismissed, per check and per language (PPY-ca4f1e, for PPY-d130d5).

The translator agent may dismiss a finding it judges wrong for the text, with a reason. Each run's provenance records what it was shown and what it dismissed
(``evaluation``: counts by check), and a later correction records, on each block it changes, the dismissals that block carried (``voidedDismissals``): a person or an
agent changed the text a dismissal was made for, which counts against the dismissal. :func:`summarize` adds those records up, so a check that is often dismissed, or
whose dismissals are later overruled, is visible. It reads provenance records only; nothing here calls a model or writes.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping


def summarize(provenances: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """``{language: {check: {shown, dismissed, overruled, dismissedShare}}}`` over the given localization provenance records. ``shown`` counts the distinct findings
    of the check the agent was shown in a run, ``dismissed`` those it dismissed, ``overruled`` the dismissals a later correction voided; ``dismissedShare`` is
    dismissed over shown (None when the check was never shown)."""
    counts: dict[str, dict[str, dict[str, int]]] = {}

    def bucket(language: str, check: str) -> dict[str, int]:
        return counts.setdefault(language, {}).setdefault(check, {"shown": 0, "dismissed": 0, "overruled": 0})

    for provenance in provenances:
        language = str((provenance.get("target") or {}).get("language") or "")
        evaluation = provenance.get("evaluation") or {}
        for check, number in (evaluation.get("shown") or {}).items():
            bucket(language, check)["shown"] += int(number)
        for check, number in (evaluation.get("dismissed") or {}).items():
            bucket(language, check)["dismissed"] += int(number)
        for correction in provenance.get("corrections") or []:
            for block in correction.get("blocks") or []:
                for dismissal in block.get("voidedDismissals") or []:
                    bucket(language, str(dismissal.get("policy")))["overruled"] += 1
    return {language: {check: {**numbers, "dismissedShare": round(numbers["dismissed"] / numbers["shown"], 4) if numbers["shown"] else None}
                       for check, numbers in sorted(checks.items())} for language, checks in sorted(counts.items())}
