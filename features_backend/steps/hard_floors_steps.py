"""The hard floors at every rung (features_backend/agents/hard-floors.feature).

The gate, the floors, the announce review chooser and the announce intake are the real code. A site's policy is the real store over fakes (the steps of
agent_policy_steps.py and operation_gate_steps.py: ``a site where ... is at ...``, ``an agent run of ...``); the Story is the facts the announce intake reads.
"""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

STEPS = Path(__file__).resolve().parent
if str(STEPS) not in sys.path:
    sys.path.insert(0, str(STEPS))

import agent_policy_steps  # noqa: E402,F401  (the policy steps these features share)
import operation_gate_steps  # noqa: E402,F401
from agent_policy_steps import ADMIN, TENANT  # noqa: E402,F401
from papyrus_content.agent_gate import floors  # noqa: E402
from papyrus_content.announcements import intake, review_policy  # noqa: E402
from papyrus_content.announcements.eligibility import StoryFacts  # noqa: E402
from papyrus_content.images.operations import OPERATIONS  # noqa: E402

FEATURES = STEPS.parent


def _ask(context, name, **extra):
    context.floor_answer = context.run.ask(name, **extra)


@when('the agent asks the gate for "{name}"')
def ask(context, name):
    _ask(context, name)


@when('the agent asks the gate whether "{name}" may go with {stars:d} stars')
def ask_with_stars(context, name, stars):
    _ask(context, name, arguments={"stars": stars})


@when('the agent asks the gate whether "{name}" may go with doubt of "{kind}"')
def ask_with_doubt(context, name, kind):
    _ask(context, name, doubts=[floors.Doubt(kind, f"a {kind.replace('_', ' ')} is recorded against it")])


@when('the agent asks the gate whether "{name}" may go with no doubt')
def ask_without_doubt(context, name):
    _ask(context, name)


@then('the gate\'s answer is "{word}"')
def answer_is(context, word):
    assert context.floor_answer.answer == word, context.floor_answer


@then('the gate\'s reason says "{text}"')
def gate_says_floor(context, text):
    assert text in context.floor_answer.reason, context.floor_answer.reason


# --- the announce review ------------------------------------------------------------------------------------------------------------------------

RUNG_APPROVAL = {"prepare": "hard", "publish_soft": "soft", "publish_auto": "none"}


@given('an announce policy at "{rung}"')
def announce_policy(context, rung):
    agent_policy_steps._fresh(context)
    context.policy.set_rung(TENANT, ADMIN, "announce", rung, reason="Seed")
    context.announce_state = context.policy.read(TENANT)


@when("the Delivery's review is chosen for a Story with an unresolved error-level finding")
def choose_with_doubt(context):
    doubts = floors.story_doubts([{"severity": "error", "status": "violation"}])
    context.review = review_policy.choose(context.announce_state, channel="x", kind="story_published", doubts=doubts)


@when("the Delivery's review is chosen for a Story with no doubt")
def choose_without_doubt(context):
    context.review = review_policy.choose(context.announce_state, channel="x", kind="story_published")


@then('the Delivery is prepared under "{approval}" review')
def prepared_under(context, approval):
    assert context.review.approval == approval, context.review


@then("the review says it was raised because of doubt")
def raised_for_doubt(context):
    assert context.review.doubt and "error level finding" in context.review.doubt.replace("-", " "), context.review
    assert "raised to hard review because of doubt" in context.review.policy, context.review.policy


# --- findings ----------------------------------------------------------------------------------------------------------------------------------


@when('the stored findings of a version are "{findings}"')
def stored_findings(context, findings):
    rows = [] if findings == "none" else [dict(zip(("severity", "status"), item.strip().split())) for item in findings.split(",")]
    context.doubts = floors.story_doubts(rows)


@then('there are {count:d} doubts of kind "{kind}"')
def doubts_of_kind(context, count, kind):
    assert len([doubt for doubt in context.doubts if doubt.kind == kind]) == count, context.doubts


# --- the three-star floor and the machine five ------------------------------------------------------------------------------------------------------


@when('the Story is announced with {stars:d} stars given by "{by}"')
def announce_with_stars(context, stars, by):
    story = StoryFacts(lineage_id="story-1", item_id="story-1-v1", version_number=1, story_type="article", section=None, published=True, retired=False, stars=stars,
                       title="Story", dek="", summary="", body="", path="/story-1", rated_by="" if by == "nobody" else by)
    # The floors are checked before any Delivery is planned: with a floor held the announcements and the stamps are never touched.
    context.intake = intake.announce_story(None, context.announce_state, None, [story], dedupe_key="story-published:story-1", kind="story_published", targets=[], require_reviewed_source=False,
                                           created_by="announce", trigger="published")


@then('nothing is announced because "{why}"')
def nothing_announced(context, why):
    assert not context.intake.announced and [held.code for held in context.intake.held] == [why], context.intake.held


# --- the operation table -----------------------------------------------------------------------------------------------------------------------


@then("no operation of the table is about writing a Message")
def no_message_operation(context):
    named = [item.name for item in OPERATIONS if "message" in item.name]
    assert not named, named


DECISIONS = ("accept", "reject", "decide", "merge", "rename", "adopt", "rate", "rating")


@then("no operation an agent may call accepts, rejects, decides, merges, renames, adopts or rates")
def no_decision_operation(context):
    allowed = [item.name for item in OPERATIONS if item.agent_allowed and item.effect != "read" and any(word in item.name.split("_") for word in DECISIONS)]
    assert allowed == ["ratings_suggest", "ratings_suggestions_review"] or set(allowed) <= {"ratings_suggest", "ratings_suggestions_review"}, allowed


@then("every floor names feature files that exist")
def floors_have_proof(context):
    missing = [f"{floor.id}: {path}" for floor in floors.FLOORS for path in floor.proof if not (FEATURES / path).is_file()]
    assert not missing and all(floor.proof for floor in floors.FLOORS), missing
