import asyncio
import contextvars

import pytest

from papyrus_content.run_async import run_to_end

WHO = contextvars.ContextVar("who", default="nobody")


async def answer():
    await asyncio.sleep(0)
    return WHO.get()


async def fail():
    raise ValueError("the model's own words")


def test_it_runs_with_no_loop_and_inside_one_with_the_callers_context():
    assert run_to_end(answer()) == "nobody"

    async def procedure():
        WHO.set("the section agent")
        return run_to_end(answer())

    assert asyncio.run(procedure()) == "the section agent"


def test_the_coroutines_own_error_is_raised_in_both_places():
    with pytest.raises(ValueError, match="own words"):
        run_to_end(fail())

    async def procedure():
        run_to_end(fail())

    with pytest.raises(ValueError, match="own words"):
        asyncio.run(procedure())
