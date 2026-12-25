"""The newsroom screen's copy-edit flags (PPY-40e228, PPY-4551d5): the content-actions function lists a Story's open and dismissed flags and dismisses one with a reason as the
signed-in person, through the same ``dismiss_on_version`` that ``papyrus guidelines findings dismiss`` runs. The backend is a fake; the handler is loaded from its file."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from papyrus_content.finding_dismissals import DISMISSALS_METADATA_KEY, UnknownVersion, copy_edit_flags, dismiss_on_version
from papyrus_content.story_reporting import create_story
from procedures.newsroom.tests.test_signed_in_person import SIGNED_IN_EVENT, SIGNED_IN_SUB, newsroom_with_profile
from procedures.newsroom.tests.tenant_support import dedicated_call
from procedures.newsroom.tests.test_story_checklist import load_handler


def finding(identifier: str, *, status: str = "violation", severity: str = "warn", policy: str = "no-hype") -> dict:
    return {"id": identifier, "status": status, "severity": severity, "policyId": policy, "message": "Say what it does.", "excerpt": "game-changing"}


def story_with_check(findings: list[dict]):
    client = newsroom_with_profile()
    story = create_story(client, title="A Story", section_key=None, actor="AI", item_type="article")
    run = {"id": story["id"], "findings": findings}
    return client, story, run


def reading(run):
    return patch("papyrus_content.editorial_commands.read_item_check_run", lambda *_args, **_kwargs: run)


def call(client, run, field: str, arguments: dict, event=SIGNED_IN_EVENT) -> dict:
    handler = load_handler()
    with dedicated_call(), reading(run), patch.object(handler, "create_authoring_client", lambda *_args, **_kwargs: (client, None)):
        return getattr(handler, field)(arguments, event)


def test_the_flags_of_the_working_version_are_listed_open_and_dismissed_with_their_reason():
    client, story, run = story_with_check([finding("a"), finding("b", severity="error", policy="claims"), finding("c", severity="info"), finding("d", status="pass")])
    assert call(client, run, "dismiss_finding_action", {"itemId": story["id"], "findingId": "a", "reason": "Quoted as written."})["ok"]
    answer = call(client, run, "copy_edit_flags_action", {"lineageId": story["lineageId"]})
    assert answer["ok"] and answer["checked"] and answer["versionId"] == story["id"]
    assert [flag["id"] for flag in answer["open"]] == ["b"], "an info finding and a pass ask for no decision"
    assert [(flag["id"], flag["reason"], flag["by"], flag["actorKind"]) for flag in answer["dismissed"]] == [("a", "Quoted as written.", "Ana Reviewer", "person")]
    assert answer["dismissed"][0]["at"] and answer["dismissed"][0]["excerpt"] == "game-changing"


def test_a_version_with_no_stored_check_is_reported_as_unchecked():
    client, story, _ = story_with_check([])
    answer = call(client, None, "copy_edit_flags_action", {"lineageId": story["lineageId"]})
    assert (answer["ok"], answer["checked"], answer["open"], answer["dismissed"]) == (True, False, [], [])


def test_a_dismissal_is_recorded_on_the_checked_version_under_the_signed_in_persons_profile_name_never_a_name_in_the_request():
    client, story, run = story_with_check([finding("a")])
    answer = call(client, run, "dismiss_finding_action", {"itemId": story["id"], "findingId": "a", "reason": "  Quoted \n as written. ", "by": "Someone Else"})
    assert (answer["ok"], answer["openFlags"], answer["open"]) == (True, 0, [])
    stored = json.loads(client.get_record("Item", story["id"])["metadata"])[DISMISSALS_METADATA_KEY]["a"]
    assert (stored["reason"], stored["by"], stored["actorKind"]) == ("Quoted as written.", "Ana Reviewer", "person")


@pytest.mark.parametrize("arguments, code, text", [
    ({"findingId": "a", "reason": ""}, "flag-rejected", "needs a reason"),
    ({"findingId": "zzz", "reason": "why"}, "flag-rejected", "No finding zzz"),
    ({"findingId": "a", "reason": "why", "itemId": "no-such-version"}, "not-found", "No saved version"),
])
def test_a_dismissal_without_a_reason_or_for_an_unknown_flag_or_version_is_refused_and_writes_nothing(arguments, code, text):
    client, story, run = story_with_check([finding("a")])
    answer = call(client, run, "dismiss_finding_action", {"itemId": story["id"], **arguments})
    assert answer["ok"] is False and answer["errors"][0]["code"] == code and text in answer["errors"][0]["message"]
    assert DISMISSALS_METADATA_KEY not in json.loads(client.get_record("Item", story["id"])["metadata"] or "{}")


@pytest.mark.parametrize("field, arguments", [("dismiss_finding_action", {"itemId": "x", "findingId": "a", "reason": "why"}), ("copy_edit_flags_action", {"lineageId": "x"})])
def test_nobody_who_is_not_signed_in_as_a_person_sees_or_dismisses_flags(field, arguments):
    client, _, run = story_with_check([finding("a")])
    answer = call(client, run, field, arguments, event={"identity": {"username": "iam-role"}})
    assert answer["ok"] is False and answer["errors"][0]["code"] == "not-signed-in"


def test_the_command_line_and_the_screen_share_one_dismissal_path():
    client, story, run = story_with_check([finding("a"), finding("b")])
    with reading(run):
        outcome = dismiss_on_version(client, story["id"], finding_id="a", reason="why", by="agent-1", kind="agent", at="2026-12-25T21:00:00Z")
        flags = copy_edit_flags(client, story["lineageId"])
        with pytest.raises(UnknownVersion):
            dismiss_on_version(client, "no-such-version", finding_id="a", reason="why", by="x", kind="person", at="now")
        with pytest.raises(UnknownVersion):
            copy_edit_flags(client, "no-such-lineage")
    assert outcome["open"] == ["b"] and [flag["id"] for flag in flags["open"]] == ["b"]
    assert flags["dismissed"][0]["actorKind"] == "agent" and flags["dismissed"][0]["by"] == "agent-1"
