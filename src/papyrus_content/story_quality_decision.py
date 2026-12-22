"""The rating agent's star suggestion, decided by the site's quality cyclotron for the Story's type (PPY-d1e586).

``QualityDecider`` is what the rating agent's ``Services.judge`` is. For a Story it opens the type's store (restored from the site's bucket; a type nobody has taught yet starts
from the guidance alone), decides the Story once, with its Section's guidance (the cyclotron keeps and never repeats the decision of an unchanged Story), and **always suggests**.
Beside the stars it carries the type's track record from its proof, in words an editor reads (``story_quality_proof.track_record``): "agreed with your ratings 7 of 10 times so
far", or "no track record yet" when no proof measured the type (Ryan, 2026-12-13). The proof measures; it never decides whether a suggestion is made.

A rung that does not let the agent write opens a throwaway copy of the store and keeps nothing; a rung that does holds the store's Assignment claim and saves the store back to the
bucket when the run ends, so a Story decided today can be reviewed by the person's rating tomorrow (``story_quality_teach.teach``). A type is opened once for the run and only when
a Story of that type is met, so nothing here grows with the number of types a site has or of ratings it holds.
"""
from __future__ import annotations

import json
import os
import tempfile
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .agent_definitions.definition import core_definition
from .ids import safe_id
from .rating_agent import RESPONSIBILITY, ModelFailed, NoSuggestion
from .run_async import run_to_end
from .story_quality_cyclotron import STARS_BY_LABEL, decision_model, guidance_context, proof_uri, quality_plan, section_of, story_item
from .story_quality_proof import track_record

NOT_A_TYPE, TAUGHT_FROM_RATING = "no_story_type", "taught_from_a_rating"


def read_proof(snapshots: Any, location: str) -> dict[str, Any] | None:
    """The type's proof from the site's bucket, or None when it has none."""
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "proof.json"
        if not snapshots.download(location, path):
            return None
        return json.loads(path.read_text(encoding="utf-8"))


def store_proof(snapshots: Any, location: str, report: Mapping[str, Any]) -> str:
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "proof.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        snapshots.upload(path, location)
    return location


class UsageReportingModel:
    """The decision model with each request's tokens reported to the run (``model_usage``), so the run record counts what the decisions cost."""

    def __init__(self, model: Any, *, tier: str = "bulk"):
        self.model, self.tier = model, tier

    @property
    def model_identity(self) -> str:
        return self.model.model_identity

    async def classify_many(self, configurations, target, training, **kwargs):
        from . import model_usage

        answers = await self.model.classify_many(configurations, target, training, **kwargs)
        used = answers.usage or {}
        model_usage.record({"agent": "rate_items", "tier": self.tier, "model": answers.model or self.model_identity, "provider": "jev", "promptTokens": int(used.get("input_tokens") or 0),
                            "completionTokens": int(used.get("output_tokens") or 0), "cachedTokens": int(used.get("cached_input_tokens") or 0)})
        return answers


@dataclass
class QualityServices:
    """Everything the decision reaches outside itself for. A test replaces each one; nothing reaches the network from inside this module otherwise."""
    client: Any
    tenant_id: str
    bucket: str
    snapshots: Any
    sections: Callable[[], Sequence[Mapping[str, Any]]]
    scratch: str
    may_write: bool = False
    model: Any = None          # the bare decision model; None means the engine's configured one, from the environment
    worker: str = "rate-agent"
    now: Callable[[], str] | None = None
    guidelines: Any = None     # the guideline store the quality rubric is read from; None means the site's own


@dataclass
class TypeState:
    cyclotron: Any
    model: Any
    classifier: str
    record: Mapping[str, Any]


class QualityDecider:
    """Decides stars for Stories one at a time, opening each type's store the first time a Story of that type is met and keeping it open until ``close``."""

    def __init__(self, services: QualityServices):
        self.services = services
        self.stack = ExitStack()
        self.types: dict[str, TypeState] = {}
        self.sections: Sequence[Mapping[str, Any]] | None = None

    def __call__(self, row: dict[str, Any], _guidelines: str = "") -> dict[str, Any]:
        return self.judge(row)

    def close(self) -> None:
        self.stack.close()

    def judge(self, row: Mapping[str, Any]) -> dict[str, Any]:
        story_type = str(row.get("type") or "")
        if not story_type:
            raise NoSuggestion(NOT_A_TYPE, "The Story has no type, and the suggestion is made for a Story type.")
        state = self.types.get(story_type)
        if state is None:
            state = self.types[story_type] = self._open(story_type)
        if self.sections is None:
            self.sections = list(self.services.sections())
        section = section_of(self.sections, row.get("section"))
        lineage = str(row.get("lineageId") or row.get("id"))
        if any(example.item.id == lineage for example in state.cyclotron.priming_examples.get(state.classifier, ())):
            raise NoSuggestion(TAUGHT_FROM_RATING, f"The {story_type} cyclotron was taught from a rating of this Story that has since been cleared: run `papyrus stories quality teach --type {story_type}` "
                                                  "so it forgets it.")
        try:
            decision = run_to_end(state.cyclotron.decide(state.model.prepare(story_item(row, section, deciding=True))))
        except (RuntimeError, ValueError, OSError) as error:
            raise ModelFailed("model_failed") from error
        result = decision.results[state.classifier]
        if result.label not in STARS_BY_LABEL:
            raise ModelFailed("model_answer_invalid")
        return {"stars": STARS_BY_LABEL[result.label], "reason": self._reason(story_type, section, result.label, result.confidence, state.record), "trackRecord": dict(state.record)}

    @staticmethod
    def _reason(story_type: str, section: Mapping[str, Any] | None, label: str, confidence: float | None, record: Mapping[str, Any]) -> str:
        where = f", read with the guidelines of the Section {section.get('title') or section.get('id')}" if section else ""
        sure = f", {confidence:.0%} sure" if confidence is not None else ""
        return f"{STARS_BY_LABEL[label]} stars from the quality decision for {story_type} Stories{where}{sure}; {record['text']}."

    def _open(self, story_type: str) -> TypeState:
        from .relevance_cyclotron import decision_model_from_environment, decision_model_identity
        
        services = self.services
        plan = quality_plan(tenant_id=services.tenant_id, bucket=services.bucket, story_type=story_type, local_path=os.path.join(services.scratch, safe_id(story_type)), optimizer=False)
        base = services.model if services.model is not None else decision_model_from_environment(plan)
        identity = getattr(base, "model_identity", None) if services.model is not None else decision_model_identity(plan)
        record = track_record(read_proof(services.snapshots, proof_uri(plan.s3_prefix)), story_type, model_identity=identity,
                              guidance_hash=guidance_context(services.client, story_type, guidelines=services.guidelines)["contextHash"])
        contextual = decision_model(UsageReportingModel(base, tier=core_definition(RESPONSIBILITY)["tier"]), services.client, story_type, guidelines=services.guidelines)
        contextual.verify_context()
        from .story_quality_teach import opened_quality_store

        cyclotron = self.stack.enter_context(opened_quality_store(plan, client=services.client, snapshots=services.snapshots, model=contextual, optimizer=None, worker=services.worker,
                                                                  now=services.now or _now, scratch=not services.may_write))
        return TypeState(cyclotron, contextual, plan.definition.classifiers[0].id, record)


def _now() -> str:
    from .section_on_accept import now_text

    return now_text()
