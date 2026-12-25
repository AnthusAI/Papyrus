"""The Lambda's side of the stream trigger: the private state and the list of changed rows, found in the lock table the task already uses."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping
from typing import Any

from ..projection.lease import lock_table_from_environment
from .ratings import REBUILD, Ratings, RatingsReader, ReferenceRatingsUnavailable, ratings_of
from .state_store import DirtyBatch, DirtyStore, DynamoStateStore

INCREMENTAL_FIELD = "incremental"
SCOPE_FIELD = "scope"
SCOPE_CHARACTERS = 8
FUNCTION_NAME_ENVIRONMENT = "AWS_LAMBDA_FUNCTION_NAME"


def scope_of(function_name: str) -> str:
    """The short stable name of a site's backend. The trigger computes the same from the snapshot function's name, so the two meet at the same items."""
    return hashlib.sha256(function_name.encode("utf-8")).hexdigest()[:SCOPE_CHARACTERS]


def state_store_from_environment(environ: Mapping[str, str] | None = None, *, scope: str | None = None, table: Any = None) -> DynamoStateStore | None:
    """The private state of the running backend, or None when there is no lock table or no function name to scope it by (the same scope the story ratings use)."""
    from ..projection.story_stars import content_actions_function_name

    environment = os.environ if environ is None else environ
    function_name = "" if scope else content_actions_function_name(environment)
    name = scope or (scope_of(function_name) if function_name else "")
    found = table if table is not None else (lock_table_from_environment(environment) if name else None)
    return DynamoStateStore(found, name) if name and found is not None else None


def ratings_reader_from_environment(environ: Mapping[str, str] | None = None) -> RatingsReader:
    """The reader a projector uses to put the private ratings on the References it reads: it looks for the state when it is called, so a projector that never reads
    a rated References file never touches the lock table. A state that is missing or written for another build is refused, never read as unrated."""

    def read() -> Ratings:
        store = state_store_from_environment(environ)
        state = store.load() if store is not None else None
        if state is None:
            raise ReferenceRatingsUnavailable(
                "This site sizes and orders its References by stars (homePage.references.fields) and the private ratings are not there to read: "
                f"{'there is no projection lock table or backend name to look them up by' if store is None else 'the state is missing or was written by another build'}. "
                f"Pages are not written without them; {REBUILD}."
            )
        return ratings_of(state.entries)

    return read


def stores_for(task: Mapping[str, Any], environ: Mapping[str, str] | None = None, *, table: Any = None) -> tuple[DynamoStateStore | None, DirtyStore | None, DirtyBatch | None]:
    """``(state store, dirty store, what changed)`` for a run in the Lambda.

    A task the trigger scheduled names ``incremental``: it gets all three. Any other run (started by hand, or by the interval rule) reads the whole
    corpus, and still gets the state store so that it leaves a state for the next incremental run. Without a lock table there is nothing to keep.
    """
    environment = os.environ if environ is None else environ
    scope = str(task.get(SCOPE_FIELD) or "") or (scope_of(environment[FUNCTION_NAME_ENVIRONMENT]) if environment.get(FUNCTION_NAME_ENVIRONMENT) else "")
    found = table if table is not None else lock_table_from_environment(environment)
    if not scope or found is None:
        return None, None, None
    if not task.get(INCREMENTAL_FIELD):
        return DynamoStateStore(found, scope), None, None
    dirty = DirtyStore(found, scope)
    return DynamoStateStore(found, scope), dirty, dirty.read()
