"""Public id claims: one row per id, a conditional create, owned by a language group."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
from fake_client import FakeAuthoringClient  # noqa: E402

from .public_id_claims import PublicIdTaken, claim_for_publish, claim_id, claim_public_id, release_public_id, run_backfill  # noqa: E402


def test_the_same_group_may_claim_again_and_another_group_may_not():
    client = FakeAuthoringClient()
    claim_public_id(client, "0a0a0a0a", "group-1")
    claim_public_id(client, "0a0a0a0a", "group-1")
    with pytest.raises(PublicIdTaken, match="0a0a0a0a"):
        claim_public_id(client, "0a0a0a0a", "group-2")
    assert list(client.tables["PublicIdClaim"]) == ["0a0a0a0a"]


def test_a_tenants_claims_are_prefixed_with_the_tenant():
    client = FakeAuthoringClient()
    client.tenant_id = "acme"
    claim_public_id(client, "0a0a0a0a", "group-1")
    assert claim_id(client, "0a0a0a0a") == "acme#0a0a0a0a" and "acme#0a0a0a0a" in client.tables["PublicIdClaim"]


def test_only_the_owner_releases_a_claim():
    client = FakeAuthoringClient()
    claim_public_id(client, "0a0a0a0a", "group-1")
    assert not release_public_id(client, "0a0a0a0a", "group-2") and "0a0a0a0a" in client.tables["PublicIdClaim"]
    assert release_public_id(client, "0a0a0a0a", "group-1") and client.tables["PublicIdClaim"] == {}


def test_a_story_that_changes_its_pinned_id_releases_the_old_claim():
    client = FakeAuthoringClient()
    item = {"id": "i1", "lineageId": "story-1", "languageGroupId": "story-1", "language": "en"}
    first = claim_for_publish(client, item, {"publicId": "0a0a0a0a"}, None)
    previous = {"id": "published-i1", "itemLineageId": "story-1", "languageGroupId": "story-1", "metadata": {"publicId": "0a0a0a0a"}}
    second = claim_for_publish(client, item, {"publicId": "0b0b0b0b"}, previous)
    assert (first.public_id, second.public_id) == ("0a0a0a0a", "0b0b0b0b") and list(client.tables["PublicIdClaim"]) == ["0b0b0b0b"]


def test_the_backfill_plans_without_writing_and_never_overwrites():
    client = FakeAuthoringClient()
    rows = [{"id": "p1", "itemLineageId": "s1", "languageGroupId": "s1", "metadata": {"publicId": "0c0c0c0c"}},
            {"id": "p2", "itemLineageId": "s2", "languageGroupId": "s2", "metadata": {"publicId": "0c0c0c0c"}}]
    client.tables["PublishedItem"] = {row["id"]: row for row in rows}
    planned = run_backfill(client, apply=False)
    assert planned["claimed"] == 1 and len(planned["clashes"]) == 1
    assert client.tables.get("PublicIdClaim", {}) == {}
    written = run_backfill(client, apply=True)
    assert written["claimed"] == 1 and [clash["publicId"] for clash in written["clashes"]] == ["0c0c0c0c"]
    assert client.tables["PublicIdClaim"]["0c0c0c0c"]["languageGroupId"] == "s1"


def test_a_new_story_claims_its_computed_id_when_it_is_created():
    from .public_id_claims import claim_new_story
    from .story_public_id import computed_public_id

    client = FakeAuthoringClient()
    assert claim_new_story(client, {"id": "s1-v1", "lineageId": "s1"}) is None
    claim = client.tables["PublicIdClaim"][computed_public_id("s1")]
    assert (claim["languageGroupId"], claim["itemLineageId"]) == ("s1", "s1")


def test_a_new_story_whose_computed_id_is_taken_is_given_a_fresh_one():
    from .public_id_claims import claim_new_story
    from .story_public_id import computed_public_id

    client = FakeAuthoringClient()
    claim_public_id(client, computed_public_id("s1"), "someone-else")
    fresh = iter(["0d0d0d0d"])
    assert claim_new_story(client, {"id": "s1-v1", "lineageId": "s1"}, fresh_id=lambda: next(fresh)) == "0d0d0d0d"
    assert client.tables["PublicIdClaim"]["0d0d0d0d"]["languageGroupId"] == "s1"


def test_a_new_story_that_pins_a_taken_id_is_refused():
    from .public_id_claims import claim_new_story

    client = FakeAuthoringClient()
    claim_public_id(client, "0e0e0e0e", "someone-else")
    with pytest.raises(PublicIdTaken):
        claim_new_story(client, {"id": "s1-v1", "lineageId": "s1"}, {"publicId": "0e0e0e0e"})


def test_the_backfill_claims_stories_that_were_never_published():
    from .story_public_id import computed_public_id

    client = FakeAuthoringClient()
    client.tables["Item"] = {
        "draft-v2": {"id": "draft-v2", "lineageId": "draft", "type": "article", "stage": "reporting", "headStageKey": "reporting", "versionState": "current"},
        "step-1": {"id": "step-1", "lineageId": "step", "type": "sub-task", "stage": "idea", "headStageKey": "idea", "versionState": "current"},
    }
    report = run_backfill(client, apply=True)
    assert report["claimed"] == 1 and list(client.tables["PublicIdClaim"]) == [computed_public_id("draft")]
    assert run_backfill(client, apply=True)["present"] == 1


class _Projector:
    """Answers pre_switch_page_key as the standard projector does for a directory-style site: the slug page and the id page."""

    def pre_switch_page_key(self, summary):
        return (f"articles/{summary.slug}/index.html", f"articles/{'x' * 8}/index.html") if summary.type == "article" else None


def _published(slug, language="en", group=None):
    return {"id": f"published-{slug}", "itemLineageId": slug, "languageGroupId": group or slug, "language": language, "type": "article",
            "slug": slug, "section": None, "metadata": {"frontMatterYaml": "title: x\n"}}


def test_the_pre_switch_pages_are_written_on_the_claim_and_the_published_row_once():
    from .public_id_claims import LEGACY_PATHS_KEY, PreSwitchRefused, legacy_paths_of, run_record_pre_switch
    from .story_public_id import computed_public_id

    client = FakeAuthoringClient()
    client.tables["PublishedItem"] = {row["id"]: row for row in (_published("the-sound"), _published("el-sonido", "es-419", "the-sound"))}
    with pytest.raises(PreSwitchRefused, match="backfill-public-id-claims"):
        run_record_pre_switch(client, _Projector(), apply=True)
    run_backfill(client, apply=True)
    planned = run_record_pre_switch(client, _Projector(), apply=False)
    assert planned["pages"] == 2 and not legacy_paths_of(client.tables["PublicIdClaim"][computed_public_id("the-sound")])
    run_record_pre_switch(client, _Projector(), apply=True)
    claim = client.tables["PublicIdClaim"][computed_public_id("the-sound")]
    assert legacy_paths_of(claim) == {"en": "articles/the-sound/index.html", "es-419": "articles/el-sonido/index.html"}
    assert client.tables["PublishedItem"]["published-el-sonido"]["metadata"]
    metadata = client.tables["PublishedItem"]["published-the-sound"]["metadata"]
    metadata = json.loads(metadata) if isinstance(metadata, str) else metadata
    assert metadata[LEGACY_PATHS_KEY]["en"] == "articles/the-sound/index.html" and metadata["frontMatterYaml"] == "title: x\n"
    with pytest.raises(PreSwitchRefused, match="never grow"):
        run_record_pre_switch(client, _Projector(), apply=True)


def test_a_publish_carries_the_claims_pre_switch_pages_and_a_new_story_has_none():
    from .public_id_claims import LEGACY_PATHS_KEY

    client = FakeAuthoringClient()
    item = {"id": "i1", "lineageId": "story-1", "languageGroupId": "story-1", "language": "en"}
    assert claim_for_publish(client, item, {}, None).legacy_paths == {}
    claim = next(iter(client.tables["PublicIdClaim"].values()))
    claim[LEGACY_PATHS_KEY] = json.dumps({"en": "articles/old/index.html"})
    assert claim_for_publish(client, item, {}, None).legacy_paths == {"en": "articles/old/index.html"}


def test_the_summary_takes_its_own_languages_pre_switch_page():
    from .projection.source import summary_from_row

    row = {**_published("el-sonido", "es-419", "the-sound"), "metadata": {"legacyPaths": {"en": "articles/the-sound/index.html", "es-419": "es/articles/el-sonido/index.html"}}}
    assert summary_from_row(row).legacy_key == "es/articles/el-sonido/index.html"
    assert summary_from_row(_published("fresh")).legacy_key is None


def test_a_translations_publish_claims_the_original_lineage_and_the_listing_finds_old_rows_that_name_a_translation():
    from .public_id_claims import CLAIM_MODEL, claim_for_publish, claims_naming_a_translation, claim_id
    from .story_public_id import computed_public_id
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
    from fake_client import FakeAuthoringClient

    original = "content-item-the-sound-1a2b3c4d"
    translation_row = {"lineageId": f"{original}--es-419", "languageGroupId": original, "language": "es-419"}
    client = FakeAuthoringClient()
    claimed = claim_for_publish(client, translation_row, {}, None)
    stored = client.get_record(CLAIM_MODEL, claim_id(client, claimed.public_id))
    assert stored["itemLineageId"] == original

    old_public_id = computed_public_id("content-item-other-9f8e7d6c")
    client.create_record_if_absent(CLAIM_MODEL, {"id": claim_id(client, old_public_id), "publicId": old_public_id, "languageGroupId": "content-item-other-9f8e7d6c",
                                                 "itemLineageId": "content-item-other-9f8e7d6c--zh-Hans"})
    client.list_tenant_rows = lambda model, fields: list(client.tables[model].values())
    assert claims_naming_a_translation(client) == [{"publicId": old_public_id, "recordedLineage": "content-item-other-9f8e7d6c--zh-Hans", "originalLineage": "content-item-other-9f8e7d6c"}]
