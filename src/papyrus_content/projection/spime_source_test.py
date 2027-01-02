"""The operator's projection reads a story's history through the GraphQL field when it has no table, and names its publication (a shared stack needs it for an IAM caller)."""
from unittest import mock

from papyrus_content.projection.spime_source import _events


def test_the_history_read_names_the_publication_and_follows_the_cursor(monkeypatch):
    monkeypatch.delenv("PAPYRUS_STORY_ACTIVITY_TABLE", raising=False)
    client = mock.Mock()
    client.graphql.side_effect = [{"storyActivityPage": {"items": [{"n": 1}], "cursor": "c1"}}, {"storyActivityPage": '{"items": [{"n": 2}], "cursor": null}'}]
    assert list(_events(client, "north", "lineage-1")) == [{"n": 1}, {"n": 2}]
    assert [call.args[1] for call in client.graphql.call_args_list] == [
        {"lineage": "lineage-1", "cursor": None, "tenant": "north"}, {"lineage": "lineage-1", "cursor": "c1", "tenant": "north"}]
