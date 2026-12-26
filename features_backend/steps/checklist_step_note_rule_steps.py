"""Whether a step needs a findings note, on the step's own record (features_backend/stories/checklist-step-note-rule.feature). The backend is the in-memory fake."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import story_checklist as checklist  # noqa: E402
STORY_LINEAGE = "story-1"
MOMENT_OF_THE_SYNC = "2026-11-07T10:00:00.000000Z"


def client_of(context):
    return context.world.client or context.world.build()


def lineage_of(context) -> str:
    return STORY_LINEAGE


def stored_versions_of_the_step(context, key: str) -> list[dict]:
    step_lineage = checklist.step_id(lineage_of(context), key)
    versions = [row for row in client_of(context).list_by_index(checklist.INDEX, lineage_of(context)) if row.get("lineageId") == step_lineage]
    assert versions, f"no stored record for the step {key!r}"
    return sorted(versions, key=lambda row: int(row.get("versionNumber") or 0))


def checklist_metadata_of_the_newest_version(context, key: str) -> dict:
    metadata = stored_versions_of_the_step(context, key)[-1].get("metadata")
    return (json.loads(metadata) if isinstance(metadata, str) else metadata)[checklist.SUMMARY_KEY]


@given("the step records were written before they said whether a note is needed")
def records_without_the_rule(context):
    client = client_of(context)
    for row in list(client.list_by_index(checklist.INDEX, lineage_of(context))):
        if row.get("type") != checklist.SUB_TASK_TYPE:
            continue
        metadata = json.loads(row["metadata"]) if isinstance(row["metadata"], str) else dict(row["metadata"])
        metadata[checklist.SUMMARY_KEY] = {name: value for name, value in metadata[checklist.SUMMARY_KEY].items() if name != checklist.MANUAL_FLAG}
        client.update_record("Item", {"id": row["id"], "metadata": json.dumps(metadata)})
    client.calls.clear()


@when("the Story's checklist is brought up to date")
def bring_up_to_date(context):
    with patch("papyrus_content.editorial_commands.read_item_check_run", lambda _item_id: context.world.check_run):
        checklist.sync_checklist(client_of(context), lineage_of(context), now=MOMENT_OF_THE_SYNC)


@then('the record of the step "{key}" says a findings note is needed')
def record_says_needed(context, key):
    assert checklist_metadata_of_the_newest_version(context, key).get(checklist.MANUAL_FLAG) is True, checklist_metadata_of_the_newest_version(context, key)


@then('the record of the step "{key}" says no findings note is needed')
def record_says_not_needed(context, key):
    assert checklist_metadata_of_the_newest_version(context, key).get(checklist.MANUAL_FLAG) is False, checklist_metadata_of_the_newest_version(context, key)


@then('the record of the step "{key}" does not say whether a note is needed')
def record_says_nothing(context, key):
    assert checklist.MANUAL_FLAG not in checklist_metadata_of_the_newest_version(context, key)


@then('the step "{key}" still has {count:d} version')
def step_version_count(context, key, count):
    assert len(stored_versions_of_the_step(context, key)) == count, [row["id"] for row in stored_versions_of_the_step(context, key)]
