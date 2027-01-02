"""The daily hygiene sweep: it reads, flags and re-sends wakes, and says one line (features_backend/agents/operations-hygiene.feature)."""
from __future__ import annotations

from datetime import datetime, timezone

from papyrus_content import operations_hygiene as hygiene
from papyrus_content import review_requests

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


class Client:
    def __init__(self):
        self.flags = {}

    def get_record(self, model, record_id):
        return self.flags.get(record_id)


def install(monkeypatch, client):
    def raise_review(c, **kwargs):
        client.flags.setdefault(kwargs["request_id"], {"id": kwargs["request_id"], **kwargs})
        return client.flags[kwargs["request_id"]]

    monkeypatch.setattr(review_requests, "raise_review", raise_review)


def run(client, **readers):
    base = {"recover": lambda now: [], "dead_letters": lambda: {}, "newest_deploy": lambda: None, "attention_runs": []}
    return hygiene.sweep(client, now=NOW, **{**base, **readers})


def test_a_clean_day_says_clean_and_writes_nothing(monkeypatch):
    client = Client()
    install(monkeypatch, client)
    answer = run(client, newest_deploy=lambda: {"jobId": "7", "status": "SUCCEED", "endedAt": "x", "reason": ""})
    assert answer["state"] == "clean" and answer["summary"] == "clean" and answer["findings"] == [] and client.flags == {}


def test_a_dead_lettered_wake_is_reported_once_a_day_and_a_failed_deploy_once_per_job(monkeypatch):
    client = Client()
    install(monkeypatch, client)
    readers = {"dead_letters": lambda: {"mom-agent-wakes-dead-letters.fifo": 2, "other.fifo": 0},
               "newest_deploy": lambda: {"jobId": "42", "status": "FAILED", "endedAt": "2026-12-14T10:00:00Z", "reason": "step build failed"}}
    first, second = run(client, **readers), run(client, **readers)
    assert first["state"] == "needs a person" and first["summary"].startswith("needs a person: 1 dead-letter queue with messages; 1 failed deploy")
    assert [finding["flag"] for finding in first["findings"]] == ["raised", "raised"] and [finding["flag"] for finding in second["findings"]] == ["existing", "existing"]
    assert len(client.flags) == 2


def test_an_overdue_record_is_woken_again_through_recover_and_unknown_runs_are_counted_not_flagged(monkeypatch):
    client = Client()
    install(monkeypatch, client)
    answer = run(client, recover=lambda now: [{"kind": "Delivery", "id": "d1", "wakeKey": "k", "flag": "raised"}],
                 attention_runs=[{"id": "r1", "outcome": "unknown", "dueAt": "t"}, {"id": "r2", "outcome": "failed"}])
    assert [finding["kind"] for finding in answer["findings"]] == ["overdue", "unknown_run"]
    assert "1 overdue record" in answer["summary"] and "1 run with an unknown outcome" in answer["summary"] and client.flags == {}


def test_a_reader_that_fails_or_is_not_named_is_said_never_skipped_quietly(monkeypatch):
    client = Client()
    install(monkeypatch, client)

    def broken():
        raise PermissionError("not allowed to read the queue")

    answer = run(client, dead_letters=broken, newest_deploy=None)
    assert answer["state"] == "needs a person" and len(answer["couldNotCheck"]) == 2
    assert "dead-letter queues (PermissionError: not allowed" in answer["summary"] and "the newest deploy (this site names nothing to read)" in answer["summary"]


def test_the_aws_readers_only_read():
    class Sqs:
        def get_queue_attributes(self, QueueUrl, AttributeNames):
            return {"Attributes": {"ApproximateNumberOfMessages": "2", "ApproximateNumberOfMessagesNotVisible": "1"}}

    assert hygiene.sqs_dead_letter_counts(Sqs(), ["https://sqs.example/123/q.fifo"])() == {"q.fifo": 3}

    class Amplify:
        def list_jobs(self, appId, branchName, maxResults):
            return {"jobSummaries": [{"jobId": "9", "status": "FAILED", "endTime": "t"}]}

        def get_job(self, appId, branchName, jobId):
            return {"job": {"steps": [{"stepName": "BUILD", "status": "FAILED", "logUrl": "https://log"}]}}

    job = hygiene.amplify_newest_job(Amplify(), "app", "main")()
    assert job == {"jobId": "9", "status": "FAILED", "endedAt": "t", "reason": "step BUILD failed (log https://log)"}


def test_a_sweep_that_could_not_check_something_raises_one_flag_for_it_a_day_and_says_what_it_lacked(monkeypatch):
    client = Client()
    install(monkeypatch, client)
    answer = run(client, newest_deploy=None)
    answer_again = run(client, newest_deploy=None)
    assert answer["state"] == hygiene.NEEDS_A_PERSON and answer_again["state"] == hygiene.NEEDS_A_PERSON
    [flag] = client.flags.values()
    assert flag["request_id"] == "hygiene-could-not-check-the-newest-deploy-20261214"
    assert "PAPYRUS_CMS_AMPLIFY_APP_ID" in flag["reason"] and "could not check the newest deploy" in flag["reason"]


def test_a_reader_that_fails_raises_a_flag_with_the_reason(monkeypatch):
    client = Client()
    install(monkeypatch, client)

    def refused():
        raise PermissionError("not allowed to list jobs")

    answer = run(client, newest_deploy=refused)
    assert answer["couldNotCheck"] and any("PermissionError" in flag["reason"] for flag in client.flags.values())
