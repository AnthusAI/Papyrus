"""The evidence behind the checklist step ``related_content`` (docs/story-procedure.md, "The Related content step"; epic PPY-cc6c66).

The step is measured, not marked: it is done when the Story has at least one linked Story (article or post) and at least one linked Reference (any role), read from the
stored relations. Where ``papyrus stories links suggest`` has no candidate of a kind, that kind's requirement is met automatically and the step's text says so. "At least one"
is the floor, never a target. A person's skip with a reason still closes the step (the checklist keeps the reason and the status and publish answers show it).

The suggestions arrive on their own, computed once per version of the Story (no model call): when the draft exists, the ranked candidates are stored on the Story's version
(``metadata.relatedSuggestions``), and the References whose match score reaches the site's threshold are linked with the role ``see_also``. The threshold is site data:
the ``autoLinkReferenceScore`` field of the site's ``procedure`` document (a number, or ``false`` to turn auto-linking off), ``DEFAULT_AUTO_LINK_SCORE`` when it is not set.
A link that was ever written for the pair (a person's, or one a person took back) is never written again. Story-to-Story links are never made here: a link between
Stories is an inline hyperlink in the copy and a stored relation, and the copy needs a writer, so the agent is given the ranked Stories instead.
"""

from __future__ import annotations

import json
from typing import Any

from .item_front_matter import metadata_to_change

KEY = "related_content"
SUGGESTIONS_KEY = "relatedSuggestions"
AUTO_LINK_FIELD = "autoLinkReferenceScore"
DEFAULT_AUTO_LINK_SCORE = 2.0
AUTO_ACTOR = "auto:related-suggestions"
AUTO_ROLE = "see_also"
LIMIT = 5

DONE, NOT_DONE, UNKNOWN = "done", "not_done", "unknown"


def _metadata(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("metadata")
    if isinstance(raw, str) and raw:
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def threshold_of(client) -> float | None:
    """The match score from which a Reference is linked by itself, or None when the site turned auto-linking off."""
    from .newsroom_process import procedure_of

    value = getattr(procedure_of(client), "auto_link_reference_score", None)
    if value is False:
        return None
    return float(DEFAULT_AUTO_LINK_SCORE if value is None else value)


def linked_counts(client, lineage: str) -> tuple[int, int]:
    """``(linked Stories, linked References)`` of the Story, from its stored relations (two index reads)."""
    from .story_links import links_of_story
    from .story_reporting import story_references

    return len(links_of_story(client, lineage)), len({row["referenceLineageId"] for row in story_references(client, lineage) if row.get("referenceLineageId")})


def stored_suggestions(story: dict[str, Any]) -> dict[str, Any] | None:
    """The suggestions stored on this very version of the Story, or None (none yet, or computed for an earlier version)."""
    stored = _metadata(story).get(SUGGESTIONS_KEY)
    return stored if isinstance(stored, dict) and stored.get("versionId") == story.get("id") else None


def compute_suggestions(client, lineage: str, story: dict[str, Any], *, now: str) -> dict[str, Any]:
    """The ranked candidates (read only, one ``suggest_links`` pass), shaped for storing and for the agent that writes the hyperlinks."""
    from .link_suggestions import suggest_links

    found = suggest_links(client, lineage, limit=LIMIT)
    stories = sorted([*found["candidates"].get("articles", []), *found["candidates"].get("posts", [])], key=lambda item: -item["score"])[:LIMIT]
    for entry in stories:
        entry["publicId"] = _public_id(client, entry["id"])
        entry.pop("alreadyLinked", None)
    return {
        "versionId": story["id"], "computedAt": now, "note": found.get("note"), "concepts": len(found.get("concepts") or []),
        "stories": [{key: entry.get(key) for key in ("id", "title", "type", "score", "publicId", "shared", "command")} for entry in stories],
        "references": [{key: entry.get(key) for key in ("id", "title", "score", "host", "shared", "command")} for entry in found["candidates"].get("references", [])],
        "autoLinked": [],
    }


def _public_id(client, lineage: str) -> str | None:
    from .story_public_id import story_public_id
    from .story_reporting import current_story_version

    try:
        return story_public_id(current_story_version(client, lineage), getattr(client, "tenant_id", None))
    except Exception:  # noqa: BLE001 - the address is a convenience for the writer, never a reason to lose the suggestion
        return None


def auto_link_references(client, lineage: str, story: dict[str, Any], suggestions: dict[str, Any], *, now: str) -> list[str]:
    """Links the suggested References that reach the site's threshold, with the role ``see_also``. A pair that has ever had a link (a person's, or one taken back) is skipped."""
    from .story_reporting import link_reference_to_story, story_reference_relation_id

    threshold = threshold_of(client)
    if threshold is None or (story.get("stage") or "") == "published":
        return []
    linked: list[str] = []
    for entry in suggestions["references"]:
        if float(entry.get("score") or 0) < threshold:
            continue
        if client.get_record("SemanticRelation", story_reference_relation_id(lineage, entry["id"])) is not None:
            continue
        done = link_reference_to_story(client, lineage, entry["id"], role=AUTO_ROLE, actor=AUTO_ACTOR, now=now, story=story,
                                       note=f"Linked automatically: shares concepts with this Story (match {entry['score']}). Unlink it with papyrus stories references unlink if it does not belong.")
        if done.get("outcome") != "exists":
            linked.append(entry["id"])
    return linked


def refresh(client, lineage: str, story: dict[str, Any], *, now: str) -> dict[str, Any]:
    """Computes the suggestions once for this version of the Story, links the References that reach the threshold and stores both on the version. Returns the stored suggestions."""
    from .record_helpers import to_aws_json

    suggestions = compute_suggestions(client, lineage, story, now=now)
    suggestions["autoLinked"] = auto_link_references(client, lineage, story, suggestions, now=now)
    metadata = metadata_to_change(story)
    metadata[SUGGESTIONS_KEY] = suggestions
    client.update_record("Item", {"id": story["id"], "metadata": to_aws_json(metadata)})
    story["metadata"] = to_aws_json(metadata)
    return suggestions


def inputs_for(client, lineage: str, story: dict[str, Any], *, draft_exists: bool, now: str | None = None) -> dict[str, Any]:
    """What the evidence reads: the links the Story has, and how many candidates of each kind the stored suggestions hold (None when they are not known).

    ``needsRefresh`` says the suggestions of this version are not computed yet: the checklist sync computes and stores them once (``refresh``)."""
    stories, references = linked_counts(client, lineage)
    inputs: dict[str, Any] = {"lineage": lineage, "early": not draft_exists, "linkedStories": stories, "linkedReferences": references,
                              "candidateStories": None, "candidateReferences": None, "stories": [], "references": [], "needsRefresh": False}
    if not draft_exists:
        return inputs
    found = stored_suggestions(story)
    if found is None:
        inputs["needsRefresh"] = (story.get("stage") or "") != "published"
        return inputs
    inputs.update(candidateStories=len(found.get("stories") or []), candidateReferences=len(found.get("references") or []),
                  stories=found.get("stories") or [], references=found.get("references") or [], autoLinked=found.get("autoLinked") or [])
    return inputs


def related_evidence(inputs: dict[str, Any] | None) -> tuple[str, str]:
    """``(state, text)``: ``done`` with what proves it, ``not_done`` with what is missing and the exact commands, or ``unknown`` when the links cannot be read."""
    if not inputs:
        return UNKNOWN, "the Story's links could not be read"
    if inputs.get("unread"):
        return UNKNOWN, "the Story's links were not read in this view"
    if inputs.get("early"):
        return NOT_DONE, "the Story has no draft yet; its related Stories and References are checked from the draft on"
    lineage = inputs["lineage"]
    missing: list[str] = []
    notes: list[str] = []
    for label, linked, candidates, shown in (("Story", inputs["linkedStories"], inputs["candidateStories"], inputs["stories"]),
                                            ("Reference", inputs["linkedReferences"], inputs["candidateReferences"], inputs["references"])):
        if linked:
            continue
        if candidates == 0:
            notes.append(f"no {label} to link was suggested, so none is required")
        elif label == "Story":
            top = "; ".join(f"{entry['title']} (lineage {entry['id']}" + (f", public id {entry['publicId']}" if entry.get("publicId") else "") + ")" for entry in shown[:3])
            missing.append("at least one linked Story: " + (f"suggested {top}. " if top else "") +
                           f"Work a natural inline hyperlink to it into the copy (built from its id address, never a slug), save the draft, then `papyrus stories related link {lineage} --to <lineage id>`")
        else:
            top = "; ".join(f"{entry['title']} ({entry['id']})" for entry in shown[:3])
            missing.append("at least one linked Reference: " + (f"suggested {top}. " if top else "") +
                           f"`papyrus stories references link {lineage} --reference <id> --role see_also`" + ("" if candidates is not None else " (the suggestions are not computed yet: `papyrus stories links suggest " + lineage + "`)"))
    if missing:
        return NOT_DONE, "needs " + "; and ".join(missing)
    parts = [f"{inputs['linkedStories']} linked Stor{'y' if inputs['linkedStories'] == 1 else 'ies'}", f"{inputs['linkedReferences']} linked Reference" + ("" if inputs["linkedReferences"] == 1 else "s")]
    return DONE, ", ".join(parts) + (f" ({'; '.join(notes)})" if notes else "")


def current_inputs(client, lineage: str, story: dict[str, Any]) -> dict[str, Any]:
    """Inputs for a gate or a refusal that must answer now: the stored suggestions, computed (and stored) first when this version has none yet."""
    inputs = inputs_for(client, lineage, story, draft_exists=bool((story.get("bodyMarkus") or "").strip()))
    if inputs["needsRefresh"]:
        try:
            from .publishing import utc_now_iso

            refresh(client, lineage, story, now=utc_now_iso())
            inputs = inputs_for(client, lineage, story, draft_exists=True)
        except Exception:  # noqa: BLE001 - not knowing the candidates leaves both kinds required
            pass
    return inputs
