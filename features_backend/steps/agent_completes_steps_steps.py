"""An agent closes the checklist steps it did (features_backend/stories/agent-completes-checklist-steps.feature). In-memory backend."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content import story_checklist as checklist  # noqa: E402
from papyrus_content.story_checklist import ChecklistError  # noqa: E402
from papyrus_newsroom import tactus_tools  # noqa: E402

LINEAGE = "story-1"
NOW = "2026-12-12T09:00:00Z"


def story_row():
    return {"id": f"{LINEAGE}-v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "type": "article", "slug": "b", "section": None,
            "status": "draft", "stage": "copywriting", "headline": "Board refuses", "title": "Board refuses", "aliases": [],
            "metadata": json.dumps({"frontMatterYaml": 'title: "Board refuses"'}), "bodyMarkus": "A short body.", "createdAt": NOW, "updatedAt": NOW, "versionCreatedAt": NOW}


@given("a Story in copywriting with its checklist open")
def story(context):
    context.backend = FakeAuthoringClient({"Item": [story_row()]})
    for step in ("concepts", "review_search", "review_people", "fact_check"):
        checklist._write(context.backend, checklist._apply(checklist._new_row(LINEAGE, step), "open", checklist.TEMPLATE_ACTOR, NOW, story_version=1), supersede=False)
    patcher = patch("papyrus_content.graphql_authoring.create_authoring_client", lambda: (context.backend, None))
    patcher.start()
    context.add_cleanup(patcher.stop)
    # The concepts step's rule (a tag that shows on a published page) has its own scenarios; here an agent only closes the step by name.
    rule = patch("papyrus_content.story_checklist._concepts_rules", lambda _client, _lineage, _key, _state, evidence: evidence)
    rule.start()
    context.add_cleanup(rule.stop)
    context.refusal = None


@when('the agent "{agent}" completes the step "{step}" with the note "{note}"')
def completes(context, agent, step, note):
    try:
        context.result = tactus_tools.papyrus_complete_story_step(LINEAGE, step, note, agent)
    except ChecklistError as error:
        context.refusal = str(error)


@when('the agent "{agent}" completes the step "{step}" with the note ""')
def completes_blank(context, agent, step):
    completes(context, agent, step, "")


def row(context, step):
    return next(item for item in checklist.read_steps(context.backend, LINEAGE) if item["stepKey"] == step)


@then('the step "{step}" is done and was closed by the agent "{agent}"')
def closed_by_agent(context, step, agent):
    item = row(context, step)
    assert context.refusal is None, context.refusal
    assert item["state"] == "done" and item["history"][-1]["actorKind"] == "agent" and item["history"][-1]["actorLabel"] == agent, item


@then('the step "{step}" is still open')
def still_open(context, step):
    assert row(context, step)["state"] == "open"


@then("the change is refused saying it needs a short findings note")
def needs_note(context):
    assert context.refusal and "findings note" in context.refusal, context.refusal


@then("the change is refused saying it needs a person's recorded instruction")
def needs_person(context):
    assert context.refusal and "person's recorded instruction" in context.refusal, context.refusal


@then("the change is refused saying it cannot be marked done by hand")
def not_by_hand(context):
    assert context.refusal and "cannot be marked done by hand" in context.refusal, context.refusal


@when("the agent runs the lens checks")
def lenses(context):
    context.lenses = tactus_tools.papyrus_check_story_lenses(LINEAGE)


@then("the lens findings are returned with their counts and problems")
def lens_result(context):
    result = context.lenses
    assert result["story"] == LINEAGE and isinstance(result["findings"], list) and result["findings"] and isinstance(result["counts"], dict) and isinstance(result["problems"], list), result
