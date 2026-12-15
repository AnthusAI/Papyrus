from decimal import Decimal

import boto3
import pytest
from moto import mock_aws

from ..monitoring_cloud import DynamoStore, _validate_config, pk, run_collection
from .x_account import AnnouncementError
from .x_news import (BudgetStop, Meter, SectionProfile, allocate_results, is_due, run, section_query, status_of, story_item, validate_modes)
from .x_news_read import x_news_read

DAY = 86_400
BINDING = {"publication": "pub", "corpusId": "knowledge-corpus-pub", "endpoint": "https://example.test/graphql", "tenantId": "tenant", "siteId": "site", "accountId": "123"}
X_READ = {"connectionFunction": "connection", "cycleCap": "1.00", "cycleDay": 1, "postPrice": "0.005", "userPrice": "0.010"}
STORY = {"id": "1001", "name": "A headline", "summary": "Grok wrote this", "hook": "A hook", "category": "Tech", "disclaimer": "This story is a summary of posts on X",
         "updated_at": "2026-12-14T10:00:00Z", "cluster_posts_results": [{"post_id": "300"}, {"post_id": "200"}, {"post_id": "250"}]}


def meter(allow=lambda amount: True, story=Decimal("0.005"), trends=Decimal("0.010")):
    return Meter(allow, story, trends)


def go(config, state=None, *, now=1_000_000, manual=False, only=None, m=None, profiles=lambda mode: [], news=lambda q, n, h: [], trends=lambda: []):
    return run(config, state, now=now, manual=manual, only=only, meter=m or meter(), profiles=profiles, news=news, trends=trends)


def test_frequency_and_window_default_together_and_are_independent():
    weekly = validate_modes({"sections": {}, "searches": {"queries": ["a"]}, "trends": {}})
    assert (weekly["sections"]["everyDays"], weekly["sections"]["windowHours"]) == (7, 168)
    daily = validate_modes({"sections": {"everyDays": 1}})["sections"]
    assert (daily["everyDays"], daily["windowHours"]) == (1, 24)
    mixed = validate_modes({"sections": {"everyDays": 7, "windowHours": 24}})["sections"]
    assert (mixed["everyDays"], mixed["windowHours"]) == (7, 24)
    assert validate_modes({"sections": {"everyDays": 60}})["sections"]["windowHours"] == 720   # X looks back 720 hours at most


@pytest.mark.parametrize("hours", [0, 721, -5, "168", 1.5])
def test_a_window_outside_x_limits_is_refused_in_plain_words(hours):
    with pytest.raises(ValueError, match="windowHours must be a whole number between 1 and 720"):
        validate_modes({"searches": {"queries": ["x"], "windowHours": hours}})


def test_unknown_modes_and_settings_are_refused():
    with pytest.raises(ValueError, match="Unknown X news mode 'weekly'"):
        validate_modes({"weekly": {}})
    with pytest.raises(ValueError, match="no setting 'interval'"):
        validate_modes({"sections": {"interval": 3}})


def test_a_mode_is_skipped_until_its_interval_passes_and_a_manual_run_ignores_it():
    mode = validate_modes({"sections": {}})["sections"]
    assert is_due(mode, None, 5, False) == (True, None)
    assert is_due(mode, {"lastRunAt": 0}, 3 * DAY, False) == (False, "skipped: not due until 1970-01-08")
    assert is_due(mode, {"lastRunAt": 0}, 7 * DAY, False) == (True, None)
    assert is_due(mode, {"lastRunAt": 0}, 3 * DAY, True) == (True, None)
    assert status_of({"sections": mode}, {"sections": {"lastRunAt": 0}})["sections"]["nextRun"] == "1970-01-08"


def test_a_tick_runs_only_the_due_mode_and_records_the_skip():
    config = {"newsModes": {"searches": {"queries": ["alpha"], "everyDays": 7}, "trends": {"everyDays": 1}}}
    asked = []
    result = go(config, {"searches": {"lastRunAt": 1_000_000 - DAY}, "trends": {"lastRunAt": 1_000_000 - DAY}}, news=lambda q, n, h: asked.append((q, n, h)) or [],
                trends=lambda: [{"trend_name": "One"}])
    assert asked == [] and result.report["modes"]["searches"]["message"].startswith("skipped: not due until ")
    assert result.report["modes"]["trends"]["status"] == "complete" and result.modes["trends"]["lastRunAt"] == 1_000_000
    assert result.modes["searches"] == {"lastRunAt": 1_000_000 - DAY}   # a skipped mode keeps its last run


def test_the_window_is_the_modes_own_and_reaches_x_as_hours():
    asked = []
    go({"newsModes": {"searches": {"queries": ["a"], "everyDays": 7, "windowHours": 24, "maxResults": 20}}}, news=lambda q, n, h: asked.append((q, n, h)) or [])
    assert asked == [("a", 20, 24)]


def test_sections_ask_more_of_the_thin_ones_from_their_own_counts():
    profiles = [SectionProfile("busy", "Busy", (), 99), SectionProfile("middle", "Middle", (), 49), SectionProfile("empty", "Empty", (), 0)]
    assert allocate_results(profiles, 10) == {"busy": 10, "middle": 20, "empty": 100}
    assert allocate_results([], 10) == {}


def test_a_section_query_is_its_own_terms_held_to_xs_length():
    query = section_query(SectionProfile("s", "Fake Networks", ("Alpha", "alpha", 'Say "hi"', "Beta"), 0))
    assert query == '"Fake Networks" OR Alpha OR "Say hi" OR Beta'
    long = SectionProfile("s", "T", tuple(f"term number {i}" for i in range(500)), 0)
    assert len(section_query(long)) <= 2048
    assert section_query(SectionProfile("s", " ", (), 0)) is None


def test_every_call_is_metered_before_it_is_made_and_a_budget_stop_makes_no_call():
    taken, asked, left = [], [], [Decimal("0.10")]   # room for two worst-case reservations of 0.05 (10 stories at 0.005)

    def allow(amount):
        if amount > left[0]:
            return False
        left[0] -= amount
        taken.append(amount)
        return True

    config = {"newsModes": {"searches": {"queries": ["a", "b", "c"], "maxResults": 10}}}
    result = go(config, m=meter(allow), news=lambda q, n, h: asked.append(q) or [])
    assert asked == ["a", "b"] and taken == [Decimal("0.050")] * 2
    assert result.report["modes"]["searches"]["status"] == "budget" and "would pass the site's X read budget" in result.report["modes"]["searches"]["message"]
    assert result.report["reservedUsd"] == "0.100" and len(result.report["calls"]) == 2
    assert result.errors[0]["stage"] == "budget"
    assert result.modes["searches"]["lastStatus"] == "budget"


def test_a_budget_stop_ends_the_whole_run_before_the_next_mode_calls_x():
    config = {"newsModes": {"searches": {"queries": ["a"]}, "trends": {}}}
    asked = []
    result = go(config, m=meter(lambda amount: False), news=lambda *a: asked.append(a) or [], trends=lambda: asked.append("trends") or [])
    assert asked == [] and result.report["modes"]["trends"]["status"] == "stopped"


def test_trends_follow_with_news_and_a_refusal_carries_xs_reason_and_no_fallback():
    config = {"newsModes": {"trends": {"followWithNews": True, "newsResultsPerTrend": 3}}}
    asked = []
    result = go(config, trends=lambda: [{"trend_name": "Two Words", "tweet_count": 5}, {"trend_name": "One"}], news=lambda q, n, h: asked.append((q, n)) or [STORY])
    assert asked == [('"Two Words"', 3), ("One", 3)] and len(result.items) == 1   # the same story is filed once

    def refused():
        raise AnnouncementError("x_news_forbidden", "X refused the personalized trends request (HTTP 403): Premium is needed. Nothing was retried.")

    failed = go({"newsModes": {"trends": {}}}, trends=refused)
    assert failed.report["modes"]["trends"]["status"] == "failed" and "Premium is needed" in failed.errors[0]["message"] and failed.items == []
    assert "trends" not in failed.modes   # a refusal is tried again on the next tick


def test_a_story_becomes_a_labelled_candidate_with_its_oldest_post_as_address_and_the_rest_as_aliases():
    item = story_item(STORY, mode="sections", query="q", section_id="s1")
    assert item.source_id == "x-news-1001" and item.title == "A headline"
    assert item.canonical_url == "https://x.com/i/status/200" and item.aliases == ("https://x.com/i/status/250", "https://x.com/i/status/300")
    detail = item.details["xNews"]
    assert detail["summaryBy"].startswith("X news summary (written by Grok") and detail["disclaimer"].startswith("This story is a summary")
    assert detail["postIds"] == ["200", "250", "300"] and detail["sectionId"] == "s1" and "x_news" not in item.details
    assert story_item({**STORY, "cluster_posts_results": []}, mode="m", query="q") is None
    assert story_item({**STORY, "name": " "}, mode="m", query="q") is None


class Accounts:
    site_id = "site"

    def __init__(self, status="connected", scopes=("tweet.read", "users.read")):
        self.connection = type("C", (), {"get": lambda _: {"accountId": "123", "status": status, "scopes": list(scopes)}})()

    def access_token(self, *, expected_account_id=None):
        return "secret-token"


def test_the_connection_task_returns_stories_never_a_token_and_relays_xs_reason():
    event = {"task": "x-news-read", "siteId": "site", "accountId": "123", "call": "news", "query": "q", "maxResults": 5, "windowHours": 24}
    seen = []
    answer = x_news_read(event, Accounts(), search=lambda q, n, h, token: seen.append((q, n, h, token)) or [STORY])
    assert answer == {"stories": [STORY]} and seen == [("q", 5, 24, "secret-token")]
    assert "secret-token" not in str(answer)

    def refuse(token):
        raise AnnouncementError("x_news_forbidden", "X refused: not allowed")

    assert x_news_read({**event, "call": "trends"}, Accounts(), trends=refuse) == {"error": "x_news_forbidden", "message": "X refused: not allowed"}
    assert x_news_read({**event, "siteId": "other"}, Accounts())["error"] == "forbidden"
    assert x_news_read({**event, "token": "x"}, Accounts())["error"] == "forbidden"
    assert x_news_read(event, Accounts(scopes=("tweet.read",)))["error"] == "x_connection_changed"


@mock_aws
def test_the_collector_files_stories_once_runs_weekly_and_keeps_each_modes_last_run():
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
    store, monitor = DynamoStore(table), "news-mom"
    table.put_item(Item={"pk": pk(monitor), "sk": "CONFIG", "sourceType": "x-news", "binding": BINDING, "xRead": X_READ, "intervalSeconds": 43_200,
                         "enabled": True, "newsModes": {"searches": {"queries": ["alpha"]}, "trends": {"everyDays": 1}}})
    calls = []

    def source(monitor_id, config, state, now, manual, only=None):
        assert monitor_id == monitor and config["newsModes"]["searches"]["windowHours"] == 168
        calls.append((state, manual))
        return go(config, state, now=now, manual=manual, news=lambda q, n, h: [STORY], trends=lambda: [])

    first = run_collection(store, monitor, now=2_000_000, news_source=source)
    assert first["status"] == "complete" and first["new"] == 1 and first["news"]["storiesFiled"] == 1
    saved = store.get_state(monitor)["modes"]
    assert saved["searches"]["lastRunAt"] == 2_000_000
    second = run_collection(store, monitor, now=2_000_000 + 86_400, news_source=source)
    assert second["new"] == 0 and second["unchanged"] == 0 and second["news"]["modes"]["searches"]["message"].startswith("skipped: not due until ")
    assert second["news"]["modes"]["trends"]["status"] == "complete"   # the daily mode ran on the next tick
    third = run_collection(store, monitor, now=2_000_000 + 90_000, news_source=source, force=True)
    assert third["unchanged"] == 1 and third["new"] == 0   # the same story is the same Reference
    assert calls[-1][1] is True


def test_a_config_with_a_window_outside_xs_limits_never_loads_and_every_problem_is_listed():
    base = {"sourceType": "x-news", "intervalSeconds": 43_200, "binding": BINDING, "xRead": X_READ}
    with pytest.raises(ValueError, match="windowHours"):
        _validate_config({**base, "newsModes": {"sections": {"windowHours": 721}}})
    config = _validate_config({**base, "enabled": False})
    assert config["newsModes"] == {} and config["enabled"] is False and config["binding"]["accountId"] == "123" and config["xRead"]["cycleDay"] == 1
    with pytest.raises(ValueError) as refused:
        _validate_config({**base, "binding": {**BINDING, "accountId": "abc", "tenantId": ""}, "xRead": {**X_READ, "cycleDay": 40, "cycleCap": "-1", "extra": 1}})
    text = str(refused.value)
    assert all(part in text for part in ("binding.tenantId is needed", "numeric X account id", "cycleDay", "cycleCap", "xRead.extra is not a setting")), text
