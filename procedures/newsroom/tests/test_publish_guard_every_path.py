"""Every way a Story version goes public stops at an open required checklist step (docs/story-procedure.md, "Publishing refuses while a required step is open").

Ryan, 2026-12-15: "I may have seen some things that have been published recently that might not have gone through the whole checklist. So let's make sure
that that really does work." Every path ends in ``publishing.publish_item``, which calls ``story_checklist.require_checklist_closed``; these tests drive each
entry point with one required step open and assert that nothing becomes public, then pin the two ways the guard itself could read an unclosed step as closed.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from unittest import mock

import pytest

from papyrus_content import story_checklist as checklist
from papyrus_content.publishing import PublishError, publish_item
from papyrus_content.story_reporting import create_story, save_story_version
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

PERSON = {"kind": "person", "label": "Ryan", "sub": "sub-1"}
OPEN_KEY = "review_social"


@pytest.fixture(autouse=True)
def the_real_gate(real_checklist_gate, monkeypatch):
    # The cover and the citation check are judged from their own records (their own tests); here only the checklist rows are under test.
    monkeypatch.setattr(checklist, "fact_check_problem", lambda *args, **kwargs: None)
    monkeypatch.setattr(checklist, "illustration_problem", lambda *args, **kwargs: None)
    # So is the concepts step (a tag that shows on a published page, its own tests): here every manual step is just marked done.
    monkeypatch.setattr(checklist, "_concepts_rules", lambda client, lineage, key, state, evidence: evidence)


def closed_story(client=None):
    """A Story with every required step closed, as an editor leaves it before publishing."""
    client = client or FakeAuthoringClient()
    item = create_story(client, title="A Story", section_key=None, actor="AI")
    client.tables["Item"][item["id"]]["type"] = "article"
    lineage = item["lineageId"]
    for key in checklist.required_keys():
        if key == "rated":
            continue
        step = checklist.STEP_BY_KEY[key]
        if key in ("fact_check", "illustration", "related_content"):
            checklist.set_step(client, lineage, key, "skipped", actor=PERSON, reason="Judged from its own records in this test.")
        elif step.manual:
            checklist.set_step(client, lineage, key, "done", actor=PERSON, note="Read it through.")
        else:
            checklist.set_step(client, lineage, key, "done", actor=PERSON)
    return client, item


def story_with_one_step_open():
    client, item = closed_story()
    checklist.set_step(client, item["lineageId"], OPEN_KEY, "open", actor=PERSON)
    return client, item


def nothing_public(client) -> bool:
    return not client.tables.get("PublishedItem") and all(row.get("status") != "published" for row in client.tables["Item"].values() if row.get("type") != "sub-task")


def via_publish_item(client, item):
    return publish_item(client, item["id"], actor="editor", approved_by="sub-1")


def via_content_publish_command(client, item):
    from papyrus_content.publish_commands import content_publish

    with mock.patch("papyrus_content.publish_commands.create_authoring_client", return_value=(client, {})), \
            mock.patch("papyrus_content.publish_commands.refuse_placeholder_slug"), \
            mock.patch("papyrus_content.projection.runtime.render_preflight"):
        try:
            content_publish(["--id", item["id"], "--json"])
        except SystemExit as raised:
            assert raised.code == 3   # the checklist's own exit code
            raise PublishError("checklist-open", "refused by the command") from None


def via_content_actions_handler(client, item):
    path = Path(__file__).resolve().parents[3] / "amplify/functions/content-actions/handler.py"
    specification = importlib.util.spec_from_file_location("content_actions_handler_for_guard", path)
    handler = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(handler)
    with mock.patch.object(handler, "authoring_client", return_value=client), mock.patch.object(handler, "render_preflight"):
        return handler.publish_item_action({"id": item["id"]}, "an editor", "sub-1")


def via_pod_load(client, item):
    from papyrus.pod.load import REFUSED, _publish

    with mock.patch("papyrus_content.publish_commands.refuse_placeholder_slug"), mock.patch("papyrus_content.projection.runtime.render_preflight"):
        answer = _publish(client, item["id"])
    if answer.startswith(REFUSED):
        raise PublishError("checklist-open" if "checklist-open" in answer else "other", answer)


def via_retire_restore(client, item):
    """A retired Story restored to the version that was live: the restore republishes it."""
    from papyrus_content.story_retire import apply_retire, plan_retire

    lineage = item["lineageId"]
    client.update_record("Item", {"id": item["id"], "stage": "retired", "metadata": json.dumps({"retiredInto": {"liveItemId": item["id"], "previousStage": "published"}})})
    apply_retire(client, plan_retire(client, lineage, undo=True))


PATHS = [via_publish_item, via_content_publish_command, via_content_actions_handler, via_pod_load, via_retire_restore]


@pytest.mark.parametrize("path", PATHS, ids=lambda path: path.__name__)
def test_a_path_that_makes_a_version_public_refuses_an_open_required_step(path):
    client, item = story_with_one_step_open()
    with pytest.raises(PublishError) as refused:
        path(client, item)
    assert refused.value.code == "checklist-open", refused.value
    assert nothing_public(client)


@pytest.mark.parametrize("path", [via_publish_item, via_content_actions_handler], ids=lambda path: path.__name__)
def test_the_same_path_publishes_once_every_required_step_is_closed(path):
    client, item = closed_story()
    path(client, item)
    assert client.tables["PublishedItem"]


def test_a_template_step_the_story_has_no_item_for_is_not_read_as_closed_when_a_revision_of_a_published_story_publishes():
    """A Story published before the template gained a step has no item for it; the revision must close it, as a translation's missing item already blocks."""
    client, item = closed_story()
    lineage = item["lineageId"]
    publish_item(client, item["id"], actor="editor", approved_by="sub-1")
    for row_id in [row_id for row_id, row in client.tables["Item"].items() if row.get("parentLineageId") == lineage and row.get("lineageId", "").endswith(("-concepts", "-related_content", "-review_search"))]:
        client.delete_record("Item", row_id)
    assert not {"concepts", "related_content", "review_search"} & {row["stepKey"] for row in checklist.read_steps(client, lineage)}
    revision = save_story_version(client, lineage, front_matter_yaml='title: "A Story"', body_markus="New words for readers.", actor="AI", change_reason="rewritten")
    with pytest.raises(checklist.ChecklistError) as refused:
        checklist.require_checklist_closed(client, revision)
    assert {"concepts", "related_content", "review_search"} <= {step["key"] for step in refused.value.open_steps}


COVER = 'title: "A Story"\nimage: "/assets/new-cover.jpg"\nimageAlt: "Two cars on a road"'


def live_story_with_open_steps():
    """A live Story whose record has steps nobody closed: the readers' review was never done and the Story links nothing (Anth.us, 2026-12-15)."""
    client, item = closed_story()
    publish_item(client, item["id"], actor="editor", approved_by="sub-1")
    for key in ("review_people", "related_content"):
        checklist.set_step(client, item["lineageId"], key, "open", actor=PERSON)
    return client, item


@pytest.mark.parametrize("path", [via_publish_item, via_content_actions_handler], ids=lambda path: path.__name__)
def test_a_new_cover_on_a_live_story_publishes_with_steps_about_its_text_open(path):
    client, item = live_story_with_open_steps()
    revision = save_story_version(client, item["lineageId"], front_matter_yaml=COVER, body_markus=item.get("bodyMarkus") or "", actor="AI", change_reason="new cover")
    path(client, revision)
    assert [row["sourceItemId"] for row in client.tables["PublishedItem"].values()] == [revision["id"]]


def test_a_new_cover_is_still_judged_as_a_cover(monkeypatch):
    client, item = live_story_with_open_steps()
    revision = save_story_version(client, item["lineageId"], front_matter_yaml=COVER, body_markus=item.get("bodyMarkus") or "", actor="AI", change_reason="new cover")
    monkeypatch.setattr(checklist, "illustration_problem", lambda *args, **kwargs: "the cover is not stored")
    with pytest.raises(checklist.ChecklistError) as refused:
        checklist.require_checklist_closed(client, revision)
    assert [step["key"] for step in refused.value.open_steps] == ["illustration"]


def test_a_new_cover_with_new_words_meets_the_whole_checklist():
    client, item = live_story_with_open_steps()
    revision = save_story_version(client, item["lineageId"], front_matter_yaml=COVER, body_markus="New words for readers.", actor="AI", change_reason="new cover and text")
    with pytest.raises(checklist.ChecklistError) as refused:
        checklist.require_checklist_closed(client, revision)
    assert {"review_people", "related_content"} <= {step["key"] for step in refused.value.open_steps}


def test_a_review_done_for_an_earlier_text_does_not_let_the_edited_text_publish():
    client, item = closed_story()
    lineage = item["lineageId"]
    publish_item(client, item["id"], actor="editor", approved_by="sub-1")
    revision = save_story_version(client, lineage, front_matter_yaml='title: "A Story"', body_markus="A different text, never read by the reviewers.", actor="AI", change_reason="rewritten")
    with pytest.raises(checklist.ChecklistError):
        checklist.require_checklist_closed(client, revision)
