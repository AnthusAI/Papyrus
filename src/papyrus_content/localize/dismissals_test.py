from papyrus_content.localize.dismissals import summarize


def run(language, shown, dismissed, corrections=()):
    return {"target": {"language": language}, "evaluation": {"language": language, "shown": shown, "dismissed": dismissed}, "corrections": list(corrections)}


def test_the_dismissals_of_a_check_are_counted_per_language_with_the_corrections_that_voided_them() -> None:
    overruled = {"blocks": [{"block": 2, "voidedDismissals": [{"policy": "bilingual-judge", "key": "k", "reason": "r"}]}, {"block": 3}]}
    found = summarize([run("es-419", {"bilingual-judge": 3, "glossary": 2}, {"bilingual-judge": 2}, [overruled]), run("es-419", {"bilingual-judge": 1}, {}),
                       run("zh-Hans", {"names": 4}, {"names": 4})])
    assert found["es-419"]["bilingual-judge"] == {"shown": 4, "dismissed": 2, "overruled": 1, "dismissedShare": 0.5}
    assert found["es-419"]["glossary"] == {"shown": 2, "dismissed": 0, "overruled": 0, "dismissedShare": 0.0}
    assert found["zh-Hans"]["names"]["dismissedShare"] == 1.0 and list(found) == ["es-419", "zh-Hans"]


def test_a_check_only_overruled_has_no_share_and_no_provenance_means_no_rows() -> None:
    assert summarize([{"target": {"language": "es-419"}, "corrections": [{"blocks": [{"voidedDismissals": [{"policy": "names"}]}]}]}]) == {
        "es-419": {"names": {"shown": 0, "dismissed": 0, "overruled": 1, "dismissedShare": None}}}
    assert summarize([]) == {}
