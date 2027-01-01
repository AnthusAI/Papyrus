import asyncio

from papyrus_content.ideas import gate


def test_an_ideas_check_that_starts_its_own_event_loop_runs_inside_a_running_loop(monkeypatch):
    async def a_lane_the_way_the_classifier_runs_it():
        return {"findings": []}

    monkeypatch.setattr(gate, "check_editorial", lambda arguments, services: asyncio.run(a_lane_the_way_the_classifier_runs_it()))
    monkeypatch.setattr(gate, "story_language", lambda item, settings: "en")
    monkeypatch.setattr(gate, "settings_from", lambda store: {})
    humanus_gate = gate.HumanusGate(services=type("Services", (), {"store": None})())

    async def inside_the_router_or_the_runner():
        return humanus_gate.check("An idea.", "ai")

    assert asyncio.run(inside_the_router_or_the_runner()) == {"findings": []}
