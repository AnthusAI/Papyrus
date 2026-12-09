from __future__ import annotations

import pytest

from papyrus_content.announcements import issue_conversion as conversion


def row(issue_id, status, *, kind="roundup", list_id="weekly"):
    return {"issueId": issue_id, "listId": list_id, "kind": kind, "status": status, "createdAt": "2026-11-12T09:00:00Z"}


def test_an_old_period_becomes_the_lists_iso_week_and_anything_else_is_refused():
    assert conversion.new_period("2026-47") == "2026-W47"
    with pytest.raises(ValueError):
        conversion.new_period("2026-W47")


def test_sent_issues_and_drafts_convert_scheduled_and_sending_ones_are_in_flight_and_the_rest_are_left():
    rows = [row("a", "sent"), row("b", "scheduled"), row("c", "sending"), row("d", "draft"), row("e", "cancelled"), row("f", "awaiting_approval"), row("g", "blocked"), row("h", "stopped"),
            row("alert", "sent", kind="alert")]
    found = conversion.plan(rows, {"a": "2026-46", "d": "2026-47"})
    assert [issue.key for issue in found.convert] == ["roundup:weekly:2026-W46"]
    assert [issue.key for issue in found.drafts] == ["roundup:weekly:2026-W47", "roundup:weekly:issue-f", "roundup:weekly:issue-g"]
    assert [issue.issue_id for issue in found.in_flight] == ["b", "c"] and [issue.issue_id for issue in found.left] == ["e", "h"]


def test_an_issue_with_no_period_row_gets_a_key_of_its_own():
    (issue,) = conversion.plan([row("m1", "sent")], {}).convert
    assert issue.key == "roundup:weekly:issue-m1"
