"""A version's MediaAsset rows carry the version's tenant, whatever the saving client's own scope (PPY-716252).

``Site`` is the authoring client of a site whose client has no tenant scope: like the real client in that case, it stamps nothing, so a row keeps exactly the
``tenantId`` it is given. The Story's rows carry the tenant "ours", as Machines on Machines' rows do.
"""
from __future__ import annotations

import json

from papyrus_content.markus_import import media_id_for
from papyrus_content.mcp_story_transaction import persist_agent_story_version
from papyrus_content.mcp_story_transaction_test import Dynamo
from papyrus_content.publishing import ItemFields, save_item
from papyrus_content.story_operations_test import Site
from papyrus_content.story_reporting import save_story_version, version_media_row

TENANT = "ours"
COVER = "assets/story/cover.png"
FRONT_MATTER = f"title: Story\nimage: {COVER}\n"


def tenant_story(*, cover: bool, cover_tenant: str | None = TENANT) -> Site:
    client = Site()
    first = save_item(client, ItemFields(id="story-v1", type="article", slug="story", section="articles", body_markus="Text.\n",
                                         front_matter_yaml=FRONT_MATTER if cover else "title: Story\n", aliases=[]), actor="AI", now="2026-01-01T00:00:00Z")
    client.update_record("Item", {"id": first["id"], "lineageId": "story", "versionState": "current", "updatedAt": "revision", "tenantId": TENANT})
    if cover:
        client.upsert("MediaAsset", {"id": media_id_for("story-v1", COVER), "itemId": "story-v1", "type": "image", "role": "body", "sortKey": "1", "alt": "Cover",
                                     "storagePath": f"media/{COVER}", **({"tenantId": cover_tenant} if cover_tenant else {}), "metadata": json.dumps({"srcPath": COVER, "sha256": "abc"})})
    return client


def cover_row(item_id: str) -> dict:
    """The row ``stories save-revision-from-files --images`` builds for a new file (``PlannedStoryImage.media_row``): it names no tenant."""
    return {"id": media_id_for(item_id, COVER), "itemId": item_id, "type": "image", "role": "body", "sortKey": f"000#{COVER}", "storagePath": f"media/{COVER}",
            "alt": "cover.png", "metadata": json.dumps({"srcPath": COVER, "sha256": "abc"})}


def media_rows_of(client, item_id):
    return client.list_by_index("mediaAssetsByItemAndSortKey", item_id)


def test_a_row_takes_its_versions_tenant_and_a_version_with_none_leaves_it_as_it_was():
    assert version_media_row({"id": "m"}, {"tenantId": TENANT}) == {"id": "m", "tenantId": TENANT}
    assert version_media_row({"id": "m", "tenantId": "stale"}, {"tenantId": TENANT})["tenantId"] == TENANT
    assert version_media_row({"id": "m"}, {}) == {"id": "m"}


def test_a_new_picture_saved_by_a_client_with_no_tenant_scope_carries_the_storys_tenant():
    client = tenant_story(cover=False)
    record = save_story_version(client, "story", front_matter_yaml=FRONT_MATTER, body_markus="Text.\n", actor="papyrus-cli", change_reason="Add the cover",
                                media_rows=lambda item_id: [cover_row(item_id)])
    assert record["tenantId"] == TENANT
    rows = media_rows_of(client, record["id"])
    assert [(row["id"], row.get("tenantId")) for row in rows] == [(media_id_for(record["id"], COVER), TENANT)]


def test_a_picture_carried_to_the_next_version_carries_the_storys_tenant_even_from_a_row_saved_without_one():
    client = tenant_story(cover=True, cover_tenant=None)   # Machines on Machines' v11 row, 2026-12-11
    record = save_story_version(client, "story", front_matter_yaml=FRONT_MATTER, body_markus="Text, edited.\n", actor="papyrus-cli", change_reason="Edit")
    assert [row.get("tenantId") for row in media_rows_of(client, record["id"])] == [TENANT]


def test_the_agent_transaction_gives_an_added_picture_the_versions_tenant():
    client = tenant_story(cover=False)
    captured = {}
    save_story_version(client, "story", front_matter_yaml=FRONT_MATTER, body_markus="Text.\n", actor="AI", change_reason="Add the cover",
                       expected_current_id="story-v1", atomic_persist=lambda lineage, current, record: captured.update(record=record))
    record = captured["record"]
    dynamo = Dynamo()
    persist_agent_story_version(client, "table", dynamo, "story", "story-v1", "revision", record, activity_table="Activity", media_table="Media",
                                added_media_rows=lambda item_id: [cover_row(item_id)])
    puts = [item["Put"]["Item"] for item in dynamo.calls[0]["TransactItems"] if "Put" in item and item["Put"]["TableName"] == "Media"]
    assert [put.get("tenantId") for put in puts] == [{"S": TENANT}]
