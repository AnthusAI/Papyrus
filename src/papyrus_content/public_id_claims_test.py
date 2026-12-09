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
