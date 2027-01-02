"""``announcements explain`` says when the Story's announce or newsletter run failed and still needs a person, so a qualifying Story with no post is not read as one that is only waiting."""
from papyrus_content.announcements.list_handlers import runs_that_need_a_person_for

STORY = "content-item-openai-s-agents-were-assigned-chip-software-they-wrote-poems-be49f01d2c0e8cee"


class AttentionIndex:
    def __init__(self, rows):
        self.rows = rows

    def list_by_index(self, index, key, **options):
        return self.rows


def failed_run(run_id, responsibility, due_at, subject=STORY, **extra):
    return {"id": run_id, "outcome": "failed", "outcomeReason": "door_responsibility_mismatch", "responsibility": responsibility, "subjectId": subject, "dueAt": due_at,
            "finishedAt": due_at, "errorSummary": "The site's gated write door refused the create of a AnnouncementDecision (responsibility_mismatch)", **extra}


def test_the_stories_failed_announce_and_newsletter_runs_are_listed_newest_first_with_the_command_that_shows_each():
    index = AttentionIndex([failed_run("announce-run", "announce", "2026-12-25T21:11:33Z"), failed_run("assembler-run", "newsletter", "2026-12-25T21:16:46Z"),
                            failed_run("other-story", "announce", "2026-12-25T21:20:00Z", subject="content-item-another"), failed_run("translate-run", "translate", "2026-12-25T21:30:00Z"),
                            failed_run("acknowledged-run", "announce", "2026-12-25T21:40:00Z", acknowledgedAt="2026-12-25T22:00:00Z")])
    found = runs_that_need_a_person_for(index, STORY)
    assert [run["runId"] for run in found] == ["assembler-run", "announce-run"]
    assert found[1]["reason"] == "door_responsibility_mismatch" and found[1]["command"] == "papyrus procedures runs show announce-run"


def test_a_story_with_no_failed_run_has_none_listed():
    assert runs_that_need_a_person_for(AttentionIndex([]), STORY) == []
