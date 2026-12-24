"""Failed announce runs are tried again once, recently, a few at a time (features_backend/agents/announce-recovery.feature)."""
from __future__ import annotations

from datetime import datetime, timezone

from papyrus_content import announce_recovery, run_attention

NOW = datetime(2026, 12, 24, 6, 0, tzinfo=timezone.utc)


def wake_for(story, what="stage_entered"):
    return {"wakeKey": f"announce|{story}|3|{what}", "procedureKey": "announce", "input": {"story": story, "version": "3", "change": "stage_entered", "stage": "published"},
            "trigger": {"kind": "event", "automationId": "announce", "summary": f"Story {story} entered published"}}


class Client:
    def __init__(self, runs):
        self.runs, self.acknowledged = runs, []

    def get_record_with_fields(self, model, record_id, fields):
        run = self.runs[record_id]
        return {"id": record_id, "requestedAt": run["requestedAt"], "wake": run.get("wake"), "attentionKey": "attention"}

    def update_record(self, model, fields):
        self.acknowledged.append(fields["id"])


class Announcements:
    def __init__(self, announced=()):
        self.announced = set(announced)

    def by_dedupe_key(self, key):
        return {"id": key} if key.split(":", 1)[1] in self.announced else None


def failed(run_id, story, requested_at, **more):
    return {"id": run_id, "outcome": "failed", "responsibility": "announce", "requestedAt": requested_at, "wake": wake_for(story), **more}


def attention(*runs):
    return [{k: v for k, v in run.items() if k not in ("wake",)} for run in runs]


def recover(runs, announced=(), maximum=3):
    client, sent = Client({run["id"]: run for run in runs}), []
    woken = announce_recovery.recover(client, announcements=Announcements(announced), attention_runs=attention(*runs), send=sent.append, now=NOW, maximum=maximum)
    return woken, sent, client


def test_a_story_whose_announce_run_failed_an_hour_ago_is_woken_again_under_a_key_of_its_own():
    woken, sent, client = recover([failed("run-aaaaaaaaaaaaaaaaaaaa", "story-1", "2026-12-24T05:00:00Z")])
    assert [entry["story"] for entry in woken] == ["story-1"]
    assert sent[0]["wakeKey"] == "announce|story-1|3|stage_entered+recovered-aaaaaaaaaaaaaaaa" and sent[0]["trigger"]["poke"]["kind"] == "recover"
    assert client.acknowledged == ["run-aaaaaaaaaaaaaaaaaaaa"]


def test_a_failed_run_older_than_forty_eight_hours_is_left_for_a_person():
    woken, sent, client = recover([failed("run-old", "story-1", "2026-12-22T05:59:00Z")])
    assert woken == [] and sent == [] and client.acknowledged == []


def test_a_story_that_has_an_announcement_is_not_woken():
    woken, sent, _ = recover([failed("run-1", "story-1", "2026-12-24T05:00:00Z")], announced=["story-1"])
    assert woken == [] and sent == []


def test_only_the_newest_failed_run_of_a_story_counts_and_only_a_few_stories_wake_newest_first():
    runs = [failed("run-1", "story-1", "2026-12-24T01:00:00Z"), failed("run-2", "story-1", "2026-12-24T03:00:00Z"), failed("run-3", "story-2", "2026-12-24T02:00:00Z"),
            failed("run-4", "story-3", "2026-12-24T04:00:00Z"), failed("run-5", "story-4", "2026-12-24T05:00:00Z")]
    woken, sent, _ = recover(runs)
    assert [entry["story"] for entry in woken] == ["story-4", "story-3", "story-1"] and len(sent) == 3
    assert woken[2]["failedRun"] == "run-2"


def test_runs_of_other_agents_and_runs_that_did_not_fail_are_not_touched():
    runs = [failed("run-1", "story-1", "2026-12-24T05:00:00Z", responsibility="rate"), {**failed("run-2", "story-2", "2026-12-24T05:00:00Z"), "outcome": "unknown"}]
    assert recover(runs)[0] == []


def test_the_failed_run_is_taken_off_the_attention_list_so_it_is_tried_again_only_once(monkeypatch):
    seen = []
    monkeypatch.setattr(run_attention, "acknowledge", lambda client, run_id, by, now: seen.append((run_id, by)))
    recover([failed("run-1", "story-1", "2026-12-24T05:00:00Z")])
    assert seen == [("run-1", "operations-hygiene")]
