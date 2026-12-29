from __future__ import annotations

import copy

from procedures.newsroom.tests.fake_client import FakeAuthoringClient

from ..publishing import ItemFields, publish_item, published_item_id_for, save_item
from ..story_reporting import save_story_version
from .restore import plan_restore, restore
from .sync import front_matter_of

NOW = "2026-12-29T12:00:00Z"
STAMPED = "title: Acme Loom\nentityKey: maker--acme-loom\nkind: maker\nreview:\n  actor: human\n  name: Ada Reader\n  'on': 2026-10-22\n"


def seeded(count: int = 3):
    client = FakeAuthoringClient()
    for number in range(count):
        save_item(client, ItemFields(type="wiki_page", slug=f"page-{number}", section="wiki", front_matter_yaml=STAMPED.replace("Acme", f"Acme {number}"),
                                     body_markus=f"# Page {number}\n\nOld words {number}.\n", aliases=[], id=f"item-wiki-page-{number}"), actor="t", now=NOW)
    return client


def backup_of(client):
    pages = []
    for row in client.tables["Item"].values():
        pages.append({"action": "revise", "section": "wiki", "slug": row["slug"], "lineageId": row["lineageId"], "itemId": row["id"],
                      "livePublishedSourceItemId": None, "row": copy.deepcopy(row)})
    return {"pages": pages}


def working(client, lineage):
    rows = [row for row in client.tables["Item"].values() if row["lineageId"] == lineage]
    return max(rows, key=lambda row: row["versionNumber"]), len(rows)


def test_a_dry_run_lists_every_save_and_writes_nothing():
    client = seeded()
    backup = backup_of(client)
    for page in backup["pages"]:  # the plan was accepted: every page changed
        save_story_version(client, page["lineageId"], front_matter_yaml="title: New\n", body_markus="New words.\n", actor="sync", change_reason="wiki-sync", now=NOW)
    before = copy.deepcopy(client.tables["Item"])
    assert restore(client, backup, apply=False) == {"saves": 3, "alreadyRestored": 0, "published": 0}
    assert client.tables["Item"] == before


def test_a_real_round_trip_puts_every_page_back_as_a_new_version():
    client = seeded()
    backup = backup_of(client)
    for page in backup["pages"]:
        save_story_version(client, page["lineageId"], front_matter_yaml="title: New\n", body_markus="New words.\n", actor="sync", change_reason="wiki-sync", now=NOW)
    assert restore(client, backup, apply=True, now=NOW) == {"saves": 3, "alreadyRestored": 0, "published": 0}
    for page in backup["pages"]:
        row, versions = working(client, page["lineageId"])
        assert versions == 3 and row["versionNumber"] == 3  # nothing deleted: original, the change, the restore
        assert row["bodyMarkus"] == page["row"]["bodyMarkus"] and front_matter_of(row) == front_matter_of(page["row"])
        assert front_matter_of(row)["review"]["actor"] == "human"  # the stored review stamp comes back with it
        assert "backup version" in row["changeReason"]


def test_a_second_restore_finds_nothing_left_to_do():
    client = seeded()
    backup = backup_of(client)
    save_story_version(client, backup["pages"][0]["lineageId"], front_matter_yaml="title: New\n", body_markus="New words.\n", actor="sync", change_reason="wiki-sync", now=NOW)
    assert restore(client, backup, apply=True, now=NOW) == {"saves": 1, "alreadyRestored": 2, "published": 0}
    assert restore(client, backup, apply=True, now=NOW) == {"saves": 0, "alreadyRestored": 3, "published": 0}
    assert all(entry["alreadyRestored"] for entry in plan_restore(backup, client.list_records("Item")))


def test_publish_puts_live_only_the_restored_pages_never_other_drafts():
    client = seeded()
    for row in list(client.tables["Item"].values()):
        publish_item(client, row["id"], actor="t", now=NOW)
    backup = backup_of(client)
    for page in backup["pages"]:
        page["livePublishedSourceItemId"] = page["itemId"]
    other = ItemFields(type="wiki_page", slug="unrelated", section="wiki", front_matter_yaml=STAMPED, body_markus="Unrelated draft.\n", aliases=[], id="item-wiki-unrelated")
    save_item(client, other, actor="t", now=NOW)
    first = backup["pages"][0]["lineageId"]
    save_story_version(client, first, front_matter_yaml=STAMPED, body_markus="New words.\n", actor="sync", change_reason="wiki-sync", now=NOW)
    assert restore(client, backup, apply=True, publish=True, now=NOW) == {"saves": 1, "alreadyRestored": 2, "published": 1}
    live = client.get_record("PublishedItem", published_item_id_for(first))
    assert "Old words" in live["bodyMarkus"]
    assert client.get_record("Item", "item-wiki-unrelated")["status"] == "draft"
