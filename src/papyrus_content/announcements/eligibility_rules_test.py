"""Which Story a list of rules announces: the type, the section, the bar, and the time the rule took effect (features_backend/announcements/announcement-rule-list.feature)."""
from __future__ import annotations

from papyrus_content.announcements.eligibility import StoryFacts, refusal, trigger_moment, verdict

SINCE = "2026-11-13T09:00:00Z"
ARTICLES = {"storyTypes": ["article"], "sections": [], "minStars": 5, "effectiveFrom": SINCE}
POSTS = {"storyTypes": ["post"], "sections": [], "minStars": 4, "effectiveFrom": SINCE}


def story(*, kind="post", stars=4, section=None, published=True, published_at="2026-11-14T09:00:00Z", rated_at="2026-11-14T09:00:00Z", retired=False):
    return StoryFacts(lineage_id="s", item_id="s-v1", version_number=1, story_type=kind, section=section, published=published, retired=retired, stars=stars, title="t", dek="", summary="",
                      body="", path="/s", rated_by="ellie", rated_at=rated_at, first_published_at=published_at)


def decide(facts, *rules, mode="on"):
    return verdict(facts, {"mode": mode, "rules": list(rules)})


def test_a_post_is_announced_by_the_rule_for_posts_and_an_article_by_the_rule_for_articles():
    for facts, number, words in ((story(), 2, "Matches rule 2, the rule for posts: 4 stars or more."), (story(kind="article", stars=5), 1, "Matches rule 1, the rule for articles: 5 stars or more.")):
        decision = decide(facts, ARTICLES, POSTS)
        assert (decision.eligible, decision.reason, decision.rule, decision.words) == (True, "eligible", number, words)


def test_each_rule_has_its_own_bar():
    assert decide(story(kind="article", stars=4), ARTICLES, POSTS).reason == "below_bar"
    assert decide(story(stars=3), ARTICLES, POSTS).words == "Its rating is below the bar of the rule for posts: 3 stars, and the bar is 4."
    assert decide(story(stars=0, rated_at=""), ARTICLES, POSTS).words == "Its rating is below the bar of the rule for posts: no stars, and the bar is 4."


def test_where_two_rules_match_the_lowest_bar_is_the_one_reported_and_the_first_in_order_breaks_a_tie():
    lenient = {**ARTICLES, "minStars": 4, "sections": ["ai"]}
    assert decide(story(kind="article", stars=5, section="ai"), ARTICLES, lenient).rule == 2
    assert decide(story(kind="article", stars=5, section="ai"), lenient, {**lenient, "sections": []}).rule == 1


def test_a_section_belongs_to_its_rule_and_a_rule_with_no_sections_is_for_every_section():
    sectioned = {**ARTICLES, "sections": ["security"], "minStars": 4}
    assert decide(story(kind="article", stars=4, section="hardware"), sectioned).reason == "section_not_announced"
    assert decide(story(kind="article", stars=4, section="security"), sectioned).eligible
    assert decide(story(kind="article", stars=5, section="hardware"), sectioned, ARTICLES).rule == 2


def test_a_type_no_rule_names_a_story_that_is_not_published_or_retired_and_a_reference_are_each_said_plainly():
    assert decide(story(kind="post"), ARTICLES).words == "No announcement rule is for this kind of Story."
    assert decide(story(published=False), POSTS).reason == "not_published"
    assert decide(story(retired=True), POSTS).reason == "retired"
    assert decide(story(kind="sub-task"), POSTS).reason == "not_a_story"
    assert decide(story(), mode="on").words == "This publication has no announcement rules, so nothing is announced."
    assert decide(story(), POSTS, mode="off").reason == "off"


def test_a_story_is_announced_under_a_rule_only_if_it_came_at_or_after_the_rule_took_effect():
    assert decide(story(published_at=SINCE, rated_at=SINCE), POSTS).eligible
    before = decide(story(published_at="2026-11-12T09:00:00Z", rated_at="2026-11-12T10:00:00Z"), POSTS)
    assert (before.eligible, before.reason) == (False, "before_rule") and "before the rule for posts took effect (13 Nov 2026 09:00 UTC)" in before.words


def test_the_later_of_publication_and_rating_is_the_trigger():
    assert decide(story(published_at="2026-11-01T09:00:00Z", rated_at="2026-11-14T09:00:00Z"), POSTS).eligible
    assert decide(story(published_at="2026-11-14T09:00:00Z", rated_at="2026-11-01T09:00:00Z"), POSTS).eligible
    assert trigger_moment(story(published_at="2026-11-14T09:00:00Z", rated_at="2026-11-15T09:00:00+00:00")).day == 15


def test_a_story_whose_times_are_not_on_record_is_not_guessed_at():
    for facts in (story(published_at=""), story(rated_at=""), story(published_at="yesterday")):
        assert decide(facts, POSTS).reason == "time_unknown"


def test_another_rule_that_took_effect_earlier_can_still_announce_it():
    later = {**POSTS, "effectiveFrom": "2026-11-20T00:00:00Z", "minStars": 3}
    assert decide(story(stars=4), later, POSTS).rule == 2
    assert decide(story(stars=3), later, POSTS).reason == "before_rule"


def test_refusal_is_the_code_and_the_words_or_nothing():
    assert refusal(story(), {"mode": "on", "rules": [POSTS]}) is None
    assert refusal(story(stars=3), {"mode": "on", "rules": [POSTS]})[0] == "below_bar"


def test_a_persons_review_is_part_of_when_a_story_became_announceable_only_on_a_reviewed_only_site():
    reviewed = story(published_at="2026-11-01T09:00:00Z", rated_at="2026-11-02T09:00:00Z")
    from dataclasses import replace

    reviewed = replace(reviewed, reviewed_at="2026-11-20T09:00:00Z")
    assert trigger_moment(reviewed, reviewed_only=True).day == 20
    assert trigger_moment(reviewed).day == 2
    assert trigger_moment(replace(reviewed, reviewed_at=""), reviewed_only=True).day == 2


def test_a_review_stamped_after_the_rule_took_effect_makes_an_earlier_story_announceable():
    from dataclasses import replace

    rules = [{"storyTypes": ["post"], "sections": [], "minStars": 4, "effectiveFrom": "2026-11-13T09:00:00Z"}]
    early = story(published_at="2026-11-01T09:00:00Z", rated_at="2026-11-02T09:00:00Z")
    settings = {"mode": "on", "rules": rules, "requireReviewedSource": True}
    assert verdict(early, settings).reason == "before_rule"
    assert verdict(replace(early, reviewed_at="2026-11-14T09:00:00Z"), settings).eligible
    assert verdict(replace(early, reviewed_at="2026-11-12T09:00:00Z"), settings).reason == "before_rule"
