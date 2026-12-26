"""The checks of the words a person or an agent saved on an X Delivery, run on that version.

A draft's checks are made once, when the announce agent writes it. A person who then saves other words used to leave the Delivery where it was: a Delivery blocked because the first draft
failed its facts check stayed blocked, and its reason still named the first draft's sentence. Now the same checks (``drafting.check_draft``) run on the words of the newest version, the
result is stored with the number of the version it judged, and a result for an older version is never read as the answer for a newer one. A pass takes a Delivery that was blocked by a
failed check back to ready, under the review it already has; a failure keeps it blocked and says which sentence of this version the Story does not support.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from papyrus_content import fact_check

from .blocked_drafts import INPUTS, blocked_for_check
from .deliveries import Deliveries
from .drafting import check_draft
from .eligibility import StoryFacts
from .post import tagged_link
from .recheck_budget import BudgetStopped, run_id_of
from .records import CHECK_FAILED_CODE, CHECKED_VERSION, READY, RecordError, json_list, version_the_checks_judged

X = "x"


@dataclass(frozen=True)
class Rechecked:
    row: dict[str, Any]
    version: int
    checks: list[dict[str, Any]]
    problems: list[str]
    unblocked: bool


def results_are_for_the_current_words(row: Mapping[str, Any]) -> bool:
    return version_the_checks_judged(row) == int(row["version"])


def words_without_the_link(text: str, link: str) -> str:
    stripped = text.strip()
    return stripped[: -len(link)].rstrip() if stripped.endswith(link) else stripped


def recheck(deliveries: Deliveries, row: Mapping[str, Any], text: str, *, story: Callable[[], StoryFacts], site_origin: Callable[[], str],
            judge: Callable[[], fact_check.Judge], budget: Any, by: str, now: str | None = None) -> Rechecked:
    if row.get("channel") != X:
        raise RecordError(f"{row['id']} is a {row.get('channel')} Delivery; only the words of an X post are checked against the Story.")
    facts = story()
    if not facts.path:
        raise RecordError(f"{row['id']} cannot be checked: {facts.no_path}, so the post has no link to carry.")
    link = tagged_link(site_origin().rstrip("/") + facts.path)
    run_id = run_id_of(str(row["id"]), int(row["version"]), budget.clock())
    budget.set_aside(run_id)
    model_call_made = False
    try:
        model = judge()
        model_call_made = True
        judged = check_draft(words_without_the_link(text, link), link, facts, judge=model)
    finally:
        budget.count(run_id, model_call_made=model_call_made)
    problems = [problem for check in judged if not check["passed"] for problem in check["problems"]]
    kept_inputs = [check for check in json_list(row.get("checks")) if check.get("name") == INPUTS]
    stored = [*({**check, "problems": list(check.get("problems") or [])} for check in judged), *kept_inputs, {"name": CHECKED_VERSION, "passed": True, "version": int(row["version"])}]
    was_blocked = blocked_for_check(row)
    if was_blocked and not problems:
        changed = deliveries._change(row, {"checks": stored, "state": READY, "blockedReason": None, "nextAttemptAt": None, "waitingFor": None}, by=by,
                                     note=f"the checks ran on version {row['version']} and passed: unblocked", now=now)
        return Rechecked(changed, int(row["version"]), stored, problems, True)
    note = f"the checks ran on version {row['version']}: " + ("passed" if not problems else "failed: " + "; ".join(problems))
    changed = deliveries._change(row, {"checks": stored}, by=by, note=note, now=now)
    return Rechecked(changed, int(row["version"]), stored, problems, False)


def failure_words(rechecked: Rechecked) -> str:
    return f"{CHECK_FAILED_CODE}: version {rechecked.version}: " + "; ".join(rechecked.problems)
