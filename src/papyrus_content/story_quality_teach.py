"""Teaching a Story type's quality cyclotron from the star ratings people gave (PPY-d1e586), and opening its store.

The store of a type is one cyclotron with one classifier (``story_quality_cyclotron.py``). It is kept as a snapshot in the site's own bucket, and opened here the way the
site cyclotron's is (``site_sweep.opened_site_cyclotron``): restored when this worker has no copy, held under an Assignment claim while it is written, and saved back.

A person's rating teaches in one of two ways, both idempotent:

* a Story the cyclotron had already decided (the agent suggested for it, then a person rated it) is **reviewed**: the rating is the label of that decision, with the
  comments people left as its explanation, so the optimizer learns from the disagreement or the agreement itself;
* a Story it never decided is a **priming example**, a labelled Story with the comments beside it. The engine bounds how many a classifier may have and how large a
  request may be, so the examples are chosen by one rule that the proof uses too (``bounded_teaching``): every star level represented, newest rating first.

Only person ratings reach here (``story_quality_cyclotron.person_rated_stories``): an agent's rating and a suggestion never teach.
"""
from __future__ import annotations

import asyncio
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from .editorial_model_context import effective_rubric
from .section_teaching_selection import request_fits_engine_budget, select_bounded_teaching
from .story_quality_cyclotron import RatedStory, section_of, snapshot_uri, story_values

TEACHING_AUTHOR = "papyrus: quality teaching"
ASSIGNMENT_TYPE = "cyclotron.quality"
#: What bounds the decisions of one open store is the run's own deadline and the site's budget, never a count: the engine wants a positive number of requests to authorize.
UNBOUNDED_REQUESTS = 2**31 - 1


def labeled(example: Mapping[str, Any]):
    """A proof or teaching item (a dict with its label, compact values and the comments people left) as a priming example."""
    from decision_flywheel import Item, LabeledItem

    note = str(example.get("explanation") or "").strip()
    return LabeledItem(Item(example["id"], example["compact"]), example["label"], "trusted", {"human_feedback": note} if note else {})


def bounded_teaching(pool: Sequence[Mapping[str, Any]], *, plan, guidance_text: str, largest_target: Mapping[str, Any]) -> list[Any]:
    """The priming examples a type is taught with: the shared bounded selection (``section_teaching_selection``), stratified by star level and newest rating first, within
    the engine's count bound and the longest run that still makes a request the engine accepts for this classifier behind its guidance."""
    if not pool:
        return []
    specification = plan.definition.classifiers[0]
    fits_request = request_fits_engine_budget(specification, effective_rubric(specification.id, plan.seed_rubrics[specification.id], guidance_text), largest_target)
    chosen = select_bounded_teaching(list(pool), section=lambda item: item["label"], chosen_at=lambda item: item["reviewedAt"], identity=lambda item: item["id"],
                                     fits=lambda prefix: fits_request([labeled(item) for item in prefix]))
    return [labeled(item) for item in chosen]


def ensure_quality_assignment(client: Any, cyclotron: str, now: str) -> str:
    """The Assignment whose claim is the one writer of a type's store (the cyclotron's lease)."""
    from .ids import safe_id

    assignment_id = f"assignment-{safe_id(ASSIGNMENT_TYPE)}-{safe_id(cyclotron)}"
    if client.get_record("Assignment", assignment_id) is None:
        queue_key = f"{ASSIGNMENT_TYPE}#{cyclotron}"
        client.upsert("Assignment", {"id": assignment_id, "assignmentTypeKey": ASSIGNMENT_TYPE, "queueKey": queue_key, "queueStatusKey": f"{queue_key}#open", "status": "open",
                                     "priority": 50, "title": f"Story quality cyclotron ({cyclotron})",
                                     "brief": "Suggest stars for published Stories and teach the Story quality cyclotron from the ratings people give.",
                                     "createdBy": "papyrus-cyclotron", "createdAt": now, "updatedAt": now, "newsroomFeedKey": "assignments"})
    return assignment_id


@contextmanager
def opened_quality_store(plan, *, client: Any, snapshots: Any, model, optimizer, worker: str, now: Callable[[], str], scratch: bool, max_requests: int = UNBOUNDED_REQUESTS) -> Iterator[Any]:
    """Open a type's cyclotron for one pass.

    The writing pass (``scratch=False``) holds the Assignment claim, restores the store from the bucket when this worker has none, and saves it back after. A pass that
    only decides without being allowed to write (``scratch=True``) opens a throwaway copy of the store: it can decide, and nothing it does is kept anywhere."""
    from decision_flywheel import Cyclotron

    from .relevance_sweep import SNAPSHOT_NAME, AssignmentClaimLease, _HeldLease

    local = Path(plan.local_path)
    uri = snapshot_uri(plan.s3_prefix) if plan.s3_prefix else None
    lease = None
    scratch_directory = tempfile.TemporaryDirectory() if scratch else None
    try:
        if scratch:
            store = Path(scratch_directory.name) / "store"
            if (local / "cyclotron.sqlite3").exists():
                shutil.copytree(local, store)
            elif snapshots and uri:
                archive = Path(scratch_directory.name) / SNAPSHOT_NAME
                if snapshots.download(uri, archive):
                    Cyclotron.restore(archive, store, lease=_HeldLease())
        else:
            store = local
            lease = AssignmentClaimLease(client, ensure_quality_assignment(client, plan.definition.id, now()), worker)
            lease.acquire()
            if snapshots and uri and not (local / "cyclotron.sqlite3").exists():
                with tempfile.TemporaryDirectory() as restore_scratch:
                    archive = Path(restore_scratch) / SNAPSHOT_NAME
                    if snapshots.download(uri, archive):
                        Cyclotron.restore(archive, local, lease=_HeldLease())
        cyclotron = Cyclotron.open(store, plan.definition, model, None if scratch else optimizer, lease=_HeldLease(), max_requests=max_requests,
                                   review_program=plan.review_program, seed_rubrics=dict(plan.seed_rubrics))
        try:
            yield cyclotron
            if not scratch and snapshots and uri:
                with tempfile.TemporaryDirectory() as upload_scratch:
                    archive = Path(upload_scratch) / SNAPSHOT_NAME
                    cyclotron.snapshot(archive)
                    snapshots.upload(archive, uri)
        finally:
            cyclotron.close()
    finally:
        if lease is not None:
            lease.release()
        if scratch_directory is not None:
            scratch_directory.cleanup()


def latest_decisions(cyclotron) -> dict[str, tuple[str, str]]:
    """The store's newest decision of each item that is not superseded: ``{item id: (decision id, state)}``. Read from the store itself, never from the site's tables."""
    found: dict[str, tuple[str, str]] = {}
    for row in cyclotron.decision_log():
        if row["state"] != "superseded":
            found[row["decision"]["itemId"]] = (row["decision"]["decisionId"], row["state"])
    return found


def teach(cyclotron, plan, rated: Sequence[RatedStory], *, sections: Sequence[Mapping[str, Any]], guidance_text: str) -> dict[str, Any]:
    """Teach one type's open store from the person ratings of its Stories. Returns ``{reviewed, primed, retracted, warnings}``. Teaching the same ratings again changes nothing."""
    classifier = plan.definition.classifiers[0].id
    warnings: list[str] = []
    decided = latest_decisions(cyclotron)
    reviewed = primed = retracted = 0
    undecided = []
    for story in rated:
        if story.lineage not in decided:
            undecided.append(story)
            continue
        decision_id, _state = decided[story.lineage]
        try:
            asyncio.run(cyclotron.review(decision_id, story.label, explanation=story.comment or None, reviewer=story.rated_by, review_id=f"rating-{story.lineage}-{story.rated_at}"))
        except ValueError as error:
            warnings.append(f"{story.lineage}: {error}")
            continue
        reviewed += 1
    examples = {}
    for story in undecided:
        section = section_of(sections, story.section)
        examples[story.lineage] = {"id": story.lineage, "label": story.label, "compact": story_values(story.row, section, deciding=False), "reviewedAt": story.rated_at,
                                   "explanation": story.comment, "by": story.rated_by, "target": story_values(story.row, section, deciding=True)}
    largest = max((example["target"] for example in examples.values()), key=lambda values: len(str(values)), default={})
    selected = bounded_teaching(list(examples.values()), plan=plan, guidance_text=guidance_text, largest_target=largest)
    selected_by_id = {example.item.id: example for example in selected}
    held = {row.item.id: row for row in cyclotron.priming_examples.get(classifier, [])}
    stale = [identifier for identifier, row in held.items() if identifier not in selected_by_id or row.label != selected_by_id[identifier].label or row.item.values != selected_by_id[identifier].item.values
             or dict(row.context or {}) != dict(selected_by_id[identifier].context or {})]
    if stale:
        asyncio.run(cyclotron.retract_priming_examples({classifier: stale}, retracted_by=f"{TEACHING_AUTHOR}: outside the bounded teaching selection or changed"))
        retracted = len(stale)
        held = {identifier: row for identifier, row in held.items() if identifier not in stale}
    for identifier, example in selected_by_id.items():
        if identifier in held:
            continue
        try:
            outcome = asyncio.run(cyclotron.add_priming_examples({classifier: [example]}, added_by=examples[identifier]["by"] or TEACHING_AUTHOR))
        except ValueError as error:
            warnings.append(f"{identifier}: {error}")
            continue
        primed += 1 if outcome["added"] else 0
    return {"reviewed": reviewed, "primed": primed, "retracted": retracted, "warnings": warnings}
