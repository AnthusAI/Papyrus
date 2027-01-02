import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from papyrus_content import agent_alarms
from papyrus_content.run_attention import attention_key

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


class Index:
    def __init__(self, *rows):
        self.rows = rows

    def list_by_index(self, name, key, **_):
        assert (name, key) == ("procedureRunsByAttention", attention_key())
        return list(self.rows)


def test_the_oldest_unknown_run_sets_the_metric_and_failures_and_quiet_sites_report_zero():
    index = Index({"id": "a", "outcome": "unknown", "dueAt": "2026-12-14T11:20:00Z"}, {"id": "b", "outcome": "unknown", "dueAt": "2026-12-14T11:50:00Z"},
                  {"id": "c", "outcome": "failed", "dueAt": "2026-12-14T01:00:00Z"})
    found = agent_alarms.check(index, NOW)
    assert (found["unknown"], found["oldestMinutes"]) == (2, 40.0)
    assert [run["id"] for run in found["runs"]] == ["a", "b"]
    assert agent_alarms.check(Index(), NOW)["oldestMinutes"] == 0.0


def test_the_threshold_is_the_queues_own_limits():
    assert agent_alarms.UNKNOWN_RUN_THRESHOLD_MINUTES == 32 == (900 + 60) * 2 // 60


def test_a_metric_line_names_its_site_and_carries_no_text():
    line = json.loads(agent_alarms.budget_reached_line("machines", "week", "2026-11-16T00:00:00+00:00"))
    assert line["Site"] == "machines" and line["BudgetReached"] == 1 and line["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [["Site"]]
    with pytest.raises(ValueError):
        agent_alarms.metric_line("", {"BudgetReached": (1, "Count")})


def test_every_alarm_has_a_whole_runbook_line():
    assert [alarm.construct for alarm in agent_alarms.ALARMS] == list(agent_alarms.BY_CONSTRUCT)
    for alarm in agent_alarms.ALARMS:
        assert alarm.what.endswith(".") and alarm.impact.endswith(".") and alarm.next.endswith("."), alarm.construct


def test_the_health_function_prints_the_metric_line_for_its_site_and_needs_a_site():
    path = Path(__file__).resolve().parents[2] / "amplify/functions/agent-health/handler.py"
    spec = importlib.util.spec_from_file_location("agent_health_handler", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    index = Index({"id": "a", "outcome": "unknown", "dueAt": "2026-12-14T11:20:00Z"})
    result = module.handler({}, None, client=index, environment={"PAPYRUS_AGENT_PUBLICATION_ID": "machines"}, now=NOW)
    assert result["oldestMinutes"] == 40.0
    with pytest.raises(RuntimeError, match="brand id"):
        module.handler({}, None, client=index, environment={}, now=NOW)


def test_a_credit_refusal_names_the_account_that_refused():
    assert agent_alarms.paid_model_account_out_of_credit('litellm.RateLimitError: OpenAIException - {"code": "credit_balance_exhausted", "type": "insufficient_quota"}') == agent_alarms.OPENAI_ACCOUNT
    assert agent_alarms.paid_model_account_out_of_credit("POST https://api.typesafe.ai/v1/systemone: 402 Your organization has no available TypeSafe API credits.") == agent_alarms.TYPESAFE_ACCOUNT
    assert agent_alarms.paid_model_account_out_of_credit("the model service answered 429: credit_balance_exhausted") == agent_alarms.OTHER_MODEL_ACCOUNT
    for error_that_is_not_about_credit in (None, "", "Task timed out after 15.00 seconds", "RateLimitError: too many requests, retry in 2 s"):
        assert agent_alarms.paid_model_account_out_of_credit(error_that_is_not_about_credit) is None


def test_a_credit_refused_line_carries_the_metric_of_its_account():
    line = json.loads(agent_alarms.model_credit_refused_line("machines", agent_alarms.TYPESAFE_ACCOUNT, "run-1"))
    assert line["Site"] == "machines" and line["TypeSafeCreditRefused"] == 1 and line["modelCreditRefused"] == {"account": "TypeSafe", "runId": "run-1"}
    assert set(agent_alarms.CREDIT_REFUSED_METRIC_OF_ACCOUNT) == {agent_alarms.OPENAI_ACCOUNT, agent_alarms.TYPESAFE_ACCOUNT, agent_alarms.OTHER_MODEL_ACCOUNT}


def test_a_refused_key_names_the_account_and_is_not_mistaken_for_missing_credit():
    invalidated_key_error = 'litellm.AuthenticationError: AuthenticationError: OpenAIException - {"message": "Your API key has been invalidated.", "code": "token_invalidated", "status": 401}'
    assert agent_alarms.paid_model_account_that_refused_its_key(invalidated_key_error) == agent_alarms.OPENAI_ACCOUNT
    assert agent_alarms.paid_model_account_out_of_credit(invalidated_key_error) is None
    assert agent_alarms.paid_model_account_that_refused_its_key("credit_balance_exhausted") is None
    line = json.loads(agent_alarms.model_key_refused_line("shipped", agent_alarms.OPENAI_ACCOUNT, "run-2"))
    assert line["ModelKeyRefused"] == 1 and line["modelKeyRefused"] == {"account": "OpenAI", "runId": "run-2"}


def test_the_age_of_a_stored_key_is_printed_in_whole_days_with_the_days_left():
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 31, 21, 26, tzinfo=timezone.utc)
    line = json.loads(agent_alarms.model_key_age_line("shipped", now - timedelta(days=29, hours=23, minutes=55), now))
    assert line["ModelKeyAgeDays"] == 29 and line["modelKeyAge"] == {"days": 29, "daysLeft": 1}
