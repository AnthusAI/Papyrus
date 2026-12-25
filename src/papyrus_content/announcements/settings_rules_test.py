"""The announcement rules as a list: what may be saved, what each rule's ``effectiveFrom`` is, and that nothing reads the old single rule
(features_backend/announcements/announcement-settings.feature and announcement-rule-list.feature tell the whole story)."""
from __future__ import annotations

import pytest

from papyrus_content.announcements.fakes import MemoryDocument
from papyrus_content.announcements.settings import (
    DEFAULT_SETTINGS,
    AnnouncementSettings,
    stamp_effective_from,
    validate,
    validate_rules,
)
from papyrus_content.announcements.rules import SettingsIncomplete, view
from papyrus_content.announcements.x_account import AnnouncementError

PRICES = {"createPost": 1, "createPostWithUrl": 1, "deletePost": 1, "readPost": 1, "asOf": "2026-11-12"}


def refused(value) -> AnnouncementError:
    with pytest.raises(AnnouncementError) as error:
        validate_rules(value)
    return error.value


def test_a_valid_list_is_kept_in_order_with_types_in_their_own_order_and_sections_without_repeats():
    assert validate_rules([{"storyTypes": ["post", "article"], "minStars": 4, "sections": ["ai", "ai", "security"]}, {"storyTypes": ["post"], "minStars": 5}]) == [
        {"storyTypes": ["article", "post"], "sections": ["ai", "security"], "minStars": 4}, {"storyTypes": ["post"], "sections": [], "minStars": 5}]


def test_no_rules_is_a_list_that_announces_nothing_and_none_means_the_same():
    assert validate_rules([]) == [] and validate_rules(None) == []


@pytest.mark.parametrize("value, code, words", [
    ({"storyTypes": ["article"], "minStars": 5}, "rules_invalid", "Rules are a list"),
    ("article", "rules_invalid", "Rules are a list"),
    (["article"], "rules_invalid", "Rule 1 is not a rule"),
    ([{"storyTypes": [], "minStars": 5}], "types_invalid", "Rule 1 has no Story types. Choose Articles, Posts or both."),
    ([{"minStars": 5}], "types_invalid", "Rule 1 has no Story types"),
    ([{"storyTypes": ["article"], "minStars": 5}, {"storyTypes": ["poster"], "minStars": 5}], "types_invalid", "Rule 2 names 'poster'"),
    ([{"storyTypes": ["reference"], "minStars": 5}], "types_invalid", "References are never announced"),
    ([{"storyTypes": ["article"]}], "stars_invalid", "Rule 1 needs a minimum star rating from 3 to 5."),
    ([{"storyTypes": ["article"], "minStars": True}], "stars_invalid", "Rule 1 needs a minimum star rating"),
    ([{"storyTypes": ["article"], "minStars": "5"}], "stars_invalid", "Rule 1 needs a minimum star rating"),
    ([{"storyTypes": ["article"], "minStars": 4.5}], "stars_invalid", "Rule 1 needs a minimum star rating"),
    ([{"storyTypes": ["article"], "minStars": 2}], "below_quality_floor", "Rule 1 can't go below your quality floor of 3 stars."),
    ([{"storyTypes": ["article"], "minStars": 6}], "stars_invalid", "Star ratings stop at 5 (rule 1)."),
    ([{"storyTypes": ["article"], "minStars": 5, "sections": "ai"}], "sections_invalid", "Rule 1: sections must be a list of section names."),
    ([{"storyTypes": ["article"], "minStars": 5, "sections": [""]}], "sections_invalid", "sections must be a list"),
    ([{"storyTypes": ["article"], "minStars": 5, "color": "red"}], "rule_field_unknown", "'color'"),
    ([{"storyTypes": ["article"], "minStars": 5, "requireReviewedSource": True}], "rule_field_unknown", "'requireReviewedSource'"),
    ([{"storyTypes": ["article"], "minStars": 5}, {"storyTypes": ["article"], "minStars": 5}], "rule_repeated", "Rule 2 repeats rule 1."),
    ([{"storyTypes": ["article", "post"], "minStars": 4, "sections": ["a", "b"]}, {"storyTypes": ["post", "article"], "minStars": 4, "sections": ["b", "a"]}], "rule_repeated", "Rule 2 repeats rule 1."),
])
def test_every_way_a_rule_can_be_wrong_has_its_own_sentence(value, code, words):
    error = refused(value)
    assert error.code == code and words in error.message, (error.code, error.message)


def test_two_rules_for_the_same_type_are_fine_when_they_mean_different_things():
    assert len(validate_rules([{"storyTypes": ["article"], "minStars": 5}, {"storyTypes": ["article"], "minStars": 4}, {"storyTypes": ["article"], "minStars": 4, "sections": ["ai"]}])) == 3


def test_the_server_stamps_a_new_rule_and_keeps_the_time_of_a_rule_that_still_means_the_same():
    stored = [{"storyTypes": ["article"], "sections": [], "minStars": 5, "effectiveFrom": "2026-11-01T00:00:00Z"}]
    proposed = validate_rules([{"storyTypes": ["post"], "minStars": 4, "effectiveFrom": "2020-01-01T00:00:00Z"}, {"storyTypes": ["article"], "minStars": 5, "effectiveFrom": "2030-01-01T00:00:00Z"}])
    assert [rule["effectiveFrom"] for rule in stamp_effective_from(proposed, stored, "2026-12-01T00:00:00Z")] == ["2026-12-01T00:00:00Z", "2026-11-01T00:00:00Z"]


def test_a_changed_bar_types_or_sections_starts_the_rule_again_and_removing_a_rule_changes_no_other():
    stored = [{"storyTypes": ["article"], "sections": [], "minStars": 5, "effectiveFrom": "T1"}, {"storyTypes": ["post"], "sections": [], "minStars": 4, "effectiveFrom": "T2"}]
    for changed in ({"storyTypes": ["article"], "minStars": 4}, {"storyTypes": ["article", "post"], "minStars": 5}, {"storyTypes": ["article"], "minStars": 5, "sections": ["ai"]}):
        assert stamp_effective_from(validate_rules([changed]), stored, "NOW")[0]["effectiveFrom"] == "NOW"
    assert [rule["effectiveFrom"] for rule in stamp_effective_from(validate_rules([{"storyTypes": ["post"], "minStars": 4}]), stored, "NOW")] == ["T2"]


def test_a_stored_rule_with_no_time_is_not_trusted_to_keep_one():
    stored = [{"storyTypes": ["article"], "sections": [], "minStars": 5}]
    assert stamp_effective_from(validate_rules([{"storyTypes": ["article"], "minStars": 5}]), stored, "NOW")[0]["effectiveFrom"] == "NOW"
    assert stamp_effective_from(validate_rules([{"storyTypes": ["article"], "minStars": 5}]), {"storyTypes": ["article"]}, "NOW")[0]["effectiveFrom"] == "NOW"


def base(**changes):
    return {**DEFAULT_SETTINGS, "prices": PRICES, **changes}


def test_dry_run_and_on_need_a_rule_but_off_does_not():
    assert validate(base(mode="off"), "not_connected")["rules"] == []
    for mode in ("dry_run", "on"):
        with pytest.raises(AnnouncementError) as error:
            validate(base(mode=mode), "connected")
        assert error.value.code == "rules_needed" and error.value.message == "Add at least one rule before choosing Dry run or On."


def test_native_cover_is_off_by_default_and_requires_a_site_configured_upload_price_when_enabled():
    assert validate(base(), "not_connected")["requireNativeImage"] is False
    with pytest.raises(AnnouncementError) as error:
        validate(base(requireNativeImage=True), "connected")
    assert error.value.code == "native_image_price_needed"
    saved = validate(base(requireNativeImage=True, prices={**PRICES, "mediaUpload": 0.01}), "connected")
    assert saved["requireNativeImage"] is True and saved["prices"]["mediaUpload"] == 0.01


def test_reviewed_only_is_gone_a_save_that_names_it_is_refused_and_a_stored_one_is_dropped_on_the_next_save():
    with pytest.raises(AnnouncementError) as error:
        validate(base(requireReviewedSource=True, rules=[{"storyTypes": ["article"], "minStars": 5}]), "connected")
    assert error.value.code == "setting_removed" and "Story checklist" in error.value.message
    document = MemoryDocument()
    document.put({"mode": "off", "rules": [], "requireReviewedSource": True, "budget": 4})
    settings = AnnouncementSettings(document, lambda: 0.0)
    with pytest.raises(SettingsIncomplete) as read:
        view(settings.read(), {})
    assert "requireReviewedSource" in str(read.value) and "next deploy rewrites" in str(read.value)
    saved = settings.save({"budget": 5}, "connected")
    assert "requireReviewedSource" not in saved and "requireReviewedSource" not in document.document
    settings.store.put({**document.document, "requireReviewedSource": False})
    settings.pause("manual", "Paused by hand.", "ryan", "2026-12-13T10:00:00Z")
    assert "requireReviewedSource" not in document.document


def test_saving_stamps_the_rules_with_the_clock_and_a_check_writes_nothing():
    document, now = MemoryDocument(), [1_800_000_000.0]
    settings = AnnouncementSettings(document, lambda: now[0])
    proposed = {"rules": [{"storyTypes": ["article"], "minStars": 5}]}
    would = settings.checked(proposed, "connected")
    assert would["rules"][0]["effectiveFrom"] == "2027-01-15T08:00:00Z" and document.document is None
    saved = settings.save(proposed, "connected")
    assert saved["rules"] == would["rules"] and document.document["rules"] == would["rules"]
    now[0] += 86400
    assert settings.save({**proposed, "mode": "off"}, "connected")["rules"][0]["effectiveFrom"] == "2027-01-15T08:00:00Z"


def test_the_old_single_rule_is_never_read():
    document = MemoryDocument()
    document.put({"mode": "off", "rules": {"minStars": 5, "storyTypes": ["article"], "sections": [], "requireReviewedSource": False}})
    with pytest.raises(AnnouncementError) as error:
        AnnouncementSettings(document, lambda: 0.0).read()
    assert error.value.code == "settings_not_migrated" and "being moved to the new list shape" in error.value.message


def test_the_old_article_threads_setting_is_gone_and_a_stored_one_is_dropped_on_the_next_save():
    """Automatic thread drafting is off (PPY-0459bb): a thread is a person's work, so the setting that asked the machine for one no longer exists."""
    assert "articleThreads" not in DEFAULT_SETTINGS and "articleThreads" not in validate(base(articleThreads=True), "connected")
