"""Hashtags for X announcements (features_backend/announcements/announcement-hashtags.feature): the concept reader over an in-memory client, and the draft with a stand-in model."""
from __future__ import annotations

import json
import re

from behave import given, then, when

from papyrus_content.announcements import drafting, hashtags, post
from papyrus_content.announcements.eligibility import StoryFacts
TAGGED_WITH = "tagged_with"


class ConceptClient:
    """list_by_index and get_records_by_id over a handful of tagged concepts."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.relations: list[dict] = []

    def tag(self, story: str, name: str, *, status: str = "accepted", used_by: int = 1) -> None:
        lineage = f"node-{name}"
        self.nodes[lineage] = {"id": lineage, "lineageId": lineage, "nodeKey": f"concept--{name}", "status": status}
        for number in range(used_by):
            subject = story if number == 0 else f"other-{name}-{number}"
            self.relations.append({"id": f"{subject}-{name}", "predicate": TAGGED_WITH, "subjectKind": "item", "subjectLineageId": subject, "objectKind": "semanticNode",
                                   "objectId": lineage, "objectLineageId": lineage})

    def list_by_index(self, index: str, key: str, **options):
        if index == "semanticRelationsBySubjectState":
            lineage = key.split("#")[1]
            return [row for row in self.relations if row["subjectLineageId"] == lineage]
        if index == "semanticRelationsByObjectState":
            lineage = key.split("#")[1]
            return [row for row in self.relations if row["objectLineageId"] == lineage]
        return []

    def get_records_by_id(self, model: str, ids: list[str]) -> dict[str, dict]:
        return {identifier: self.nodes[identifier] for identifier in ids if identifier in self.nodes}


def _words(text: str) -> list[str]:
    return re.findall(r'"([^"]+)"', text)


@given('a Story "{story}" tagged with the accepted concepts "{first}" used by {first_uses:d} Stories and "{second}" used by {second_uses:d} Stories')
def _two_concepts(context, story, first, first_uses, second, second_uses):
    context.concepts = ConceptClient()
    context.concepts.tag(story, first, used_by=first_uses)
    context.concepts.tag(story, second, used_by=second_uses)


@given('a Story "{story}" tagged with the accepted concept "{name}" used by {uses:d} Stories')
def _one_concept(context, story, name, uses):
    context.concepts = ConceptClient()
    context.concepts.tag(story, name, used_by=uses)


@given('"{story}" is also tagged with the concept "{name}" that is only suggested')
def _suggested(context, story, name):
    context.concepts.tag(story, name, status="suggested")


@when('the hashtags of "{story}" are read')
def _read(context, story):
    context.read_hashtags = hashtags.story_hashtags(context.concepts, story)


@then("the hashtags are {expected}")
def _hashtags_are(context, expected):
    assert context.read_hashtags == _words(expected), context.read_hashtags


STORY = StoryFacts(lineage_id="story-1", item_id="story-1-v1", version_number=1, story_type="article", section=None, published=True, retired=False, stars=4,
                   title="Reporters learn to direct machines", dek="", summary="Newsrooms are learning what programmers learned.", body="", path="/story-1", rated_by="ellie")


def _judge(claim, cited, info=None):
    return {"verdict": "supported", "quotes": [" ".join(cited.values()).split("\n")[0]], "explanation": "", "attribution_lost": False, "claim_is_only_about_source_limits": False}


class Counts:
    """A stand-in for the count of a hashtag's posts on X: what it says, what it was asked, and why it cannot answer when it cannot."""

    def __init__(self) -> None:
        self.says: dict[str, int] = {}
        self.asked: list[str] = []
        self.refusal: str | None = None

    def __call__(self, query: str) -> int:
        self.asked.append(query)
        if self.refusal:
            raise RuntimeError(self.refusal)
        return self.says.get(query, 0)


def _counts(context) -> Counts:
    if getattr(context, "counts", None) is None:
        context.counts = Counts()
    return context.counts


def _ensure(context) -> None:
    context.offered = getattr(context, "offered", [])
    context.counts = getattr(context, "counts", None)
    context.wired = getattr(context, "wired", False)


@given("X counts hashtags")
def _x_counts(context):
    _ensure(context)
    context.wired = True
    _counts(context)


@given("X is not wired")
def _x_not_wired(context):
    _ensure(context)
    context.wired = False


@given('X cannot count hashtags because "{reason}"')
def _x_cannot(context, reason):
    _x_counts(context)
    context.counts.refusal = reason


@given('X says "{tag}" had {posts:d} posts in the last 7 days')
def _x_says(context, tag, posts):
    _counts(context).says[tag] = posts


@given("the Story's concepts are {tags}")
def _concepts(context, tags):
    _ensure(context)
    context.offered = _words(tags)


def _activity(context):
    return context.counts if getattr(context, "wired", False) else None


@when("the draft proposes the hashtags {tags}")
def _proposes(context, tags):
    _draft(context, _words(tags))


@when('the draft puts "{tag}" in its text')
def _tag_in_text(context, tag):
    _draft(context, [], text=f"Newsrooms are learning what programmers learned. {tag}")


@when("words that leave no room are drafted and the hashtags {tags} are proposed")
def _proposes_without_room(context, tags):
    _draft(context, _words(tags), text="Newsrooms are learning what programmers learned. " + "x" * (drafting.DRAFT_WEIGHT - 51))


def _draft(context, proposed, text="Newsrooms are learning what programmers learned."):
    _ensure(context)
    seen = {}

    def llm(system, user, schema):
        seen["system"], seen["user"] = system, user
        return {"text": text, "hashtags": proposed}

    context.model_saw = seen
    context.draft = drafting.draft_announcement(STORY, "https://example.test/story-1", guidelines="Voice: plain.", llm=llm, judge=getattr(context, "judge", _judge),
                                                hashtags=context.offered, activity=_activity(context))


@then('the post text ends with "{ending}"')
def _ends(context, ending):
    assert context.draft.text.endswith(ending), context.draft.text


@then('the post text does not contain "{words}"')
def _lacks(context, words):
    assert words not in context.draft.text, context.draft.text


@then("the post text has no hashtag")
def _no_tag(context):
    assert "#" not in context.draft.text, context.draft.text


@then("every check passes")
def _all_pass(context):
    assert context.draft.passed, context.draft.failures


@then('the check "{name}" fails saying "{words}"')
def _fails(context, name, words):
    check = next(check for check in context.draft.checks if check["name"] == name)
    assert not check["passed"] and any(words in problem for problem in check["problems"]), check


@then("the model was told to return no hashtags")
def _told_none(context):
    assert "Return an empty `hashtags` list" in context.model_saw["system"], context.model_saw["system"]


@then("the checks have no hashtags check")
def _no_check(context):
    assert all(check["name"] != "hashtags" for check in context.draft.checks), context.draft.checks


@then("X was asked to count {number:d} hashtags")
def _asked(context, number):
    assert len(context.counts.asked) == number, context.counts.asked


@then('the hashtags check records the candidates "{first}" with {first_posts:d} and "{second}" with {second_posts:d}, the threshold {threshold:d} and the choice "{chosen}"')
def _recorded(context, first, first_posts, second, second_posts, threshold, chosen):
    check = next(check for check in context.draft.checks if check["name"] == "hashtags")
    assert check["candidates"] == [{"tag": first, "posts": first_posts}, {"tag": second, "posts": second_posts}], check
    assert check["threshold"] == threshold and check["chosen"] == [chosen] and check["passed"], check


@then('the hashtags check records that counting stopped because "{reason}"')
def _stopped(context, reason):
    check = next(check for check in context.draft.checks if check["name"] == "hashtags")
    assert check["lookupError"] == reason and check["chosen"] == [] and [c["posts"] for c in check["candidates"]] == [None, None], check


@then('explaining the Delivery written from that draft says "{counted}" and "{chosen}"')
def _explained(context, counted, chosen):
    from papyrus_content.announcements.explain import explain_delivery
    from papyrus_content.announcements.channel_announce import INPUTS

    inputs = {"name": INPUTS, "passed": True, "storyVersion": 1, "guidelines": "", "model": "stand-in", "guidelineLayers": [], "examples": []}
    answer = explain_delivery({"id": "delivery-1", "checks": json.dumps([*context.draft.checks, inputs])}, [])
    assert counted in answer["words"] and chosen in answer["words"], answer["words"]
    assert answer["hashtags"]["chosen"] == ["#NewsroomAI"], answer


@then("the model is asked for at most 8 candidate hashtags")
def _asked_for_candidates(context):
    assert "up to 8 candidates" in context.system, context.system


@then('the model is given the concepts {tags} as context, not as choices')
def _concepts_as_context(context, tags):
    content = json.loads(context.user)
    assert content["concepts"] == _words(tags) and "hashtagChoices" not in content, content


# --- the one redraft for a draft that is only too long ---------------------------------------------------------------------------------------------------------

SHORT = "Newsrooms are learning what programmers learned."
LONG = SHORT + " " + "x" * (drafting.DRAFT_WEIGHT + 20)


@given("the model's first text is too long and its second is short enough")
def _long_then_short(context):
    context.texts, context.hashtags_chosen = [LONG, SHORT], []


@given("the model's texts are both too long")
def _long_twice(context):
    context.texts, context.hashtags_chosen = [LONG, LONG], []


@given("the model writes a hashtag in a short text")
def _tag_in_short_text(context):
    context.texts, context.hashtags_chosen = [SHORT + " #Politics"] * 2, []


@given('the model proposes the hashtags "{tag}" both times')
def _proposes_both_times(context, tag):
    context.hashtags_chosen = [tag]


@when("the announcement draft is written")
def _written(context):
    context.requests = []

    def llm(system, user, schema):
        context.requests.append(user)
        text = context.texts[min(len(context.requests), len(context.texts)) - 1]
        return {"text": text, "hashtags": context.hashtags_chosen}

    _ensure(context)
    context.draft = drafting.draft_announcement(STORY, "https://example.test/story-1", guidelines="Voice: plain.", llm=llm, judge=getattr(context, "judge", _judge),
                                                hashtags=context.offered, activity=_activity(context))


@then("the draft model was asked twice and the second request named the overrun")
def _asked_twice_with_overrun(context):
    assert len(context.requests) == 2 and "tooLongBy" in context.requests[1] and "tooLongBy" not in context.requests[0], context.requests


@then("the draft model was asked two times")
def _asked_twice(context):
    assert len(context.requests) == 2, len(context.requests)


@then("the draft model was asked one time")
def _asked_once(context):
    assert len(context.requests) == 1, len(context.requests)


OVERSTATED = "All newsrooms are learning what programmers learned."


def _judge_refusing_overstatement(claim, cited, info=None):
    if claim.startswith("All "):
        return {"verdict": "not_supported", "quotes": [], "explanation": "The Story does not say all newsrooms.", "attribution_lost": False, "claim_is_only_about_source_limits": False}
    return _judge(claim, cited, info)


@given("the model's first text overstates the Story and its second keeps the Story's words")
def _overstated_then_faithful(context):
    context.texts, context.hashtags_chosen, context.judge = [OVERSTATED, SHORT], [], _judge_refusing_overstatement


@then("the draft model was asked twice and the second request named the unsupported sentence")
def _asked_twice_with_unsupported(context):
    assert len(context.requests) == 2, context.requests
    second = json.loads(context.requests[1])
    assert any(OVERSTATED in problem for problem in second["unsupported"]) and "unsupported" not in json.loads(context.requests[0]), second


@when("the announcement prompt is built")
def _prompt_built(context):
    _ensure(context)
    context.system, context.user = drafting.prompt(STORY, "Voice: plain.", concepts=context.offered, propose=context.wired)


@then("the weight limit given to the model leaves room for a 24-character hashtag")
def _limit_leaves_room(context):
    limit = drafting.DRAFT_WEIGHT - post.weighted_length(" #" + "x" * 24) - drafting.COUNTING_MARGIN
    assert f"at most {limit} on X" in context.system, context.system
