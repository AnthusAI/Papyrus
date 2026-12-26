"""Reads that do not depend on each other, asked for side by side.

Every read of the site is a round trip, and a request that gathers its guidelines, packs and history by asking for one after another spends most of its time waiting.
The site client keeps one connection for each thread, so independent reads can share it. A failure of any read is raised to the caller, as if the reads had run in turn."""
from __future__ import annotations

import contextvars
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from typing import Any, Callable

MOST_READS_AT_ONCE = 8


def read_side_by_side(reads: list[Callable[[], Any]], *, most_at_once: int = MOST_READS_AT_ONCE) -> list[Any]:
    """The answer of each read, in the order given. The first failure in that order is raised once every read has finished."""
    if len(reads) <= 1:
        return [read() for read in reads]
    with ThreadPoolExecutor(max_workers=min(most_at_once, len(reads))) as pool:
        futures = [pool.submit(contextvars.copy_context().run, read) for read in reads]
        return [future.result() for future in futures]


class EditorialStoreAnsweringOnce:
    """An editorial store whose three reads that every pack needs (the publication, the policies, the context of a section) are made once however many packs ask,
    even when they ask at the same moment: the second asker waits for the first answer. Each asker gets its own copy of the answer."""

    def __init__(self, store: Any):
        self._store = store
        self._answers: dict[tuple, Any] = {}
        self._locks: dict[tuple, threading.Lock] = {}
        self._guard = threading.Lock()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)

    def _answer(self, key: tuple, read: Callable[[], Any]) -> Any:
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            if key not in self._answers:
                self._answers[key] = read()
        return deepcopy(self._answers[key])

    def publication_key(self) -> str:
        return self._answer(("publication_key",), self._store.publication_key)

    def list_policies(self) -> list[dict[str, Any]]:
        return self._answer(("list_policies",), self._store.list_policies)

    def get_editorial_context(self, section: str | None) -> dict[str, Any]:
        return self._answer(("get_editorial_context", section), lambda: self._store.get_editorial_context(section))
