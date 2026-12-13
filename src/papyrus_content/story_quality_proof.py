"""The quality proof: how often does the star suggestion of one Story type agree with held-out person ratings? (PPY-d1e586)

It is the Section proof (``section_proof.py``) for the quality decision, one report for each Story type. The labels are the star ratings people gave published Stories
of the type (three, four or five stars) and nothing else: an agent's rating, a suggestion and a rating under three stars are never used. Every rated Story is held out
exactly once, taught only by the ratings outside its own fold (with the comments people left), and decided by the configured decision model behind the type's guidance,
with and without that teaching. The folds are pooled, and the report says how often the decision matched the person, for each star level and for each Section.

Nothing is suggested before a proof exists: a type with too few ratings gets a ``not-yet-provable`` report that says why and holds no numbers (a number from a handful of
ratings would look like evidence and be noise). The report also keeps one ``(confidence, agreed)`` pair for each held-out Story, from which a confidence threshold is
learned (``quality_gate``): the lowest confidence at which the agreement of the decisions at or above it reaches the target, as the automatic Section's is. A type whose
decisions never reach the target at any confidence is not suggested for either.

The report holds aggregate numbers only: no Story text, no comment and no name of a person. It is stored in the site's own bucket beside the type's store.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from .auto_accept import DEFAULT_PRECISION, learn_threshold
from .priming_proof import (CROSS_VALIDATION_SET_VERSION, DEFAULT_FOLD_COUNT, _assembled_held_out_set, cross_validation_fingerprint, held_out_selection_rank,
                            run_priming_proof, verify_cross_validation_set)
from .story_quality_cyclotron import LABELS, NO_SECTION_NAME, RatedStory, classifier_id, decision_model, label_counts, section_of, story_item, story_values

QUALITY_PROOF_SCHEMA = "cyclotron-story-quality-proof/v1"
QUALITY_CALIBRATION_SCHEMA = "cyclotron-story-quality-calibration/v1"
#: The evidence floors, as the Section proof's are: fewer ratings than this and a percentage would be noise, so the type is reported as not yet provable.
MINIMUM_RATED_STORIES = 10
MINIMUM_STORIES_PER_STAR_LEVEL = 2
MINIMUM_STAR_LEVELS = 2
SMALL_SAMPLE_RATED_STORIES = 30
#: The agreement a suggestion must reach on held-out ratings: the target the live agreement report holds the agent to (``rating_agreement.report``).
TARGET_AGREEMENT = DEFAULT_PRECISION


def why_not_provable(counts: Mapping[str, int]) -> str | None:
    total = sum(counts.values())
    if total < MINIMUM_RATED_STORIES:
        return f"Only {total} Stories of this type have been rated three to five stars by a person; the proof needs at least {MINIMUM_RATED_STORIES}."
    levels = [label for label in LABELS if counts[label] >= MINIMUM_STORIES_PER_STAR_LEVEL]
    if len(levels) < MINIMUM_STAR_LEVELS:
        return (f"People gave almost every Story of this type the same stars ({', '.join(f'{label}: {counts[label]}' for label in LABELS)}), so there is nothing to measure but "
                f"the majority; the proof needs at least {MINIMUM_STAR_LEVELS} star levels with at least {MINIMUM_STORIES_PER_STAR_LEVEL} Stories each.")
    return None


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def metrics(outcomes: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """Agreement of (person's label, decision's label) pairs: overall, for each star level a person gave, and as a confusion table."""
    correct = sum(1 for person, decided in outcomes if person == decided)
    per_level = {}
    for label in LABELS:
        rated = [decided for person, decided in outcomes if person == label]
        found = sum(1 for decided in rated if decided == label)
        per_level[label] = {"personRated": len(rated), "found": found, "recall": _ratio(found, len(rated))}
    confusion = {person: {decided: sum(1 for p, d in outcomes if p == person and d == decided) for decided in LABELS} for person in LABELS}
    return {"decided": len(outcomes), "correct": correct, "agreement": _ratio(correct, len(outcomes)), "perStarLevel": per_level, "confusion": confusion}


def majority_answer_rate(labels: Sequence[str]) -> float | None:
    return _ratio(max((labels.count(label) for label in set(labels)), default=0), len(labels))


def by_section(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, Any]:
    """Agreement of the decisions made with teaching, for each Section the held-out Stories were in."""
    sections = sorted({str(row["section"] or NO_SECTION_NAME) for row in rows})
    return {section: (lambda picked: {"decided": len(picked), "agreed": sum(1 for row in picked if row["human"] == row[key]),
                                      "agreement": _ratio(sum(1 for row in picked if row["human"] == row[key]), len(picked))})(
        [row for row in rows if str(row["section"] or NO_SECTION_NAME) == section]) for section in sections}


# --- the folds --------------------------------------------------------------------------------------------------------------------------------------


def proof_items(rated: Sequence[RatedStory], sections: Sequence[Mapping[str, Any]], model) -> list[dict[str, Any]]:
    """Each rated Story as a proof item: the Story as it is decided (prepared by the guidance model, so its guidance hash is part of the frozen set), as it teaches, and
    the person's comment, which is kept out of the held-out values so it cannot leak the label."""
    items = []
    for story in rated:
        section = section_of(sections, story.section)
        target = model.prepare(story_item(story.row, section, deciding=True))
        items.append({"id": story.lineage, "label": story.label, "values": dict(target.values), "compact": story_values(story.row, section, deciding=False),
                      "reviewedAt": story.rated_at, "explanation": story.comment, "section": (section or {}).get("id") or story.section})
    return items


def freeze_folds(items: Sequence[Mapping[str, Any]], *, plan, proof_id: str, fold_count: int, frozen_at: str) -> dict[str, Any]:
    """Every rated Story held out exactly once; consecutive ranked Stories of a star level go to different folds."""
    ranked = {label: sorted((dict(item) for item in items if item["label"] == label), key=lambda item: held_out_selection_rank(proof_id, item["id"])) for label in LABELS}
    fold_items: list[list[dict[str, Any]]] = [[] for _ in range(fold_count)]
    position = 0
    for label in LABELS:
        for item in ranked[label]:
            fold_items[position % fold_count].append(item)
            position += 1
    folds = [_assembled_held_out_set(plan=plan, proof_id=f"{proof_id}/fold-{number}", held_out_items=held,
                                     teaching_items=[item for other, others in enumerate(fold_items) if other != number for item in others], frozen_at=frozen_at,
                                     selection=f"fold {number + 1} of {fold_count}; sha256(proofId, lineageId) rank, dealt round-robin across star levels")
             for number, held in enumerate(fold_items) if held]
    cross_validation_set = {"version": CROSS_VALIDATION_SET_VERSION, "proofId": proof_id, "frozenAt": frozen_at, "folds": folds}
    cross_validation_set["fingerprint"] = cross_validation_fingerprint(cross_validation_set)
    verify_cross_validation_set(cross_validation_set)
    return cross_validation_set


def fold_teaching(fold: Mapping[str, Any], *, plan, guidance_text: str) -> list[Any]:
    """The priming examples a fold teaches with: the teaching pool narrowed by the rule the live store is taught with (``story_quality_teach.bounded_teaching``)."""
    from .story_quality_teach import bounded_teaching

    return bounded_teaching(list(fold["teachingPool"]), plan=plan, guidance_text=guidance_text, largest_target=max((item["values"] for item in fold["items"]), key=lambda values: len(json.dumps(values, ensure_ascii=False))))


def pooled_decisions(cross_validation_set: Mapping[str, Any], *, plan, model, publication: str, guidance_text: str) -> list[dict[str, Any]]:
    """One row for each held-out Story: the person's label, what the decision said without teaching and with it (and how sure), and the Story's Section."""
    rows: list[dict[str, Any]] = []
    for fold in cross_validation_set["folds"]:
        teaching = fold_teaching(fold, plan=plan, guidance_text=guidance_text)
        outcomes: list[tuple[int, list[tuple[str, str]]]] = []
        confidences: list[tuple[int, list[tuple[str, str, float | None]]]] = []
        run_priming_proof(fold, plan=plan, priming_examples=teaching, model=model, label_schedule=[len(teaching)], publication=publication, outcome_sink=outcomes,
                          confidence_sink=confidences)
        without, taught = outcomes[0][1], (outcomes[-1][1] if len(outcomes) > 1 else None)
        for index, held in enumerate(fold["items"]):
            rows.append({"id": held["id"], "human": without[index][0], "without": without[index][1], "with": taught[index][1] if taught else None,
                         "confidence": confidences[-1][1][index][2] if taught else None})
    return rows


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def prove_story_type(story_type: str, rated: Sequence[RatedStory], *, plan, client, sections: Sequence[Mapping[str, Any]], model, proof_id: str, publication: str,
                     fold_count: int = DEFAULT_FOLD_COUNT, dry_run: bool = False, ran_at: str | None = None, model_identity: str | None = None,
                     guidelines: Any = None) -> dict[str, Any]:
    """The proof of one Story type: a report with the type's numbers, or the reason it is not yet provable, or (dry run) only that it is provable. ``model`` is the bare
    decision model; the proof puts the type's guidance in front of it exactly as a decision does."""
    from .story_quality_cyclotron import guidance_context

    ran_at = ran_at or _now()
    counts = label_counts(rated)
    reason = why_not_provable(counts)
    skeleton = {"storyType": story_type, "classifierId": classifier_id(story_type), "labelCounts": counts, "personRatedStories": len(rated)}
    if reason:
        verdict = {**skeleton, "status": "not-yet-provable", "reason": reason}
    elif dry_run:
        verdict = {**skeleton, "status": "provable", "reason": None}
    else:
        guidance = guidance_context(client, story_type, guidelines=guidelines)
        contextual = decision_model(model, client, story_type, guidelines=guidelines)
        items = proof_items(rated, sections, contextual)
        cross_validation_set = freeze_folds(items, plan=plan, proof_id=f"{proof_id}/{story_type}", fold_count=max(2, min(fold_count, len(rated) // 2)), frozen_at=ran_at)
        section_of_item = {item["id"]: item["section"] for item in items}
        rows = pooled_decisions(cross_validation_set, plan=plan, model=contextual, publication=publication, guidance_text=guidance["text"])
        for row in rows:
            row["section"] = section_of_item[row["id"]]
        taught = [row for row in rows if row["with"] is not None]
        verdict = {**skeleton, "status": "proven", "reason": None, "folds": len(cross_validation_set["folds"]), "heldOutFingerprint": cross_validation_set["fingerprint"],
                   "guidanceHash": guidance["contextHash"], "majorityAnswerRate": majority_answer_rate([row["human"] for row in rows]),
                   "withoutTeaching": metrics([(row["human"], row["without"]) for row in rows]),
                   "withTeaching": metrics([(row["human"], row["with"]) for row in taught]) if len(taught) == len(rows) else None,
                   "bySection": by_section(taught, "with") if len(taught) == len(rows) else None,
                   "sampleSizeCaveats": sample_size_caveats(len(rated)),
                   "calibration": ({"schema": QUALITY_CALIBRATION_SCHEMA, "arm": "withTeaching",
                                    "pairs": sorted([round(float(row["confidence"]), 6), row["human"] == row["with"]] for row in taught if row["confidence"] is not None)}
                                   if len(taught) == len(rows) else None)}
    return {"schema": QUALITY_PROOF_SCHEMA, "proofId": proof_id, "publication": publication, "storyType": story_type, "cyclotronId": plan.definition.id,
            "decisionModel": model_identity or getattr(model, "model_identity", None), "ranAt": ran_at, "dryRun": dry_run,
            "labels": {"source": "Stories a person rated three, four or five stars (and the comments people left on them); an agent's rating, a suggestion and a rating under three stars are never used",
                       "personRatedStories": len(rated)},
            "design": {"method": f"Up to {fold_count}-fold cross-validation: every person-rated Story of the type is held out exactly once and taught only by the ratings outside its own fold; "
                                 "folds are pooled.",
                       "conditions": {"freshStorePerFold": True, "rubric": "the site's quality rubric for the type in front of a neutral learned rubric", "optimizer": False, "reviewProgram": False},
                       "minimums": {"ratedStories": MINIMUM_RATED_STORIES, "storiesPerStarLevel": MINIMUM_STORIES_PER_STAR_LEVEL, "starLevels": MINIMUM_STAR_LEVELS},
                       "targetAgreement": TARGET_AGREEMENT},
            "result": verdict,
            "caveats": ["Every number is measured against what people rated, not against an independent truth.",
                        "A type with few ratings is reported as not yet provable instead of as a number.",
                        "The report holds aggregate numbers only: no Story text, no comment and no person's name."]}


def sample_size_caveats(rated_count: int) -> list[str]:
    caveats = [f"Agreement rests on {rated_count} person-rated Stories; one more agreeing answer moves it by about {round(100 / rated_count, 1)} percentage points."]
    if rated_count < SMALL_SAMPLE_RATED_STORIES:
        caveats.append(f"With fewer than {SMALL_SAMPLE_RATED_STORIES} rated Stories, treat agreement as a rough indication, not a measured accuracy.")
    return caveats


# --- the gate: a suggestion only where the proof earns it -------------------------------------------------------------------------------------------

NO_PROOF, STALE_PROOF, NOT_PROVABLE, NO_THRESHOLD = "no_proof", "stale_proof", "not_yet_provable", "no_threshold"


def quality_gate(report: Mapping[str, Any] | None, story_type: str, *, model_identity: str | None, guidance_hash: str, target: float = TARGET_AGREEMENT) -> dict[str, Any]:
    """The confidence from which a suggestion for this Story type may be made, learned from the held-out ratings of its proof, or ``{"threshold": None, "code", "reason"}``.

    Nothing is suggested without a proof that was run for this type, with this decision model and behind this guidance (the quality rubric, mission and policy as they are
    now): a proof of another rubric measured another decision."""
    if not report:
        return {"threshold": None, "code": NO_PROOF, "reason": f"no quality proof for {story_type} Stories: run `papyrus stories quality prove --type {story_type} --apply`"}
    if report.get("schema") != QUALITY_PROOF_SCHEMA or report.get("dryRun") or report.get("storyType") != story_type:
        return {"threshold": None, "code": NO_PROOF, "reason": f"the stored proof is not a {QUALITY_PROOF_SCHEMA} report that was run for {story_type} Stories"}
    result = report.get("result") or {}
    if result.get("status") != "proven":
        return {"threshold": None, "code": NOT_PROVABLE, "reason": result.get("reason") or f"the {story_type} proof measured nothing"}
    if model_identity and report.get("decisionModel") and report["decisionModel"] != model_identity:
        return {"threshold": None, "code": STALE_PROOF, "reason": f"the proof measured {report['decisionModel']}, but the decision uses {model_identity}; run the proof again"}
    if result.get("guidanceHash") != guidance_hash:
        return {"threshold": None, "code": STALE_PROOF,
                "reason": f"the quality rubric, mission or policy changed since the {story_type} proof ({report.get('proofId')}); run the proof again"}
    calibration = result.get("calibration") or {}
    if calibration.get("schema") != QUALITY_CALIBRATION_SCHEMA or not calibration.get("pairs"):
        return {"threshold": None, "code": NOT_PROVABLE, "reason": "the proof holds no held-out decisions to learn a confidence from"}
    learned = learn_threshold([(float(confidence), bool(agreed)) for confidence, agreed in calibration["pairs"]], target)
    if learned["threshold"] is None:
        return {**learned, "code": NO_THRESHOLD, "reason": f"the {story_type} decision does not agree with people at the target at any confidence: "
                                                           + learned["reason"].replace("editor votes on positive verdicts", "held-out person ratings")}
    return {**learned, "code": None, "heldOut": len(calibration["pairs"]), "proofId": report.get("proofId"), "decisionModel": report.get("decisionModel"), "targetAgreement": target}
