"""What every announcement channel's part of the announce agent shares (PPY-a3fceb): the decision record (``Prepared``), the inputs a draft was written under and how they are read back,
the checks recorded with a draft, what follows writing a Delivery (block and flag a failed draft, finish a dry run), and the address comparison that decides a relink.

X was the only channel, so these lived in ``x_announce``; LinkedIn needs the same, and nothing here names a channel."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Mapping

from . import blocked_drafts, check_revision
from .decisions import Outcome
from .deliveries import Deliveries, Plan
from .drafting import Draft
from .eligibility import StoryFacts, Verdict
from .intake import Held
from .learned_examples import Read
from .post import LINK
from .previous_said import Said
from .records import DRAFTED, READY, json_list
from .rules import DRY_RUN

INPUTS = blocked_drafts.INPUTS


@dataclass
class Prepared:
    """What the X part decided for one Story: the Delivery to write (``plan``), or why there is none (``held``). ``problems`` are the failed checks of a draft that is to be blocked."""

    plan: Plan | None = None
    held: Held | None = None
    problems: list[str] | None = None
    dry_run: bool = False

    @property
    def writes(self) -> bool:
        return self.plan is not None


def inputs_of(story: StoryFacts, guidelines: str, model: str, *, layers: list[dict[str, Any]] | None = None, learned: Read | None = None, matched: Verdict | None = None,
              previous: Said | None = None, origin: str | None = None) -> dict[str, Any]:
    """What a draft is written under: the Story's version, a fingerprint of the guidelines, the guideline layers it read (id, version and hash of each) and the examples it read (the
    Delivery of each), and the site origin its link was built on (the link's base). When the Story, the guidelines, the examples or the origin change, a blocked draft is drafted again
    and a Delivery blocked at send time because its link could not be checked is checked again; otherwise it never is. ``papyrus announcements explain --delivery`` prints this."""
    entry = {"name": INPUTS, "passed": True, "storyVersion": story.version_number, "guidelines": hashlib.sha256(guidelines.encode("utf-8")).hexdigest()[:16], "model": model,
             "guidelineLayers": list(layers or []), "examples": learned.ids if learned else [], "previous": previous.delivery if previous else None,
             "checks": check_revision.current()}
    if learned and learned.rules:
        entry["rules"] = learned.rule_ids
    if origin is not None:
        entry["siteOrigin"] = origin
    if matched is not None and matched.eligible:
        entry.update({"rule": matched.recorded})   # the rule that announced it, as the Announcements list says it
    return entry


def recorded_inputs(row: Mapping[str, Any]) -> dict[str, Any] | None:
    return next((check for check in json_list(row.get("checks")) if check.get("name") == INPUTS), None)


def failed_problems(row: Mapping[str, Any]) -> list[str]:
    """The problems of the checks that failed, in the words they were recorded in."""
    return [problem for check in json_list(row.get("checks")) if check.get("passed") is False for problem in check.get("problems") or []]


def checks_with_inputs(draft: Draft | None, inputs: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [*([{**check, "problems": list(check.get("problems") or [])} for check in draft.checks] if draft else []), dict(inputs)]


def after_announce(deliveries: Deliveries, prepared: Prepared, outcome: Outcome, *, by: str, now: str | None = None) -> dict[str, Any] | None:
    """The Delivery was written with the Announcement: a draft that failed its checks is blocked and asks once, and a dry run is finished as one. Returns the X Delivery as it stands.

    Safe to call again after a crash: a Delivery that is already blocked or already a dry run is left as it is, and the Announcement's flag is raised once."""
    plan = prepared.plan
    row = next((delivery for delivery in outcome.deliveries if (delivery["channel"], delivery["accountId"]) == (plan.channel, plan.account_id)), None) if plan else None
    if row is None:
        return None
    if prepared.problems and row.get("state") in (DRAFTED, READY):
        row, _ = blocked_drafts.block_and_flag(deliveries, row, problems=prepared.problems, by=by, now=now)
    elif prepared.dry_run and row.get("state") == READY:
        row = deliveries.mark_dry_run(row, by=by, now=now)
    return row


def finish(deliveries: Deliveries, row: Mapping[str, Any], settings: Mapping[str, Any], *, by: str, now: str | None = None) -> dict[str, Any]:
    """What a crash may have left of an X Delivery that exists: a draft whose failed checks never blocked it (it blocks and asks once now), or a ready Delivery of a site in dry run
    (it is finished as one). Anything else is returned as it is."""
    problems = failed_problems(row)
    if row.get("state") == DRAFTED and problems:
        blocked, _ = blocked_drafts.block_and_flag(deliveries, row, problems=problems, by=by, now=now)
        return blocked
    if row.get("state") == READY and settings["mode"] == DRY_RUN and not row.get("attempts"):
        return deliveries.mark_dry_run(row, by=by, now=now)
    return dict(row)


def links_elsewhere(words: str, origin: str, path: str) -> bool:
    """Whether the words link this site at an address other than ``path``, the one the site names the Story at (the slug after an id is decoration, so only the rest is compared)."""
    from urllib.parse import urlsplit

    from papyrus_content.story_public_path import id_path

    ours = [urlsplit(url) for url in LINK.findall(words) if url.startswith(origin)]
    if not ours:
        return False
    here = id_path(path) or path.rstrip("/")
    return any((id_path(found.path) or found.path.rstrip("/")) != here for found in ours)


class MissingUrlSettings(RuntimeError):
    """The run has no ``SITE_URLS_JSON`` (the wake carried no ``siteUrls``) and the Story's page is not in the sitemap, so its link cannot be named."""
