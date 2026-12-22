"""Running one coroutine to its end from ordinary code, whether or not the thread is already inside an event loop (PPY-34785c).

A Tactus procedure runs inside an event loop, and the tools it calls are ordinary functions on that loop's thread. ``asyncio.run`` refuses to start there, so a tool that decides with a
cyclotron worked from the command line and in the router and failed on every run in the procedure runner (190 times on Machines on Machines, 2026-12-22).
"""
from __future__ import annotations

import asyncio
import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Coroutine


def run_to_end(coroutine: Coroutine[Any, Any, Any]) -> Any:
    """The coroutine's result, or its exception. Inside a running loop it gets a loop of its own on a short-lived thread, with the caller's context."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="run-to-end") as pool:
        return pool.submit(contextvars.copy_context().run, asyncio.run, coroutine).result()
