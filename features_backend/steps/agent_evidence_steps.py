"""Promotion evidence and the rating agent's agreement (features_backend/agents/promotion-evidence.feature and rating-agreement.feature).

The operation (``agents_evidence``, ``papyrus procedures evidence show``), the evidence and agreement code, the agent policy and its version history are the real code. What is stood in for
is the site's two indexes the evidence reads, the review requests by state and the Stories by lineage; every read of them is recorded, and any other read fails.
The policy steps (a site where an agent was set to a rung, set-rung, a wake) are those of agent_set_rung_steps.py.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from behave import given, then, when

STEPS = Path(__file__).resolve().parent
if str(STEPS) not in sys.path:
    sys.path.insert(0, str(STEPS))

import agent_set_rung_steps as rungs  # noqa: E402,F401  (the policy steps these features share)
from agent_set_rung_steps import Client, TENANT  # noqa: E402
from papyrus_content import review_requests  # noqa: E402
from papyrus_content import agent_poke_in_handlers  # noqa: E402
from papyrus_content.agent_definitions import definition as agent_definition, release as agent_release  # noqa: E402
from papyrus_content.images.handlers import ImageOperationError  # noqa: E402

INDEXES = ("reviewRequestsByState", "itemsByLineageAndVersion")
AFTER_RUNG, BEFORE_RUNG = "2026-11-18T09:00:00Z", "2026-11-16T09:00:00Z"   # the policy's first version is saved at 2026-11-17T00:00:00Z
RATED_AT = "2026-11-18T10:00:00Z"
DAY_REVIEW = "rr-ratings-2026-11-18"


class IndexClient(Client):
    """The site as the evidence reads it: two indexes, each read recorded. A get, a list or a query of anything else fails the scenario."""

    def __init__(self, api, reviews, items):
        super().__init__(api)
        self.reviews, self.items, self.reads = reviews, items, []

    def graphql(self, query, variables=None):
        raise AssertionError(f"the evidence made a request that is not an index read: {query[:60]}")

    def list_by_index(self, index, key, **_):
        self.reads.append(index)
        assert index in INDEXES, f"the evidence read {index}"
        if index == "reviewRequestsByState":
            return [dict(row) for row in self.reviews.values() if row["reviewStateKey"] == key]
        return [dict(row) for row in self.items.get(key, [])]

    def get_record(self, model, record_id):
        raise AssertionError(f"the evidence read one {model} by key")

    def list_records(self, model, **_):
        raise AssertionError(f"the evidence listed the whole {model} table")


def _site(context):
    if not hasattr(context, "evidence_reviews"):
        context.evidence_reviews, context.evidence_items, context.evidence_count = {}, {}, 0
    return context


def _next(context):
    _site(context).evidence_count += 1
    return context.evidence_count


def _review_row(review_id, state, raised_by, *, links=(), answer=None, updated_at=AFTER_RUNG):
    return {"id": review_id, "state": state, "reviewStateKey": review_requests.review_state_key(state), "mode": "soft_review", "reason": "A review",
            "raisedBy": raised_by, "raisedAt": updated_at, "updatedAt": updated_at, "subject": json.dumps({"type": "batch", "id": review_id}),
            "links": json.dumps(list(links)), "answer": json.dumps(answer) if answer else None}


def _raise_reviews(context, agent, count, decision, at=AFTER_RUNG):
    for _ in range(count):
        number = _next(context)
        review_id = f"rr-{agent}-{number}"
        if decision == "timed_out":
            row = _review_row(review_id, "timed_out", f"agent:{agent}", updated_at=at)
        else:
            row = _review_row(review_id, "answered", f"agent:{agent}", answer={"decision": decision, "by": "ed", "at": at}, updated_at=at)
        context.evidence_reviews[review_id] = row


for _pattern, _decision in (("people approved", "approve"), ("people rejected", "reject"), ("people answered with feedback", "feedback"), ("timed out", "timed_out")):
    def _make(decision):
        def step(context, agent, count):
            _raise_reviews(_site(context), agent, count, decision)
        return step

    given('the agent "{agent}" raised {count:d} reviews that %s' % _pattern)(_make(_decision))
    given('the agent "{agent}" raised {count:d} review that %s' % _pattern)(_make(_decision))


@given('the agent "{agent}" raised {count:d} reviews that people rejected, answered before the rung began')
def rejected_before(context, agent, count):
    _raise_reviews(_site(context), agent, count, "reject", BEFORE_RUNG)


def _add_stories(context, count, section, suggested, rated, *, by="agent:rate", suggested_at=AFTER_RUNG, story_type=None):
    _site(context)
    review = context.evidence_reviews.get(DAY_REVIEW)
    if review is None:
        review = context.evidence_reviews[DAY_REVIEW] = _review_row(DAY_REVIEW, "open", "agent:rate")
    links = json.loads(review["links"])
    for _ in range(count):
        number = _next(context)
        lineage = f"story-{number}"
        row = {"id": f"item-{number}", "lineageId": lineage, "versionState": "current", "versionNumber": 1, "versionCreatedAt": suggested_at, "section": section,
               "starSuggestion": suggested, "starSuggestedBy": by, "starSuggestedAt": suggested_at, "starSuggestionRun": "run-1"}
        if story_type is not None:
            row["type"] = story_type
        if rated is not None:
            row.update({"starRating": rated, "starRatedAt": RATED_AT, "starRatedBy": "ed"})
        context.evidence_items[lineage] = [row]
        links.append({"type": "story", "id": lineage, "label": f"Story {number}"})
    review["links"] = json.dumps(links)


@given('{count:d} Stories in "{section}" suggested {suggested:d} stars that people rated {rated:d} stars')
@given('{count:d} Story in "{section}" suggested {suggested:d} stars that people rated {rated:d} stars')
def rated_stories(context, count, section, suggested, rated):
    _add_stories(context, count, section, suggested, rated)


@given('{count:d} "{story_type}" Stories in "{section}" suggested {suggested:d} stars that people rated {rated:d} stars')
def typed_rated_stories(context, count, story_type, section, suggested, rated):
    _add_stories(context, count, section, suggested, rated, story_type=story_type)


@given('{count:d} Stories in "{section}" suggested {suggested:d} stars that nobody has rated')
def unrated_stories(context, count, section, suggested):
    _add_stories(context, count, section, suggested, None)


@given('{count:d} Stories in "{section}" suggested {suggested:d} stars by another agent that people rated {rated:d} stars')
def other_agent_stories(context, count, section, suggested, rated):
    _add_stories(context, count, section, suggested, rated, by="agent:announce")


@given('{count:d} Stories in "{section}" suggested {suggested:d} stars that people rated {rated:d} stars, suggested before the rung began')
def earlier_stories(context, count, section, suggested, rated):
    _add_stories(context, count, section, suggested, rated, suggested_at=BEFORE_RUNG)


@given("a review of the agent links a Story that has no record")
def gone_story(context):
    _site(context)
    review = context.evidence_reviews.setdefault(DAY_REVIEW, _review_row(DAY_REVIEW, "open", "agent:rate"))
    review["links"] = json.dumps([*json.loads(review["links"]), {"type": "story", "id": "story-gone", "label": "Gone"}])


def _ask(context, agent, **extra):
    _site(context)
    context.index_client = IndexClient(context.api, context.evidence_reviews, context.evidence_items)
    definitions = agent_release.load(None, agent_definition.CORE_DIRECTORY)
    try:
        context.result = agent_poke_in_handlers.evidence_of(context.index_client, context.store, TENANT, definitions, {"id": agent, **extra})
        context.refusal = None
    except ImageOperationError as error:
        context.result, context.refusal = None, error


@when('an admin asks for the evidence on "{agent}"')
def ask(context, agent):
    _ask(context, agent)


@when('an admin asks for the evidence on "{agent}" over every rung')
def ask_all(context, agent):
    _ask(context, agent, allRungs=True)


def _result(context):
    assert context.refusal is None, context.refusal
    return context.result


@then("the evidence counts {accepted:d} accepted, {changed:d} changed and {rejected:d} rejected")
def counts(context, accepted, changed, rejected):
    result = _result(context)
    assert (result["accepted"], result["changed"], result["rejected"]) == (accepted, changed, rejected), result


def _agreement(context, agreed, decided, agreement=None):
    agreement = agreement or _result(context)["agreement"]
    assert (agreement["agreed"], agreement["decided"]) == (agreed, decided), agreement
    return agreement


@then("the agreement is {agreed:d} of {decided:d}")
def agreement_is(context, agreed, decided):
    _agreement(context, agreed, decided)


@then("the agreement is {agreed:d} of {decided:d} with a lower bound at or above the target of 90%")
def lower_meets(context, agreed, decided):
    assert _agreement(context, agreed, decided)["lower"] >= 0.9 == _result(context)["target"]


@then("the agreement is {agreed:d} of {decided:d} with a lower bound under the target of 90%")
def lower_under(context, agreed, decided):
    assert _agreement(context, agreed, decided)["lower"] < 0.9 == _result(context)["target"]


@then("the agreement is {agreed:d} of {decided:d} with an upper bound under the target of 90%")
def upper_under(context, agreed, decided):
    assert _agreement(context, agreed, decided)["upper"] < 0.9 == _result(context)["target"]


@then("the evidence says the agent is ready to promote")
def ready(context):
    result = _result(context)
    assert result["readyToPromote"] and result["agreement"]["verdict"] == "ready to promote", result


@then("the evidence does not say the agent is ready to promote")
def not_ready(context):
    assert not _result(context)["readyToPromote"]


@then("the evidence says there is too little evidence")
def little(context):
    assert _result(context)["agreement"]["verdict"] == "too little evidence", _result(context)


@then("the evidence says the agent is below target")
def below(context):
    assert _result(context)["agreement"]["verdict"] == "below target", _result(context)


@then("the evidence says there are no decisions yet")
def none_yet(context):
    result = _result(context)
    assert result["agreement"]["verdict"] == "no decisions yet" and result["decided"] == 0 and not result["readyToPromote"], result


@then("every read was a read of an index")
def index_reads(context):
    _result(context)
    assert context.index_client.reads and set(context.index_client.reads) <= set(INDEXES), context.index_client.reads


@then('the site\'s policy is still version {version:d} and "{agent}" is still at "{rung}"')
def policy_unchanged(context, version, agent, rung):
    state = context.store.read(TENANT)
    assert state.version == version and state.document["agents"][agent]["rung"] == rung, state


@then("the evidence is refused naming the agents there are")
def refused(context):
    assert context.refusal is not None and context.refusal.code == "not_found", context.refusal
    assert "poet is not an agent registered on this site" in context.refusal.message and "announce" in context.refusal.message, context.refusal.message


def _ratings(context):
    return _result(context)["ratings"]


@then("the rating report shows {kept:d} kept, {raised:d} raised, {lowered:d} lowered and {made_five:d} made five")
def directions(context, kept, raised, lowered, made_five):
    ratings = _ratings(context)
    assert (ratings["kept"], ratings["raised"], ratings["lowered"], ratings["made_five"]) == (kept, raised, lowered, made_five), ratings


@then("the rating agreement is {agreed:d} of {decided:d}")
def rating_agreement_is(context, agreed, decided):
    _agreement(context, agreed, decided, _ratings(context)["agreement"])


@then('in the section "{section}" the rating agreement is {agreed:d} of {decided:d}')
def section_agreement(context, section, agreed, decided):
    _agreement(context, agreed, decided, _ratings(context)["bySection"][section]["agreement"])


@then('for the Story type "{story_type}" the rating agreement is {agreed:d} of {decided:d}')
def type_agreement(context, story_type, agreed, decided):
    _agreement(context, agreed, decided, _ratings(context)["byType"][story_type]["agreement"])


@then('in the section "{section}" the upper bound is under the target of 90%')
def section_upper(context, section):
    assert _ratings(context)["bySection"][section]["agreement"]["upper"] < 0.9


@then("{count:d} suggestions are pending")
def pending(context, count):
    assert _ratings(context)["pending"] == count, _ratings(context)


@then("{count:d} linked Story is reported as gone")
def gone(context, count):
    assert _ratings(context)["gone"] == count, _ratings(context)


@then('"{name}" is an operation of the table that only reads')
def only_reads(context, name):
    from papyrus_content.images.operations import operation

    found = operation(name)
    assert found is not None and found.effect == "read", found


@then('"{command}" is among the commands the hosted tools offer')
def hosted_offers(context, command):
    from papyrus_content.hosted_commands import hosted_commands

    offered = hosted_commands({}, tenant=None, single_publication=True)
    assert command.removeprefix("papyrus ") in offered, sorted(offered)


@then('"{command}" is not a command of the site')
def not_a_command(context, command):
    from papyrus_content.command_registry import GRAMMAR

    assert command.removeprefix("papyrus ") not in {verb.words for verb in GRAMMAR}, command
