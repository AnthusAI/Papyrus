"""The facts check of an X draft reads a model's sentences as prose (the behaviour is features_backend/announcements/x-announcement-recovery.feature)."""
from papyrus_content import fact_check

STORY = ("Money helped only a little. In the paid versions, people earned 10 US cents for each right answer and lost 10 cents for each wrong one. "
         "With the assistant there, they still declined at most 8% of the questions.")


def literal(claim: str, *, prose: bool) -> list[dict]:
    return fact_check.literal_check(claim, [STORY], prose=prose)


def test_a_sentence_opened_by_a_capitalised_ordinary_word_is_not_a_name_the_story_must_contain():
    claim = "Paying for accuracy helped only a little."
    assert literal(claim, prose=False) == [{"term": "Paying", "kind": "name"}]
    assert literal(claim, prose=True) == []


def test_a_name_inside_the_sentence_is_still_checked_as_prose():
    assert literal("Money helped, said Walter Quattrociocchi.", prose=True) == [{"term": "Walter", "kind": "name"}, {"term": "Quattrociocchi", "kind": "name"}]
    assert {row["term"] for row in literal("Paying Walter helped only a little.", prose=True)} >= {"Walter"}   # a name of two words is always checked


def test_check_claims_takes_prose_down_to_the_literal_check():
    def supports(claim, cited, info=None):
        return {"verdict": "supported", "quotes": ["Money helped only a little."], "explanation": "", "attribution_lost": False, "claim_is_only_about_source_limits": False}

    claims = [{"claim": "Paying for accuracy helped only a little.", "sources": ["story"]}]
    held = fact_check.check_claims(claims, {"story": STORY}, judge=supports)["claims"][0]
    assert held["verdict"] == fact_check.NOT_SHOWN and held["literal"]["unmatched"]
    passed = fact_check.check_claims(claims, {"story": STORY}, judge=supports, prose=True)["claims"][0]
    assert passed["verdict"] == fact_check.VERIFIED and passed["literal"]["unmatched"] == []
