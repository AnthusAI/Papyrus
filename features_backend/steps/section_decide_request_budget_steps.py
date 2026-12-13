"""Steps for section-decide-request-budget.feature: the Section decide path asks the engine for the selector alone."""
import tempfile
from pathlib import Path

from behave import given, then, when

SECTION_NAMES = ["security", "cloud", "policy", "research", "hardware", "robotics", "safety", "open", "legal", "culture"]
ENGINE_REQUEST_BYTES = 32000


def _tmp(context) -> Path:
    if not getattr(context, "section_budget_tmp", None):
        context.section_budget_tmp = Path(tempfile.mkdtemp(prefix="section-decide-budget-"))
    return context.section_budget_tmp


def _sections():
    from papyrus_content.site_sweep_test import section

    return [section(name, number + 1) for number, name in enumerate(SECTION_NAMES)]


def _budget_model():
    """A scripted model that composes the engine's own combined request, as every real decision model does, so an over-budget request refuses here too."""
    import json

    from decision_flywheel.batched_classification import BatchedAnswers, batch_request
    from decision_flywheel.models import DecisionResult
    from papyrus_content.site_sweep_test import SectionModel

    class BudgetModel(SectionModel):
        request_sizes: list = []

        async def classify_many(self, configs, target, training, **kwargs):
            request, _identities = batch_request(configs, target, training)
            BudgetModel.request_sizes.append(len(json.dumps(request, ensure_ascii=False).encode()))
            BudgetModel.classifiers.append(sorted(configs))
            return await super().classify_many(configs, target, training, **kwargs)

        classifiers: list = []

    BudgetModel.request_sizes, BudgetModel.classifiers = [], []
    return BudgetModel()


@given("a site with ten Sections whose people placed {count:d} References")
def step_site(context, count):
    from features_backend.steps.cyclotron_relevance_sweep_steps import SweepClient, reference
    from papyrus_content.site_sweep_test import curate_into_section, prepared

    context.steering = prepared(_tmp(context))
    rows = [reference(f"reference-{index:03d}", f"A {SECTION_NAMES[index % 10]} article about {SECTION_NAMES[index % 10]} number {index}, "
                      + "with the longer text a real source carries. " * 8, "accepted") for index in range(count)]
    rows.append(reference("reference-pending", "A safety notice from a lab", "pending"))
    context.client = SweepClient({"Reference": rows})
    for index, row in enumerate(rows[:count]):
        curate_into_section(context.client, row, section_id=SECTION_NAMES[index % 10], actor_kind="human",
                            at=f"2026-01-01T{index // 3600:02d}:{index // 60 % 60:02d}:{index % 60:02d}Z")


@when("the site cyclotron is taught and a pending Reference is decided")
def step_decide(context):
    from papyrus_content.site_sweep_test import sweep

    context.model = _budget_model()
    context.result = sweep(context.steering, context.client, _tmp(context), model=context.model, sections=_sections())


@then("the Reference is decided with no warning")
def step_decided(context):
    assert context.result.warnings == [], context.result.warnings
    assert context.result.decided == 1


@then("every request the model received was within the engine's request budget")
def step_within_budget(context):
    sizes = type(context.model).request_sizes
    assert sizes and max(sizes) <= ENGINE_REQUEST_BYTES, sizes


@then("the cyclotron decided with the Section selector alone")
def step_selector_alone(context):
    asked = type(context.model).classifiers
    assert asked and all(len(classifiers) == 1 and classifiers[0].startswith("section-selector-") for classifiers in asked), asked


@when("the Section plan for deciding and the Section plan for proving the selector are built")
def step_plans(context):
    from papyrus_content.site_cyclotron import build_site_cyclotron, plan_for_one_classifier

    sections = _sections()
    context.deciding = build_site_cyclotron(context.steering, sections)
    every_classifier = build_site_cyclotron(context.steering, sections, include_fit=True)
    context.proving_fit = every_classifier
    selector = next(spec.id for spec in every_classifier.definition.classifiers if spec.id.startswith("section-selector-"))
    context.proving_selector = plan_for_one_classifier(every_classifier, selector)


@then("both hold the Section selector alone with the same rubric")
def step_same_shape(context):
    assert [spec.id for spec in context.deciding.definition.classifiers] == [spec.id for spec in context.proving_selector.definition.classifiers]
    assert context.deciding.definition.classifiers == context.proving_selector.definition.classifiers
    assert context.deciding.seed_rubrics == context.proving_selector.seed_rubrics
    assert len(context.deciding.definition.classifiers) == 1


@then("the plan for proving the fit classifiers holds a binary classifier per Section, each proved in a request of its own")
def step_fit(context):
    from papyrus_content.site_cyclotron import plan_for_one_classifier

    fits = [spec for spec in context.proving_fit.definition.classifiers if spec.id.startswith("section-fit-")]
    assert len(fits) == 10
    assert all(len(plan_for_one_classifier(context.proving_fit, spec.id).definition.classifiers) == 1 for spec in fits)
