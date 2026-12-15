"""A rewrite reopens the steps that reviewed the old text; a tweak does not (Ryan, 2026-12-15: "we should be able to make little tweaks to articles without redoing the
whole entire checklist"; docs/story-procedure.md, "A rewrite reopens what reviewed the old text, a tweak does not").

The saver says when a version is a rewrite (``save_story_version(rewrite=True)``); every other save is a tweak. The reopen is made by the checklist sync that follows a
save, once; the publish gate then refuses the open step like any other.
"""

from __future__ import annotations

import json

import pytest

from papyrus_content import story_checklist as checklist
from papyrus_content.publishing import publish_item
from papyrus_content.story_reporting import save_story_version
from procedures.newsroom.tests.fake_client import FakeAuthoringClient
from procedures.newsroom.tests.test_publish_guard_every_path import PERSON, closed_story, the_real_gate  # noqa: F401  (the autouse gate fixture)

LENSES = ("review_people", "review_reader_agents", "review_search", "review_social")
FRONT = 'title: "A Story"'


def states(client, lineage):
    return {row["stepKey"]: row for row in checklist.read_steps(client, lineage)}


def published_story():
    client, item = closed_story()
    publish_item(client, item["id"], actor="editor", approved_by="sub-1")
    return client, item, item["lineageId"]


def revise(client, lineage, body, front=FRONT, rewrite=False):
    return save_story_version(client, lineage, front_matter_yaml=front, body_markus=body, actor="AI", change_reason="revised", rewrite=rewrite)


def test_a_rewrite_reopens_the_copy_edit_and_every_review_lens_with_a_note_naming_the_edit():
    client, item, lineage = published_story()
    revision = revise(client, lineage, "A different text, never read by the reviewers.", rewrite=True)
    rows = states(client, lineage)
    for key in LENSES:
        assert rows[key]["state"] == checklist.OPEN, key
        assert rows[key]["actorLabel"] == checklist.TEXT_EDIT_REVIEW_ACTOR["label"]
        assert f"version {revision['versionNumber']} edits the text that the review on version 1 was for" in rows[key]["note"]
    with pytest.raises(checklist.ChecklistError) as refused:
        checklist.require_checklist_closed(client, revision)
    assert set(LENSES) <= {step["key"] for step in refused.value.open_steps}


def test_a_tweak_of_the_text_keeps_the_copy_edit_the_review_lenses_and_skips_closed():
    client, item = closed_story()
    lineage = item["lineageId"]
    checklist.set_step(client, lineage, "review_search", "skipped", actor=PERSON, reason="Short notice")
    publish_item(client, item["id"], actor="editor", approved_by="sub-1")
    tweak = revise(client, lineage, "A corrected text, one typo fixed.")
    rows = states(client, lineage)
    assert all(rows[key]["state"] == checklist.STEP_DONE for key in LENSES if key != "review_search")
    assert rows["review_search"]["state"] == checklist.SKIPPED
    assert rows["copy_edit"]["state"] == checklist.STEP_DONE
    checklist.require_checklist_closed(client, tweak)


def test_a_tweak_of_a_draft_keeps_the_reviews_closed_too():
    client, item = closed_story()
    lineage = item["lineageId"]
    revise(client, lineage, "A corrected text.")
    rows = states(client, lineage)
    assert all(rows[key]["state"] == checklist.STEP_DONE for key in LENSES)


def test_a_rewrite_anywhere_in_the_chain_reopens_even_when_the_last_save_was_a_tweak():
    client, item, lineage = published_story()
    revise(client, lineage, "A new argument entirely.", rewrite=True)
    last = revise(client, lineage, "A new argument entirely, one comma fixed.")
    rows = states(client, lineage)
    assert all(rows[key]["state"] == checklist.OPEN for key in LENSES)
    with pytest.raises(checklist.ChecklistError):
        checklist.require_checklist_closed(client, last)


def test_the_rewrite_is_stored_on_its_version_alone():
    client, item, lineage = published_story()
    first = revise(client, lineage, "A new argument.", rewrite=True)
    second = revise(client, lineage, "A new argument, tidied.")
    assert json.loads(first["metadata"])["revisionKind"] == "rewrite"
    assert "revisionKind" not in json.loads(second["metadata"])


def test_a_picture_only_or_unchanged_text_version_keeps_the_reviews_closed():
    client, item, lineage = published_story()
    unchanged = revise(client, lineage, item.get("bodyMarkus") or "")
    revise(client, lineage, (item.get("bodyMarkus") or "") + '\n\n::image{src="assets/a.png" alt="A figure"}\n', front=FRONT + "\nimage: /pictures/cover.jpg")
    rows = states(client, lineage)
    assert all(rows[key]["state"] == checklist.STEP_DONE for key in LENSES)
    checklist.require_checklist_closed(client, unchanged)


def test_a_skip_of_a_review_reopens_on_a_text_edit_and_the_note_quotes_the_reason():
    client, item = closed_story()
    lineage = item["lineageId"]
    checklist.set_step(client, lineage, "review_search", "skipped", actor=PERSON, reason="Short notice")
    revise(client, lineage, "An edited text.", rewrite=True)
    row = states(client, lineage)["review_search"]
    assert row["state"] == checklist.OPEN
    assert "reason given then: Short notice" in row["note"]


@pytest.mark.parametrize("state", ["skipped", "done"])
def test_an_answer_with_no_recorded_version_reopens_on_the_next_rewrite_only(state):
    client, item = closed_story()
    lineage = item["lineageId"]
    checklist.set_step(client, lineage, "review_search", state, actor=PERSON, reason="Legacy", note="Read it")
    row = states(client, lineage)["review_search"]
    stored = client.tables["Item"][row["itemId"]]
    meta = json.loads(stored["metadata"])
    meta["checklist"]["entry"].pop("storyVersion")
    stored["metadata"] = json.dumps(meta)
    revise(client, lineage, item.get("bodyMarkus") or "", front=FRONT + "\nimage: /pictures/cover.jpg")   # a picture only: it stays
    assert states(client, lineage)["review_search"]["state"] == state
    revise(client, lineage, "A tweak of the text.", front=FRONT + "\nimage: /pictures/cover.jpg")
    assert states(client, lineage)["review_search"]["state"] == state
    revise(client, lineage, "A rewrite of the text.", front=FRONT + "\nimage: /pictures/cover.jpg", rewrite=True)
    reopened = states(client, lineage)["review_search"]
    assert reopened["state"] == checklist.OPEN
    assert "no recorded version" in reopened["note"]


def test_only_the_steps_that_read_the_text_have_a_done_answer_reopened():
    procedure = checklist.DEFAULT_PROCEDURE
    assert {key for key in procedure.by_key if checklist._reads_the_text(procedure, key)} == {"copy_edit", *LENSES}   # not the cover, not the citation check (judged from the text at the gate)


def test_the_reopen_is_written_once_on_save_and_reading_or_gating_writes_nothing():
    client, item, lineage = published_story()
    revision = revise(client, lineage, "An edited text.", rewrite=True)
    before = {key: dict(row) for key, row in client.tables["Item"].items()}
    for _ in range(2):
        with pytest.raises(checklist.ChecklistError):
            checklist.require_checklist_closed(client, revision)
        checklist.read_steps(client, lineage)
    assert client.tables["Item"] == before


def test_a_person_who_closes_the_reopened_step_for_the_rewritten_text_publishes_it():
    client, item, lineage = published_story()
    revision = revise(client, lineage, "An edited text.", rewrite=True)
    for key in LENSES + ("copy_edit",):
        checklist.set_step(client, lineage, key, "done", actor=PERSON, note="Read the edited text.")
    checklist.require_checklist_closed(client, revision)


@pytest.mark.parametrize("path", [("stories", "save-revision"), ("stories", "save-revision-from-files")])
def test_both_save_commands_take_the_rewrite_marking(path):
    from papyrus_content.command_registry import BY_PATH

    verb = BY_PATH[path]
    assert verb.command.optional["rewrite"] == {"type": "boolean"}
    assert "--rewrite" in verb.help and "tweak" in verb.help


def test_the_hosted_save_sends_the_rewrite_marking_only_when_asked():
    from papyrus_content.mcp_story_writes import StaffStoryWrites

    sent = []

    class Graphql:
        def graphql(self, query, variables):
            sent.append(json.loads(variables["input"]))
            return {"agentSaveStoryDraft": json.dumps({"ok": True})}

    writes = StaffStoryWrites()
    writes.client = Graphql()
    writes.story_save_revision(None, lineageId="s", expectedCurrentVersionId="v", body="b", reason="r")
    writes.story_save_revision(None, lineageId="s", expectedCurrentVersionId="v", body="b", reason="r", rewrite=True)
    assert "rewrite" not in sent[0] and sent[1]["rewrite"] is True
