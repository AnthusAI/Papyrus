"""The records door: a plugin's Lambda reaches the Announcement and Delivery records only through the function that holds the model grant."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from papyrus_content.announcements import records_door
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.records_door import DoorClient, DoorRefused, handle
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend
from papyrus_content.graphql_authoring import INDEX_DEFINITIONS

REPOSITORY = Path(__file__).resolve().parents[3]


def door(backend: RecordsBackend) -> DoorClient:
    return DoorClient(lambda request: json.loads(json.dumps(handle(backend, json.loads(json.dumps(request))))))


def test_the_door_runs_only_the_calls_models_and_indexes_it_opens() -> None:
    backend = RecordsBackend()
    with pytest.raises(DoorRefused, match="no call 'delete_record'"):
        handle(backend, {"method": "delete_record", "args": ["Delivery", "x"]})
    with pytest.raises(DoorRefused, match="does not open the model 'Item'"):
        handle(backend, {"method": "get_record", "args": ["Item", "x"]})
    with pytest.raises(DoorRefused, match="does not open the index 'itemsByLineageAndVersion'"):
        handle(backend, {"method": "list_by_index", "args": ["itemsByLineageAndVersion", "x"]})
    with pytest.raises(DoorRefused):
        handle(backend, {"method": "get_record", "args": []})
    assert handle(backend, {"method": "get_record", "args": ["Delivery", "nothing"]}) == {"result": None}


def test_what_the_door_opens_exists_in_the_site_api() -> None:
    from papyrus_content.graphql_authoring import MUTATIONS

    assert [index for index in records_door.INDEXES if index not in INDEX_DEFINITIONS] == []
    assert [model for model in records_door.MODELS if model not in MUTATIONS] == []
    source = "".join(path.read_text(encoding="utf-8") for path in (REPOSITORY / "amplify/data/schema.ts", REPOSITORY / "amplify/functions/announcements/schema.ts"))
    for model in (records_door.DECISION_MODEL, records_door.DELIVERY_MODEL):
        assert re.search(rf"\b{model}: a\b", source), f"{model} is a model of the site's schema"


def test_the_function_that_holds_the_grant_answers_the_door() -> None:
    handler = (REPOSITORY / "amplify/functions/content-actions/handler.py").read_text(encoding="utf-8")
    assert "if field == RECORDS_DOOR_FIELD" in handler and "handle_records_door(authoring_client(), arguments, story_saver=save_issue_story)" in handler
    schema = (REPOSITORY / "amplify/data/schema.ts").read_text(encoding="utf-8")
    assert "allow.resource(contentActions)" in schema[schema.index("function functionGrants"):schema.index("export const schema")]


def test_the_records_code_runs_unchanged_over_the_door_and_pages_newest_first() -> None:
    backend = RecordsBackend()
    client = door(backend)
    deliveries = Deliveries(client, MemoryDeliveryFiles(backend))
    announcements = Announcements(client, deliveries)
    for number in range(records_door.PAGE + 5):
        plan = Plan(channel="email", account_id="site", approval="hard", approval_policy="test", text=f"# Issue {number}\n\nWords.\n", audience=("weekly",), state="ready")
        outcome = announcements.announce(dedupe_key=f"roundup:weekly:2027-W{number:03d}", kind="roundup", stories=[], plans=[plan], created_by="t", trigger="schedule",
                                         release_at=f"2027-01-{1 + number // 24:02d}T{number % 24:02d}:00:00Z", now="2027-01-01T00:00:00Z", stories_optional=True)
        assert outcome is not None and outcome.created
    assert announcements.by_dedupe_key("roundup:weekly:2027-W003")["kind"] == "roundup"
    assert len(list(deliveries.for_account("email", "site"))) == records_door.PAGE + 5, "every page of the account's Deliveries reaches the caller"
    first = next(iter(deliveries.for_account("email", "site")))
    assert deliveries.text(first).startswith("# Issue "), "the words come from the files, not from the catalog row"


def test_content_actions_holds_the_tables_and_grants_the_issue_story_write_needs_and_the_runner_holds_none() -> None:
    """The issue Story's atomic write (``issueStorySave``) runs in content-actions, so that function needs the Item, activity and media tables named and the transactional grants, and the shared
    runner's role names no site table (it asks the function, ``issue_story_door``)."""
    backend = (REPOSITORY / "amplify/site-backend.ts").read_text(encoding="utf-8")
    assert re.search(r"wireMcpStoryTables\(\s*contentActions", backend) or "wireMcpStoryTables(backend.contentActions" in backend, "content-actions gets PAPYRUS_ITEM_TABLE and the transactional Item grants"
    assert "allowStoryActivityAppend(contentActionsLambda, storyActivityTable)" in backend
    runner = (REPOSITORY / "infra/procedures/papyrus-procedure-runner.yaml").read_text(encoding="utf-8")
    assert "PAPYRUS_ITEM_TABLE" not in runner and "PAPYRUS_STORY_ACTIVITY_TABLE" not in runner
