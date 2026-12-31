"""Steps for features_backend/stories/live-change-note.feature: a site can require a note on every change to a live Story (publish_gate.live_change_record)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.agent_live_story_change_steps import AGENT, ITEM_ID, NOW, PERSON, _as  # noqa: E402
from papyrus_content import publish_gate  # noqa: E402
from papyrus_content.publishing import ItemFields, publish_item, save_item  # noqa: E402

NEVER_PUBLISHED_ITEM_ID = "item-articles-never-published"


def metadata_of_the_published_version(context, item_id: str = ITEM_ID) -> dict:
    stored = context.client.tables["PublishedItem"]["published-" + item_id]["metadata"]
    return json.loads(stored) if isinstance(stored, str) else stored


@given("the site requires a note on every change to a live Story")
def site_requires_live_change_note(context) -> None:
    publish_gate.set_live_change_note(context.client, publish_gate.LIVE_CHANGE_NOTE_REQUIRED, by="admin", now=NOW)


@given("a draft article that was never published")
def draft_never_published(context) -> None:
    save_item(context.client, ItemFields(type="article", slug="never-published", section="articles", front_matter_yaml="title: Brand new\n", body_markus="Hello.\n",
                                         aliases=[], id=NEVER_PUBLISHED_ITEM_ID), actor="behave", now=NOW)


@when("an agent publishes the new version declaring that no fact changed")
def agent_declares_no_factual_change(context) -> None:
    _as(context, AGENT, lambda: publish_item(context.client, ITEM_ID, actor="Example assistant", now=NOW, no_factual_change=True))


@when("an editor publishes the new version")
def editor_publishes(context) -> None:
    _as(context, PERSON, lambda: publish_item(context.client, ITEM_ID, actor="editor", now=NOW, approved_by="editor-sub-1"))


@when("an agent publishes the draft that was never published")
def agent_publishes_first_time(context) -> None:
    _as(context, AGENT, lambda: publish_item(context.client, NEVER_PUBLISHED_ITEM_ID, actor="Example assistant", now=NOW))


@then("the draft that was never published is live")
def first_publish_is_live(context) -> None:
    assert context.error is None, context.error
    assert publish_gate.LIVE_CHANGE_KEY not in metadata_of_the_published_version(context, NEVER_PUBLISHED_ITEM_ID)


@then("the published version records no statement about the change")
def records_no_statement(context) -> None:
    assert publish_gate.LIVE_CHANGE_KEY not in metadata_of_the_published_version(context)


@then('the published version says no fact changed, and only the editors\' record names "{declared_by}"')
def records_no_factual_change(context, declared_by: str) -> None:
    assert metadata_of_the_published_version(context)[publish_gate.LIVE_CHANGE_KEY] == {"kind": publish_gate.NO_FACTUAL_CHANGE}
    stored = context.client.tables["Item"][ITEM_ID]["metadata"]
    editors_record = (json.loads(stored) if isinstance(stored, str) else stored)[publish_gate.PUBLISH_RECORD_FOR_EDITORS_KEY]
    assert editors_record["liveChange"] == {"kind": publish_gate.NO_FACTUAL_CHANGE, "declaredBy": declared_by}, editors_record


@then("the refusal names the public correction and the declaration that no fact changed")
def refusal_names_both_ways(context) -> None:
    assert "--public-correction" in context.error.message and "--no-factual-change" in context.error.message, context.error.message


@then("the site's publish approval is still required")
def approval_is_still_required(context) -> None:
    settings = publish_gate.read_settings(context.client)
    assert (settings["approval"], settings["liveChangeNote"]) == (publish_gate.REQUIRED, publish_gate.LIVE_CHANGE_NOTE_REQUIRED), settings
