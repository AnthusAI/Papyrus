"""Steps for the Section neighbours (features_backend/references/section-neighbours.feature).

The site's vector index is a small in-memory one (papyrus_content/reference_neighbours_test.py), its References are rows in the same fake data client the section agent
uses, and the decision model is the scripted one, which here also remembers the text it was asked about.
"""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.reference_auto_section_steps import accepted, row  # noqa: E402
from features_backend.steps.section_on_accept_steps import _site  # noqa: E402
from papyrus_content.reference_neighbours import agreement_with_editors, section_neighbours  # noqa: E402
from papyrus_content.reference_neighbours_test import Index  # noqa: E402

TITLES = {"alpha#security": "Security", "alpha#music": "Music", "alpha#art": "Art"}


def _index(context) -> Index:
    if not getattr(context, "neighbour_index", None):
        context.neighbour_index = Index({}, {})
        site = _site(context)
        site.model.texts = []
        original = site.model.classify_many

        async def remembering(configs, target, training, **kwargs):
            site.model.texts.append(target.values["text"])
            return await original(configs, target, training, **kwargs)

        site.model.classify_many = remembering
        site.neighbours = lambda reference: section_neighbours(site.client, context.neighbour_index, reference)
        original_services = site.services

        def services():
            built = original_services()
            built.neighbours = site.neighbours
            return built

        site.services = services
    return context.neighbour_index


def _file_neighbours(context, target: str, filings: list[tuple[str, str]], *, start: int = 0) -> None:
    """Neighbours of ``target`` at growing distance: each is an accepted Reference filed in a Section by the given kind of actor, with a vector."""
    index, site = _index(context), _site(context)
    for number, (section_id, kind) in enumerate(filings, start=start):
        lineage = f"{target}-n{number}"
        site.client.upsert("Reference", {**accepted(lineage, f"A neighbour {number}"), "curationSectionId": section_id, "curationSectionActorKind": kind})
        index.vectors[lineage], index.status[lineage] = [1.0, 0.02 * (number + 1)], "accepted"


@given('the ten closest editor-filed References of "{target}" are {counts}')
def step_ten(context, target, counts):
    filings = []
    for part in counts.replace(" and ", ",").split(","):
        number, section_id = part.strip().split(" in ")
        filings += [(section_id.strip('"'), "human")] * int(number)
    _file_neighbours(context, target, filings)


@given('the closest References of "{target}" were all filed by the machine in "{machine}", and ten farther ones by editors in "{editors}"')
def step_machine_neighbours(context, target, machine, editors):
    _file_neighbours(context, target, [(machine, "cyclotron")] * 5 + [(machine, "agent")] * 5 + [(editors, "human")] * 10)


@given('only {count:d} editor-filed References are among the nearest of "{target}"')
def step_few(context, count, target):
    _file_neighbours(context, target, [("alpha#security", "human")] * count + [("alpha#music", "cyclotron")] * 20)


@given('Reference "{lineage}" titled "{title}" was accepted with no section and has a vector')
def step_with_vector(context, lineage, title):
    index, site = _index(context), _site(context)
    site.client.upsert("Reference", accepted(lineage, title))
    index.vectors[lineage], index.status[lineage] = [1.0, 0.0], "accepted"


@given('Reference "{lineage}" titled "{title}" was accepted with no section and has no vector')
def step_without_vector(context, lineage, title):
    _index(context)
    _site(context).client.upsert("Reference", accepted(lineage, title))


@then('the section reason of "{lineage}" says "{text}"')
def step_reason(context, lineage, text):
    reason = row(_site(context).client, lineage).get("curationSectionReason") or ""
    assert text in reason, reason


@then('the selector was told "{text}" about "{lineage}"')
def step_told(context, text, lineage):
    assert any(text in told for told in _site(context).model.texts), _site(context).model.texts


@then('the section agent detail says "{text}"')
def step_run_says(context, text):
    assert text in _site(context).last["detail"], _site(context).last["detail"]


@given('editors filed References "p1" to "p10" in "{section_id}" and the ten closest to each are the other editor-filed ones')
def step_placed(context, section_id):
    index, site = _index(context), _site(context)
    context.placed = []
    for number in range(1, 12):
        lineage = f"p{number}"
        site.client.upsert("Reference", {**accepted(lineage, f"Placed {number}"), "curationSectionId": section_id, "curationSectionActorKind": "human"})
        index.vectors[lineage], index.status[lineage] = [1.0, 0.02 * number], "accepted"
        if number <= 10:
            context.placed.append((site.client.tables["Reference"][f"{lineage}-v1"], section_id))


@when("the neighbour agreement of the placed References is measured")
def step_measure(context):
    site = _site(context)
    context.agreement = agreement_with_editors([(site.neighbours(reference), section_id) for reference, section_id in context.placed])


@then("the measured agreement is {agreed:d} of {n:d} overall and {above:d} of {above_n:d} at or above the 70% cut")
def step_agreement(context, agreed, n, above, above_n):
    report = context.agreement
    assert (report["overall"]["agreed"], report["overall"]["n"]) == (agreed, n), report
    assert (report["atOrAboveCut"]["agreed"], report["atOrAboveCut"]["n"]) == (above, above_n), report
