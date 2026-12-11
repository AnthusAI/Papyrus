"""The named conditions of the hint table (epic PPY-439a1a).

Each is a small pure function of ``Facts``: the command, its arguments, its result or refusal, and the caller. It returns None or False when its hint does not
apply, and True or the values its hint's templates need when it does. A condition never reads the backend, never guesses at the task and never remembers a
caller: the hosted server is stateless.
"""
from __future__ import annotations

from typing import Any, Callable

from .select import Facts


def figure_check_passed(facts: Facts) -> dict | None:
    """``figures check`` found no problem: the figure's folder is named after its slug."""
    if not isinstance(facts.result, dict) or facts.result.get("ok") is not True:
        return None
    metadata = facts.arguments.get("metadata")
    slug = metadata.get("slug") if isinstance(metadata, dict) else None
    return {"folder": f"./{slug}"} if isinstance(slug, str) and slug.strip() else None


CONDITIONS: dict[str, Callable[[Facts], Any]] = {
    "figure_check_passed": figure_check_passed,
}
