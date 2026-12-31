"""``papyrus announcements correct``: a correction of a Delivery that went, with the words of a new Delivery's checks.

The words are checked before anything is written, so a text that fails leaves the catalog as it was. What is written is ``Deliveries.supersede`` (the next generation, the old
Delivery marked superseded, the ``supersedes`` relation); the refusals it raises are plain sentences. The old post is deleted by ``withdrawals.Withdrawals.delete_superseded`` (the site's own X channel, when the correction is made, or the deliver side just before it sends the new one).

The checks are the ones a post's words get when an Announcement is made (``drafting.check_draft``: length, markup, the rule lane and the facts against the Story). Only the X
post has them, so a Delivery on another channel gets the record's own rules (words that are not empty).
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from papyrus_content import fact_check

from . import link_reads
from .deliveries import Deliveries, Plan
from .drafting import check_draft
from papyrus_content.story_address import SiteAddresses

from .eligibility import StoryFacts, load_story
from .post import compose, tagged_link
from .records import HARD, RecordError

X = "x"
HELD_FOR_A_PERSON_TO_READ = "a correction of a public post is read by a person before it goes"


class ChecksFailed(RecordError):
    """The words did not pass. ``checks`` are all of them, with the problems in plain words; nothing was written."""

    def __init__(self, problems: list[str], checks: list[dict[str, Any]]):
        super().__init__("The corrected text did not pass its checks: " + "; ".join(problems) + ".")
        self.problems, self.checks = problems, checks


class CannotCheck(RecordError):
    """The words cannot be checked, so nothing is corrected."""


def story_of(client: Any, announcement: str, *, addresses: SiteAddresses | None, loader: Callable[..., StoryFacts] = load_story) -> StoryFacts:
    """The Story an X post is about: an X Announcement is about one Story, and the post's facts are checked against it."""
    lineages = sorted({link["objectLineageId"] for link in link_reads.stories_of_announcement(client, announcement)})
    if len(lineages) != 1:
        raise CannotCheck(f"{announcement} is about {len(lineages)} Stories; the facts of a post are checked against one Story, so this text cannot be checked.")
    facts = loader(client, lineages[0], addresses=addresses)
    if not facts.path:
        raise CannotCheck(f"{announcement} cannot be corrected: {facts.no_path}, so the corrected post has no link to carry.")
    return facts


def check_words(old: Mapping[str, Any], text: str, *, story: Callable[[], StoryFacts], site_origin: Callable[[], str], judge: Callable[[], fact_check.Judge]) -> list[dict[str, Any]]:
    """The checks of a new Delivery's words. Raises ``ChecksFailed`` when any fails. The Story, the origin and the judge are made only when a check needs them."""
    if not text.strip():
        raise ChecksFailed(["The corrected text is empty"], [{"name": "words", "passed": False, "problems": ["The corrected text is empty"]}])
    if old["channel"] != X:
        return [{"name": "words", "passed": True, "problems": []}]
    facts = story()
    checks = check_draft(text, tagged_link(site_origin().rstrip("/") + facts.path), facts, judge=judge())
    problems = [problem for check in checks if not check["passed"] for problem in check["problems"]]
    if problems:
        raise ChecksFailed(problems, checks)
    return checks


def words(old: Mapping[str, Any], text: str, *, story: Callable[[], StoryFacts], site_origin: Callable[[], str]) -> str:
    """The words the new Delivery carries. An X Delivery's words are the post exactly as it will go: the checked draft, a blank line and the Story's tagged link (the draft
    itself may not carry a link, so the link is added here, as it is when a Delivery is first drafted). A Delivery on another channel carries the text as given."""
    text = text.strip()
    if old["channel"] != X:
        return text
    return compose(text, tagged_link(site_origin().rstrip("/") + story().path))


def correct(deliveries: Deliveries, old: Mapping[str, Any], text: str, checks: list[dict[str, Any]], *, by: str, drafted_by: str, now: str | None = None) -> dict[str, Any]:
    """Write the correction: the new Delivery has the same channel, account, mode, audience and picture as the old one. An X correction is under hard review whatever the old one was, so
    a person reads the post as it will go before the worker sends it; any other channel keeps the review the old Delivery had."""
    held = old["channel"] == X
    plan = Plan(channel=old["channel"], account_id=old["accountId"], approval=HARD if held else old["approval"], approval_policy=HELD_FOR_A_PERSON_TO_READ if held else old["approvalPolicy"],
                text=text.strip(), mode=old["mode"],
                audience=old.get("audience") or (), image_key=old.get("imageKey"), drafted_by=drafted_by, checks=[{"name": check["name"], "passed": check["passed"]} for check in checks])
    return deliveries.supersede(old, plan, by=by, now=now)
