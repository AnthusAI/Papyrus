"""Public id claims: one row per id, a conditional create, owned by a language group."""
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
    assert (first, second) == ("0a0a0a0a", "0b0b0b0b") and list(client.tables["PublicIdClaim"]) == ["0b0b0b0b"]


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
        "draft-v2": {"id": "draft-v2", "lineageId": "draft", "type": "article", "stage": "copywriting", "headStageKey": "copywriting", "versionState": "current"},
        "step-1": {"id": "step-1", "lineageId": "step", "type": "sub-task", "stage": "idea", "headStageKey": "idea", "versionState": "current"},
    }
    report = run_backfill(client, apply=True)
    assert report["claimed"] == 1 and list(client.tables["PublicIdClaim"]) == [computed_public_id("draft")]
    assert run_backfill(client, apply=True)["present"] == 1
