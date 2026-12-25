"""What a call counts as when its cost is not known, and that the shared transports report what they use."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from papyrus_content import model_cost, model_usage, procedure_runner, relevance_cyclotron, spend_estimates as estimates, unusual_cost, web_search
from papyrus_content.model_usage import record_charge, record_response
from papyrus_newsroom import tavily_research


@pytest.fixture(autouse=True)
def nothing_recorded_before():
    model_usage.drain()
    yield
    model_usage.drain()


def charged(calls, **site):
    """What the ledger is given for a run that made these calls."""
    decision = SimpleNamespace(responsibility="rate", state=None)
    spend = procedure_runner.spend_of({"tenantId": "alpha"}, decision, *procedure_runner.usage_record({"usage": calls}))
    return round(float(spend["costUsd"] or 0) + spend["estimatedUsd"], 6), spend["unpricedCalls"]


def test_every_kind_has_an_estimate_above_nothing():
    assert estimates.ESTIMATED_USD and all(amount > 0 for amount in estimates.ESTIMATED_USD.values())
    assert estimates.estimated_usd("a kind nobody listed") == estimates.estimated_usd(None) == estimates.ESTIMATED_USD[estimates.MODEL_CALL]


@pytest.mark.parametrize("call,dollars,unpriced", [
    ({"model": "a-model-with-no-price", "promptTokens": 10, "completionTokens": 10}, 0.10, 1),
    ({"model": "gpt-6-luna", "promptTokens": 0, "completionTokens": 0}, 0.10, 1),                       # a priced model that reported no tokens
    ({"model": "x", "kind": estimates.CYCLOTRON_DECISION, "promptTokens": 5, "completionTokens": 0}, 0.01, 1),
    ({"model": "jev-1.13.0", "kind": estimates.CYCLOTRON_DECISION, "promptTokens": 1_000_000, "completionTokens": 10}, 0.042, 0),
    ({"model": "tavily", "kind": estimates.TAVILY_RESEARCH}, 2.00, 1),
    ({"model": "tavily", "kind": estimates.TAVILY_CREDIT, "costUsd": 0.016}, 0.016, 0),
])
def test_a_call_counts_at_its_price_or_at_its_kinds_estimate(call, dollars, unpriced):
    assert charged([call]) == (dollars, unpriced)


def test_an_estimate_is_never_shown_as_the_cost_of_a_run():
    usage, cost_usd = procedure_runner.usage_record({"usage": [{"model": "a-model-with-no-price", "promptTokens": 1}]})
    assert cost_usd is None and usage["estimatedUsd"] == 0.10 and usage["unpricedCalls"] == 1


def test_a_caller_that_names_no_estimate_has_its_unpriced_calls_counted():
    spend = unusual_cost.spend_for_run(tenant_id="alpha", responsibility=None, document={}, cost_usd=None, calls=3, unpriced_calls=3)
    assert spend["estimatedUsd"] == 0.30


def test_a_search_reports_the_credits_it_used_and_other_providers_their_estimate():
    answer = {"results": [], "usage": {"credits": 2}}
    web_search.TavilyProvider(environ={"TAVILY_API_KEY": "k"}, http=lambda *a, **k: answer).run(web_search.SearchRequest("q"))
    web_search.PerplexityProvider(environ={"PERPLEXITY_API_KEY": "k"}, http=lambda *a, **k: {"results": []}).run(web_search.SearchRequest("q"))
    calls = model_usage.drain()
    assert [(call["provider"], call.get("costUsd")) for call in calls] == [("tavily", 0.016), ("perplexity", None)] and charged(calls) == (0.036, 1)


def test_deep_research_reports_the_task_it_bought(monkeypatch):
    monkeypatch.setattr(tavily_research, "_request", lambda *a, **k: (201, {"request_id": "task-1"}))
    tavily_research.create_tavily_research_task(input_text="A question")
    assert [call["kind"] for call in model_usage.drain()] == [estimates.TAVILY_RESEARCH]


def test_a_decision_model_and_its_optimizer_report_their_tokens():
    class Decisions:
        model_identity = "jev-1.13.0"

        async def classify_many(self, *args, **kwargs):
            return SimpleNamespace(model=None, usage={"input_tokens": 900, "output_tokens": 3})

    class Optimizer:
        max_calls, calls, model = 10, 1, "gpt-6-luna"

        def __call__(self, messages):
            return SimpleNamespace(model="gpt-6-luna", usage={"prompt_tokens": 50, "completion_tokens": 7, "prompt_tokens_details": None})

    asyncio.run(relevance_cyclotron.UsageReportingModel(Decisions()).classify_many((), None, ()))
    optimizer = relevance_cyclotron.UsageReportingOptimizer(Optimizer())
    optimizer([{"role": "user", "content": "x"}])
    decision, proposal = model_usage.drain()
    assert (decision["model"], decision["promptTokens"], proposal["model"], proposal["promptTokens"]) == ("jev-1.13.0", 900, "gpt-6-luna", 50)
    assert optimizer.max_calls == 10, "the optimizer's own ceiling is still read through it"


def test_an_answer_with_no_usage_is_still_recorded():
    record_response({"output": []}, agent="responses", model="gpt-6-luna")
    assert model_cost.estimate_cost(model_usage.drain())["unpricedCalls"] == 1


def test_calls_a_childs_own_process_made_are_read_from_the_log(tmp_path, monkeypatch):
    def run(command, *, env, **_):
        monkeypatch.setenv(model_usage.LOG_KEY, env[model_usage.LOG_KEY])
        record_response({"usage": {"input_tokens": 5, "output_tokens": 1}}, agent="agent", model="gpt-6-luna")
        record_charge(estimates.NESTED_PROCEDURE, agent="references.summarize", provider="tactus")
        with open(command[-1], "w", encoding="utf-8") as handle:
            json.dump({"success": True, "output": {}, "usage": [{"model": "gpt-6-luna"}]}, handle)
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(procedure_runner.subprocess, "run", run)
    outcome = procedure_runner.execute_in_child(tmp_path, tmp_path / "p.tac", {}, timeout_seconds=5, environment={})
    assert len(outcome["usage"]) == 2 and outcome["usage"][1]["kind"] == estimates.NESTED_PROCEDURE
