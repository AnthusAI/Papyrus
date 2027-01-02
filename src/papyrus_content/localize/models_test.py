"""The Responses API wire of the translator's turns (no network: the transport is a fake that records the payload)."""
from __future__ import annotations

import json

from papyrus_content.localize.models import AGENT_SYSTEM, AGENT_TOOLS, ResponsesModels, Spend

LANGUAGES = {"source": "en", "target": "es-419", "source_name": "English", "target_name": "Spanish (Latin America)"}


def answer(*items, usage=None):
    return {"model": "gpt-6-luna", "output": list(items), "usage": usage or {"input_tokens": 120, "output_tokens": 30}}


def call(name, arguments, call_id="call-1"):
    return {"type": "function_call", "call_id": call_id, "name": name, "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)}


def test_a_turn_sends_the_transcript_and_the_five_tools_and_stores_nothing_on_the_service() -> None:
    sent = []
    spend = Spend()
    models = ResponsesModels(spend, transport=lambda payload: sent.append(payload) or answer(call("check", {"blocks": []}), call("done", {"summary": "ok"}, "call-2")))
    transcript = [{"role": "user", "content": "{}"}]
    reply = models.agent_turn({"languages": LANGUAGES, "registerNotes": ["Use usted."], "input": transcript})
    (payload,) = sent
    assert payload["input"] == transcript and payload["store"] is False and payload["tool_choice"] == "required"
    assert [tool["name"] for tool in payload["tools"]] == ["check", "check_document", "revise", "dismiss", "done"] == [tool["name"] for tool in AGENT_TOOLS]
    assert all(tool["strict"] and tool["parameters"]["additionalProperties"] is False and set(tool["parameters"]["required"]) == set(tool["parameters"]["properties"]) for tool in AGENT_TOOLS)
    assert "Use usted." in payload["instructions"] and "Spanish (Latin America)" in payload["instructions"] and "{register}" not in payload["instructions"]
    assert reply["calls"] == [{"callId": "call-1", "name": "check", "arguments": {"blocks": []}, "raw": None},
                              {"callId": "call-2", "name": "done", "arguments": {"summary": "ok"}, "raw": None}]
    assert spend.by_purpose()["agent"]["calls"] == 1 and spend.by_purpose()["agent"]["promptTokens"] == 120


def test_arguments_that_are_not_json_come_back_as_such_for_the_agent_to_be_told() -> None:
    models = ResponsesModels(Spend(), transport=lambda payload: answer({"type": "reasoning", "summary": []}, call("revise", "{oops")))
    (made,) = models.agent_turn({"languages": LANGUAGES, "registerNotes": [], "input": []})["calls"]
    assert made["arguments"] is None and made["raw"] == "{oops"


def test_the_agent_prompt_names_every_tool_and_the_rule_that_a_structure_finding_cannot_be_dismissed() -> None:
    text = AGENT_SYSTEM.format(register="", **LANGUAGES)
    for tool in ("check(", "check_document(", "revise(", "dismiss(", "done("):
        assert tool in text, tool
    assert "cannot be dismissed" in text and "mustFix" in text and "Keep every placeholder" in text
