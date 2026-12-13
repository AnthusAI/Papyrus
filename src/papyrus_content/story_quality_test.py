"""The star suggestion as a learned decision for each site and Story type (PPY-d1e586), on an in-memory site and a scripted decision model: method, not editorial quality."""
import json
from unittest import mock

import pytest

from features_backend.steps.cyclotron_relevance_sweep_steps import LocalBucket
from papyrus_content import model_usage
from papyrus_content.rating_agent import ModelFailed, NoSuggestion
from papyrus_content.story_quality_cyclotron import (BODY_EXCERPT_CHARACTERS, classifier_id, cyclotron_id, decision_model, guidance_context, is_person_label, person_rated_stories,
                                                     quality_plan, rated_by_type, section_of, story_values)
from papyrus_content.story_quality_decision import QualityDecider, QualityServices, read_proof, store_proof
from papyrus_content.story_quality_fakes import HeldLease, ScriptedModel, QualitySite, SECTIONS, guidelines_of, note, save_rubric, story_row
from papyrus_content.story_quality_proof import (MINIMUM_RATED_STORIES, NO_PROOF, NO_THRESHOLD, NOT_PROVABLE, QUALITY_PROOF_SCHEMA, STALE_PROOF, prove_story_type, quality_gate)
from papyrus_content.story_quality_teach import latest_decisions, opened_quality_store, teach

TENANT, BUCKET = "alpha", "site-bucket"


def plan_for(tmp_path, story_type="release", name="store"):
    return quality_plan(tenant_id=TENANT, bucket=BUCKET, story_type=story_type, local_path=str(tmp_path / name), optimizer=False)


def rated_site(count_per_label=4, story_type="release", other_sections=False):
    """A site whose people rated Stories three, four and five stars; a Story's words say what the scripted model will answer for it."""
    site = QualitySite()
    save_rubric(site, {"types": {"release": "A release note names what changed.", "article": "Leads with the finding."}, "rubric": "Reports something checkable."})
    number = 0
    for stars, word in ((3, "plain"), (4, "STRONG"), (5, "EXCEPTIONAL")):
        for _ in range(count_per_label):
            number += 1
            site.stories.append(story_row(f"{story_type}-{number}", story_type, stars=stars, title=f"{word} story {number}", body=f"{word} {number}",
                                          section="opinion" if other_sections and number % 2 else "news"))
    return site


# --- who teaches ------------------------------------------------------------------------------------------------------------------------------------


def test_only_people_teach_and_only_three_to_five_stars():
    site = QualitySite()
    site.stories = [story_row("a", "article", stars=4), story_row("b", "article", stars=5, rated_by="agent:rate"), story_row("c", "article", stars=2),
                    story_row("d", "article", stars=3, rated_by="Ada via cli (Claude)"), story_row("e", "article"), story_row("f", "article", stars=4, rated_by="automation:rate"),
                    story_row("g", "article", stars=4, sourceLineageId="a"), story_row("h", "release", stars=3)]
    taught = {rated.lineage: rated for rated in person_rated_stories(site)}
    assert sorted(taught) == ["a", "d", "h"]
    assert taught["d"].label == "three" and taught["a"].label == "four"
    assert [name for name in ("agent:x", "automation:x", "") if is_person_label(name)] == []
    assert list(rated_by_type(site)) == ["article", "release"]
    assert site.index_reads == [("itemsByHeadStageForQuality", "published")] * 2


def test_comments_are_the_notes_people_wrote_on_the_story_and_nothing_a_machine_wrote():
    site = QualitySite()
    site.stories = [story_row("a", "article", stars=4)]
    site.threads["a"] = [note("The sourcing is strong.", number=1), note("A research packet.", kind="research_packet", number=2), note("Posted by an operator.", author_kind="operator", number=3),
                         note("Needs a firmer lede.", number=4)]
    assert next(iter(person_rated_stories(site))).comment == "The sourcing is strong.\n\nNeeds a firmer lede."


# --- what the decision reads ------------------------------------------------------------------------------------------------------------------------


def test_the_decided_story_carries_its_sections_whole_guidance_and_an_example_only_its_name():
    row = story_row("a", "release", title="v2 ships", body="word " * 2000)
    section = section_of(SECTIONS, "news")
    deciding = story_values(row, section, deciding=True)["text"]
    for words in ("Mission: Report what happened.", "Policy: Name sources.", "Assignment guidance: Lead with the finding.", "Reject when: Reject a press release rewritten as news."):
        assert words in deciding
    teaching = story_values(row, section, deciding=False)["text"]
    assert "Section: News" in teaching and "Mission:" not in teaching
    assert len(deciding) < BODY_EXCERPT_CHARACTERS + 1000 and deciding.rstrip().endswith("...")
    assert "Section" not in story_values(story_row("b", "release", section=None), None, deciding=True)["text"]


def test_the_guidance_is_the_publication_doctrine_then_the_types_rubric_else_the_site_wide_one():
    site = rated_site(1)
    release, article, post = (guidance_context(site, name, guidelines=guidelines_of(site)) for name in ("release", "article", "post"))
    assert "The publication's mission." in release["text"] and "A release note names what changed." in release["text"] and "Leads with the finding." not in release["text"]
    assert "Leads with the finding." in article["text"]
    assert "Reports something checkable." in post["text"] and "A release note names what changed." not in post["text"]
    assert len({release["contextHash"], article["contextHash"], post["contextHash"]}) == 3
    bare = QualitySite()
    assert "quality rubric" not in guidance_context(bare, "release", guidelines=guidelines_of(bare))["text"]


def test_a_change_to_the_rubric_changes_the_guidance_hash_and_nothing_else_does():
    site = rated_site(1)
    before = guidance_context(site, "release", guidelines=guidelines_of(site))["contextHash"]
    assert guidance_context(site, "release", guidelines=guidelines_of(site))["contextHash"] == before
    current = guidelines_of(site).current_row("quality-rubric", None)["id"]
    save_rubric(site, {"types": {"release": "A release note names what broke."}}, version=current)
    assert guidance_context(site, "release", guidelines=guidelines_of(site))["contextHash"] != before


# --- the proof ---------------------------------------------------------------------------------------------------------------------------------------


def prove(site, tmp_path, story_type="release", model=None, **options):
    model = model or ScriptedModel()
    rated = list(person_rated_stories(site, story_type=story_type, comments=False))
    report = prove_story_type(story_type, rated, plan=plan_for(tmp_path, story_type, "proof"), client=site, sections=SECTIONS, model=model, proof_id="proof-a", publication="Example",
                              ran_at="2026-12-02T10:00:00Z", guidelines=guidelines_of(site), **options)
    return report, model


def test_a_type_with_too_few_ratings_is_not_yet_provable_with_the_reason_and_no_numbers(tmp_path):
    site = rated_site(1)
    report, model = prove(site, tmp_path)
    result = report["result"]
    assert result["status"] == "not-yet-provable" and f"at least {MINIMUM_RATED_STORIES}" in result["reason"] and model.calls == 0
    assert not {"withTeaching", "withoutTeaching", "calibration", "bySection"} & set(result)


def test_a_type_where_everyone_gave_the_same_stars_has_nothing_to_measure(tmp_path):
    site = QualitySite()
    site.stories = [story_row(f"r-{index}", "release", stars=3) for index in range(12)]
    result = prove(site, tmp_path)[0]["result"]
    assert result["status"] == "not-yet-provable" and "same stars" in result["reason"]


def test_the_proof_measures_agreement_with_held_out_person_ratings_by_star_level_and_section(tmp_path):
    site = rated_site(4, other_sections=True)
    report, model = prove(site, tmp_path)
    assert report["schema"] == QUALITY_PROOF_SCHEMA and report["storyType"] == "release" and report["cyclotronId"] == cyclotron_id(TENANT, "release")
    result = report["result"]
    assert result["status"] == "proven" and result["labelCounts"] == {"three": 4, "four": 4, "five": 4}
    taught = result["withTeaching"]
    assert taught["decided"] == 12 and taught["correct"] == 12 and taught["agreement"] == 1.0
    assert taught["perStarLevel"]["five"] == {"personRated": 4, "found": 4, "recall": 1.0}
    assert result["withoutTeaching"]["decided"] == 12 and result["majorityAnswerRate"] == 0.3333
    assert sorted(result["bySection"]) == ["news", "opinion"] and sum(row["decided"] for row in result["bySection"].values()) == 12
    assert len(result["calibration"]["pairs"]) == 12 and result["guidanceHash"]
    assert report["design"]["targetAgreement"] == 0.9 and model.calls == 24


def test_the_proof_puts_the_rubric_in_front_of_the_learned_rubric_and_reads_the_sections_guidance(tmp_path):
    report, model = prove(rated_site(4), tmp_path)
    assert report["result"]["status"] == "proven"
    rubric = model.rubrics[0]
    assert rubric.startswith("Current database editorial guidance governs this classifier.")
    assert "A release note names what changed." in rubric and rubric.index("A release note names what changed.") < rubric.index("Supplementary learned criteria:")
    assert "Judge a release Story" in rubric.split("Supplementary learned criteria:", 1)[1]
    assert all("Mission: Report what happened." in target for target in model.targets)


def test_a_held_out_story_is_never_taught_to_the_cyclotron_that_decides_it(tmp_path):
    site = rated_site(4)
    report, model = prove(site, tmp_path)
    assert report["result"]["folds"] == 5 and max(model.examples_seen) == 10
    taught_with = [(story, taught) for story, taught in model.taught_when_deciding if taught]
    assert taught_with and all(story not in taught for story, taught in taught_with)   # no Story is decided by a cyclotron that was taught its own rating


def test_the_report_holds_no_story_text_comment_or_name(tmp_path):
    site = rated_site(4)
    site.threads["release-1"] = [note("A secret opinion about this Story.")]
    text = json.dumps(prove(site, tmp_path)[0])
    for leaked in ("secret opinion", "STRONG story", "EXCEPTIONAL", "ada", "Mission:"):
        assert leaked not in text


def test_a_dry_run_says_what_is_provable_and_calls_no_model(tmp_path):
    report, model = prove(rated_site(4), tmp_path, dry_run=True)
    assert report["dryRun"] is True and report["result"]["status"] == "provable" and model.calls == 0


# --- the gate ----------------------------------------------------------------------------------------------------------------------------------------


ENOUGH = 14   # Stories for each star level: a decision that agrees with every held-out rating clears the 90% target (its 95% lower bound) from 35 ratings on


def proven(tmp_path, site=None):
    site = site or rated_site(ENOUGH)
    report, _ = prove(site, tmp_path, model_identity="scripted-quality")
    return site, report, guidance_context(site, "release", guidelines=guidelines_of(site))["contextHash"]


def test_twelve_agreeing_ratings_are_too_few_to_clear_the_target_and_the_reason_says_so(tmp_path):
    site = rated_site(4)
    report, _ = prove(site, tmp_path, model_identity="scripted-quality")
    assert report["result"]["withTeaching"]["agreement"] == 1.0
    gate = quality_gate(report, "release", model_identity="scripted-quality", guidance_hash=report["result"]["guidanceHash"])
    assert gate["threshold"] is None and gate["code"] == NO_THRESHOLD and "best 95% lower bound 75.7%" in gate["reason"]


def test_no_proof_no_suggestion_and_the_reason_says_what_to_run(tmp_path):
    gate = quality_gate(None, "release", model_identity="scripted-quality", guidance_hash="x")
    assert gate["threshold"] is None and gate["code"] == NO_PROOF and "stories quality prove --type release" in gate["reason"]


def test_a_proof_of_another_type_or_not_yet_provable_gives_no_threshold(tmp_path):
    site, report, hashed = proven(tmp_path)
    assert quality_gate(report, "article", model_identity="scripted-quality", guidance_hash=hashed)["code"] == NO_PROOF
    thin = prove(rated_site(1), tmp_path)[0]
    gate = quality_gate(thin, "release", model_identity="scripted-quality", guidance_hash=hashed)
    assert gate["code"] == NOT_PROVABLE and "at least 10" in gate["reason"]


def test_a_proof_is_stale_after_the_rubric_or_the_model_changed(tmp_path):
    site, report, hashed = proven(tmp_path)
    assert quality_gate(report, "release", model_identity="scripted-quality", guidance_hash=hashed)["code"] is None
    changed = quality_gate(report, "release", model_identity="scripted-quality", guidance_hash="another-rubric")
    assert changed["code"] == STALE_PROOF and "rubric, mission or policy changed" in changed["reason"]
    assert quality_gate(report, "release", model_identity="another-model", guidance_hash=hashed)["code"] == STALE_PROOF


def test_the_threshold_is_learned_from_held_out_decisions_and_a_type_that_never_agrees_gets_none(tmp_path):
    site, report, hashed = proven(tmp_path)
    gate = quality_gate(report, "release", model_identity="scripted-quality", guidance_hash=hashed)
    assert gate["threshold"] == pytest.approx(0.9) and gate["heldOut"] == 3 * ENOUGH and gate["targetAgreement"] == 0.9 and gate["proofId"] == "proof-a"
    report["result"]["calibration"]["pairs"] = [[0.9, index % 2 == 0] for index in range(3 * ENOUGH)]
    never = quality_gate(report, "release", model_identity="scripted-quality", guidance_hash=hashed)
    assert never["threshold"] is None and never["code"] == NO_THRESHOLD and "held-out person ratings" in never["reason"]


# --- teaching ----------------------------------------------------------------------------------------------------------------------------------------


def taught_store(tmp_path, site, *, name="store", bucket=None):
    plan = plan_for(tmp_path, name=name)
    rated = list(person_rated_stories(site, story_type="release"))
    guidance = guidance_context(site, "release", guidelines=guidelines_of(site))
    snapshots = bucket or LocalBucket(tmp_path / "bucket")
    model = decision_model(ScriptedModel(), site, "release", guidelines=guidelines_of(site))
    with mock.patch("papyrus_content.relevance_sweep.AssignmentClaimLease", HeldLease):
        with opened_quality_store(plan, client=site, snapshots=snapshots, model=model, optimizer=None, worker="w", now=lambda: "2026-12-02T10:00:00Z", scratch=False) as cyclotron:
            result = teach(cyclotron, plan, rated, sections=SECTIONS, guidance_text=guidance["text"])
            primed = {row.item.id: row for row in cyclotron.priming_examples[classifier_id("release")]}
    return plan, snapshots, result, primed


def test_the_ratings_of_people_teach_the_type_as_priming_examples_with_their_comments(tmp_path):
    site = rated_site(2)
    site.threads["release-1"] = [note("A sound release note.")]
    site.stories.append(story_row("release-agent", "release", stars=5, rated_by="agent:rate"))
    _plan, _bucket, result, primed = taught_store(tmp_path, site)
    assert result == {"reviewed": 0, "primed": 6, "retracted": 0, "warnings": []}
    assert sorted(primed) == sorted(f"release-{number}" for number in range(1, 7)) and "release-agent" not in primed
    assert {row.label for row in primed.values()} == {"three", "four", "five"}
    assert primed["release-1"].context == {"human_feedback": "A sound release note."}
    assert "Mission:" not in primed["release-1"].item.values["text"]


def test_teaching_the_same_ratings_again_changes_nothing_and_a_new_rating_adds_one(tmp_path):
    site = rated_site(2)
    plan, bucket, first, _ = taught_store(tmp_path, site)
    assert first["primed"] == 6
    site.stories.append(story_row("release-new", "release", stars=4, rated_at="2026-12-05T10:00:00Z"))
    _, _, second, primed = taught_store(tmp_path, site, name="again", bucket=bucket)
    assert (second["primed"], second["retracted"]) == (1, 0) and len(primed) == 7


def test_a_person_changing_a_rating_replaces_the_example_that_taught_the_old_one(tmp_path):
    site = rated_site(2)
    _plan, bucket, _first, _ = taught_store(tmp_path, site)
    site.stories[0].update(starRating=5, starRatedAt="2026-12-06T10:00:00Z")
    _, _, second, primed = taught_store(tmp_path, site, name="again", bucket=bucket)
    assert (second["retracted"], second["primed"]) == (1, 1) and primed["release-1"].label == "five"


def test_a_story_the_cyclotron_decided_before_a_person_rated_it_is_reviewed_with_the_rating_as_the_label(tmp_path):
    import asyncio

    from decision_flywheel import Cyclotron

    from papyrus_content.relevance_sweep import _HeldLease

    site = rated_site(2)
    plan = plan_for(tmp_path)
    model = decision_model(ScriptedModel(), site, "release", guidelines=guidelines_of(site))
    unrated = story_row("release-late", "release", title="plain story late", body="plain late")
    with Cyclotron.open(plan.local_path, plan.definition, model, lease=_HeldLease(), max_requests=100, review_program=plan.review_program, seed_rubrics=dict(plan.seed_rubrics)) as cyclotron:
        from papyrus_content.story_quality_cyclotron import story_item

        decision = asyncio.run(cyclotron.decide(model.prepare(story_item(unrated, section_of(SECTIONS, "news"), deciding=True))))
        assert latest_decisions(cyclotron) == {"release-late": (decision.decision_id, "open")}
        site.stories.append({**unrated, "starRating": 4, "starRatedBy": "ada", "starRatedAt": "2026-12-07T10:00:00Z"})
        rated = [rated for rated in person_rated_stories(site, story_type="release")]
        result = teach(cyclotron, plan, rated, sections=SECTIONS, guidance_text=guidance_context(site, "release", guidelines=guidelines_of(site))["text"])
        assert result["reviewed"] == 1 and result["primed"] == 6
        assert [(row["item"].id, row["label"], row["reviewer"]) for row in cyclotron.labels()] == [("release-late", "four", "ada")]


# --- the decision ------------------------------------------------------------------------------------------------------------------------------------


def decider(tmp_path, site, *, may_write=False, model=None, bucket=None):
    return QualityDecider(QualityServices(site, TENANT, BUCKET, bucket or LocalBucket(tmp_path / "bucket"), lambda: SECTIONS, str(tmp_path / "run"), may_write=may_write,
                                          model=model or ScriptedModel(), worker="rate:run-1", now=lambda: "2026-12-08T10:00:00Z", guidelines=guidelines_of(site)))


def ready_site(tmp_path):
    """A site with rated Stories, a taught store and a proof in its bucket, as `stories quality teach` and `prove` leave them."""
    site = rated_site(ENOUGH)
    _plan, bucket, _result, _ = taught_store(tmp_path, site)
    report, _ = prove(site, tmp_path, model_identity="scripted-quality")
    store_proof(bucket, f"{plan_for(tmp_path).s3_prefix}/proof.json", report)
    return site, bucket


def unrated(lineage, words, **extra):
    return story_row(lineage, "release", title=f"{words} story {lineage}", body=f"{words} {lineage}", **extra)


def test_with_no_proof_a_story_gets_no_suggestion_and_the_reason(tmp_path):
    site = rated_site(4)
    taught_store(tmp_path, site)
    with pytest.raises(NoSuggestion) as refusal:
        decider(tmp_path, site).judge(unrated("new-1", "plain"))
    assert refusal.value.code == NO_PROOF and "stories quality prove --type release" in refusal.value.detail


def test_with_a_proof_but_no_taught_store_the_reason_says_to_teach(tmp_path):
    site = rated_site(ENOUGH)
    report, _ = prove(site, tmp_path, model_identity="scripted-quality")
    bucket = LocalBucket(tmp_path / "bucket")
    store_proof(bucket, f"{plan_for(tmp_path).s3_prefix}/proof.json", report)
    with pytest.raises(NoSuggestion) as refusal:
        decider(tmp_path, site, bucket=bucket).judge(unrated("new-1", "plain"))
    assert refusal.value.code == "no_store" and "stories quality teach --type release" in refusal.value.detail


def test_a_proven_taught_type_suggests_stars_with_the_reason_and_the_sections_guidance(tmp_path):
    site, bucket = ready_site(tmp_path)
    model = ScriptedModel()
    deciding = decider(tmp_path, site, bucket=bucket, model=model)
    answers = {name: deciding.judge(unrated(name, word)) for name, word in (("a", "plain"), ("b", "STRONG"), ("c", "EXCEPTIONAL"))}
    deciding.close()
    assert {name: answer["stars"] for name, answer in answers.items()} == {"a": 3, "b": 4, "c": 5}
    assert "quality decision for release Stories" in answers["b"]["reason"] and "Section News" in answers["b"]["reason"] and "proof proof-a" in answers["b"]["reason"]
    assert all("Reject when: Reject a press release rewritten as news." in target for target in model.targets)


def test_a_decision_below_the_learned_confidence_is_not_suggested(tmp_path):
    site, bucket = ready_site(tmp_path)
    with pytest.raises(NoSuggestion) as refusal:
        decider(tmp_path, site, bucket=bucket).judge(unrated("new-2", "UNSURE plain"))
    assert refusal.value.code == "below_threshold" and "50.0% sure" in refusal.value.detail


def test_a_changed_rubric_stops_the_suggestions_until_the_type_is_proved_again(tmp_path):
    site, bucket = ready_site(tmp_path)
    save_rubric(site, {"types": {"release": "Another rubric."}}, version=guidelines_of(site).current_row("quality-rubric", None)["id"])
    with pytest.raises(NoSuggestion) as refusal:
        decider(tmp_path, site, bucket=bucket).judge(unrated("new-3", "plain"))
    assert refusal.value.code == STALE_PROOF


def test_a_type_with_no_ratings_gets_no_suggestion_while_another_type_is_suggested_for(tmp_path):
    site, bucket = ready_site(tmp_path)
    deciding = decider(tmp_path, site, bucket=bucket)
    assert deciding.judge(unrated("new-4", "plain"))["stars"] == 3
    with pytest.raises(NoSuggestion) as refusal:
        deciding.judge(story_row("post-1", "post"))
    assert refusal.value.code == NO_PROOF and "post" in refusal.value.detail
    with pytest.raises(NoSuggestion):
        deciding.judge(story_row("post-2", "post"))   # remembered: the type is not opened or proved again for the run
    deciding.close()


def test_without_the_right_to_write_the_decision_keeps_nothing_and_with_it_the_store_is_saved(tmp_path):
    site, bucket = ready_site(tmp_path)
    snapshot = tmp_path / "bucket" / plan_for(tmp_path).s3_prefix.removeprefix("s3://") / "state.tar.gz"
    before = snapshot.read_bytes()
    HeldLease.held.clear()
    observing = decider(tmp_path, site, bucket=bucket, may_write=False)
    observing.judge(unrated("new-5", "plain"))
    observing.close()
    assert snapshot.read_bytes() == before and HeldLease.held == []
    with mock.patch("papyrus_content.relevance_sweep.AssignmentClaimLease", HeldLease):
        proposing = decider(tmp_path, site, bucket=bucket, may_write=True)
        proposing.judge(unrated("new-5", "plain"))
        proposing.close()
    assert snapshot.read_bytes() != before and [entry.split()[0] for entry in HeldLease.held] == ["acquire", "release"]


def test_a_story_whose_rating_taught_the_store_and_was_since_cleared_waits_for_the_next_teaching(tmp_path):
    site, bucket = ready_site(tmp_path)
    cleared = next(row for row in site.stories if row["lineageId"] == "release-1")
    unrated_again = {key: value for key, value in cleared.items() if not key.startswith("starRat")}
    with pytest.raises(NoSuggestion) as refusal:
        decider(tmp_path, site, bucket=bucket).judge(unrated_again)
    assert refusal.value.code == "taught_from_a_rating" and "stories quality teach --type release" in refusal.value.detail


def test_the_models_calls_are_reported_to_the_run_under_the_definitions_tier(tmp_path):
    site, bucket = ready_site(tmp_path)
    model_usage.drain()
    deciding = decider(tmp_path, site, bucket=bucket)
    deciding.judge(unrated("new-6", "plain"))
    deciding.close()
    calls = model_usage.drain()
    assert len(calls) == 1 and calls[0]["tier"] == "bulk" and calls[0]["model"] == "scripted" and calls[0]["promptTokens"] == 1000 and calls[0]["provider"] == "jev"


def test_a_story_with_no_type_and_a_failing_model_are_answered_plainly(tmp_path):
    site, bucket = ready_site(tmp_path)
    with pytest.raises(NoSuggestion) as refusal:
        decider(tmp_path, site, bucket=bucket).judge({"lineageId": "x", "title": "Untyped"})
    assert refusal.value.code == "no_story_type"

    class Failing(ScriptedModel):
        async def classify_many(self, *args, **kwargs):
            raise RuntimeError("The decision model answered 500.")

    with pytest.raises(ModelFailed):
        decider(tmp_path, site, bucket=bucket, model=Failing()).judge(unrated("new-7", "plain"))


def test_the_proof_is_read_from_and_stored_in_the_sites_own_bucket(tmp_path):
    bucket = LocalBucket(tmp_path / "bucket")
    where = f"{plan_for(tmp_path).s3_prefix}/proof.json"
    assert where.startswith("s3://site-bucket/tenants/alpha/site/cyclotron/quality/release/") and read_proof(bucket, where) is None
    store_proof(bucket, where, {"schema": "x"})
    assert read_proof(bucket, where) == {"schema": "x"}
    assert plan_for(tmp_path, "release").s3_prefix != plan_for(tmp_path, "article").s3_prefix
    assert plan_for(tmp_path).definition.id == "story-quality-alpha-release" and plan_for(tmp_path).definition.classifiers[0].labels == ("three", "four", "five")
