"""A channel's shape sets how a draft is measured and told its limit (the behaviour is features_backend/announcements/linkedin-announcements.feature)."""
from papyrus_content.announcements import drafting
from papyrus_content.announcements.eligibility import StoryFacts
from papyrus_content.announcements.post_shape import LINKEDIN_SHAPE, SHAPES, X_SHAPE

STORY = StoryFacts(lineage_id="L1", item_id="I1", version_number=1, story_type="article", section=None, published=True, retired=False, stars=4,
                   title="Agents arrive", dek="A look at what changed.", summary="Agents now run unattended.", body="Agents now run unattended.", path="/articles/1/agents")
LINK = "https://site.example/articles/1/agents"


def supports_everything(claim, cited, info=None):
    return {"verdict": "supported", "quotes": [claim], "explanation": "", "attribution_lost": False, "claim_is_only_about_source_limits": False}


def drafter(text):
    return lambda system, user, schema: {"text": text, "hashtags": []}


def test_x_keeps_its_limit_and_its_words():
    system, _ = drafting.prompt(STORY, "Voice: plain.")
    assert f"weigh at most {X_SHAPE.draft_weight} on X" in system and "X account" in system


def test_linkedin_is_told_its_own_limit_in_characters():
    system, _ = drafting.prompt(STORY, "Voice: plain.", shape=LINKEDIN_SHAPE)
    assert f"be at most {LINKEDIN_SHAPE.draft_weight} characters" in system and "LinkedIn account" in system and " on X" not in system


def test_a_post_that_fits_linkedin_but_not_x_passes_on_linkedin():
    words = "Agents now run unattended. " * 20
    tagged = LINKEDIN_SHAPE.tagged_link("https://site.example/articles/1/agents")
    on_linkedin = drafting.draft_announcement(STORY, tagged, guidelines="Voice: plain.", llm=drafter(words.strip()), judge=supports_everything, shape=LINKEDIN_SHAPE)
    on_x = drafting.draft_announcement(STORY, X_SHAPE.tagged_link("https://site.example/articles/1/agents"), guidelines="Voice: plain.", llm=drafter(words.strip()), judge=supports_everything)
    assert {check["name"]: check["passed"] for check in on_linkedin.checks}["length"] is True
    assert {check["name"]: check["passed"] for check in on_x.checks}["length"] is False


def test_a_linkedin_draft_over_the_house_limit_names_linkedin():
    long_words = "Agents now run unattended. " * 60
    draft = drafting.draft_announcement(STORY, LINK, guidelines="Voice: plain.", llm=drafter(long_words.strip()), judge=supports_everything, shape=LINKEDIN_SHAPE)
    assert any(problem.startswith("Too long for LinkedIn by") for problem in draft.failures)


def test_each_channel_tags_its_links_with_its_own_source():
    assert "utm_source=x&" in X_SHAPE.tagged_link(LINK) and "utm_source=linkedin&" in LINKEDIN_SHAPE.tagged_link(LINK)
    assert set(SHAPES) == {"x", "linkedin"}
