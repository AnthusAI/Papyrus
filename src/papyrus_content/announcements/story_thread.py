"""The X thread a person writes with the article, before it publishes (PPY-0459bb).

A multi-post thread is a person's work. Once the article draft is agreed, the editor writes it on the Story: the posts (text, kind, pictures from the article's illustrations, alt text)
and the time it goes out. It is stored as the Story's X Delivery in the state ``drafted``, made by the person, on the one Announcement the Story has (the once-only key
``story-published:<lineage>``). That is the same record the announce agent writes when a Story publishes, so a Story has **one Announcement and one live X Delivery, never two**:

* **Nothing yet:** the Announcement and the Delivery are made here, before publication. When the Story publishes, the announce agent finds the Delivery (``XAnnouncer.consider``), drafts nothing for
  X, and ``release`` makes it ready, under the review the publication's policy gives, at the time the editor chose. The star rule does not apply: writing the thread is the editor's decision to announce.
* **The automatic single post is still waiting** (drafted, ready, blocked, failed or a dry run): the thread takes its place. The post is superseded by the next generation of the same Delivery,
  so exactly one X Delivery is live and the replaced one can no longer send (the guard that opens an attempt refuses a superseded Delivery).
* **The single post already went** (sending or sent): refused in words with the post's address. A thread would be a second announcement; that is a decision for a person, not made here.
* **The single post was withdrawn:** refused too. A person stopped the announcement; a thread would start a new one.
* **A thread already exists:** it is edited (``threads save-revision``), not written again.

Nothing here talks to X.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping, Sequence

from . import delivery_text, thread
from .delivery_text import HUMAN, MACHINE
from .decisions import Announcements
from .deliveries import Deliveries, Plan
from .link_reads import StoryRef
from .records import (
    DELIVERY_WITHDRAWN, DRAFTED, HARD, NONE, READY, SENDING, SENT, SYSTEM, RecordError, announcement_id, now_iso, open_attempt_of, story_published_key,
)

CHANNEL = "x"
STORY_PUBLISHED = "story_published"
#: ``draftedBy`` of a Delivery a person wrote. A machine's draft says ``machine``.
HAND_WRITTEN = "human"
#: What a hand-written thread's ``approvalPolicy`` says until its Story publishes. The Delivery is made where the agent policy is not read (the write door), so it waits under ``hard`` and
#: takes the publication's review (``review_policy.choose``) when the Story publishes, unless a person set a review on this Delivery in the meantime.
AWAITING_POLICY = "hand-written thread: the publication's review applies when its Story publishes"


class AlreadyAnnounced(RecordError):
    """The Story already has an X announcement that went, was going out, or was stopped; a thread would be a second one."""


class ThreadExists(RecordError):
    """The Story already has a thread draft. It is edited, not written again."""


def is_hand_written(row: Mapping[str, Any]) -> bool:
    """A Delivery a person wrote as a thread: made by a person, and a thread."""
    return row.get("draftedBy") == HAND_WRITTEN and thread.is_thread(row)


def x_delivery(announcements: Announcements, lineage: str) -> dict[str, Any] | None:
    """The Story's live X Delivery: the highest generation among the Deliveries of its once-only Announcement. Two index queries; None when it has none."""
    key = story_published_key(lineage)
    if announcements.by_dedupe_key(key) is None:
        return None
    rows = [row for row in announcements.deliveries.for_announcement(announcement_id(key)) if row["channel"] == CHANNEL]
    return max(rows, key=lambda row: int(row["generation"])) if rows else None


def _refusal(row: Mapping[str, Any]) -> RecordError | None:
    """Why a Story's existing X Delivery cannot be replaced by a thread, in words; None when it can."""
    state = row.get("state")
    if state in (SENT, SENDING) or open_attempt_of(row):
        where = f" at {row['resultUrl']}" if row.get("resultUrl") else ""
        return AlreadyAnnounced(f"This Story was already announced on X{where}; a thread would be a second announcement. Nothing was saved.")
    if state == DELIVERY_WITHDRAWN:
        return AlreadyAnnounced(f"The X announcement of this Story ({row['id']}) was withdrawn; a thread would start a new announcement, which is not made here. Nothing was saved.")
    if is_hand_written(row):
        return ThreadExists(f"This Story already has a thread draft, {row['id']}. Edit it (threads show, then threads save-revision) instead of writing another. Nothing was saved.")
    return None


@dataclass(frozen=True)
class Started:
    """The thread draft that was made: its Delivery, and the single post it replaced (None when there was none)."""

    row: dict[str, Any]
    replaced: str | None


def skeleton(link: str) -> list[thread.Post]:
    """A thread with nothing written: the one post that carries the Story's link. The editor adds the posts before it; with fewer than two posts it does not meet the rules, so it is
    not sent (``release``)."""
    return [thread.Post(thread.LINK_POST, link)]


def start(announcements: Announcements, story_ref: StoryRef, *, link: str, posts: Sequence[thread.Post] | None, account_id: str, by: str, now: str | None = None,
          published: bool = False, owner: str = HUMAN) -> Started:
    """Make the Story's X thread draft, replacing an automatic single post that has not gone, and refusing when one went. ``posts`` are checked (``thread.validate``) by the caller; None
    makes the empty ``skeleton``.

    ``owner`` is whose the posts are: a person's (``human``) are theirs and pinned, an agent's (``machine``) are not, so the agent's own later save replaces them. The skeleton is nobody's
    words, only the Story's link, and is never pinned whoever started the thread (PPY-002ba6): pinned, it would stay first however the thread is rewritten.

    A thread that replaces a single post takes that post's review, release and lock times (the publication's review as it was configured when the Story published), and, when the Story is
    already ``published`` and the posts are given, is ready at once: no later wake of the announce agent is needed to send it."""
    now = now or now_iso()
    deliveries: Deliveries = announcements.deliveries
    chosen = list(posts) if posts is not None else skeleton(link)
    plan = Plan(channel=CHANNEL, account_id=account_id, approval=HARD, approval_policy=AWAITING_POLICY, text=thread.words_of(chosen), drafted_by=HAND_WRITTEN, state=DRAFTED,
                posts=thread.structure_of(chosen), owner=MACHINE if posts is None else owner)
    for _ in range(2):   # a draft that the announce agent wrote between the read and the write is found on the second pass and replaced
        existing = x_delivery(announcements, story_ref.lineage_id)
        if existing is not None:
            refused = _refusal(existing)
            if refused is not None:
                raise refused
            inherited = replace(plan, approval=existing["approval"], approval_policy=existing["approvalPolicy"], release_at=existing["releaseAt"], lock_at=existing.get("lockAt"),
                                state=READY if published and posts is not None else DRAFTED)
            replaced = deliveries.supersede(existing, inherited, by=by, now=now, unsent=True)
            return Started(replaced, existing["id"])
        outcome = announcements.announce(dedupe_key=story_published_key(story_ref.lineage_id), kind=STORY_PUBLISHED, stories=[story_ref], plans=[plan], created_by=by,
                                         trigger="a person wrote the X thread", release_at=now, now=now)
        written = next((row for row in outcome.deliveries if row["channel"] == CHANNEL), None) if outcome else None
        if written is not None and written.get("draftedBy") == HAND_WRITTEN:
            return Started(written, None)
    raise RecordError("The X announcement of this Story changed while the thread was being saved. Nothing was saved; try again.")


def release(deliveries: Deliveries, row: Mapping[str, Any], *, choice: Any, text: str, by: str, now: str | None = None,
            canonical_link: Callable[[], str | None] | None = None, rebuilt_link: str | None = None) -> tuple[dict[str, Any], str | None]:
    """The Story published and its person-written thread waits as a draft: make it ready, under the review the publication's policy gives (``choice``, a ``review_policy.ReviewChoice``), at the
    time the editor set (the Delivery's own release time; one that has passed means as soon as it is approved). Returns the Delivery and, when it is not made ready, why in words.

    A thread that does not meet every rule is left a draft and says so: it is never sent half written, and nothing else is announced in its place.

    A thread written before its Story published carries the address rebuilt from the site's settings, which a site whose pages live under their own segment does not serve. ``canonical_link``
    names the address the site's sitemap lists for the Story now (None while it does not list it). When the thread carries another one it is relinked as a machine's new version before it is
    made ready; while the sitemap does not list the page yet, a thread that carries something other than ``rebuilt_link`` stays a draft and says why."""
    if row.get("state") != DRAFTED or not is_hand_written(row):
        return dict(row), None
    if canonical_link is not None:
        relinked, why = _relinked(deliveries, row, canonical_link(), rebuilt_link, by=by, now=now)
        if why:
            return dict(row), why
        row = relinked
    try:
        problems = thread.problems_of(thread.analyze(thread.posts_in(row, delivery_text.sendable_entry(row), text)))
    except thread.ThreadMismatch as mismatch:
        problems = [str(mismatch)]
    if problems:
        return dict(row), "the thread you wrote is not finished, so it was not sent: " + "; ".join(problems)
    now = now or now_iso()
    current = dict(row)
    if choice is not None and choice.prepares and current.get("approvalPolicy") == AWAITING_POLICY:
        changes: dict[str, Any] = {"approval": choice.approval, "approvalPolicy": choice.policy}
        if choice.approval == NONE:
            changes.update(approvedVersion=int(current["version"]), approvedBy=SYSTEM, approvedAt=now)
        current = deliveries._change(current, changes, by=by, note=f"review set to {choice.approval} by the publication's policy as its Story published", now=now)
    return deliveries.mark_ready(current, by=by, now=now), None


def _relinked(deliveries: Deliveries, row: Mapping[str, Any], canonical: str | None, rebuilt: str | None, *, by: str, now: str | None) -> tuple[dict[str, Any], str | None]:
    """The thread with its link corrected to the Story's canonical address, as a machine's recorded change; unchanged when it already carries it. Returns why it cannot be settled, in words."""
    from .delivery_versions import Versions

    versions = Versions(deliveries)
    try:
        carried = thread.canonical_link(versions.thread_posts(row))
    except (RecordError, thread.ThreadMismatch):
        return dict(row), None
    if canonical is None:
        if carried is None or carried == rebuilt:
            return dict(row), None
        return dict(row), (f"the thread's link ({carried}) is not the address the Story's page was expected at, and the site's sitemap does not list the published page yet, "
                           "so the link must be updated once it does (threads save-revision with the Story's canonical link)")
    if carried == canonical:
        return dict(row), None
    saved = versions.relink_thread(row["id"], replaces=int(row["version"]), link=canonical, by=by, now=now)
    return (saved.row if saved.saved else dict(row)), (None if saved.saved else saved.reason)
