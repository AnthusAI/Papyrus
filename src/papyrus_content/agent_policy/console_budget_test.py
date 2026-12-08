from __future__ import annotations

import json

from papyrus_content.agent_policy.console_budget import read_budget
from papyrus_content.agent_policy.function import PokeInServices, handle
from papyrus_content.agent_policy.function_test import ENVIRONMENT, event, store


class Runs:
    tenant_id = "alpha"

    def __init__(self, *rows):
        self.rows = [{"id": f"run-{index}", "tenantId": "alpha", "runStatus": "waiting", "waitingFor": "budget cycle", "requestedAt": at, "wakeKey": key,
                      "wake": json.dumps({"wakeKey": key, "publicationId": "mom"})} for index, (key, at) in enumerate(rows)]

    def list_by_index(self, index, value, **_):
        return self.rows


def ask(policy, request, runs, sent, **options):
    return handle(event(request, **options), policy, ENVIRONMENT, "alpha", PokeInServices(None, None, lambda wake, deduplication=None: sent.append(wake["wakeKey"]), site_client=runs))


def test_a_site_with_no_budget_shows_the_default_and_the_waiting_wakes():
    shown = read_budget(store(), "alpha", ["a"])
    assert (shown["budget"], shown["isDefault"], shown["default"], shown["waiting"]) == (None, True, {"amountUsd": 10.0, "period": "month"}, ["a"])


def test_a_save_writes_the_budget_and_sends_the_waiting_wakes_oldest_first():
    policy, sent = store(), []
    answer = ask(policy, {"op": "agents_set_budget", "amount": 12.5, "period": "day", "reason": "Launch", "apply": True}, Runs(("late", "2026-11-23T10:00:00Z"), ("early", "2026-11-23T08:00:00Z")), sent)
    assert answer["ok"] is True and answer["result"]["applied"] is True, answer
    assert policy.read("alpha").document["site"]["budget"] == {"amountUsd": 12.5, "period": "day"}
    assert sent == ["early", "late"]


def test_a_preview_without_apply_saves_and_sends_nothing():
    policy, sent = store(), []
    answer = ask(policy, {"op": "agents_set_budget", "amount": 3, "period": "week", "reason": "Look", "apply": False}, Runs(("a", "2026-11-23T08:00:00Z")), sent)
    assert answer["result"]["action"] == "dry-run" and answer["result"]["waiting"] == ["a"], answer
    assert "budget" not in policy.read("alpha").document["site"] and sent == []


def test_not_a_number_is_refused_whatever_json_allows():
    for amount in (float("nan"), float("inf"), True, None, "5"):
        answer = ask(store(), {"op": "agents_set_budget", "amount": amount, "period": "week", "reason": "x", "apply": True}, Runs(), [])
        assert answer["ok"] is False and answer["error"] == "invalid_input", (amount, answer)


def test_a_token_from_another_client_is_refused_before_anything_is_read():
    answer = ask(store(), {"op": "agents_budget"}, Runs(), [], client="cli-client")
    assert answer["ok"] is False and answer["error"] == "human_required"
