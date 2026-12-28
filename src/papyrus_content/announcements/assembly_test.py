from __future__ import annotations

from papyrus_content.announcements import assembly, delivery_lock


def test_a_blurb_repeats_the_last_issue_by_its_words_and_not_by_its_title_or_link():
    last = "[Tide tables](https://machines.example/a) The tables are out. Read on.\n\nAnother."
    assert assembly.repeats_last_issue("[Other title](https://machines.example/b) the TABLES are out", last)
    assert not assembly.repeats_last_issue("[Tide tables](https://machines.example/a) A new column.", last)
    assert not assembly.repeats_last_issue("Anything at all.", None)


def test_only_the_machine_after_a_persons_approval_leaves_the_approved_version_the_one_that_goes():
    versions = [{"number": 1, "owner": "machine"}, {"number": 2, "owner": "machine"}, {"number": 3, "owner": "machine"}]
    row = {"version": 3, "approvedVersion": 2, "approvedBy": "ellie", "versions": versions}
    assert delivery_lock.last_approved_assembly(row) == 2
    assert delivery_lock.last_approved_assembly({**row, "versions": [*versions[:2], {"number": 3, "owner": "human"}]}) is None
    assert delivery_lock.last_approved_assembly({**row, "approvedBy": "system"}) is None
    assert delivery_lock.last_approved_assembly({**row, "approvedVersion": 3}) is None


def test_a_version_that_is_locked_or_approved_keeps_what_the_assembly_knew_about_it():
    from papyrus_content.announcements import delivery_text as dt

    facts = {"stories": {"https://a.example/x": "x"}, "leftOut": {"y": "too big"}, "closing": "More"}
    row = {"version": 4, "lockedVersion": 1, "approvedVersion": 2, "versions": [{"number": number, "by": "assembler", **facts} for number in (1, 2, 3, 4)]}
    kept = dt.with_next_version(row, {"number": 5, "by": "assembler", **facts})
    assert [version["number"] for version in kept if "stories" in version] == [1, 2, 5]
    assert kept[2] == {"number": 3, "by": "assembler"}
