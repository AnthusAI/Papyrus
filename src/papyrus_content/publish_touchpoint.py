"""One human touchpoint at the publish request: the person's review and the star rating together (Ryan, 2026-12-12, PPY-50d5d6).

On a site that sets the design-system setting ``publishReviewAndRatingTogether`` (off when unset), agents do every checklist step before the publish request,
including suggesting stars. The person then does two things at once, when they approve the publish: they confirm the suggested stars, and they are the named
person who closes the review of readers (``review_people``, the Story's human review stamp). The agreed rules are unchanged: an agent only suggests stars, a
person confirms them, and only a named person closes ``review_people``.

* ``ask_addendum`` is the sentence the publish request carries, so the person sees the suggested stars and what their approval also records.
* ``settle`` runs when a person's approval publishes: it confirms the pending suggestion as that person's rating and closes ``review_people`` in their name.
  It changes nothing when the setting is off, for a Story with no suggestion (the rating is then left as it is), or for a step already closed."""
from __future__ import annotations

from typing import Any

SETTING = "publishReviewAndRatingTogether"
REVIEW_STEP = "review_people"
REVIEW_NOTE = "Reviewed by the person who approved publishing, together with the star rating, at the publish request."


def enabled(client) -> bool:
    from .figures.records import DesignSystemRecords

    return DesignSystemRecords(client).settings().get(SETTING) is True


def _suggestion(client, item: dict[str, Any]) -> dict[str, Any] | None:
    from .rating_suggestions import pending_suggestion, read_suggestion_row

    return pending_suggestion(read_suggestion_row(client, item["id"]))


def _review_open(client, lineage: str) -> bool:
    from .story_checklist import OPEN, read_steps

    return any(row["stepKey"] == REVIEW_STEP and row["state"] == OPEN for row in read_steps(client, lineage))


def ask_addendum(client, item: dict[str, Any]) -> str:
    """What the publish request adds to its ask: the suggested stars and the review, as one step. Empty when the site does not work this way."""
    if not enabled(client):
        return ""
    suggestion = _suggestion(client, item)
    stars = (f"Suggested stars: {suggestion['stars']}" + (" (a five-star candidate)" if suggestion["candidate"] else "") +
             f", by {suggestion['by'] or 'an agent'}.") if suggestion else "No stars are suggested yet; rate the Story yourself."
    return f" {stars} Approving also confirms the stars as your rating and records your review of the Story, so there is nothing else to do."


def settle(client, item: dict[str, Any], *, person: str) -> dict[str, Any]:
    """A person's approval to publish confirms the suggested stars as their rating and closes the review of readers in their name."""
    result = {"rated": None, "reviewed": False}
    if not enabled(client):
        return result
    from .story_checklist import ACTOR_AGENT, ACTOR_PERSON, set_step
    from .story_signals import set_story_stars

    lineage = item.get("lineageId") or item["id"]
    suggestion = _suggestion(client, item)
    if suggestion is not None:
        set_story_stars(client, lineage, suggestion["stars"], apply=True, agent=person.removeprefix("agent:") if person.startswith("agent:") else None)
        result["rated"] = suggestion["stars"]
    if _review_open(client, lineage):
        from .publish_gate import AGENT_APPROVER_PREFIX

        kind = ACTOR_AGENT if person.startswith(AGENT_APPROVER_PREFIX) else ACTOR_PERSON   # an agent in an editor's session approves as that session; it is recorded as the agent
        set_step(client, lineage, REVIEW_STEP, "done", actor={"kind": kind, "label": person}, note=REVIEW_NOTE)
        result["reviewed"] = True
    return result
