"""The star suggestion's per-site, per-type Cyclotron decision (features_backend/agents/story-quality-cyclotron.feature).

The store, the teaching, the proof, the gate and the decision are the real code, on the real cyclotron engine. What is stood in for is the world: the site's data (an in-memory
site, ``story_quality_fakes.QualitySite``), its bucket (a folder), the Assignment claim and the decision model, which answers from the words of a Story."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.cyclotron_relevance_sweep_steps import LocalBucket  # noqa: E402
from papyrus_content import model_usage  # noqa: E402
from papyrus_content.rating_agent import NoSuggestion  # noqa: E402
from papyrus_content.story_quality_cyclotron import classifier_id, decision_model, guidance_context, person_rated_stories, quality_plan  # noqa: E402
from papyrus_content.story_quality_decision import QualityDecider, QualityServices, store_proof  # noqa: E402
from papyrus_content.story_quality_fakes import WRITING_RULE, save_writing_guidelines, HeldLease, QualitySite, SECTIONS, ScriptedModel, guidelines_of, note, save_rubric, story_row  # noqa: E402
from papyrus_content.story_quality_proof import prove_story_type  # noqa: E402
from papyrus_content.story_quality_teach import opened_quality_store, teach  # noqa: E402

TENANT, BUCKET = "alpha", "site-bucket"
WORDS = {3: "plain", 4: "STRONG", 5: "EXCEPTIONAL"}


def _site(context):
    if not hasattr(context, "quality_site"):
        context.quality_site = QualitySite()
        context.quality_dir = Path(tempfile.mkdtemp(prefix="story-quality-spec-"))
        context.add_cleanup(__import__("shutil").rmtree, context.quality_dir, True)
        context.quality_bucket = LocalBucket(context.quality_dir / "bucket")
        context.quality_model = ScriptedModel()
        context.quality_counter = 0
        context.quality_runs = 0
    return context.quality_site


def _plan(context, story_type, name="store"):
    return quality_plan(tenant_id=TENANT, bucket=BUCKET, story_type=story_type, local_path=str(context.quality_dir / name), optimizer=False)


def _rate(context, count, story_type, *, opinion=False):
    site = _site(context)
    for stars, word in WORDS.items():
        for _ in range(count):
            context.quality_counter += 1
            number = context.quality_counter
            site.stories.append(story_row(f"{story_type}-{number}", story_type, stars=stars, title=f"{word} story {number}", body=f"{word} {number}",
                                          section="opinion" if opinion and number % 2 else "news"))


@given("a site whose people rated {count:d} {story_type} Stories at each of 3, 4 and 5 stars")
def people_rated(context, count, story_type):
    _rate(context, count, story_type)


@given('a site whose people rated {count:d} {story_type} Stories at each of 3, 4 and 5 stars, some in the Section "opinion"')
def people_rated_in_sections(context, count, story_type):
    _rate(context, count, story_type, opinion=True)


@given("an agent rated a release Story 5 stars and a person rated one 2 stars")
def agent_and_two_stars(context):
    _site(context).stories += [story_row("release-agent", "release", stars=5, rated_by="agent:rate"), story_row("release-low", "release", stars=2)]


@given('a person wrote the note "{words}" on the release Story "{lineage}"')
def person_note(context, words, lineage):
    _site(context).threads[lineage] = [note(words)]


@given('the site\'s quality rubric for "{story_type}" is "{text}"')
def site_rubric(context, story_type, text):
    save_rubric(_site(context), {"types": {story_type: text}})


def _teach(context, story_type, name="store"):
    site = _site(context)
    plan = _plan(context, story_type, name)
    rated = list(person_rated_stories(site, story_type=story_type))
    guidance = guidance_context(site, story_type, guidelines=guidelines_of(site))
    model = decision_model(ScriptedModel(), site, story_type, guidelines=guidelines_of(site))
    with mock.patch("papyrus_content.relevance_sweep.AssignmentClaimLease", HeldLease):
        with opened_quality_store(plan, client=site, snapshots=context.quality_bucket, model=model, optimizer=None, worker="spec", now=lambda: "2026-12-02T10:00:00Z", scratch=False) as cyclotron:
            context.quality_taught = teach(cyclotron, plan, rated, sections=SECTIONS, guidance_text=guidance["text"])
            context.quality_primed = {row.item.id: row for row in cyclotron.priming_examples[classifier_id(story_type)]}


def _prove(context, story_type):
    site = _site(context)
    context.quality_model = ScriptedModel()
    context.quality_proof = prove_story_type(story_type, list(person_rated_stories(site, story_type=story_type, comments=False)), plan=_plan(context, story_type, "proof"), client=site,
                                             sections=SECTIONS, model=context.quality_model, proof_id="proof-a", publication="Example", ran_at="2026-12-02T10:00:00Z",
                                             model_identity="scripted-quality", guidelines=guidelines_of(site))


@when('the quality cyclotron of the type "{story_type}" is taught')
@given('the quality cyclotron of the type "{story_type}" was taught')
def teach_type(context, story_type):
    _teach(context, story_type)


@when('the quality cyclotron of the type "{story_type}" is taught again')
def teach_again(context, story_type):
    _teach(context, story_type, "again")


@given('the quality cyclotron of the type "{story_type}" was taught and proved')
def taught_and_proved(context, story_type):
    _teach(context, story_type)
    _prove(context, story_type)
    store_proof(context.quality_bucket, f"{_plan(context, story_type).s3_prefix}/proof.json", context.quality_proof)


@when('the quality proof of the type "{story_type}" is run')
def run_proof(context, story_type):
    _prove(context, story_type)


@when('a person changes the rating of "{lineage}" to {stars:d} stars')
def person_rerates(context, lineage, stars):
    row = next(row for row in _site(context).stories if row["lineageId"] == lineage)
    row.update(starRating=stars, starRatedAt="2026-12-06T10:00:00Z")


@then("it was taught with {count:d} Stories and none of them is the agent's or the 2-star Story")
def taught_with(context, count):
    assert len(context.quality_primed) == count and not {"release-agent", "release-low"} & set(context.quality_primed), sorted(context.quality_primed)


@then("each was taught as the stars the person gave")
def taught_as_stars(context):
    rows = {row["lineageId"]: row["starRating"] for row in context.quality_site.stories}
    assert all(row.label == {3: "three", 4: "four", 5: "five"}[rows[identifier]] for identifier, row in context.quality_primed.items())


@then('the example for "{lineage}" carries the comment "{words}"')
def example_comment(context, lineage, words):
    assert context.quality_primed[lineage].context == {"human_feedback": words}, context.quality_primed[lineage].context


@then('{count:d} example was withdrawn and {added:d} added, and the example for "{lineage}" teaches five stars')
def replaced(context, count, added, lineage):
    assert (context.quality_taught["retracted"], context.quality_taught["primed"]) == (count, added), context.quality_taught
    assert context.quality_primed[lineage].label == "five"


@then('the proof says the type is not yet provable because "{words}"')
def not_provable(context, words):
    result = context.quality_proof["result"]
    assert result["status"] == "not-yet-provable" and words in result["reason"], result


@then("the proof holds no agreement numbers")
def no_numbers(context):
    assert not {"withTeaching", "withoutTeaching", "calibration", "bySection"} & set(context.quality_proof["result"])


@then("the decision model was never called")
def model_never_called(context):
    assert context.quality_model.calls == 0


@then("the proof measured {count:d} held-out ratings and the decision agreed with all {agreed:d}")
def proof_measured(context, count, agreed):
    taught = context.quality_proof["result"]["withTeaching"]
    assert (taught["decided"], taught["correct"]) == (count, agreed), taught


@then('the proof reports agreement for the Sections "{first}" and "{second}"')
def proof_sections(context, first, second):
    assert sorted(context.quality_proof["result"]["bySection"]) == [first, second]


@then("no Story is decided by a cyclotron that was taught its own rating")
def never_taught_its_own(context):
    taught_with_examples = [(story, taught) for story, taught in context.quality_model.taught_when_deciding if taught]
    assert taught_with_examples and all(story not in taught for story, taught in taught_with_examples)


@then("the proof holds no Story text, comment or name")
def no_leaks(context):
    text = json.dumps(context.quality_proof)
    assert not [word for word in ("secret opinion", "STRONG story", "EXCEPTIONAL", "ada", "Mission:") if word in text]


@then('every request carried the rubric ahead of "{marker}"')
def rubric_first(context, marker):
    rubrics = context.quality_model.rubrics
    assert rubrics and all(rubric.startswith("Current database editorial guidance governs this classifier.") and rubric.index("A release note names what changed.") < rubric.index(marker)
                           for rubric in rubrics)


@then("every decided Story carried the Section's mission, policy, assignment guidance and kill criteria")
def section_guidance(context):
    for words in ("Mission: Report what happened.", "Policy: Name sources.", "Assignment guidance: Lead with the finding.", "Reject when: Reject a press release rewritten as news."):
        assert all(words in target for target in context.quality_model.targets), words


# --- the decision -----------------------------------------------------------------------------------------------------------------------------------------


def _decider(context, *, may_write=False):
    context.quality_runs += 1
    context.quality_decider = QualityDecider(QualityServices(_site(context), TENANT, BUCKET, context.quality_bucket, lambda: SECTIONS, str(context.quality_dir / f"run-{context.quality_runs}"),
                                                              may_write=may_write, model=ScriptedModel(), worker="rate:spec", now=lambda: "2026-12-08T10:00:00Z", guidelines=guidelines_of(_site(context))))
    return context.quality_decider


def _unrated(lineage, words, story_type="release"):
    return story_row(lineage, story_type, title=f"{words} story {lineage}", body=f"{words} {lineage}")


def _decide(decider, row):
    try:
        return decider.judge(row)
    except NoSuggestion as refusal:
        return refusal


@when("the agent decides an unrated release Story with no proof stored")
@when("the agent decides an unrated release Story")
def decide_one(context):
    decider = _decider(context)
    model_usage.drain()
    context.quality_answer = _decide(decider, _unrated("new-1", "plain"))
    decider.close()
    context.quality_usage = model_usage.drain()


@when("the agent decides unrated release Stories that read plain, STRONG, EXCEPTIONAL and UNSURE")
def decide_several(context):
    decider = _decider(context)
    context.quality_answers = {word: _decide(decider, _unrated(f"new-{word}", word)) for word in ("plain", "STRONG", "EXCEPTIONAL", "UNSURE plain")}
    decider.close()


@when("the agent decides an unrated release Story and an unrated post Story")
def decide_two_types(context):
    decider = _decider(context)
    context.quality_answers = {"release": _decide(decider, _unrated("new-r", "plain")), "post": _decide(decider, _unrated("new-p", "plain", "post"))}
    decider.close()


@when('the site\'s people change the quality rubric for "{story_type}"')
def change_rubric(context, story_type):
    site = _site(context)
    save_rubric(site, {"types": {story_type: "Another rubric."}}, version=guidelines_of(site).current_row("quality-rubric", None)["id"])


def _snapshot(context):
    return context.quality_dir / "bucket" / _plan(context, "release").s3_prefix.removeprefix("s3://") / "state.tar.gz"


@when("the agent decides an unrated release Story without the right to write")
def decide_without_writing(context):
    context.quality_before = _snapshot(context).read_bytes()
    HeldLease.held.clear()
    decider = _decider(context, may_write=False)
    _decide(decider, _unrated("new-w", "plain"))
    decider.close()


@when("the agent decides an unrated release Story with the right to write")
def decide_with_writing(context):
    HeldLease.held.clear()
    with mock.patch("papyrus_content.relevance_sweep.AssignmentClaimLease", HeldLease):
        decider = _decider(context, may_write=True)
        _decide(decider, _unrated("new-w", "plain"))
        decider.close()


def _answer(answer):
    assert not isinstance(answer, NoSuggestion), answer
    return answer


@then('the suggestion is {stars:d} stars and its reason ends "{words}"')
def suggestion_ends(context, stars, words):
    answer = _answer(context.quality_answer)
    assert answer["stars"] == stars and answer["reason"].endswith(words), answer


@then('the suggestion is {stars:d} stars and its reason says the record was "{words}"')
def suggestion_out_of_date(context, stars, words):
    answer = _answer(context.quality_answer)
    assert answer["stars"] == stars and words in answer["reason"], answer


@then('the suggestions are 3, 4, 5 and 3 stars, each with a reason that says "{words}"')
def suggestions(context, words):
    answers = context.quality_answers
    assert [_answer(answers[word])["stars"] for word in ("plain", "STRONG", "EXCEPTIONAL", "UNSURE plain")] == [3, 4, 5, 3]
    assert all(words in answer["reason"] for answer in answers.values()), answers


@then('each suggestion carries the track record {agreed:d} of {decided:d} from the proof "{proof}"')
def carries_record(context, agreed, decided, proof):
    assert all((a["trackRecord"]["agreed"], a["trackRecord"]["decided"], a["trackRecord"]["proofId"]) == (agreed, decided, proof) for a in context.quality_answers.values())


@then('the release Story has a track record and the post Story has "{words}"')
def two_types(context, words):
    answers = context.quality_answers
    assert "agreed with your ratings" in answers["release"]["reason"] and answers["post"]["trackRecord"]["text"] == words and answers["post"]["stars"] == 3, answers


@then("the proof and the store of \"release\" are in the site's own bucket under the type's own folder")
def bucket_layout(context):
    root = context.quality_dir / "bucket" / "site-bucket" / "tenants" / TENANT / "site" / "cyclotron" / "quality" / "release"
    assert (root / "proof.json").is_file() and (root / "state.tar.gz").is_file()
    assert not (root.parent / "post").exists()


@then("the type's stored cyclotron is unchanged")
def store_unchanged(context):
    assert _snapshot(context).read_bytes() == context.quality_before and HeldLease.held == []


@then("the type's stored cyclotron is saved and its claim was held and released")
def store_saved(context):
    assert _snapshot(context).read_bytes() != context.quality_before and [entry.split()[0] for entry in HeldLease.held] == ["acquire", "release"]


@then('the run is told of {count:d} model call at the tier "{tier}"')
def usage_told(context, count, tier):
    assert len(context.quality_usage) == count and context.quality_usage[0]["tier"] == tier, context.quality_usage


@given('the site\'s writing guidelines say "{words}"')
def site_writing_guidelines(context, words):
    save_writing_guidelines(_site(context), WRITING_RULE.replace("Say what happened, plainly.", words))


@when("the site's people change the writing guidelines")
def change_writing_guidelines(context):
    site = _site(context)
    save_writing_guidelines(site, WRITING_RULE.replace("game-changing", "revolutionary"), version=guidelines_of(site).current_row("writing", None)["id"])


@then("the guidance reads the policy, then the writing guidelines, then the rubric")
def guidance_order(context):
    text = guidance_context(_site(context), "release", guidelines=guidelines_of(_site(context)))["text"]
    assert text.index("The publication's policy.") < text.index("## publication: writing guidelines") < text.index("A release note names what changed."), text
