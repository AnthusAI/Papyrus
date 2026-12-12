"""The one rules object becomes a one-rule list, once, without making any old Story announceable (features_backend/announcements/announcement-rules-migration.feature)."""
from __future__ import annotations

import json

from papyrus_content.announcements import rules_migration
from papyrus_content.announcements.rules_migration import MARKER_KEY, RulesMigrationFailed, ensure_rules_are_a_list, list_shape, migrate
from papyrus_content.announcements.settings import AnnouncementSettings, decode_document
from papyrus_content.announcements.stores import DynamoSettings

AT = "2026-11-30T12:00:00Z"
OLD = {"mode": "on", "rules": {"minStars": 5, "storyTypes": ["article"], "sections": ["ai"], "requireReviewedSource": True}, "budget": 10, "pause": {"paused": False}}


def encoded(document, depth=1):
    for _ in range(depth):
        document = json.dumps(document)
    return document


class Client:
    """The data API as production answers: the ``settings`` field is a JSON string (an AWSJSON value), and ``depth`` 2 is the string with one more level of encoding on it."""

    def __init__(self, document, depth=1):
        self.depth = depth
        self.row = None if document is None else {"id": "settings", "settings": encoded(document, depth)}
        self.calls = []
        self.graphql = self._graphql

    def _graphql(self, query, variables):
        self.calls.append(query)
        if "getAnnouncementSettings" in query:
            return {"getAnnouncementSettings": self.row}
        assert isinstance(variables["input"]["settings"], str), "AWSJSON goes in as a string"
        self.row = {"id": "settings", "settings": variables["input"]["settings"]}
        return {"updateAnnouncementSettings": {"id": "settings"}}

    def document(self):
        return decode_document(self.row["settings"])[0]


class Store:
    def __init__(self):
        self.objects, self.reads = {}, 0

    def get(self, key):
        self.reads += 1
        return self.objects.get(key)

    def put(self, key, body):
        self.objects[key] = body


def test_the_object_becomes_a_rule_that_takes_effect_at_the_move_and_review_moves_beside_the_rules():
    assert list_shape(OLD, AT) == {"mode": "on", "budget": 10, "pause": {"paused": False}, "requireReviewedSource": True,
                                   "rules": [{"storyTypes": ["article"], "sections": ["ai"], "minStars": 5, "effectiveFrom": AT}]}


def test_a_rule_that_cannot_be_one_becomes_no_rule_so_nothing_is_announced_by_mistake():
    for old in ({"minStars": 5, "storyTypes": []}, {"minStars": 2, "storyTypes": ["article"]}, {"minStars": 5, "storyTypes": ["reference"]}, {"storyTypes": ["article"]}, {}):
        assert list_shape({"mode": "on", "rules": old}, AT)["rules"] == []


def test_types_come_in_their_own_order_and_a_missing_review_flag_is_off():
    assert list_shape({"rules": {"minStars": 4, "storyTypes": ["post", "article"]}}, AT) == {"rules": [{"storyTypes": ["article", "post"], "sections": [], "minStars": 4, "effectiveFrom": AT}],
                                                                                              "requireReviewedSource": False}


def test_migrate_rewrites_the_old_shape_only():
    client = Client(OLD)
    assert migrate(client.graphql, now=lambda: AT) == {"announcementRules": "moved", "rules": 1}
    assert client.document()["rules"][0]["effectiveFrom"] == AT and len(client.calls) == 2
    client.calls.clear()
    assert migrate(client.graphql, now=lambda: "later") == {"announcementRules": "already a list"} and len(client.calls) == 1
    assert Client(None).graphql and migrate(Client(None).graphql, now=lambda: AT) == {"announcementRules": "no settings"}


def test_a_document_with_no_rules_key_is_a_list_already_and_is_left_alone():
    client = Client({"mode": "off"})
    assert migrate(client.graphql, now=lambda: AT) == {"announcementRules": "already a list"} and len(client.calls) == 1


def test_the_marker_makes_every_later_deploy_read_one_object_and_nothing_else():
    client, store = Client(OLD), Store()
    assert ensure_rules_are_a_list(client, store, now=lambda: AT)["announcementRules"] == "moved"
    assert json.loads(store.objects[MARKER_KEY])["at"] == AT
    client.calls.clear()
    store.reads = 0
    assert ensure_rules_are_a_list(client, store, now=lambda: "later") == {"announcementRules": "already moved"} and client.calls == [] and store.reads == 1


def test_a_failed_move_leaves_no_marker_so_the_next_deploy_finishes_it():
    class Broken(Client):
        def _graphql(self, query, variables):
            if "update" in query.lower():
                raise RuntimeError("throttled")
            return super()._graphql(query, variables)

    store = Store()
    try:
        ensure_rules_are_a_list(Broken(OLD), store, now=lambda: AT)
    except RuntimeError:
        pass
    assert MARKER_KEY not in store.objects


def test_the_marker_is_under_the_migrations_prefix():
    assert rules_migration.MARKER_KEY == "_papyrus/migrations/announcement-rules.json"


import pytest  # noqa: E402


@pytest.mark.parametrize("depth", [1, 2])
def test_the_document_as_the_data_api_returns_it_is_a_json_string_and_the_old_object_inside_it_is_moved(depth):
    client = Client(OLD, depth)
    assert isinstance(client.row["settings"], str)
    assert migrate(client.graphql, now=lambda: AT) == {"announcementRules": "moved", "rules": 1}
    assert client.document()["rules"] == [{"storyTypes": ["article"], "sections": ["ai"], "minStars": 5, "effectiveFrom": AT}]
    assert isinstance(client.row["settings"], str) and decode_document(client.row["settings"])[1] == depth   # written back in the form it was read in


@pytest.mark.parametrize("depth", [1, 2])
def test_a_string_document_that_already_holds_a_list_is_left_alone(depth):
    client = Client({"mode": "off", "rules": []}, depth)
    assert migrate(client.graphql, now=lambda: AT) == {"announcementRules": "already a list"} and len(client.calls) == 1


def test_a_document_that_is_not_an_object_is_refused_in_words_not_read_as_empty():
    for row in ("not json", json.dumps([1]), json.dumps("x"), 5):
        client = Client(None)
        client.row = {"id": "settings", "settings": row}
        with pytest.raises(ValueError):
            migrate(client.graphql, now=lambda: AT)


def test_a_failed_move_names_the_site_and_the_reason_and_writes_no_marker(monkeypatch):
    monkeypatch.setenv("SITE_ID", "mom")
    client, store = Client(None), Store()
    client.row = {"id": "settings", "settings": "not json"}
    with pytest.raises(RulesMigrationFailed) as failed:
        ensure_rules_are_a_list(client, store, now=lambda: AT)
    assert "mom" in str(failed.value) and "not JSON" in str(failed.value) and "next deploy tries again" in str(failed.value) and failed.value.site == "mom"
    assert MARKER_KEY not in store.objects


class Table:
    """A DynamoDB table whose ``settings`` attribute is a JSON string, as the function writes it (``DynamoSettings.put``)."""

    def __init__(self, text):
        self.item = None if text is None else {"id": "settings", "settings": text}

    def get_item(self, **kwargs):
        return {"Item": self.item} if self.item else {}

    def update_item(self, **kwargs):
        self.item = {"id": "settings", "settings": kwargs["ExpressionAttributeValues"][":settings"]}


@pytest.mark.parametrize("depth", [1, 2])
def test_the_reader_reads_the_string_form_the_function_stores_and_the_form_the_data_api_gives(depth):
    store = DynamoSettings(Table(encoded({"mode": "off", "rules": [], "budget": 5}, depth)), lambda: 0.0)
    assert AnnouncementSettings(store, lambda: 0.0).read()["budget"] == 5


def test_the_reader_that_sees_the_old_object_inside_the_string_refuses_in_words_and_a_save_stores_a_string():
    table = Table(encoded(OLD))
    settings = AnnouncementSettings(DynamoSettings(table, lambda: 0.0), lambda: 0.0)
    with pytest.raises(Exception, match="being moved to the new list shape"):
        settings.read()
    migrated = Client(OLD)
    migrate(migrated.graphql, now=lambda: AT)
    table.item = {"id": "settings", "settings": migrated.row["settings"]}
    document = settings.read()
    assert document["rules"][0]["effectiveFrom"] == AT and document["requireReviewedSource"] is True
    settings.store.put({**document, "budget": 3})
    assert isinstance(table.item["settings"], str) and json.loads(table.item["settings"])["budget"] == 3
