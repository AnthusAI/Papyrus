import pytest

from papyrus_content.agent_enabled import AutomationEnabledReader


class Records:
    def __init__(self, rows):
        self.rows, self.reads, self.error = rows, [], None

    def get_record(self, model, record_id):
        assert model == "Automation"
        self.reads.append(record_id)
        if self.error:
            raise self.error
        return self.rows.get(record_id)


def test_a_record_with_enabled_false_is_disabled_and_every_other_is_enabled():
    reader = AutomationEnabledReader(Records({"off": {"enabled": False}, "on": {"enabled": True}, "unset": {}}))
    assert (reader("off"), reader("on"), reader("unset")) == (False, True, True)


def test_an_agent_with_no_record_is_left_to_the_runner_to_decide():
    assert AutomationEnabledReader(Records({}))("unregistered") is True


def test_an_answer_is_held_for_a_while_then_read_again():
    now = [0.0]
    records = Records({"agent": {"enabled": True}})
    reader = AutomationEnabledReader(records, answer_seconds=60, clock=lambda: now[0])
    assert reader("agent") and reader("agent") and records.reads == ["agent"]
    records.rows["agent"] = {"enabled": False}
    now[0] = 61
    assert reader("agent") is False and records.reads == ["agent", "agent"]


def test_a_record_that_cannot_be_read_sends_the_wake_and_logs_it(capsys):
    records = Records({"agent": {"enabled": False}})
    records.error = TimeoutError("AppSync timed out")
    reader = AutomationEnabledReader(records)
    assert reader("agent") is True and reader("agent") is True
    assert len(records.reads) == 2, "a failure is not held"
    assert capsys.readouterr().out.count("papyrus_agent_enabled_unreadable") == 2
