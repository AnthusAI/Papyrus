from __future__ import annotations

from papyrus_content import wake_keys
from papyrus_content.announcements import assembly, delivery_lock


def test_a_blurb_repeats_the_last_issue_by_its_words_and_not_by_its_title_or_link():
    last = "[Tide tables](https://machines.example/a) The tables are out. Read on.\n\nAnother."
    assert assembly.repeats_last_issue("[Other title](https://machines.example/b) the TABLES are out", last)
    assert not assembly.repeats_last_issue("[Tide tables](https://machines.example/a) A new column.", last)
    assert not assembly.repeats_last_issue("Anything at all.", None)


def test_the_wake_of_a_qualifying_story_is_for_the_issue_and_paid():
    request = assembly.wake_for("weekly", "2026-W46", "tide-tables", at="2026-11-17T09:00:00Z")
    assert request["trigger"]["paid"] is True and request["trigger"]["subject"] == {"type": "issue", "id": "issue:weekly:2026-W46"}
    assert request["trigger"]["story"] is None
    assert wake_keys.checked(request["wakeKey"]).startswith("assembler|issue:weekly:2026-W46|")


def test_only_the_machine_after_a_persons_approval_leaves_the_approved_version_the_one_that_goes():
    versions = [{"number": 1, "owner": "machine"}, {"number": 2, "owner": "machine"}, {"number": 3, "owner": "machine"}]
    row = {"version": 3, "approvedVersion": 2, "approvedBy": "ellie", "versions": versions}
    assert delivery_lock.last_approved_assembly(row) == 2
    assert delivery_lock.last_approved_assembly({**row, "versions": [*versions[:2], {"number": 3, "owner": "human"}]}) is None
    assert delivery_lock.last_approved_assembly({**row, "approvedBy": "system"}) is None
    assert delivery_lock.last_approved_assembly({**row, "approvedVersion": 3}) is None
