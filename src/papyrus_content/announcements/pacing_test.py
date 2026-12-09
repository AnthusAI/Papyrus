"""Pacing groups are generic: the publication names the field and value, and the engine attaches no meaning to them. Gherkin: announcement-post-spacing.feature."""
from __future__ import annotations

import pytest

from papyrus_content.announcements import pacing
from papyrus_content.announcements.records import RecordError

GROUP = {"minMinutes": 60, "groups": {"slot": {"minutes": 720, "sourceField": "tier", "sourceValue": "featured"}}}


class Client:
    def __init__(self, items, links):
        self.items, self.links = items, links

    def list_by_index(self, *_):
        return self.links

    def get_record(self, kind, key):
        return self.items.get(key)


def link(object_id):
    return {"predicate": "announces", "objectId": object_id}


def settings(value):
    return {"spacing": {"x#me": value}}


def test_a_number_is_plain_spacing_with_no_groups():
    assert pacing.for_delivery(settings(30), "x", "me", {"announcementId": "a"}, Client({}, [])) == pacing.Pacing(30, None)
    assert pacing.for_delivery({}, "x", "me", {"announcementId": "a"}, Client({}, [])) == pacing.Pacing(None, None)


def test_only_matching_groups_apply_and_every_matching_source_counts():
    client = Client({"i1": {"tier": "routine"}, "i2": {"tier": "featured"}}, [link("i1"), link("i2")])
    assert pacing.for_delivery(settings(GROUP), "x", "me", {"announcementId": "a"}, client) == pacing.Pacing(60, {"slot": 720})
    client = Client({"i1": {"tier": "routine"}}, [link("i1")])
    assert pacing.for_delivery(settings(GROUP), "x", "me", {"announcementId": "a"}, client) == pacing.Pacing(60, {})


def test_without_visible_sources_every_group_applies_as_a_precaution():
    assert pacing.for_delivery(settings(GROUP), "x", "me", {"announcementId": "a"}, Client({}, [])) == pacing.Pacing(60, {"slot": 720})


def test_an_unreadable_linked_source_prevents_sending():
    with pytest.raises(RecordError, match="could not be read"):
        pacing.for_delivery(settings(GROUP), "x", "me", {"announcementId": "a"}, Client({}, [link("missing")]))
