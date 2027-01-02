"""`papyrus reviews ...` (PPY-ab6a50): raise, list, show, answer, steering, applied, withdraw and the recipient rules."""
import json

import pytest

from fake_client import FakeAuthoringClient
from papyrus_content import graphql_authoring
from papyrus_content import review_requests as rr
from papyrus_content.registered_commands import run_registered_command


@pytest.fixture
def run(monkeypatch, capsys):
    client = FakeAuthoringClient()
    client.endpoint = "https://example.appsync-api.us-east-1.amazonaws.com/graphql"
    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda: (client, {}))
    monkeypatch.setenv("PAPYRUS_ACTOR_LABEL", "tester")

    def invoke(command, *flags):
        capsys.readouterr()
        if command in ("list", "show", "answer"):
            run_registered_command(f"reviews:{command}", list(flags))
        else:
            rr.run_command(command, list(flags))
        return capsys.readouterr().out

    invoke.client = client
    return invoke


class RecordedTimers:
    def __init__(self):
        self.synced = []

    def sync(self, row):
        self.synced.append((row["id"], row.get("dueAt")))


def test_raise_list_show_answer_and_steering_round_trip(run, monkeypatch):
    from papyrus_content import review_deadline_timers

    timers = RecordedTimers()
    monkeypatch.setattr(review_deadline_timers.ReviewDeadlineTimers, "from_environment", classmethod(lambda cls, environment, **_: timers))
    out = run("raise", "--subject-type", "batch", "--subject-id", "w43", "--mode", "soft_review", "--reason", "3 new story ideas to review",
              "--raised-by", "idea-pipeline", "--deadline-days", "7", "--id", "rr-w43",
              "--links", json.dumps([{"label": "idea 1", "type": "story", "id": "idea-1"}]))
    assert out.startswith("reviews\trr-w43\tsoft_review\topen\tbatch:w43\tproceeds ")
    assert [request_id for request_id, due in timers.synced if due] == ["rr-w43"], "the deadline is a follow-up timer"
    assert "rr-w43" in run("list", "--state", "open")
    assert "ask\t-" in run("show", "--id", "rr-w43")
    answered = run("answer", "--id", "rr-w43", "--decision", "feedback", "--feedback", "Fewer listicles", "--steer", "not_this_kind")
    assert "answered" in answered and "feedback" in answered
    steering = json.loads(run("steering", "--raised-by", "idea-pipeline", "--json"))["result"]
    assert steering[0]["feedback"] == "Fewer listicles" and steering[0]["by"] == "tester"
    run("applied", "--id", "rr-w43", "--run", "run-9")
    assert "applied\trun run-9" in run("show", "--id", "rr-w43")
    assert json.loads(run("steering", "--raised-by", "idea-pipeline", "--json"))["result"] == []


def test_a_hard_gate_raise_with_a_deadline_is_refused_and_withdraw_works(run):
    with pytest.raises(rr.ReviewError, match="no deadline"):
        run("raise", "--subject-type", "story", "--subject-id", "s", "--mode", "hard_gate", "--reason", "r", "--deadline-days", "2")
    run("raise", "--subject-type", "story", "--subject-id", "s", "--mode", "flag", "--reason", "FYI", "--id", "rr-flag")
    assert "withdrawn" in run("withdraw", "--id", "rr-flag", "--note", "no longer applies")


def test_a_soft_review_with_a_deadline_needs_the_site_named_in_the_environment(run, monkeypatch):
    from papyrus_content.review_deadline_timers import ReviewDeadlineTimerError

    for name in ("PAPYRUS_AGENT_PUBLICATION_ID", "PAPYRUS_AWS_ACCOUNT_ID", "AWS_REGION"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ReviewDeadlineTimerError, match="PAPYRUS_AGENT_PUBLICATION_ID, PAPYRUS_AWS_ACCOUNT_ID, AWS_REGION"):
        run("raise", "--subject-type", "story", "--subject-id", "s", "--mode", "soft_review", "--reason", "r", "--deadline-days", "2")
    assert not run.client.tables.get("ReviewRequest"), "nothing is raised without its timer"


def test_recipient_rules_are_set_and_resolved(run):
    run("recipients", "--set", "--scope", "mode", "--key", "hard_gate", "--roles", "editor", "--emails", "extra@example.test")
    out = json.loads(run("recipients", "--mode", "hard_gate", "--json"))["result"]
    assert out["emails"] == ["extra@example.test"] and out["source"] == "mode hard_gate"


def test_an_unknown_command_is_refused(run):
    with pytest.raises(ValueError, match="Unsupported"):
        run("frobnicate")
