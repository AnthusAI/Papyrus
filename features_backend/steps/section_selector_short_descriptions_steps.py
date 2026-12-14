"""Steps for section-selector-short-descriptions.feature: the selector's rubric is the short Section descriptions, in the proof, teaching and decide alike."""
import asyncio
import tempfile
from pathlib import Path

from behave import given, then, when

from papyrus_content.editorial_context import build_context
from papyrus_content.editorial_model_context import ContextualDecisionModel, effective_rubric
from papyrus_content.section_teaching_selection import ENGINE_REQUEST_BYTES
from papyrus_content.site_cyclotron import (build_site_cyclotron, section_selector_classifier_id, selector_seed_rubric,
                                            short_section_description)

SECTION_IDS = [f"section-{number:02d}" for number in range(10)]
LONG_SENTENCE = "Cover everything that matters about this beat with care, evidence and a plain voice for working readers across the industry"


def _tmp(context) -> Path:
    if not getattr(context, "selector_tmp", None):
        context.selector_tmp = Path(tempfile.mkdtemp(prefix="selector-short-"))
    return context.selector_tmp


def _section(section_id, order):
    return {"id": section_id, "title": section_id.replace("-", " ").title(), "shortTitle": section_id, "type": "canonical",
            "editorialMission": f"{LONG_SENTENCE}, {section_id}. " + " ".join(f"Second sentence {n} of the long mission." for n in range(8)),
            "editorialPolicy": "Policy. " * 150, "assignmentGuidance": "Assignment guidance. " * 100, "killCriteria": "Kill criteria. " * 40,
            "enabled": True, "sortOrder": order}


@given("a ten-Section site whose editorial guidance is long and whose people placed {count:d} References")
def step_site(context, count):
    from features_backend.steps.cyclotron_relevance_sweep_steps import SweepClient, reference
    from papyrus_content import site_sweep_test
    from papyrus_content.site_sweep_test import curate_into_section, prepared

    context.sections = [_section(section_id, order) for order, section_id in enumerate(SECTION_IDS)]
    context.steering = prepared(_tmp(context))
    rows = [reference(f"reference-{index:03d}", f"A {SECTION_IDS[index % 10]} article {index} " + "with a long descriptive title " * 4, "accepted")
            for index in range(count)]
    context.client = SweepClient({"Reference": rows})
    for index, row in enumerate(rows):
        curate_into_section(context.client, row, section_id=SECTION_IDS[index % 10], actor_kind="human",
                            at=f"2026-01-01T{index // 3600:02d}:{index // 60 % 60:02d}:{index % 60:02d}Z")
    context.site_sweep_test = site_sweep_test


@when("the ten-Section site cyclotron is taught")
def step_teach(context):
    from decision_flywheel import Cyclotron

    context.result = context.site_sweep_test.sweep(context.steering, context.client, _tmp(context), sections=context.sections)
    context.plan = build_site_cyclotron(context.steering, context.sections)
    with Cyclotron.open(context.plan.local_path, context.plan.definition, context.site_sweep_test.SectionModel(),
                        review_program=context.plan.review_program) as cyclotron:
        context.primed = {classifier: list(rows) for classifier, rows in cyclotron.priming_examples.items()}


class _Recorder:
    model_identity = "recorder"

    async def classify_many(self, configurations, target, training, **kwargs):
        self.configurations, self.target, self.training = configurations, target, training


@when("the selector's decision request is built exactly as decide builds it")
def step_decide_request(context):
    from decision_flywheel import Item
    from decision_flywheel.batched_classification import batch_request
    from decision_flywheel.classifier_config import ClassifierConfig

    selector = section_selector_classifier_id(SECTION_IDS)
    guidance = build_context({"key": "example"}, {"sectionId": None, "sectionIds": SECTION_IDS},
                             [{"scope": "section", "kind": "policy", "source": "section-row", "text": section["editorialPolicy"] + section["assignmentGuidance"] + section["killCriteria"]}
                              for section in context.sections], mode="cloud")
    recorder = _Recorder()
    model = ContextualDecisionModel(recorder, lambda: {selector: guidance})
    examples = context.primed[selector]
    specification = next(spec for spec in context.plan.definition.classifiers if spec.id == selector)
    config = ClassifierConfig(specification.task, rubric=context.plan.seed_rubrics[selector], example_ids=tuple(row.item.id for row in examples))
    target = model.prepare(Item("target", {"text": "A long candidate source " * 120}))
    asyncio.run(model.classify_many({selector: config}, target, {selector: examples}))
    context.selector, context.examples, context.guidance_bytes = selector, examples, len(guidance["text"])
    context.sent_rubric = recorder.configurations[selector].rubric
    context.request = batch_request(recorder.configurations, recorder.target, recorder.training, max_request_bytes=ENGINE_REQUEST_BYTES)


@then("the request is within the engine's byte budget")
def step_within_budget(context):
    assert context.guidance_bytes > 15000, context.guidance_bytes
    assert len(str(context.request).encode("utf-8")) <= ENGINE_REQUEST_BYTES


@then("the request is primed with more than {count:d} examples from several Sections")
def step_primed(context, count):
    assert len(context.examples) > count, len(context.examples)
    assert len({row.label for row in context.examples}) > 3


@then("the request carries no editorial guidance beyond the short Section descriptions")
def step_no_guidance(context):
    assert context.sent_rubric == selector_seed_rubric(context.sections)
    assert "Kill criteria" not in context.sent_rubric and "Assignment guidance" not in context.sent_rubric


@then("the proof's measured rubric is the rubric the request carries")
def step_same_rubric(context):
    assert effective_rubric(context.selector, context.plan.seed_rubrics[context.selector]) == context.sent_rubric


@given("a Section whose mission runs to several long sentences")
def step_long_mission(context):
    context.sections = [_section("section-00", 0)]


@when("the Section is described for the selector")
def step_describe(context):
    context.description = short_section_description(context.sections[0])


@then("the description starts with the title and holds only the first sentence, cut within 200 characters")
def step_description(context):
    assert context.description.startswith("Section 00. Cover everything")
    assert "Second sentence" not in context.description
    assert len(context.description) <= len("Section 00. ") + 203
