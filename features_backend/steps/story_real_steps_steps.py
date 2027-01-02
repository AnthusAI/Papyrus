"""A Story a run makes from a finding closes direction, research and outline by their records (features_backend/stories/story-real-steps.feature).
The backend is the in-memory fake, with the three things the Assignment and packet writes ask of a real one stubbed (attachment bodies, the newsroom
summary and the reference links by Reference)."""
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
from papyrus_content import assignments, assignments_workflow, model_attachments, newsroom_process as process, records, story_real_steps as steps  # noqa: E402
from papyrus_content.story_reporting import save_story_version  # noqa: E402

LINEAGE = "story-1"
NOW = "2026-12-12T09:00:00Z"
OPINION = "https://ttab.example/opinion.pdf"
ACTOR = "Ruling analyst"


class Backend(FakeAuthoringClient):
    def __init__(self, rows):
        super().__init__({"Item": rows, "Assignment": [], "Reference": [{"id": "ref-1", "lineageId": "ref-1", "versionNumber": 1, "versionState": "current"}]})
        self.relations = []

    def update_newsroom_summary(self, *args, **kwargs):
        return None

    def list_semantic_relations_by_object_state(self, state):
        return [relation for relation in self.relations if relation.get("objectState") == state]


def story_row():
    return {"id": f"{LINEAGE}-v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "type": "article", "slug": "board", "section": None,
            "status": "draft", "stage": "reporting", "headline": "Board refuses", "title": "Board refuses", "aliases": [],
            "metadata": json.dumps({"frontMatterYaml": 'title: "Board refuses"'}), "bodyMarkus": "First.", "createdAt": NOW, "updatedAt": NOW,
            "versionCreatedAt": "2026-12-12T09:01:00Z"}


def use_backend(context):
    context.backend = Backend([story_row()])
    bodies = {}

    def upload(client, expected, body):
        bodies[expected["id"]] = body if isinstance(body, bytes) else str(body).encode("utf-8")
        client._table("ModelAttachment")[expected["id"]] = dict(expected, status="active")

    download = lambda client, entry, **_: bodies[entry["id"]]  # noqa: E731
    # The readers import the function by name, so each of them is patched where it is used.
    stack = [patch.object(records, "upload_attachment_body", upload), patch.object(model_attachments, "download_attachment_buffer", download),
             patch.object(assignments, "download_attachment_buffer", download), patch.object(assignments_workflow, "download_attachment_buffer", download)]
    for patcher in stack:
        patcher.start()
        context.add_cleanup(patcher.stop)
    context.refusal = None


def assessed(context) -> dict:
    facts = process.story_facts(context.backend, LINEAGE, read_check_run=lambda item: None)
    return {row["key"]: row["state"] for row in process.assess(facts)["steps"]}


@given('a ruling Story at the "reporting" stage made from a Board decision')
def story(context):
    use_backend(context)


@then('the Story\'s "{key}" step is "{state}"')
def step_is(context, key, state):
    assert assessed(context)[key] == state, assessed(context)


@then("none of those three steps is marked not applicable")
def none_not_applicable(context):
    states = assessed(context)
    assert "not_applicable" not in (states["direction"], states["research"], states["outline"])


@given("the run opened the Story's Assignment")
@when('the run opens the Story\'s Assignment with the direction "{direction}"')
def opens(context, direction="Analyze the Board's decision in the opinion"):
    try:
        context.assignment = steps.open_assignment(context.backend, LINEAGE, direction=direction, actor=ACTOR, corpus_key="distinctive")["assignmentId"]
    except ValueError as error:
        context.refusal = str(error)


@when("the run opens the Story's Assignment with the direction \"\"")
def opens_blank(context):
    opens(context, "")


@when('the run records its research from the opinion "{url}"')
def research(context, url):
    steps.record_research(context.backend, context.assignment, summary="The Board affirmed the refusal.", sources=[{"url": url, "title": "Opinion"}], actor=ACTOR)


@when("the run records research with no source")
def research_without_source(context):
    try:
        steps.record_research(context.backend, context.assignment, summary="Found something.", sources=[], actor=ACTOR)
    except ValueError as error:
        context.refusal = str(error)


@when("the run saves the outline and then the draft")
def outline_then_draft(context):
    steps.save_outline(context.backend, LINEAGE, body_markus="- the rule\n- its limits", reason="Outline", actor=ACTOR)
    save_story_version(context.backend, LINEAGE, front_matter_yaml='title: "Board refuses"', body_markus="The draft.", actor=ACTOR, change_reason="Draft")


@then("the Assignment is refused saying it needs its direction")
def refused_direction(context):
    assert context.refusal and "needs its direction" in context.refusal


@then("the research is refused saying it needs a source")
def refused_source(context):
    assert context.refusal and "at least one source" in context.refusal


@given("the opinion is a Reference the Story cites")
def cites(context):
    context.backend.relations.append({"id": "rel-1", "predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": LINEAGE, "objectState": "reference#ref-1#current",
                                      "metadata": json.dumps({"role": "cited"})})


@then("the stories citing that Reference are the Story and nothing else")
def citing(context):
    assert [row["storyLineageId"] for row in steps.stories_citing_source(context.backend, "ref-1")] == [LINEAGE]


@then("the stories citing an opinion nobody has used are none")
def not_citing(context):
    assert steps.stories_citing_source(context.backend, "ref-unused") == []
