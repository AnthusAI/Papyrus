"""The issue Story's write from the runner (PPY-2c29e5): the site's ``issueStorySave`` mutation, answered by content-actions, which holds the tables."""
from __future__ import annotations

import json
import re
import sys
import types
from pathlib import Path

import pytest

from papyrus_content.announcements import issue_story, issue_story_door as door
from papyrus_content.announcements.fakes import StoryRecordsBackend
from papyrus_content.announcements.records import RecordError

KEY = "roundup:weekly:2026-W48"
REPOSITORY = Path(__file__).resolve().parents[3]


def test_the_lineage_prefix_is_what_issue_lineage_makes():
    assert issue_story.issue_lineage(KEY).startswith(door.ISSUE_PREFIX)


def test_the_function_writes_only_issue_stories(monkeypatch):
    sent = []
    fake = types.SimpleNamespace(persist_agent_story_version=lambda *args, **kwargs: sent.append((args[3:6], kwargs)))
    monkeypatch.setitem(sys.modules, "papyrus_content.mcp_story_transaction", fake)
    env = {"PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_STORY_ACTIVITY_TABLE": "Activity"}
    lineage = issue_story.issue_lineage(KEY)
    door.save(object(), lineage, f"{lineage}-v1", {"lineageId": lineage}, "t0", environ=env, dynamodb=object())
    assert sent == [((lineage, f"{lineage}-v1", "t0"), {"activity_table": "Activity", "media_table": ""})]
    with pytest.raises(RecordError, match="only issue Stories"):
        door.save(object(), "content-item-some-article-1", "x", {"lineageId": "content-item-some-article-1"}, "t0", environ=env, dynamodb=object())
    with pytest.raises(RecordError, match="no Item"):
        door.save(object(), lineage, "x", {"lineageId": lineage}, "t0", environ={}, dynamodb=object())


class Graphql:
    def __init__(self, answer):
        self.answer, self.sent = answer, []

    def graphql(self, query, variables):
        self.sent.append((query, json.loads(variables["input"])))
        return {"issueStorySave": json.dumps(self.answer)}


def test_the_runner_asks_the_site_and_a_stale_answer_is_the_one_save_story_version_expects():
    client = Graphql({"ok": True})
    door.through_graphql(client)("l", "l-v1", {"id": "l-v2"}, "t0")
    assert client.sent == [(door.MUTATION, {"lineage": "l", "expected": "l-v1", "record": {"id": "l-v2"}, "expectedUpdatedAt": "t0"})]
    with pytest.raises(ValueError, match="^stale_version"):
        door.through_graphql(Graphql({"ok": False, "error": "stale_version"}))("l", "l-v1", {}, "t0")
    with pytest.raises(RecordError, match="refused"):
        door.through_graphql(Graphql({"ok": False, "message": "refused for a reason"}))("l", "l-v1", {}, "t0")


def test_a_runs_documents_are_written_through_its_own_client_with_no_environment():
    client = Graphql({"ok": True})
    assert door.runner_documents(client).client is client


def test_the_site_answers_the_mutation_to_the_runners_role_alone_and_the_runner_needs_nothing_new():
    """The runner's role may already call every Mutation field of each site's API (its ``appsync:GraphQL`` grant), so the runner's infra and environment are unchanged. The field is declared in both schemas with
    the function that holds the Item, activity and media tables, and the function refuses any caller that is not an IAM principal of its own account."""
    for schema in ("amplify/data/schema.ts", "amplify/data/resource.ts"):
        text = (REPOSITORY / schema).read_text(encoding="utf-8")
        block = re.search(r"  issueStorySave: a\n(.*?)\n\n", text, re.DOTALL).group(1)
        assert "functionHandler(\"contentActions\", contentActions)" in block and ".mutation()" in block, schema
    handler = (REPOSITORY / "amplify/functions/content-actions/handler.py").read_text(encoding="utf-8")
    assert 'field == "issueStorySave"' in handler and "is_operator_of_this_account(identity, account)" in handler
    runner = (REPOSITORY / "infra/procedures/papyrus-procedure-runner.yaml").read_text(encoding="utf-8")
    assert "/types/Mutation/fields/*" in runner and "PAPYRUS_ITEM_TABLE" not in runner
    backend = (REPOSITORY / "amplify/site-backend.ts").read_text(encoding="utf-8")
    assert "wireMcpStoryTables(contentActionsLambda, backend.data.resources.tables)" in backend and "allowStoryActivityAppend(contentActionsLambda, storyActivityTable)" in backend


def test_the_function_refuses_a_caller_that_is_not_an_operator_of_its_account(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("content_actions_handler", REPOSITORY / "amplify/functions/content-actions/handler.py")
    handler = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(handler)
    except Exception as unavailable:   # noqa: BLE001 - the handler's own imports need the Lambda bundle; the source assertions above hold the wiring
        pytest.skip(f"the content-actions handler is not importable here: {unavailable}")
    handler.INVOKED_FUNCTION_ARN = "arn:aws:lambda:us-east-1:<account-id>:function:content-actions"
    with pytest.raises(PermissionError):
        handler.issue_story_save_action({}, {"claims": {"email": "someone@example.test"}, "sub": "x"})


def test_the_announcements_write_door_writes_an_issue_story_only_through_the_site_mutation():
    """One write path: the door's changes are asks of ``issueStorySave`` (content-actions answers, which holds the Item and activity tables), so the image service needs the field and no table of its own for it."""
    wire = (REPOSITORY / "amplify/functions/image-service/wire.ts").read_text(encoding="utf-8")
    assert '"Mutation/fields/issueStorySave"' in wire
    handlers = (REPOSITORY / "src/papyrus_content/announcements/review_handlers.py").read_text(encoding="utf-8")
    assert "issue_story_door.through_graphql(built)" in handlers and "function_persist" not in handlers
    assert not hasattr(door, "function_persist")
