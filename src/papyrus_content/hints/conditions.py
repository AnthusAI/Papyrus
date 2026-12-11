"""The named conditions of the hint table (epic PPY-439a1a).

Each is a small pure function of ``Facts``: the command, its arguments, its result or refusal, and the caller. It returns None or False when its hint does not
apply, and True or the values its hint's templates need when it does. A condition never reads the backend, never guesses at the task and never remembers a
caller: the hosted server is stateless.
"""
from __future__ import annotations

from typing import Any, Callable

from .select import Facts


def figure_check_passed(facts: Facts) -> dict | None:
    """``figures check`` found no problem: the figure's folder is named after its slug."""
    if not isinstance(facts.result, dict) or facts.result.get("ok") is not True:
        return None
    metadata = facts.arguments.get("metadata")
    slug = metadata.get("slug") if isinstance(metadata, dict) else None
    return {"folder": f"./{slug}"} if isinstance(slug, str) and slug.strip() else None


#: The four things the figures skill tells an agent to write in a figure's metadata before it draws: when all are there, the skill is in use.
FIGURE_CRITERIA = ("audience", "shows", "complements", "surrounding_text")


def figure_has_criteria(facts: Facts) -> bool:
    """The figure's metadata holds the figures skill's four criteria, so the agent is already following the skill."""
    metadata = facts.arguments.get("metadata")
    return isinstance(metadata, dict) and all(str(metadata.get(key) or "").strip() for key in FIGURE_CRITERIA)


def _design_system_version(facts: Facts):
    """The version under ``designSystemVersion`` (None when the site stores none), or ``...`` when the answer does not say (the option was given, or --packaged)."""
    if not isinstance(facts.result, dict) or "designSystemVersion" not in facts.result or facts.arguments.get("withDesignSystem"):
        return ...
    return facts.result["designSystemVersion"]


def site_has_design_system(facts: Facts) -> dict | None:
    """The site stores a design system and this call did not ask for it."""
    version = _design_system_version(facts)
    return {"version": version} if isinstance(version, int) else None


def site_has_no_design_system(facts: Facts) -> bool:
    """The answer says the site stores no design system."""
    return _design_system_version(facts) is None


def story_named(facts: Facts) -> dict | None:
    """The command names a Story (``--story``)."""
    story = facts.arguments.get("story")
    return {"story": story} if isinstance(story, str) and story.strip() else None


def raster_upload_for_story(facts: Facts) -> dict | None:
    """An upload address was asked for a picture that is not an SVG, for a Story: a photograph or an illustration, whose style the site may set."""
    named = story_named(facts)
    media = str(facts.arguments.get("mediaType") or "").lower()
    return named if named and media and media != "image/svg+xml" else None


def candidate_with_image_type(facts: Facts) -> dict | None:
    """A candidate was added to a Story under a named image type."""
    named = story_named(facts)
    image_type = facts.arguments.get("imageType")
    return {**named, "image_type": image_type} if named and isinstance(image_type, str) and image_type.strip() else None


def _missing_guidance(facts: Facts) -> dict | None:
    """The tripwire's finding: under ``guidanceNotRead`` in a write's answer, or the refusal's own facts (hints/tripwire.py)."""
    if not isinstance(facts.result, dict):
        return None
    found = facts.result if facts.error else facts.result.get("guidanceNotRead")
    return found if isinstance(found, dict) and found.get("kind") else None


def figure_guidance_not_read(facts: Facts) -> dict | None:
    """A picture was put on a Story with no receipt for the site's current figure rules and design system."""
    found = _missing_guidance(facts)
    return {"rules": found["rules"], "design": found["design"]} if found and found["kind"] == "figure" and "designRead" not in found else None


def design_system_changed(facts: Facts) -> dict | None:
    """The quoted receipt names an older version of the design system."""
    found = _missing_guidance(facts)
    return {"read": found["designRead"], "design": found["design"]} if found and found["kind"] == "figure" and "designRead" in found else None


def image_guidance_not_read(facts: Facts) -> dict | None:
    """A cover or a picture was put on a Story with no receipt for the current visual style of its section."""
    found = _missing_guidance(facts)
    return {"story": found["story"], "image": found["image"]} if found and found["kind"] == "image" and found.get("story") else None


CONDITIONS: dict[str, Callable[[Facts], Any]] = {
    "figure_guidance_not_read": figure_guidance_not_read,
    "design_system_changed": design_system_changed,
    "image_guidance_not_read": image_guidance_not_read,
    "site_has_design_system": site_has_design_system,
    "site_has_no_design_system": site_has_no_design_system,
    "story_named": story_named,
    "raster_upload_for_story": raster_upload_for_story,
    "candidate_with_image_type": candidate_with_image_type,
    "figure_check_passed": figure_check_passed,
    "figure_has_criteria": figure_has_criteria,
}
