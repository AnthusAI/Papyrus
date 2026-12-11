"""A rating whose page pass fails is retried in full: the task puts the stored rating back and raises (``story_stars_task.py``)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from papyrus_content.operator_errors import GraphQLRequestError
from papyrus_content.projection import story_stars_task
from papyrus_content.projection.story_stars import MemoryStarStore


class Client:
    def get_record(self, model, record_id):
        if model == "Item":
            return {"id": record_id, "lineageId": "lineage-a", "type": "post", "starRating": 5}
        return {"id": record_id, "type": "post", "status": "published"}


def context_with(store):
    return SimpleNamespace(source=SimpleNamespace(star_store=store, extra_types=()))


def test_a_failed_page_pass_leaves_the_rating_new_so_the_retry_rewrites_the_pages(monkeypatch):
    store = MemoryStarStore()
    store.record({"lineage-a": 4})
    monkeypatch.setattr(story_stars_task, "is_projectable", lambda published, extra: True)
    monkeypatch.setattr(story_stars_task, "effective_rating", lambda item: {"stars": 5})

    def times_out(context):
        raise GraphQLRequestError("GraphQL request failed: Client execution did not complete before the specified timeout configuration: 10000 millis")

    monkeypatch.setattr(story_stars_task, "project_stale_listings", times_out)
    with pytest.raises(GraphQLRequestError):
        story_stars_task.run_story_stars_task(context_with(store), Client(), {"itemId": "item-a-v2"})
    assert store.load()["lineage-a"] == 4

    passes = []
    monkeypatch.setattr(story_stars_task, "project_stale_listings", lambda context: passes.append(1) or SimpleNamespace(ok=True, written=["posts/index.html"], errors=[]))
    report = story_stars_task.run_story_stars_task(context_with(store), Client(), {"itemId": "item-a-v2"})
    assert passes == [1] and report["pagesRewritten"] == 1 and store.load()["lineage-a"] == 5
