"""A Reference that already has a Story based on it is not given a second one (PPY-50d5d6).

A decision the TTAB monitor found, or any Reference an editor starts a Story from, becomes one Story. Two runs for one decision (a retry, a deferred item that was
also run by hand) made two. The check is in code, at every path that creates a Story from a source, not in an agent's prompt: it reads the Stories ``based_on`` the
Reference through the index of links by Reference (one read) and refuses, naming the Story that is already there.

The one way past it is a variation: a different take on the same source is not a second Story but an alternative of the first, through the existing StoryVariation
path (``story_variations.py``). A caller who means that names the variation, and it must be a variation (offered or accepted) of the Story that holds the source."""
from __future__ import annotations

from typing import Any, Iterable

BASED_ON_ROLE = "based_on"


class StoryAlreadyBasedOnSource(ValueError):
    """The Reference already has a Story based on it. ``existing`` lists them (``lineageId``, ``title``, ``stage``)."""

    def __init__(self, message: str, existing: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.existing = existing


def stories_holding(client: Any, reference_lineage_ids: Iterable[str], *, besides: str | None = None) -> list[dict[str, Any]]:
    """The Stories ``based_on`` any of the References (by lineage id), except ``besides``: one indexed read for each Reference."""
    from .story_reporting import latest_story_version, stories_based_on_reference

    found: dict[str, dict[str, Any]] = {}
    for reference in dict.fromkeys(reference_lineage_ids):
        for link in stories_based_on_reference(client, reference):
            lineage = str(link.get("storyLineageId") or "")
            if link.get("role") != BASED_ON_ROLE or not lineage or lineage == besides or lineage in found:
                continue
            try:
                story = latest_story_version(client, lineage)
            except Exception:   # noqa: BLE001 - a link whose Story cannot be read still holds the source: it is named by its id
                story = {}
            found[lineage] = {"lineageId": lineage, "title": story.get("title") or story.get("slug") or "", "stage": story.get("stage"), "referenceLineageId": reference}
    return list(found.values())


def ensure_source_unclaimed(client: Any, reference_lineage_ids: Iterable[str], *, variation: str | None = None, besides: str | None = None) -> None:
    """Raise ``StoryAlreadyBasedOnSource`` when a Story is already based on one of the References, unless ``variation`` names a variation (offered or accepted)
    of one of those Stories."""
    held = stories_holding(client, list(reference_lineage_ids), besides=besides)
    if not held:
        return
    if variation:
        from .story_variations import ACCEPTED, OFFERED, variations_of

        for story in held:
            if any(row["id"] == variation and row.get("status") in (OFFERED, ACCEPTED) for row in variations_of(client, story["lineageId"])):
                return
        raise StoryAlreadyBasedOnSource(f"{variation} is not an offered or accepted variation of {_names(held)}, so it cannot start another Story from the same source.", held)
    raise StoryAlreadyBasedOnSource(
        f"The source already has a Story based on it: {_names(held)}. A second Story is not made from it. Work on that Story, or offer a variation of it "
        "(StoryVariation) and pass that variation's id to ask for another Story.", held)


def _names(held: list[dict[str, Any]]) -> str:
    return "; ".join(f"{row['lineageId']}" + (f" (\"{row['title']}\", {row['stage']})" if row.get("title") else "") for row in held)
