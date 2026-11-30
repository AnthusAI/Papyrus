"""The one rules object becomes a one-rule list, once, without making any old Story announceable (features_backend/announcements/announcement-rules-migration.feature)."""
from __future__ import annotations

import json

from papyrus_content.announcements import rules_migration
from papyrus_content.announcements.rules_migration import MARKER_KEY, ensure_rules_are_a_list, list_shape, migrate

AT = "2026-11-30T12:00:00Z"
OLD = {"mode": "on", "rules": {"minStars": 5, "storyTypes": ["article"], "sections": ["ai"], "requireReviewedSource": True}, "budget": 10, "pause": {"paused": False}}


class Client:
    def __init__(self, document):
        self.row = None if document is None else {"id": "settings", "settings": json.dumps(document)}
        self.calls = []
        self.graphql = self._graphql

    def _graphql(self, query, variables):
        self.calls.append(query)
        if "getAnnouncementSettings" in query:
            return {"getAnnouncementSettings": self.row}
        self.row = {"id": "settings", "settings": variables["input"]["settings"]}
        return {"updateAnnouncementSettings": {"id": "settings"}}

    def document(self):
        return json.loads(self.row["settings"])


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
