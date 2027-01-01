"""Running a whole tool call away from the event loop a procedure runs in (PPY-34785c).

Tactus runs a procedure inside an event loop and calls its tools as ordinary functions on that loop's thread. A tool that decides with a cyclotron starts a loop of its own
(``asyncio.run``), which refuses to start there: the Section agent failed on every run in the procedure runner (190 times on Machines on Machines, 2026-12-22) and worked from the command
line. The whole call moves, not only the decision, because the cyclotron's database can be used only by the thread that opened it: one thread opens it, decides and closes it.
"""
from __future__ import annotations

import asyncio
import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable


def off_the_loop(work: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """``work``'s result, or its exception. Called where no loop runs it is a plain call; inside one it runs on a short-lived thread with the caller's context."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return work(*args, **kwargs)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="off-the-loop") as pool:
        return pool.submit(contextvars.copy_context().run, lambda: work(*args, **kwargs)).result()
