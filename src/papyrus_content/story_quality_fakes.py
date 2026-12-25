"""An in-memory site and a scripted decision model for the story quality specs and tests (PPY-d1e586). No network, no AWS.

``QualitySite`` is the guideline fake backend (``guidelines.fakes``) with what the quality cyclotron reads besides guidelines: the publication's mission and policy, the
published head partition with the Stories' ratings, a Story's conversation, and the Assignment a store's claim is held on. ``ScriptedModel`` stands where the decision model is
and answers from the words of the Story: it records the rubric each request carried, so a spec can check what stood in front of what was learned.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Iterator, Mapping

from .guidelines.fakes import FakeBackend, FakeFiles

SCRIPT = {"EXCEPTIONAL": "five", "STRONG": "four"}   # a word in a Story's text, and the label the scripted model gives it; every other Story is three


class QualitySite(FakeBackend):
    def __init__(self, *, publication: str = "example"):
        super().__init__(publication=publication)
        self.endpoint = "https://example.invalid/graphql"
        self.files = FakeFiles(self)
        for kind in ("mission", "policy"):
            self.items.append({"id": f"doctrine-{kind}", "lineageId": f"doctrine-{kind}", "slug": f"editorial-doctrine-{kind}", "type": "doctrine", "status": "private",
                               "versionState": "current", "versionNumber": 1, "body": [f"The publication's {kind}."], "tenantId": None})
        self.stories: list[dict[str, Any]] = []
        self.threads: dict[str, list[dict[str, Any]]] = {}      # a Story's lineage -> its conversation's messages
        self.assignments: dict[str, dict[str, Any]] = {}
        self.index_reads: list[tuple[str, str]] = []

    def iterate_newest_first(self, index_name: str, key_value: str, *, page_size: int = 50) -> Iterator[dict[str, Any]]:
        self.index_reads.append((index_name, key_value))
        yield from copy.deepcopy(self.stories)

    def list_by_index(self, index: str, key: str, **options: Any) -> list[dict]:
        if index == "messageThreadsByAnchor":
            lineage = key.removeprefix("item#")
            return [{"id": f"thread-{lineage}", "threadKind": "story_reporting"}] if lineage in self.threads else []
        if index == "messagesByThreadAndSequence":
            return copy.deepcopy(self.threads.get(key.removeprefix("thread-"), []))
        return super().list_by_index(index, key, **options)

    def get_record(self, model: str, record_id: str) -> dict | None:
        assert model == "Assignment", model
        return copy.deepcopy(self.assignments.get(record_id))

    def upsert(self, model: str, record: dict) -> None:
        assert model == "Assignment", model
        self.assignments[record["id"]] = copy.deepcopy(record)


class HeldLease:
    """The Assignment claim of a store, stood in for: it records that it was held and let go."""
    held: list[str] = []

    def __init__(self, client: Any, assignment_id: str, worker: str, **_: Any):
        self.assignment_id = assignment_id

    def acquire(self) -> None:
        HeldLease.held.append(f"acquire {self.assignment_id}")

    def release(self) -> None:
        HeldLease.held.append(f"release {self.assignment_id}")


class ScriptedModel:
    """A decision model that reads a Story's words: STRONG is four stars, EXCEPTIONAL five, anything else three. Sure of itself unless a Story says UNSURE."""
    model_identity = "scripted-quality"

    def __init__(self):
        self.calls = 0
        self.rubrics: list[str] = []
        self.targets: list[str] = []
        self.examples_seen: list[int] = []
        self.taught_when_deciding: list[tuple[str, tuple[str, ...]]] = []   # (the Story decided, the Stories it was taught with)

    async def classify_many(self, configs, target, training, **kwargs):
        from decision_flywheel.batched_classification import BatchedAnswers
        from decision_flywheel.models import DecisionResult

        self.calls += 1
        text = target.values["text"]
        label = next((candidate for word, candidate in SCRIPT.items() if word in text), "three")
        sure = 0.5 if "UNSURE" in text else 0.9
        answers = {}
        for classifier, config in configs.items():
            self.rubrics.append(config.rubric)
            self.targets.append(text)
            self.examples_seen.append(len(training.get(classifier, ())))
            self.taught_when_deciding.append((target.id, tuple(example.item.id for example in training.get(classifier, ()))))
            labels = list(config.task.labels)
            weights = {candidate: (sure if candidate == label else (1 - sure) / (len(labels) - 1)) for candidate in labels}
            answers[classifier] = {"decision": DecisionResult(label, weights)}
        return BatchedAnswers(answers, "scripted", {"input_tokens": 1000, "output_tokens": 10}, 1)


def story_row(lineage: str, story_type: str, *, stars: int | None = None, rated_by: str = "ada", rated_at: str = "2026-12-01T10:00:00Z", section: str | None = "news",
              title: str | None = None, body: str = "A plain report.", **extra: Any) -> dict[str, Any]:
    row = {"id": f"{lineage}-v1", "lineageId": lineage, "versionState": "current", "stage": "published", "status": "published", "type": story_type, "section": section,
           "title": title or f"Story {lineage}", "headline": title or f"Story {lineage}", "deck": "", "bodyMarkus": body, **extra}
    if stars is not None:
        row.update({"starRating": stars, "starRatedBy": rated_by, "starRatedAt": rated_at})
    return row


def note(content: str, *, author_kind: str = "staff", kind: str = "note", role: str = "user", at: str = "2026-12-01T09:00:00Z", number: int = 1) -> dict[str, Any]:
    return {"id": f"message-{number}", "messageKind": kind, "authorKind": author_kind, "role": role, "content": content, "status": "active", "createdAt": at, "sequenceNumber": number}


SECTIONS = [{"id": "news", "title": "News", "shortTitle": "News", "type": "canonical", "editorialMission": "Report what happened.", "editorialPolicy": "Name sources.",
             "assignmentGuidance": "Lead with the finding.", "killCriteria": "Reject a press release rewritten as news.", "enabled": True, "sortOrder": 1}]


def save_rubric(site: QualitySite, document: Mapping[str, Any], *, version: str = "none") -> None:
    from .guidelines import GuidelineStore
    from .guidelines.quality_rubric import KIND

    GuidelineStore(site, site.files).save(KIND, {"schemaVersion": 1, **document}, expected_current_version_id=version, actor="Ada Admin", reason="The rubric", now="2026-12-01T08:00:00Z")


def guidelines_of(site: QualitySite):
    from .guidelines import GuidelineStore

    return GuidelineStore(site, site.files)


def json_size(value: Any) -> int:
    return len(json.dumps(value))


WRITING_RULE = """---
id: https://example.org/id/plain
type: papyrus:Guideline
name: plain-claims
description: No hype words.
kind: writing
scope: publication
severity: error
avoid:
  - game-changing
maxLength: 400
---
Say what happened, plainly.
"""


def save_writing_guidelines(site: QualitySite, rule: str = WRITING_RULE, *, version: str = "none") -> None:
    guidelines_of(site).save("writing", None, files={"plain-claims/GUIDELINE.md": rule}, expected_current_version_id=version, actor="Ada Admin", reason="Rules", now="2026-12-01T08:00:00Z")
