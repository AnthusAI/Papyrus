"""The Story procedure definition (PPY-c63c9f): the doc table lists every step, and assess is pure over facts."""
from pathlib import Path

from papyrus_content import newsroom_process as process

DOC = Path(__file__).resolve().parents[3] / "docs" / "story-procedure.md"


def facts(stage="reporting", **changes):
    base = {"lineage": "s1", "stage": stage, "versionId": "s1-v1", "versionNumber": 1, "body": "", "metadata": {}, "assignments": [],
            "checkRun": None, "checkRunError": False}
    return {**base, **changes}


def test_every_step_key_is_in_the_doc_table():
    rows = {line.split("|")[1].strip() for line in DOC.read_text(encoding="utf-8").splitlines() if line.startswith("|")}
    assert [step.key for step in process.STEPS if step.key not in rows] == []


def test_not_built_steps_are_never_done():
    states = {row["key"]: row["state"] for row in process.assess(facts("published"))["steps"]}
    assert states["illustration"] == states["typesetting"] == "unknown"


def test_fact_check_is_done_only_by_a_passing_check_recorded_for_the_current_text():
    from papyrus_content.story_citation_check import CITATION_CHECK_METADATA_KEY, checked_text_digest

    body = "The order renames AI. [@order]"
    drafted = {"stage": "copywriting", "body": body, "versionNumber": 3, "metadata": {"outline": {"versionNumber": 2}}}
    record = {"passed": True, "versionNumber": 3, "textDigest": checked_text_digest(body, {})}
    state_of = lambda **changes: {row["key"]: row["state"] for row in process.assess(facts(**{**drafted, **changes}))["steps"]}["fact_check"]  # noqa: E731
    assert state_of() == "not_done"
    assert state_of(metadata={"outline": {"versionNumber": 2}, CITATION_CHECK_METADATA_KEY: record}) == "done"
    assert state_of(body=body + " It bans it.", metadata={"outline": {"versionNumber": 2}, CITATION_CHECK_METADATA_KEY: record}) == "not_done"
    assert state_of(metadata={"outline": {"versionNumber": 2}, CITATION_CHECK_METADATA_KEY: {**record, "passed": False}}) == "not_done"


def test_copy_edit_is_done_only_when_every_flag_is_fixed_or_dismissed_with_a_reason():
    from papyrus_content.finding_dismissals import DISMISSALS_METADATA_KEY

    warning = {"id": "f-1", "status": "violation", "severity": "warn", "policyId": "no-hype", "excerpt": "game-changing"}
    run = {"lanes": {"rules": {"status": "ran"}}, "findings": [warning]}
    drafted = {"stage": "copywriting", "body": "text", "versionNumber": 3, "metadata": {"outline": {"versionNumber": 2}}, "checkRun": run}

    def copy_edit(**changes):
        steps = process.assess(facts(**{**drafted, **changes}))["steps"]
        return next(row for row in steps if row["key"] == "copy_edit")

    open_row = copy_edit()
    assert open_row["state"] == "not_done" and "1 open flag: f-1 (no-hype, warn)" in open_row["detail"]
    dismissed = copy_edit(metadata={"outline": {"versionNumber": 2}, DISMISSALS_METADATA_KEY: {"f-1": {"reason": "quoted on purpose"}}})
    assert dismissed["state"] == "done"
    assert copy_edit(checkRun={**run, "findings": []})["state"] == "done"


def test_held_and_spiked_have_no_next_step():
    assert process.assess(facts("held"))["next"] is None
    assert process.assess(facts("spiked"))["next"] is None


def test_next_lines_for_an_idea():
    lines = process.next_lines(process.assess(facts("idea")))
    assert lines[0].split("\t")[:2] == ["next", "coverage"]   # the coverage check comes before the choice of the idea (PPY-f6f19d)


def test_recorded_version_is_recorded_inferred_from_time_or_unknown():
    times = {1: "2026-11-03T09:01:00Z", 2: "2026-11-03T10:00:00Z", 3: "2026-11-03T11:00:00Z"}
    assert process.recorded_version({"storyVersion": 2, "changedAt": "2026-11-03T11:30:00Z"}, times) == (2, "recorded")
    assert process.recorded_version({"changedAt": "2026-11-03T10:30:00Z"}, times) == (2, "inferred from the time it was recorded")
    assert process.recorded_version({"changedAt": "2026-11-03T08:00:00Z"}, times) == (None, "unknown")
    assert process.recorded_version({}, times) == (None, "unknown")


def test_an_unknown_version_of_a_done_review_is_stale_and_a_skipped_one_is_not():
    facts = {"lineage": "s", "stage": "copywriting", "versionId": "s-v3", "versionNumber": 3, "body": "x", "metadata": {}, "assignments": [], "checkRun": None,
             "checkRunError": False, "versionTimes": {3: "2026-11-03T11:00:00Z"}}
    stored = [{"stepKey": "review_people", "state": "done", "changedAt": "2026-11-03T08:00:00Z"},
              {"stepKey": "review_search", "state": "skipped", "changedAt": "2026-11-03T08:00:00Z"}]
    resolved = process.resolve(process.assess(facts), stored, facts)
    rows = {row["key"]: row for row in resolved["steps"]}
    assert rows["review_people"]["state"] == "stale" and "unknown version" in rows["review_people"]["freshness"]
    assert rows["review_search"]["state"] == "skipped"
    assert [row["key"] for row in resolved["stale"]] == ["review_people"]
    assert resolved["status"] == "blocked"   # other required steps are open


def test_a_copy_edit_step_already_done_on_the_checklist_stays_done_and_an_open_one_says_which_flags_are_open():
    warning = {"id": "f-1", "status": "violation", "severity": "warn", "policyId": "no-hype", "excerpt": "game-changing"}
    run = {"lanes": {"rules": {"status": "ran"}}, "findings": [warning]}
    story = facts(stage="copywriting", body="text", versionNumber=1, metadata={"outline": {"versionNumber": 0}}, checkRun=run)
    assessment = process.assess(story)
    closed = process.resolve(assessment, [{"stepKey": "copy_edit", "state": "done", "storyVersion": 1}], story)
    assert next(row for row in closed["steps"] if row["key"] == "copy_edit")["state"] == "done"
    opened = process.resolve(assessment, [], story)
    row = next(row for row in opened["steps"] if row["key"] == "copy_edit")
    assert row["state"] == "not_done" and "1 open flag: f-1" in row["hint"]


def test_a_done_fact_check_is_stale_when_the_text_changed_after_it_even_if_the_versions_since_are_tweaks():
    from papyrus_content.story_citation_check import CITATION_CHECK_METADATA_KEY, checked_text_digest

    recorded_body, current_body = "The order renames AI. [@order]", "The order renames AI. [@order] It also bans it."
    metadata = {"outline": {"versionNumber": 2}, CITATION_CHECK_METADATA_KEY: {"passed": True, "versionNumber": 16, "textDigest": checked_text_digest(recorded_body, {})}}
    stored = [{"stepKey": "fact_check", "state": "done", "storyVersion": 16}]

    def fact_check_row(body):
        story = facts(stage="copywriting", body=body, versionNumber=20, metadata=metadata, rewrites=[], textFingerprints={})
        return next(row for row in process.resolve(process.assess(story), stored, story)["steps"] if row["key"] == "fact_check")

    changed = fact_check_row(current_body)
    assert changed["state"] == "stale" and "text has changed" in changed["hint"]
    assert fact_check_row(recorded_body)["state"] == "done"
