"""How often a person agreed with the rating agent, by Story type and by section (PPY-89f253, slice L4).

The rating agent suggests stars beside a Story's rating and a person rates (``rating_suggestions.py``). Both stay on the Story's working record, so a
decision is a Story that has a suggestion by the agent and a person's rating:

* ``kept``: the person rated what was suggested (three or four stars);
* ``raised`` or ``lowered``: the person rated higher or lower than suggested;
* ``made_five``: a five-star candidate (suggestion 5) the person rated five. A candidate is never a rating until a person gives five, so this is the
  person taking the candidate; a candidate rated lower is ``lowered``.

Agreement is ``kept`` plus ``made_five`` over the decided, with the 95% interval and the verdict against the site's target (``agent_evidence.Agreement``).
A suggestion nobody has rated yet is *pending*, not a decision.

Reads indexes only: the agent's review requests by their state index (they link every Story it suggested for, on the day it did), then each linked
Story's working version by the lineage index. A Story a run's undo took back is no longer in its review, so it is not counted; a linked Story that
cannot be found is counted as ``gone``, never skipped silently.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from papyrus_content import review_requests
from papyrus_content.agent_evidence import ACCEPTED, CHANGED, RATINGS_REVIEW_PREFIX, Decision, agreement_of, since
from papyrus_content.auto_accept import DEFAULT_PRECISION
from papyrus_content.item_stars import item_stars
from papyrus_content.rating_suggestions import FIVE, suggestion_of
from papyrus_content.story_reporting import current_story_version

KEPT, RAISED, LOWERED, MADE_FIVE = "kept", "raised", "lowered", "made_five"
DIRECTIONS = (KEPT, RAISED, LOWERED, MADE_FIVE)
AGREEING = (KEPT, MADE_FIVE)
NO_SECTION = "(no section)"
NO_TYPE = "(no type)"


def direction(suggested: int, rated: int) -> str:
    if suggested == FIVE:
        return MADE_FIVE if rated == FIVE else LOWERED
    return KEPT if rated == suggested else RAISED if rated > suggested else LOWERED


@dataclass(frozen=True)
class Read:
    decisions: list[Decision]
    pending: int      # suggestions nobody has rated yet
    gone: int         # Stories a review links that have no record
    suggested: int    # every Story the agent suggested for that the reviews still link


def read(client: Any, responsibility: str, start: str | None = None) -> Read:
    """The decisions, found through the agent's ratings reviews and the Stories they link. ``start`` leaves out suggestions made before it."""
    by = f"agent:{responsibility}"
    stories: list[str] = []
    for request in review_requests.list_reviews(client, raised_by=by):
        if str(request["id"]).startswith(RATINGS_REVIEW_PREFIX):
            stories.extend(str(link["id"]) for link in request["links"] if link.get("type") == "story")
    decisions: list[Decision] = []
    pending = gone = suggested = 0
    for lineage in dict.fromkeys(stories):
        try:
            row = current_story_version(client, lineage)
        except ValueError:
            gone += 1
            continue
        suggestion = suggestion_of(row)
        if suggestion is None or suggestion["by"] != by or not since(suggestion["at"], start):
            continue
        suggested += 1
        rated = item_stars(row)
        if rated is None:
            pending += 1
            continue
        kind = direction(suggestion["stars"], rated)
        decisions.append(Decision(ACCEPTED if kind in AGREEING else CHANGED, row.get("starRatedAt"), kind, str(row.get("section") or NO_SECTION), str(row.get("type") or NO_TYPE)))
    return Read(decisions, pending, gone, suggested)


def _breakdown(decisions: list[Decision], target: float) -> dict[str, Any]:
    counts = {kind: sum(1 for decision in decisions if decision.detail == kind) for kind in DIRECTIONS}
    return {**counts, "agreement": agreement_of(decisions, target).as_dict()}


def report(found: Read, target: float = DEFAULT_PRECISION) -> Mapping[str, Any]:
    """Agreement overall, by Story type and by section, each with its interval, and the changes by direction. A Story type has its own quality decision
    (``story_quality_cyclotron.py``), so its agreement is its own number."""
    sections = sorted({decision.section for decision in found.decisions})
    types = sorted({decision.story_type for decision in found.decisions})
    return {"suggested": found.suggested, "pending": found.pending, "gone": found.gone, **_breakdown(found.decisions, target),
            "byType": {story_type: _breakdown([d for d in found.decisions if d.story_type == story_type], target) for story_type in types},
            "bySection": {section: _breakdown([d for d in found.decisions if d.section == section], target) for section in sections}}
