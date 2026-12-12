"""The issue Story's write through the records door (PPY-2c29e5): the function's side refuses anything that is not an issue Story, and the runner's side asks the function."""
from __future__ import annotations

import json
import sys
import types

import pytest

from papyrus_content.announcements import issue_story, issue_story_door as door
from papyrus_content.announcements.fakes import StoryRecordsBackend, memory_story_persist
from papyrus_content.announcements.records import RecordError
from papyrus_content.announcements.records_door import DoorRefused, handle

KEY = "roundup:weekly:2026-W48"


def test_the_lineage_prefix_is_what_issue_lineage_makes():
    assert issue_story.issue_lineage(KEY).startswith(door.ISSUE_PREFIX)


def test_the_door_refuses_a_save_where_no_saver_is_given():
    with pytest.raises(DoorRefused):
        handle(object(), {"method": "issueStorySave", "args": []})


def test_the_function_writes_only_issue_stories(monkeypatch):
    sent = []
    fake = types.SimpleNamespace(persist_agent_story_version=lambda *args, **kwargs: sent.append((args[3:5], kwargs)))
    monkeypatch.setitem(sys.modules, "papyrus_content.mcp_story_transaction", fake)
    env = {"PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_STORY_ACTIVITY_TABLE": "Activity"}
    lineage = issue_story.issue_lineage(KEY)
    handle(object(), {"method": "issueStorySave", "args": [lineage, f"{lineage}-v1", {"lineageId": lineage}, "t0"]},
           story_saver=lambda client, *args: door.save(client, *args, environ=env, dynamodb=object()))
    assert sent == [((lineage, f"{lineage}-v1"), {"activity_table": "Activity", "media_table": ""})]
    with pytest.raises(RecordError, match="only issue Stories"):
        door.save(object(), "content-item-some-article-1", "x", {"lineageId": "content-item-some-article-1"}, "t0", environ=env, dynamodb=object())
    with pytest.raises(RecordError, match="no Item"):
        door.save(object(), lineage, "x", {"lineageId": lineage}, "t0", environ={}, dynamodb=object())


def test_the_runner_asks_the_function_and_a_stale_answer_is_the_one_save_story_version_expects():
    calls = []
    persist = door.through_door(lambda request: calls.append(request) or {"result": None})
    persist("l", "l-v1", {"id": "l-v2"}, "t0")
    assert calls == [{"method": "issueStorySave", "args": ["l", "l-v1", {"id": "l-v2"}, "t0"], "kwargs": {}}]

    def stale(request):
        raise RecordError("stale_version: The current Story changed")

    with pytest.raises(ValueError, match="^stale_version"):
        door.through_door(stale)("l", "l-v1", {}, "t0")


def test_a_run_that_names_no_function_stops_in_words():
    with pytest.raises(RecordError, match="PAPYRUS_CONTENT_ACTIONS_FUNCTION"):
        door.runner_documents(object(), environ={})


def test_the_runner_invokes_the_named_function_with_the_records_door_field():
    seen = {}

    class Payload:
        def read(self):
            return b"null"

    class Lambda:
        def invoke(self, **kwargs):
            seen.update(kwargs)
            return {"Payload": Payload()}

    documents = door.runner_documents(StoryRecordsBackend(), environ={door.FUNCTION_VARIABLE: "site-content-actions"}, lambda_client=Lambda())
    documents.persist("l", "l-v1", {"id": "l-v2"}, "t0")
    assert seen["FunctionName"] == "site-content-actions" and json.loads(seen["Payload"])["fieldName"] == "recordsDoor"
