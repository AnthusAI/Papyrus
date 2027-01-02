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
    """A candidate was added to a Story under a named image type, on a site that has a visual style (or does not say)."""
    if site_has_no_image_style(facts):
        return None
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


def _story(facts: Facts) -> dict | None:
    """The next-step facts of a Story answer: ``nextSteps`` after a write, ``procedure`` from ``stories procedure show`` (story_next_commands.hint_facts)."""
    if not isinstance(facts.result, dict):
        return None
    for key in ("nextSteps", "procedure"):
        holder = facts.result.get(key)
        if isinstance(holder, dict) and holder.get("versionId") and holder.get("lineageId"):
            return holder
    return None


def _open(facts: Facts, key: str) -> dict | None:
    story = _story(facts)
    if story and any(row["key"] == key for row in story.get("open") or ()):
        return {"story": story["lineageId"], "version": story["versionId"], "revision": story.get("revision") or ""}
    return None


def story_saved(facts: Facts) -> dict | None:
    """The answer names the Story whose text was just saved (the preview of that text is the next thing a person looks at)."""
    story = _story(facts)
    return {"story": story["lineageId"]} if story else None


def draft_step_open(facts: Facts) -> dict | None:
    return _open(facts, "draft")


def rated_step_open(facts: Facts) -> dict | None:
    return _open(facts, "rated")


def publish_step_open(facts: Facts) -> dict | None:
    """Publishing is the next step only when it is the one required step left: the hint says every step is closed, so a Story with another required step open is not offered it."""
    story = _story(facts)
    if story and any(row["key"] != "publish" and not row.get("optional") for row in story.get("open") or ()):
        return None
    return _open(facts, "publish")


def coverage_step_open(facts: Facts) -> dict | None:
    """The Story's first step, the check of what the newsroom already covers, is still open (PPY-f6f19d)."""
    found = _open(facts, "coverage")
    return {"story": found["story"]} if found else None


def _first_manual(facts: Facts, person: bool) -> dict | None:
    story = _story(facts)
    found = next((row for row in (story or {}).get("open") or () if row.get("manual") and row["key"] != "coverage" and bool(row.get("personReview")) == person), None)   # the coverage step has its own hint
    return {"story": story["lineageId"], "step": found["key"]} if found else None


def checklist_step_open(facts: Facts) -> dict | None:
    """A step done by hand with a findings note is open (the first one)."""
    return _first_manual(facts, False)


def review_step_open(facts: Facts) -> dict | None:
    """A review a signed-in editor closes is open: the editor, or an agent in that editor's session, closes it."""
    return _first_manual(facts, True)


def next_stage_named(facts: Facts) -> dict | None:
    story = _story(facts)
    if story and story.get("nextStage"):
        return {"story": story["lineageId"], "version": story["versionId"], "revision": story.get("revision") or "", "stage": story["nextStage"]}
    return None


def site_has_no_image_style(facts: Facts) -> bool:
    """The answer says the site stores no image guidelines, so there is no visual style to follow."""
    return isinstance(facts.result, dict) and "imageStyleVersion" in facts.result and facts.result["imageStyleVersion"] is None


def _shown_design_system(facts: Facts) -> dict | None:
    stored = facts.result.get("designSystem") if isinstance(facts.result, dict) else None
    return stored if isinstance(stored, dict) and stored.get("version") is not None else None


def design_system_shown(facts: Facts) -> bool:
    """``figures design show`` printed a stored design system."""
    return _shown_design_system(facts) is not None


def design_guide_not_shown(facts: Facts) -> bool:
    """The stored design system has a guide and this answer did not print it (no --guide)."""
    stored = _shown_design_system(facts)
    return bool(stored and stored.get("guide") and not stored.get("guideText"))


def approval_waiting(facts: Facts) -> dict | None:
    """The publish gate filed or found a review request for a person (publish_gate.py): the refusal's facts name it and what approving it does."""
    found = facts.result if isinstance(facts.result, dict) else {}
    if not found.get("reviewRequestId"):
        return None
    outcome = "takes the page down" if found.get("action") == "unpublish" else f"publishes version {found.get('versionNumber') or found.get('versionId')}"
    return {"request": found["reviewRequestId"], "outcome": outcome}


def leads_listed(facts: Facts) -> dict | None:
    """``ideas leads list`` returned story leads: the first one's id, so the hint can name the lead to read."""
    leads = facts.result.get("leads") if isinstance(facts.result, dict) else None
    first = leads[0].get("leadId") if leads and isinstance(leads[0], dict) else None
    return {"lead": first} if isinstance(first, str) and first else None


def no_leads_found(facts: Facts) -> bool:
    """``ideas leads list`` returned no story leads at all: nothing is detected yet, which is what curation (accepting References) changes."""
    return isinstance(facts.result, dict) and facts.result.get("count") == 0 and not facts.result.get("leads")


def uncovered_topic_shown(facts: Facts) -> dict | None:
    """``topics show`` found a topic with no linked Story: its label, so the hint can start an idea from it."""
    topic = facts.result.get("topic") if isinstance(facts.result, dict) else None
    if isinstance(topic, dict) and topic.get("covered") is False and topic.get("label"):
        first = (topic.get("representatives") or [{}])[0].get("lineageId")
        return {"label": topic["label"], "reference": first} if first else None
    return None


def topic_has_new_evidence(facts: Facts) -> dict | None:
    """``topics show`` found members that arrived after a linked Story's last version: the Story and the first such Reference, to link."""
    topic = facts.result.get("topic") if isinstance(facts.result, dict) else None
    evidence = (topic or {}).get("newEvidence") if isinstance(topic, dict) else None
    return {"story": evidence[0]["storyLineageId"], "reference": evidence[0]["referenceLineageId"]} if evidence else None


def refused_story_named(facts: Facts) -> dict | None:
    """The refused command names its Story."""
    story = facts.arguments.get("lineageId")
    return {"story": story} if isinstance(story, str) and story.strip() else None


def _adopted(facts: Facts) -> dict | None:
    """The answer of an adoption that was saved (never a dry run, nor one that changed nothing)."""
    return facts.result if isinstance(facts.result, dict) and facts.result.get("applied") else None


def adopted_agent_named(facts: Facts) -> dict | None:
    """The adopted automation holds a registered agent definition, whose id is what procedures set-rung takes."""
    adopted = _adopted(facts)
    return {"agent": adopted["agent"]} if adopted and adopted.get("agent") else None


def adopted_agent_unnamed(facts: Facts) -> bool:
    adopted = _adopted(facts)
    return adopted is not None and not adopted.get("agent")


def rung_previewed(facts: Facts) -> dict | None:
    """A rung change shown and not saved. With a scope the line would need every --scope again, so there is no hint: the line shown must be the whole one."""
    result = facts.result if isinstance(facts.result, dict) else {}
    if result.get("action") != "dry-run" or not result.get("changed") or result.get("scope"):
        return None
    return {"agent": result["id"], "rung": result["rung"], "reason": result["reason"]}


def rung_saved(facts: Facts) -> dict | None:
    result = facts.result if isinstance(facts.result, dict) else {}
    return {"agent": result["id"], "rung": result["rung"]} if result.get("applied") else None


CONDITIONS: dict[str, Callable[[Facts], Any]] = {
    "refused_story_named": refused_story_named,
    "adopted_agent_named": adopted_agent_named,
    "adopted_agent_unnamed": adopted_agent_unnamed,
    "rung_previewed": rung_previewed,
    "rung_saved": rung_saved,
    "leads_listed": leads_listed,
    "no_leads_found": no_leads_found,
    "uncovered_topic_shown": uncovered_topic_shown,
    "topic_has_new_evidence": topic_has_new_evidence,
    "approval_waiting": approval_waiting,
    "design_system_shown": design_system_shown,
    "design_guide_not_shown": design_guide_not_shown,
    "site_has_no_image_style": site_has_no_image_style,
    "story_saved": story_saved,
    "draft_step_open": draft_step_open,
    "rated_step_open": rated_step_open,
    "publish_step_open": publish_step_open,
    "coverage_step_open": coverage_step_open,
    "checklist_step_open": checklist_step_open,
    "review_step_open": review_step_open,
    "next_stage_named": next_stage_named,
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
