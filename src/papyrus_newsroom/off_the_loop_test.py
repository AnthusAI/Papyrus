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
