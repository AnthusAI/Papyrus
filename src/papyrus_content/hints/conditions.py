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


#: The four things the figures skill tells an agent to write in a figure's metadata before it draws: when all are there, the skill is in use.
FIGURE_CRITERIA = ("audience", "shows", "complements", "surrounding_text")


def figure_has_criteria(facts: Facts) -> bool:
    """The figure's metadata holds the figures skill's four criteria, so the agent is already following the skill."""
    metadata = facts.arguments.get("metadata")
    return isinstance(metadata, dict) and all(str(metadata.get(key) or "").strip() for key in FIGURE_CRITERIA)


CONDITIONS: dict[str, Callable[[Facts], Any]] = {
    "figure_check_passed": figure_check_passed,
    "figure_has_criteria": figure_has_criteria,
}
