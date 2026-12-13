"""Steps for section-proof-priming-bound.feature: the shared rule that bounds what primes a Section classifier, in the proof and in teaching."""
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

from papyrus_content import section_proof
from papyrus_content.section_teaching_selection import ENGINE_PRIMING_BOUND, select_bounded_teaching


def _tmp(context) -> Path:
    if not getattr(context, "section_bound_tmp", None):
        context.section_bound_tmp = Path(tempfile.mkdtemp(prefix="section-proof-bound-"))
    return context.section_bound_tmp


@given("a site whose people placed {security:d} References in Security and {cloud:d} in Cloud")
def step_proof_site(context, security, cloud):
    from papyrus_content.section_proof_test import build_client
    from papyrus_content.site_sweep_test import prepared

    context.steering = prepared(_tmp(context))
    context.client = build_client([f"security advisory {index}" for index in range(security)], [f"cloud notice {index}" for index in range(cloud)])


@when("the Section selector is proved with five folds")
def step_prove(context):
    from papyrus_content.section_proof_test import prove

    context.primed_folds = []
    real = section_proof.run_priming_proof

    def recording(fold, **options):
        context.primed_folds.append((len(fold["teachingPool"]), {example.label for example in options["priming_examples"]}, len(options["priming_examples"])))
        return real(fold, **options)

    with mock.patch.object(section_proof, "run_priming_proof", recording):
        context.report, _model = prove(context.client, context.steering, selector_only=True, fold_count=5)


@then("the proof ends proven with {count:d} held-out decisions")
def step_proven(context, count):
    assert context.report["selector"]["status"] == "proven", context.report["selector"]
    assert context.report["selector"]["withTeaching"]["decided"] == count


@then("every fold's teaching pool is larger than the engine's priming bound")
def step_pool_larger(context):
    assert len(context.primed_folds) == 5
    assert all(pool > ENGINE_PRIMING_BOUND for pool, _labels, _count in context.primed_folds), context.primed_folds


@then("every fold is primed with at least one and at most 200 choices, from both Sections")
def step_fold_bounded(context):
    for _pool, labels, count in context.primed_folds:
        assert 0 < count <= ENGINE_PRIMING_BOUND, context.primed_folds
        assert labels == {"security", "cloud"}, context.primed_folds


@given("{big:d} placed choices in one Section, {small:d} in another and one old choice in a third")
def step_choices(context, big, small):
    context.choices = ([(f"a{index:03d}", "a", f"2026-01-{1 + index % 28:02d}T00:00:00Z") for index in range(big)]
                       + [(f"b{index:03d}", "b", "2026-02-01T00:00:00Z") for index in range(small)]
                       + [("c000", "c", "2020-01-01T00:00:00Z")])


def _choose(choices):
    return select_bounded_teaching(choices, section=lambda choice: choice[1], chosen_at=lambda choice: choice[2], identity=lambda choice: choice[0])


@when("the shared rule chooses what primes a classifier")
def step_choose(context):
    context.selected = _choose(context.choices)


@then("exactly {count:d} are chosen")
def step_count(context, count):
    assert len(context.selected) == count


@then("all three Sections are represented")
def step_all_sections(context):
    assert {choice[1] for choice in context.selected} == {"a", "b", "c"}


@then("the smaller Section keeps all its choices and the largest keeps its newest")
def step_newest(context):
    in_b = [choice for choice in context.selected if choice[1] == "b"]
    in_a = [choice for choice in context.selected if choice[1] == "a"]
    assert len(in_b) == 30
    newest = sorted((choice for choice in context.choices if choice[1] == "a"), key=lambda choice: (choice[2], choice[0]), reverse=True)[:len(in_a)]
    assert set(in_a) == set(newest)


@then("choosing again from the same choices in another order gives the same 200")
def step_deterministic(context):
    assert _choose(list(reversed(context.choices))) == context.selected


@given("a site whose people placed {count:d} References in Security and Cloud")
def step_teach_site(context, count):
    from features_backend.steps.cyclotron_relevance_sweep_steps import SweepClient, reference
    from papyrus_content.site_sweep_test import curate_into_section, prepared

    context.steering = prepared(_tmp(context))
    rows = [reference(f"reference-{index:03d}", f"A {'security' if index % 3 else 'cloud'} article {index}", "accepted") for index in range(count)]
    context.client = SweepClient({"Reference": rows})
    for index, row in enumerate(rows):
        curate_into_section(context.client, row, section_id="security" if index % 3 else "cloud", actor_kind="human",
                            at=f"2026-01-01T00:{index // 60:02d}:{index % 60:02d}Z")


@when("the site cyclotron is taught")
def step_teach(context):
    from decision_flywheel import Cyclotron
    from papyrus_content.site_cyclotron import build_site_cyclotron
    from papyrus_content.site_sweep_test import SECTIONS, SectionModel, sweep

    context.result = sweep(context.steering, context.client, _tmp(context))
    plan = build_site_cyclotron(context.steering, SECTIONS)
    with Cyclotron.open(plan.local_path, plan.definition, SectionModel(), review_program=plan.review_program) as cyclotron:
        context.primed = {classifier: {row.item.id for row in rows} for classifier, rows in cyclotron.priming_examples.items()}


@then("no warning says priming is bounded")
def step_no_warning(context):
    assert not any("bounded" in warning for warning in context.result.warnings), context.result.warnings


@then("every classifier is primed with the same choices, within the engine's bound, from both Sections")
def step_same_choices(context):
    sets = list(context.primed.values())
    assert sets and all(chosen == sets[0] for chosen in sets)
    assert 0 < len(sets[0]) <= ENGINE_PRIMING_BOUND
    assert {int(identity.split("-")[1]) % 3 == 0 for identity in sets[0]} == {True, False}
