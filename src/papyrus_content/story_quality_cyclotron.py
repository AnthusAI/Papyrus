"""The star suggestion as a learned Cyclotron decision, one for each site and Story type (PPY-d1e586).

The rating agent used to ask one model one question for every Story of every site. A publication's idea of a good Story is its own, and one publication has very
different kinds of Story, so the suggestion (three stars, four stars, or a five-star candidate that a person decides) is now a Cyclotron decision for each site **and**
each Story type, built the way the Section selector of the site cyclotron is (``site_cyclotron.py``, docs/cyclotron-priming.md "Site cyclotron"):

* one classifier, ``story-quality-<type>``, with the labels ``three``, ``four`` and ``five``, in a cyclotron of its own for the type (``story-quality-<tenant>-<type>``);
  the engine has no list of types: a type is whatever Story type a person rated, and its classifier is made from that;
* the store, its snapshot and the proof sit in the site's own bucket, under ``tenants/<tenant>/site/cyclotron/quality/<type>/``, with the newsroom's data;
* the decision's guidance is the site's explicit quality rubric for the type (else the site-wide one) after the publication's mission and policy, put in front of the learned
  rubric by ``editorial_model_context.ContextualDecisionModel``, so the optimizer never rewrites it; the learned rubric starts neutral and grows from the site's people;
* the decided Story carries its Section, with the Section's mission, policy, assignment guidance and kill criteria when it has one, so alignment with them counts;
* it learns only from the star ratings of people, and the comments they left on the Story: a rating written by an agent never teaches it, and neither does a suggestion;
* a proof against held-out person ratings (``story_quality_proof.py``) comes before any suggestion.

This module is what the teaching, the proof and the decision share: names, plan, items, the guidance, and the person ratings.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Iterator, Mapping, Sequence

from .ids import safe_id
from .item_stars import item_stars
from .section_teaching_selection import ENGINE_REQUEST_BYTES

LABELS = ("three", "four", "five")
STARS_BY_LABEL = {"three": 3, "four": 4, "five": 5}
LABEL_BY_STARS = {stars: label for label, stars in STARS_BY_LABEL.items()}
CLASSIFIER_PREFIX = "story-quality-"
PUBLISHED = "published"
NO_SECTION_NAME = "(no section)"
RATED_INDEX = "itemsByHeadStageForQuality"   # graphql_authoring.INDEX_DEFINITIONS: the published head rows with who rated them and when
#: The Story text a decision reads. One request to the decision model may not exceed ENGINE_REQUEST_BYTES, and every primed example goes into it, so a Story is
#: read as its first words: the excerpt leaves room for about twenty examples and the Story being decided.
BODY_EXCERPT_CHARACTERS = ENGINE_REQUEST_BYTES // 20
#: Whoever wrote a rating under one of these labels is not a person: its stars never teach (``agent:<id>`` on the hosted tools, ``automation:<id>`` for a run).
NOT_A_PERSON_PREFIXES = ("agent:", "automation:")
#: A person's comments on a Story are the notes people wrote in its conversation (``story_reporting.story_messages``): notes and editor notes, by staff, never an operator's or a machine's.
COMMENT_KINDS = ("note", "editor_note")
NEUTRAL_SEED = ("Judge a {type} Story on the elements this site's people rate and say matter in {type} Stories. Three stars is the usual Story that does what the publication "
                "publishes, four stars is clearly better than the usual one, five stars is exceptional. The guidance above states what the site asks for.")


def classifier_id(story_type: str) -> str:
    return f"{CLASSIFIER_PREFIX}{safe_id(story_type)}"


def cyclotron_id(tenant_id: str, story_type: str) -> str:
    return f"story-quality-{tenant_id}-{safe_id(story_type)}"


def question(story_type: str) -> str:
    return (f"How many stars is this {story_type} Story worth on this publication: three (the usual Story that does what the publication publishes), "
            "four (clearly better than the usual Story), or five (exceptional, a candidate for a person to decide)?")


def seed_rubric(story_type: str) -> str:
    return NEUTRAL_SEED.format(type=story_type)


def classifier_spec(story_type: str):
    from decision_flywheel import ClassifierSpec

    return ClassifierSpec(classifier_id(story_type), LABELS, question(story_type))


def is_person_label(label: Any) -> bool:
    """Whether a rating was written by a person: a label that names an agent or an automation is not one, and a person's rating made through an agent (``NAME via cli (AGENT)``) is."""
    text = str(label or "").strip()
    return bool(text) and not text.startswith(NOT_A_PERSON_PREFIXES)


# --- where the store and the proof live -------------------------------------------------------------------------------------------------------------


def quality_prefix(bucket: str, tenant_id: str, story_type: str) -> str:
    """The site's own bucket, with the newsroom's data: the Section cyclotron's store and proof sit beside it (``section_on_accept.site_prefix``)."""
    from .section_on_accept import site_prefix

    return f"{site_prefix(bucket, tenant_id)}/quality/{safe_id(story_type)}"


def snapshot_uri(prefix: str) -> str:
    from .relevance_sweep import SNAPSHOT_NAME

    return f"{prefix.rstrip('/')}/{SNAPSHOT_NAME}"


def proof_uri(prefix: str) -> str:
    return f"{prefix.rstrip('/')}/proof.json"


def quality_plan(*, tenant_id: str, bucket: str, story_type: str, local_path: str, optimizer: bool = True):
    """The plan the engine runs a site's quality cyclotron for one Story type with: derived from the site's identity and nothing typed.

    The decision model, optimizer and review program are the engine's defaults for a cyclotron (``normalize_relevance_cyclotron_config``), as the Section cyclotron's are.
    No cap on decisions a day: what bounds the work is the run's own deadline and the site's budget. ``local_path`` is the scratch directory of this one run."""
    from decision_flywheel import CyclotronDefinition, ReviewProgram

    from .relevance_cyclotron import REVIEW_PROGRAM_FIELDS, RelevanceCyclotronPlan, normalize_relevance_cyclotron_config

    relevance = normalize_relevance_cyclotron_config({"cyclotronId": f"relevance-{tenant_id}", **({} if optimizer else {"optimizer": None})})
    specification = classifier_spec(story_type)
    identifier = cyclotron_id(tenant_id, story_type)
    program = ReviewProgram(**{REVIEW_PROGRAM_FIELDS[key]: (tuple(value) if key == "rates" else value) for key, value in relevance["reviewProgram"].items()})
    return RelevanceCyclotronPlan(CyclotronDefinition(identifier, (specification,), seed=f"{identifier}-v1"), {specification.id: seed_rubric(story_type)}, program,
                                  dict(relevance["decisionModel"]), dict(relevance["optimizer"]) if relevance["optimizer"] else None, local_path,
                                  quality_prefix(bucket, tenant_id, story_type), relevance["maxRequestsPerSweep"], relevance["reviewControl"], True, None, None)


# --- the guidance: what a person wrote, in front of what is learned ---------------------------------------------------------------------------------


def guidance_context(client: Any, story_type: str, *, guidelines: Any = None) -> dict[str, Any]:
    """The editorial context pack of one Story type's decision: the publication's mission and policy, the site's writing guidelines, then the site's quality rubric for the type.

    The rubric is the type's own, else the site-wide one, else absent (the decision then has the doctrine and what it has learned). The pack's hash changes when either
    changes, which is what makes a decision, and a proof, stale."""
    from .editorial_context import _entry as context_entry, build_context, resolve_editorial_context
    from .guidelines.agent_text import writing_text
    from .guidelines.layering import resolve_guidelines
    from .guidelines.quality_rubric import FOR_TYPE, read_quality_rubric
    from .guidelines.store import GuidelineStore

    pack = resolve_editorial_context(client, endpoint=getattr(client, "endpoint", None) or "unknown", optional_publication_doctrine=True)
    rubric = read_quality_rubric(client, story_type, guidelines or GuidelineStore(client))
    entries = list(pack["entries"])
    writing = resolve_guidelines(guidelines or GuidelineStore(client), "writing")
    if writing["found"] and writing_text(writing["document"]):
        layers = writing["layers"]
        entries.append(context_entry("publication", "writing guidelines", writing_text(writing["document"]),
                                     {"id": "writing-guidelines", "lineageId": "writing-guidelines", "versionNumber": max((int(layer.get("versionNumber") or 0) for layer in layers), default=None),
                                      "contentHash": fingerprint(*(f"{layer.get('scope')}:{layer.get('versionNumber')}:{layer.get('contentHash')}" for layer in layers))}))
    if rubric["text"]:
        reference = rubric["reference"] or {}
        label = f"quality rubric for {story_type} Stories" if rubric["scope"] == FOR_TYPE else "quality rubric for every Story type"
        entries.append(context_entry("publication", label, rubric["text"], {"id": reference.get("itemId"), "lineageId": reference.get("slug"),
                                                                            "versionNumber": reference.get("versionNumber"), "contentHash": reference.get("contentHash")}))
    return build_context(pack["publication"], {"sectionId": None, "storyType": story_type}, entries, mode="cloud", warnings=pack.get("warnings"),
                         missing_publication_doctrine=pack.get("missingPublicationDoctrine"))


def decision_model(model: Any, client: Any, story_type: str, *, guidelines: Any = None):
    """``model`` behind the guidance of this type: every request re-reads it, and its hash is part of each decided item's identity."""
    from .editorial_model_context import ContextualDecisionModel

    return ContextualDecisionModel(model, lambda: {classifier_id(story_type): guidance_context(client, story_type, guidelines=guidelines)})


# --- the Story as the decision reads it -------------------------------------------------------------------------------------------------------------


def _title(row: Mapping[str, Any]) -> str:
    return str(row.get("headline") or row.get("title") or "")


def _excerpt(body: Any) -> str:
    text = str(body or "").strip()
    if len(text) <= BODY_EXCERPT_CHARACTERS:
        return text
    return text[:BODY_EXCERPT_CHARACTERS].rsplit(None, 1)[0].rstrip() + " ..."


def section_of(sections: Sequence[Mapping[str, Any]], value: Any) -> Mapping[str, Any] | None:
    """The newsroom Section a Story's section value means, or None when it has none (or the value names no single Section: the Story is then read without one)."""
    from .section_ids import match_section

    if not str(value or "").strip():
        return None
    try:
        return match_section(sections, str(value))
    except ValueError:
        return None


def story_values(row: Mapping[str, Any], section: Mapping[str, Any] | None, *, deciding: bool) -> dict[str, Any]:
    """The values of a Story's item. The decided Story carries its Section's whole guidance (mission, policy, assignment guidance, kill criteria); a Story that teaches
    or is held out to prove carries the Section's name only, so a request holds many examples and one Section's guidance once, for the Story being decided."""
    from .site_cyclotron import section_seed_rubric

    lines = [f"Story type: {row.get('type')}", f"Title: {_title(row)}"]
    if row.get("deck"):
        lines.append(f"Deck: {row['deck']}")
    if section is not None:
        lines.append(section_seed_rubric({**section, "title": section.get("title") or section.get("id"), "editorialMission": section.get("editorialMission") or "",
                                         "editorialPolicy": section.get("editorialPolicy") or ""})
                     if deciding else f"Section: {section.get('title') or section.get('id')}")
    elif row.get("section"):
        lines.append(f"Section: {row['section']}")
    lines += ["", _excerpt(row.get("bodyMarkus"))]
    return {key: value for key, value in {"text": "\n".join(lines), "title": _title(row), "type": row.get("type"),
                                          "section": (section or {}).get("id") or row.get("section")}.items() if value}


def story_item(row: Mapping[str, Any], section: Mapping[str, Any] | None, *, deciding: bool):
    from decision_flywheel import Item

    return Item(str(row.get("lineageId") or row["id"]), story_values(row, section, deciding=deciding))


# --- a person's ratings -----------------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RatedStory:
    """A published Story a person rated three, four or five stars: what the decision learns from, with the person's comments on it."""
    lineage: str
    story_type: str
    stars: int
    rated_by: str
    rated_at: str
    section: str | None
    row: Mapping[str, Any] = field(repr=False, compare=False, default_factory=dict)
    comment: str = ""

    @property
    def label(self) -> str:
        return LABEL_BY_STARS[self.stars]


def person_comment(client: Any, lineage: str) -> str:
    """What people wrote about a Story: the notes of its conversation by staff, oldest first, one blank line apart. Read through the thread and message indexes."""
    from .story_reporting import story_messages

    notes = [str(row.get("content") or "").strip() for row in story_messages(client, lineage)
             if row.get("messageKind") in COMMENT_KINDS and (row.get("authorKind") or "staff") == "staff" and row.get("role") != "system"]
    return "\n\n".join(note for note in notes if note)


def person_rated_stories(client: Any, *, comments: bool = True, story_type: str | None = None) -> Iterator[RatedStory]:
    """Every published Story that a person rated three to five stars, from the published head partition (one page at a time, newest first), with their comments.

    A rating of one or two stars is left out: the decision answers three, four or five, and a Story under three stars should not have been published. A rating an agent
    wrote, a translation (judged through its original) and a Story with no type never teach. This is read when a site's store is taught or proved, never per Story."""
    from .content_item_lifecycle import is_story_item_type

    for row in client.iterate_newest_first(RATED_INDEX, PUBLISHED):
        stars = item_stars(row)
        if stars not in LABEL_BY_STARS or not is_person_label(row.get("starRatedBy")) or row.get("sourceLineageId") or not is_story_item_type(row.get("type")):
            continue
        if story_type is not None and row.get("type") != story_type:
            continue
        lineage = str(row.get("lineageId") or row["id"])
        yield RatedStory(lineage, str(row["type"]), stars, str(row["starRatedBy"]), str(row.get("starRatedAt") or ""), row.get("section"), row,
                         person_comment(client, lineage) if comments else "")


def rated_by_type(client: Any, **options: Any) -> dict[str, list[RatedStory]]:
    grouped: dict[str, list[RatedStory]] = {}
    for rated in person_rated_stories(client, **options):
        grouped.setdefault(rated.story_type, []).append(rated)
    return dict(sorted(grouped.items()))


def label_counts(rated: Sequence[RatedStory]) -> dict[str, int]:
    return {label: sum(1 for story in rated if story.label == label) for label in LABELS}


def fingerprint(*parts: Any) -> str:
    return hashlib.sha256("\n".join(str(part) for part in parts).encode("utf-8")).hexdigest()[:16]
