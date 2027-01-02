"""`postSinceHours` in a router config: the router posts decisions for (and sends predictions of) only items observed within the last N hours.

The bound is a range read of the sparse `routing` index (`gsi1sk >= since`), so older rows are never read, never posted and never changed. The
`decided` partition (References still to deliver for items already decided) is not bounded. Offline: the router tests' in-memory table and
scripted machine API. features_backend/monitoring/monitoring-router-post-since.feature tells the same story in prose.
"""
from copy import deepcopy

import pytest

from papyrus_content import monitoring_router as mr
from papyrus_content import reference_prediction_queue as queue
from papyrus_content.monitoring import _iso
from papyrus_content.monitoring_cloud import DynamoStore, run_collection
from papyrus_content.monitoring_view import TableViewStore
from procedures.newsroom.tests.test_monitoring_router import (
    COLLECTOR_CONFIG, ENDPOINT, FEED, Delivery, FakeTable, LabAppSync, go, router_config, routing_of, setup_router)

NOW = 1_796_900_000          # the run's clock (December 2026)
HOUR = 3600
OLD_ITEM, NEW_ITEM = "101", "102"   # the Hacker News ids of the story observed 72 hours ago and the one observed 2 hours ago
ITEMS = FEED.split(b"<item>")
OLD_FEED = ITEMS[0] + b"<item>" + ITEMS[1] + b"</channel></rss>"
NEW_FEED = ITEMS[0] + b"<item>" + ITEMS[2] + b"</channel></rss>"
ENDPOINT_ANTH = ENDPOINT.replace("abc123", "api0")
CORPUS = "knowledge-corpus-anth-us"


def old_and_new_table() -> FakeTable:
    """Two collected stories: one observed 72 hours before NOW, one observed 2 hours before NOW."""
    table = FakeTable()
    table.put_item(COLLECTOR_CONFIG)
    run_collection(DynamoStore(table), "hn", fetch=lambda url: OLD_FEED, now=NOW - 72 * HOUR)
    run_collection(DynamoStore(table), "hn", fetch=lambda url: NEW_FEED, now=NOW - 2 * HOUR)
    return table


def posted_items(cyclotron) -> set[str]:
    """The item ids the router asked the lab to decide (per-publication posts)."""
    return {call[2]["payload"]["item"]["id"] for call in cyclotron.posts() if call[2].get("operation") == "decide"}


def item(source_id: str) -> str:
    return mr.item_id_for("hn", source_id)


# --- config ------------------------------------------------------------------------------------------

def test_the_setting_is_optional_and_carried_for_cyclotron_and_hold_configs():
    assert "postSinceHours" not in mr.validate_router_config(router_config())
    assert mr.validate_router_config(router_config(postSinceHours=48))["postSinceHours"] == 48
    held = mr.validate_router_config(router_config(decisions="hold", postSinceHours=48))
    assert held["postSinceHours"] == 48 and held["decisions"] == "hold"


@pytest.mark.parametrize("value", [0, -1, 1.5, "48", True])
def test_anything_but_a_positive_whole_number_of_hours_is_refused(value):
    with pytest.raises(ValueError, match="postSinceHours"):
        mr.validate_router_config(router_config(postSinceHours=value))


def test_a_direct_monitor_refuses_the_setting_because_it_posts_nothing_to_the_cyclotron():
    with pytest.raises(ValueError, match="postSinceHours"):
        mr.validate_router_config({**router_config(decisions="direct"), "cyclotron": None, "postSinceHours": 48})


def test_the_bound_is_a_key_condition_in_the_index_sort_key_format():
    table = old_and_new_table()
    store = mr.RouterStore(table)
    since = _iso(NOW - 48 * HOUR)
    rows = store.query_partition(mr.gsi_partition("hn", mr.PARTITION_COLLECTED), since=since)
    assert [row["sourceId"] for row in rows] == [NEW_ITEM]
    assert len(store.query_partition(mr.gsi_partition("hn", mr.PARTITION_COLLECTED))) == 2


# --- posting -------------------------------------------------------------------------------------------

def test_with_the_setting_only_the_recent_story_is_posted_and_the_old_one_is_left_untouched():
    table = old_and_new_table()
    old_before = deepcopy(table.items[("MONITOR#hn", f"DISC#{OLD_ITEM}#000001")])
    store, cyclotron = setup_router(table, postSinceHours=48)
    go(table, store, cyclotron, now=NOW)
    assert posted_items(cyclotron) == {item(NEW_ITEM)}
    assert table.items[("MONITOR#hn", f"DISC#{OLD_ITEM}#000001")] == old_before   # not deleted, not final, not moved
    assert ("MONITOR#hn", f"ROUTE#{OLD_ITEM}#000001") not in table.items
    assert routing_of(table)[f"DISC#{NEW_ITEM}#000001"] == "routed"


def test_without_the_setting_both_stories_are_posted():
    table = old_and_new_table()
    store, cyclotron = setup_router(table)
    go(table, store, cyclotron, now=NOW)
    assert posted_items(cyclotron) == {item(OLD_ITEM), item(NEW_ITEM)}


def test_a_dry_run_monitor_validates_only_the_recent_story():
    table = old_and_new_table()
    store, _ = setup_router(table, mode="dry-run", postSinceHours=48)
    go(table, store, None, now=NOW)
    assert routing_of(table) == {f"DISC#{OLD_ITEM}#000001": "collected", f"DISC#{NEW_ITEM}#000001": "dry-run-validated"}


def test_the_decided_partition_still_delivers_an_old_story():
    table = old_and_new_table()
    store, cyclotron = setup_router(table)
    delivery = Delivery()
    delivery.fail = {"p-apyr-us"}
    go(table, store, cyclotron, now=NOW - 71 * HOUR, deliver=delivery)   # the old story is decided; one delivery fails and waits
    assert routing_of(table)[f"DISC#{OLD_ITEM}#000001"] == "decided"
    table.items[("MONITOR#hn", "CONFIG#router")]["postSinceHours"] = 48
    posts_before, delivery.fail = len(cyclotron.posts()), set()
    go(table, store, cyclotron, now=NOW, deliver=delivery)
    assert ("p-apyr-us", OLD_ITEM) in {(pub, source) for pub, source, *_ in delivery.calls[-4:]}
    assert routing_of(table)[f"DISC#{OLD_ITEM}#000001"] == "routed"
    assert item(OLD_ITEM) not in {c[2]["payload"]["item"]["id"] for c in cyclotron.posts()[posts_before:] if c[2].get("operation") == "decide"}


# --- prediction requests -------------------------------------------------------------------------------

@pytest.fixture
def predictions(monkeypatch):
    monkeypatch.setattr("papyrus_content.records.upload_attachment_body", lambda client, expected, body: None)
    table = FakeTable()
    store, cyclotron = setup_router(table)
    client = LabAppSync(ENDPOINT_ANTH, CORPUS)
    queue_store = TableViewStore(table, "hn")
    for name, age in (("old", 72), ("new", 2)):
        identifier = f"reference-user-intake-{name}-v1"
        client.rows[("Reference", identifier)] = {
            "id": identifier, "lineageId": identifier.removesuffix("-v1"), "versionNumber": 1, "versionState": "current", "corpusId": CORPUS,
            "sourceUri": f"https://example.org/{name}", "title": f"The {name} page", "curationStatus": "pending", "createdAt": "2026-11-05T10:00:00Z",
            "feedStateKey": f"{CORPUS}#unrated", "feedArrivalAt": "2026-11-05T10:00:00.000Z",
            "predictionSortKey": f"0.500000#2026-11-05T10:00:00.000Z#{identifier}"}
        queue.queue_reference_predictions(queue_store, endpoint=ENDPOINT_ANTH, subject="user-intake", now=_iso(NOW - age * HOUR),
                                          references=[{"referenceId": identifier, "sourceUri": f"https://example.org/{name}", "title": f"The {name} page"}])

    def drain():
        return go(table, store, cyclotron, now=NOW, task="email-references", appsync=lambda endpoint: client)

    return type("Predictions", (), {"table": table, "cyclotron": cyclotron, "client": client, "drain": staticmethod(drain)})


def lane(table) -> dict[str, dict]:
    return {row["predictFor"]["referenceId"]: row for row in table.by_prefix("DISC#") if row.get("gsi1pk") == f"ROUTING#hn#{queue.LANE}"}


def test_with_the_setting_an_old_prediction_request_is_not_posted_and_keeps_its_place(predictions):
    predictions.table.items[("MONITOR#hn", "CONFIG#router")]["postSinceHours"] = 48
    old_before = deepcopy(lane(predictions.table)["reference-user-intake-old-v1"])
    result = predictions.drain()
    assert result["counts"]["predicted"] == 1 and len(predictions.cyclotron.posts()) == 1
    assert predictions.client.rows[("Reference", "reference-user-intake-new-v1")].get("predictionDecidedAt")
    assert not predictions.client.rows[("Reference", "reference-user-intake-old-v1")].get("predictionDecidedAt")
    assert lane(predictions.table) == {"reference-user-intake-old-v1": old_before}


def test_without_the_setting_both_prediction_requests_are_posted(predictions):
    result = predictions.drain()
    assert result["counts"]["predicted"] == 2 and len(predictions.cyclotron.posts()) == 2
