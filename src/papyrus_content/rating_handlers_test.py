"""The rating handlers as the door runs them (``execute``): the real handlers and the real gate, a stood-in Story store.

An agent working in a signed-in session rates and confirms as that session's editor may; an unattended run under the site's agent policy never does, at any
rung (Ryan, 2026-12-14; features_backend/agents/rating-suggestions.feature)."""
import pytest

from papyrus_content.images.handlers import Caller, execute  # first: it wires every handler table
from papyrus_content import rating_handlers, story_reporting, story_signals
from papyrus_content.agent_gate.gate import GateRun
from papyrus_content.agent_policy.resolve import PolicyState


class Store:
    def __init__(self, rows):
        self.rows, self.writes = rows, []

    def graphql(self, query, variables):
        lineage = variables["id"].removesuffix("-v1")
        return {"getItem": {"id": variables["id"], "lineageId": lineage, **self.rows[lineage]}}


@pytest.fixture
def store(monkeypatch):
    store = Store({"story-a": {}, "story-b": {"starSuggestion": 4, "starSuggestedBy": "agent:rate", "starSuggestedAt": "2026-12-14T08:00:00.000Z", "starSuggestionRun": "run-1"}})

    def current(client, lineage):
        return {"id": f"{lineage}-v1", "lineageId": lineage, **store.rows[lineage]}

    def set_stars(client, lineage, stars, *, apply, agent=None):
        store.rows[lineage] = {"starRating": stars, "starRatedBy": agent or "ada"}
        store.writes.append((lineage, stars, agent))
        return {"lineageId": lineage, "stars": stars, "applied": True}

    monkeypatch.setattr(story_reporting, "current_story_version", current)
    monkeypatch.setattr(story_signals, "set_story_stars", set_stars)
    monkeypatch.setattr(rating_handlers, "_publication", lambda client: "site")
    return store


def handlers(store):
    return rating_handlers.signed_in_handlers(lambda: store)


def gated(rung="propose"):
    policy = PolicyState(1, {"schemaVersion": 1, "site": {}, "agents": {"rate": {"rung": rung}}})
    run = GateRun(policy, "rate", "run-1")
    return Caller(kind="agent", subject="rate", gate_run=run)


def test_an_agent_signed_in_as_an_editor_sets_a_rating_even_five_stars(store):
    answer = execute("ratings_set", {"story": "story-a", "stars": 5}, Caller(kind="agent", subject="claude"), handlers(store))
    assert answer["ok"], answer
    assert answer["result"]["stars"] == 5 and answer["result"]["ratedBy"] == "agent:claude"
    assert store.writes == [("story-a", 5, "claude")]


def test_an_agent_signed_in_as_an_editor_confirms_a_suggestion(store):
    answer = execute("ratings_confirm", {"story": "story-b"}, Caller(kind="agent", subject="claude"), handlers(store))
    assert answer["ok"], answer
    assert answer["result"]["stars"] == 4 and answer["result"]["changed"] is False
    assert store.writes == [("story-b", 4, "claude")]


@pytest.mark.parametrize("rung", ["off", "observe", "propose", "draft", "prepare", "publish_soft", "publish_auto"])
@pytest.mark.parametrize("operation,arguments", [("ratings_set", {"story": "story-a", "stars": 5}), ("ratings_confirm", {"story": "story-b"})])
def test_an_unattended_run_never_rates_at_any_rung(store, rung, operation, arguments):
    answer = execute(operation, arguments, gated(rung), handlers(store))
    assert answer["ok"] is False and store.writes == []


@pytest.mark.parametrize("operation,arguments", [("ratings_set", {"story": "story-a", "stars": 4}), ("ratings_confirm", {"story": "story-b"})])
def test_the_handler_itself_refuses_a_caller_with_no_session_authority(store, operation, arguments):
    caller = Caller(kind="agent", subject="rate", gate_run=object())
    handler = rating_handlers.RATING_HANDLERS[operation]
    with pytest.raises(rating_handlers.ImageOperationError) as refused:
        handler(store, arguments, caller)
    assert refused.value.code == "not_authorized" and store.writes == []
