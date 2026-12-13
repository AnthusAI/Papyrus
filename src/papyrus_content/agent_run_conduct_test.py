import json

from papyrus_content import agent_run_conduct as conduct

ROW = {"id": "run-1", "rung": "propose", "policyVersion": 4, "output": json.dumps({
    "result": {"gate_answers": {"policyVersion": 4, "gate": [{"operation": "ratings_suggest", "answer": "allowed", "reason": "r", "count": 3}]},
               "writes": [{"kind": "rating_suggestion", "id": "story-1", "operation": "ratings_suggest", "stars": 4}], "would_do": []},
    "conduct": {"asked": [{"operation": "stories_save_version", "answer": "human_required", "reason": "needs draft", "neededRung": "draft", "count": 2}],
                "writes": [{"kind": "story_write", "id": "story-1", "operation": "stories_save_version", "version": "story-1-v2"}], "wouldDo": []},
    "gate": {"policyVersion": 4, "gate": [{"operation": "stories_save_version", "answer": "human_required"}], "reviewRequestId": "gate-run-1"}})}


def test_a_run_lists_what_it_asked_what_was_refused_and_every_write_with_its_version():
    shown = conduct.of_run(ROW)
    assert [(entry["operation"], entry["answer"], entry["count"]) for entry in shown["asked"]] == [("stories_save_version", "human_required", 2), ("ratings_suggest", "allowed", 3)]
    assert shown["allowed"] == ["ratings_suggest"] and [entry["operation"] for entry in shown["refused"]] == ["stories_save_version"]
    assert [(write["kind"], write["id"], write.get("version")) for write in shown["writes"]] == [("rating_suggestion", "story-1", None), ("story_write", "story-1", "story-1-v2")]
    assert all(write["says"] for write in shown["writes"]) and shown["reviewRequestId"] == "gate-run-1"
    assert (shown["rung"], shown["policyVersion"]) == ("propose", 4)
    assert "was refused 2 (stories_save_version)" in conduct.says(shown)


def test_a_run_that_recorded_nothing_lists_nothing_and_a_dry_run_lists_no_write():
    empty = conduct.of_run({"id": "run-2", "output": None})
    assert empty["asked"] == empty["writes"] == empty["wouldDo"] == empty["refused"] == []
    dry = conduct.of_run({"id": "run-3", "rung": "observe", "policyVersion": 1, "output": {"result": {"writes": [], "would_do": [{"kind": "would_do", "id": "story-9", "operation": "ratings_suggest", "stars": 3}]}}})
    assert dry["writes"] == [] and [item["says"] for item in dry["wouldDo"]] == ["Would have done ratings_suggest on story-9 at 3 stars; nothing was changed."]
