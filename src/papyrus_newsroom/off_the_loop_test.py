import asyncio
import contextvars

import pytest

from papyrus_newsroom import tactus_tools
from papyrus_newsroom.off_the_loop import off_the_loop

WHO = contextvars.ContextVar("who", default="nobody")


def decide(wake=None):
    """What a decision does: it starts a loop of its own."""
    async def answer():
        return {"by": WHO.get(), "wake": wake}

    return asyncio.run(answer())


def in_a_procedure(call):
    async def procedure():
        WHO.set("the agent")
        return call()

    return asyncio.run(procedure())


def test_work_that_starts_a_loop_runs_with_and_without_one_around_it():
    assert off_the_loop(decide) == {"by": "nobody", "wake": None}
    assert in_a_procedure(lambda: off_the_loop(decide, wake=1)) == {"by": "the agent", "wake": 1}


def test_the_works_own_error_is_raised():
    def fail():
        raise ValueError("the model's own words")

    with pytest.raises(ValueError, match="own words"):
        in_a_procedure(lambda: off_the_loop(fail))


@pytest.mark.parametrize("module, name, tool", [("section_on_accept", "assign_section", tactus_tools.papyrus_assign_section), ("rating_agent", "rate_items", tactus_tools.papyrus_rate_items)])
def test_the_deciding_tools_work_inside_a_procedure(monkeypatch, module, name, tool):
    import importlib

    monkeypatch.setattr(importlib.import_module(f"papyrus_content.{module}"), name, decide)
    assert in_a_procedure(lambda: tool(change="accepted", subject_id="r-1"))["wake"]["subjectId"] == "r-1"


def test_the_story_copy_edit_tool_runs_its_checks_when_the_procedure_runner_has_a_loop_running(monkeypatch):
    import types

    from papyrus_content import copy_edit, editorial_checks, graphql_authoring

    async def a_lane_the_way_the_classifier_runs_it():
        return "checked"

    def copy_edit_that_starts_a_loop(client, services, **options):
        return {"lane": asyncio.run(a_lane_the_way_the_classifier_runs_it()), "story": options["story"]}

    monkeypatch.setattr(tactus_tools, "_ask_the_gate", lambda tool, stage="": None)
    monkeypatch.setattr(copy_edit, "copy_edit_version", copy_edit_that_starts_a_loop)
    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda: (types.SimpleNamespace(graphql=None, tenant_id=None), None))
    monkeypatch.setattr(editorial_checks, "GraphQLEditorialStore", lambda **options: object())
    monkeypatch.setattr(editorial_checks, "Services", lambda **options: object())

    assert in_a_procedure(lambda: tactus_tools.papyrus_copy_edit_story_version("story-1")) == {"lane": "checked", "story": "story-1"}
