"""The deliver side of X: the pause, the budget and the one worker that sends an X Delivery (PPY-efd06c).

``SpendControl`` is what the old announcement pipeline knew about guards, kept as it was and moved off the old row shape: the pause, the account connection, the budget against the cycle's
spend (``spend.SpendLedger``, ``budget.py``), and the rule that a pause the budget caused ends by itself when there is room again while a pause a person made never does.

``XRunner`` hands one due X Delivery to its account's single worker (``attempts.AccountWorker``) and does what only the deliver side may:

* **X is off until the owner turns it on.** The runner refuses to send unless the site's mode is ``on``. A dry run is finished when the Delivery is made and never reaches it.
* **A correction deletes the old post first.** A Delivery that supersedes another is sent only after the post it replaces has been taken down (``withdrawals.Withdrawals.delete_superseded``,
  safe to repeat), so the account never carries both. The deletion cost is written on the old Delivery.
* **The guards are Caducus's, asked before every post.** A pause or the budget refuses the attempt (``guard.SpendGuard``); the attempt closes ``refused`` and the Delivery waits. A refusal
  for the budget also pauses announcements, with the reason, and tells the editors; ``resume_blocked`` puts a Delivery back to ready when the guard lifts.
* **An account that needs connecting again, or a site with no budget or billing day, sends nothing** and says so in words; no attempt is opened.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from . import budget as budget_module
from . import thread
from .copy_edit_gate import COPY_EDIT_BLOCKED_CODE, released_over_copy_edit, words_without_links
from .attempts import AccountWorker, HandoffBlocked, NotReleasable, send_unless_taken
from .deliveries import Deliveries
from .records import BLOCKED, BUDGET_REACHED_CODE, PAUSED_CODE, RELEASE, RecordError, now_iso
from .rules import OFF, ON, PAUSE_BUDGET, SYSTEM, post_price, view
from .pacing import for_delivery
from .spend import SpendLedger
from .withdrawals import Withdrawals
from .x_channel import CHANNEL, XChannel
from . import blocked_drafts
from .link_guard import LINK_BLOCKED_CODE, LinkGuardRejected, VerifiedShare


STALE_TITLE_BLOCKED_CODE = "link post title is out of date"


class _GuardedTransport:
    """Verify exactly what the locked attempt is handing over, on both send and re-submit."""

    def __init__(self, transport: Any, *, guard: Callable[[Mapping[str, Any], str], VerifiedShare] | None,
                 require_image: Callable[[], bool], before_submit: Callable[[Mapping[str, Any]], None],
                 thread_preflight: Callable[[Mapping[str, Any], list[thread.Post]], None] | None = None,
                 copy_edit: Callable[[Mapping[str, Any], list[str]], list[str]] | None = None):
        self.transport, self.guard = transport, guard
        self.copy_edit = copy_edit
        self.require_image, self.before_submit = require_image, before_submit
        self.thread_preflight = thread_preflight

    def _copy_edit_gate(self, row: Mapping[str, Any], text: str) -> None:
        """Every post about to be handed over, each post of a thread on its own except the link post (its words are the Story's own title, which the title check below holds to the Story's current one), goes through the copy edit again here, so words that were never checked (hand-written, saved by command or
        connector) or were changed after their check cannot go. A problem, or a check that could not run, blocks the Delivery and nothing is sent."""
        if self.copy_edit is None or released_over_copy_edit(row):
            return
        try:
            posts = [post.text for post in thread.posts_of(row, text) if post.kind != thread.LINK_POST] if thread.is_thread(row) else [text]
        except thread.ThreadMismatch as mismatch:
            raise HandoffBlocked(str(mismatch)) from mismatch
        problems = self.copy_edit(row, posts)
        if problems:
            raise HandoffBlocked(f"{COPY_EDIT_BLOCKED_CODE}: " + "; ".join(problems) + ". Nothing was sent: rewrite the words, or release it yourself after reading it.")

    def submit(self, row: Mapping[str, Any], text: str, event_id: str) -> None:
        self._copy_edit_gate(row, text)
        if thread.is_thread(row):
            row = self._thread_row(row, text)
        elif self.guard is not None:
            try:
                verified = self.guard(row, text)
            except Exception as error:
                reason = str(error) if isinstance(error, LinkGuardRejected) else "the published URL and share image could not be verified"
                raise HandoffBlocked(f"{LINK_BLOCKED_CODE}: {reason}") from error
            if verified.image is None:
                raise HandoffBlocked(f"{LINK_BLOCKED_CODE}: the Story's page declares no share image, so the post would go out with no picture and no link preview. Add a picture to the Story (a cover or an illustration in its body), publish it, and the post is checked again. Nothing was sent.")
            # These fields are only attached to this handoff, never written to a Delivery.
            row = {**row, "shareImage": dict(verified.image),
                   "shareImageRequired": self.require_image(), "shareTitle": verified.title, "shareDescription": verified.description}
        elif self.require_image():
            raise HandoffBlocked(f"{LINK_BLOCKED_CODE}: no share-image guard is configured")
        self.before_submit(row)
        self.transport.submit(row, text, event_id)

    def _thread_row(self, row: Mapping[str, Any], text: str) -> Mapping[str, Any]:
        """A thread is handed over only whole and checked: its words match its plan, the installed Caducus can post it, the budget covers what is left of it, and the link and every
        picture were verified at this handoff (the pictures' descriptions travel on the row, never on the Delivery)."""
        try:
            posts = thread.posts_of(row, text)
        except thread.ThreadMismatch as mismatch:
            raise HandoffBlocked(str(mismatch)) from mismatch
        if not posts[0].picture:
            raise HandoffBlocked(f"{LINK_BLOCKED_CODE}: the lead post has no picture and the Story's link is in the last post, so the lead would go out as bare text. Give the lead post one of the Story's illustrations (threads save-revision), or add a picture to the Story first. Nothing was sent.")
        if not self.transport.supports_threads():
            raise HandoffBlocked("thread: the installed Caducus release cannot post a thread, so nothing was sent")
        if self.thread_preflight is not None:
            self.thread_preflight(row, posts)
        if self.guard is None:
            raise HandoffBlocked(f"{LINK_BLOCKED_CODE}: no share-image guard is configured")
        try:
            verified = self.guard(row, text)
        except Exception as error:
            reason = str(error) if isinstance(error, LinkGuardRejected) else "the published URL and the illustrations could not be verified"
            raise HandoffBlocked(f"{LINK_BLOCKED_CODE}: {reason}") from error
        self._link_post_title_is_current(posts[-1], verified)
        return {**row, "threadMedia": [dict(media) for media in verified.media]}

    @staticmethod
    def _link_post_title_is_current(link_post: thread.Post, verified: VerifiedShare) -> None:
        """A link post that has words carries the Story's title as it is now: the Story's title may have changed since the post was written. Nothing is sent until the post names the current title."""
        words = words_without_links(link_post.text).rstrip(":").strip()
        if words and verified.title and words != verified.title:
            raise HandoffBlocked(f"{STALE_TITLE_BLOCKED_CODE}: the link post says \"{words}\" but the Story is now titled \"{verified.title}\". Change the link post to the current title, or to the link alone. Nothing was sent.")

    def delivery(self, event_id: str) -> Any:
        return self.transport.delivery(event_id)


BUDGET_PAUSE_REASON = "Budget reached for this cycle"
#: The blocked Deliveries ``resume_blocked`` puts back: those a pause or the budget stopped.
GUARD_CODES = (PAUSED_CODE, BUDGET_REACHED_CODE)


class NotSendable(RecordError):
    """X is not ready to send: the site's mode is not on, the account needs connecting, or the budget is not set. ``code`` is the short form."""

    def __init__(self, code: str, words: str):
        super().__init__(words)
        self.code = code


@dataclass
class SpendControl:
    """The settings document's reader and writer (``settings.AnnouncementSettings``), the account connection's status, the spend ledger and a way to tell the editors
    (``notify(kind, facts)``; None tells no one)."""

    settings: Any
    connection: Callable[[], Mapping[str, Any]]
    ledger: SpendLedger
    notify: Callable[[str, Mapping[str, Any]], None] | None = None
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)

    def current(self) -> dict[str, Any]:
        """The settings and the connection as one flat view (``rules.view``)."""
        return view(self.settings.read(), self.connection())

    def standing(self, settings: Mapping[str, Any]) -> budget_module.Standing:
        start = budget_module.cycle_start(self.now(), int(settings["billingCycleDay"]))
        return budget_module.standing(settings, self.ledger.spent(settings["accountId"], start), self.now())

    def lift_budget_pause(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        """A pause the budget caused ends by itself when the budget has room again (a new cycle, or the owner raised it). A pause a person made never does."""
        settings = settings or self.current()
        if not (settings["paused"] and settings["pauseKind"] == PAUSE_BUDGET and settings["pausedBy"] == SYSTEM):
            return settings
        if settings["budget"] is None or settings["billingCycleDay"] is None or self.standing(settings).would_pass(post_price(settings)):
            return settings
        self.settings.resume_if(PAUSE_BUDGET)
        return self.current()

    def pause_for_budget(self, story: str = "") -> dict[str, Any]:
        """The budget was reached: announcements pause with the reason, and the editors are told. Pausing again changes nothing the owner can see."""
        settings = self.current()
        if not settings["paused"]:
            self.settings.pause(PAUSE_BUDGET, BUDGET_PAUSE_REASON, SYSTEM, self.now().strftime("%Y-%m-%dT%H:%M:%SZ"))
            self._tell("announcement.budget-reached", story=story, spent=self.standing(self.current()).sentence())
        return self.current()

    def _tell(self, kind: str, **facts: Any) -> None:
        if self.notify is not None:
            self.notify(kind, facts)

    def ready_to_send(self) -> dict[str, Any]:
        """The settings, or why nothing is sent: X is not on, the account needs connecting again, or the budget and the billing day are not set."""
        settings = self.lift_budget_pause()
        if settings["mode"] != ON:
            raise NotSendable("not_on", "Announcements are not turned on for this publication, so nothing is sent to X.")
        if not settings["connected"]:
            words = "The X account needs connecting again" if settings["connectionStatus"] == "needs_reconnecting" else "No X account is connected"
            if settings["connectionStatus"] == "needs_reconnecting":
                self._tell("announcement.account-needs-reconnecting", reason=words)
            raise NotSendable("account_needs_reconnecting", words)
        if settings["budget"] is None or settings["billingCycleDay"] is None:
            raise NotSendable("settings_incomplete", "Enter a budget and the day your X billing cycle starts")
        return settings


class XRunner:
    def __init__(self, deliveries: Deliveries, withdrawals: Withdrawals, channel: XChannel, control: SpendControl, *, by: str = "deliver",
                 link_guard: Callable[[Mapping[str, Any], str], VerifiedShare] | None = None, site_origin: str = "",
                 copy_edit: Callable[[Mapping[str, Any], list[str]], list[str]] | None = None):
        self.deliveries, self.withdrawals, self.channel, self.control, self.by = deliveries, withdrawals, channel, control, by
        self.link_guard = link_guard
        self.copy_edit = copy_edit
        self.site_origin = site_origin.strip().rstrip("/")   # what the link check ran under; recorded on a Delivery it blocks, so a later change of it is seen

    def send(self, delivery: str, *, now: str | None = None) -> dict[str, Any]:
        """Send one X Delivery through its account's worker. Nothing is sent, and no attempt opens, when X is not ready (``NotSendable``) or the Delivery may not go yet
        (``attempts.NotReleasable``)."""
        now = now or now_iso()
        self.control.ready_to_send()
        row = self.deliveries.get(delivery)
        if row is None or row["channel"] != CHANNEL:
            raise RecordError(f"There is no X Delivery {delivery}.")
        worker = self._worker(row, now)
        return self._after(worker.send(delivery, by=self.by, now=now))

    def settle(self, delivery: str, *, now: str | None = None) -> dict[str, Any]:
        """Read what Caducus recorded for a Delivery whose attempt had no answer yet, and close the attempt if it says how it ended. Hands nothing over unless Caducus has no
        record of the event at all (it dedupes on the event id)."""
        row = self.deliveries.get(delivery)
        if row is None or row["channel"] != CHANNEL:
            raise RecordError(f"There is no X Delivery {delivery}.")
        now = now or now_iso()
        return self._after(self._worker(row, now, new_attempt=False).settle(delivery, by=self.by, now=now))

    def _worker(self, row: Mapping[str, Any], now: str, *, new_attempt: bool = True) -> AccountWorker:
        def before_submit(locked_row: Mapping[str, Any]) -> None:
            if supersedes := locked_row.get("supersedes"):
                old = self.deliveries.get(supersedes)
                if old is not None:
                    self.withdrawals.delete_superseded(old, by=self.by, now=now)

        transport = _GuardedTransport(self.channel, guard=self.link_guard, before_submit=before_submit, thread_preflight=self._thread_preflight, copy_edit=self.copy_edit,
                                      require_image=lambda: self.control.settings.read().get("requireNativeImage") is True)
        pacing = for_delivery(self.control.settings.read(), CHANNEL, row["accountId"], row, self.deliveries.client) if new_attempt else None
        return AccountWorker(self.deliveries, transport, CHANNEL, row["accountId"], posts=self.control.ledger,
                             spacing_minutes=pacing.minutes if pacing else None, pacing_groups=pacing.groups if pacing else None)

    def _thread_preflight(self, row: Mapping[str, Any], posts: list[thread.Post]) -> None:
        """What is left of the thread (the posts an earlier attempt confirmed are paid) is priced at the site's current price list and held against the budget as a whole, so a thread is
        not begun that the budget cannot finish. A price the thread needs and the site has not set stops it in words."""
        settings = self.control.current()
        left = thread.estimate(posts[len(thread.posted_before(row)):], settings["prices"])
        if left["missing"]:
            raise HandoffBlocked(f"thread cannot be priced: set the {', '.join(left['missing'])} price in the announcement settings")
        if self.control.standing(settings).would_pass(Decimal(left["total"])):
            raise HandoffBlocked(BUDGET_REACHED_CODE)

    def _after(self, written: dict[str, Any]) -> dict[str, Any]:
        """A refusal for the budget also pauses announcements, with the reason, and tells the editors."""
        if written.get("state") == BLOCKED and written.get("blockedReason") == BUDGET_REACHED_CODE:
            self.control.pause_for_budget()
        if blocked_drafts.blocked_for_link(written):
            written = blocked_drafts.record_origin(self.deliveries, written, self.site_origin, by=self.by)
        return written

    def send_due(self, now: str | None = None) -> list[dict[str, Any]]:
        """Send every X Delivery whose time has come (one read of the sparse due index), the one released first going first: the index orders by due time only, and Deliveries
        held by post spacing all wait for the same time, so without this a later one could take the place of an earlier one. One that may not go yet, or that X is not ready
        for, is left as it is. One that another runner took first is that runner's (``attempts.send_unless_taken``), not a failure of this one."""
        now = now or now_iso()
        sent = []
        for row in sorted(self.deliveries.due(now), key=_oldest_release_first):
            if row["channel"] != CHANNEL:
                continue
            try:
                written = send_unless_taken(self.deliveries, row["id"], lambda: self.send(row["id"], now=now))   # another runner sweeping the same moment may take it first
            except (NotReleasable, NotSendable):
                continue
            if written is not None:
                sent.append(written)
        return sent


def _oldest_release_first(row: dict[str, Any]) -> tuple[str, str, str]:
    """The order X Deliveries are sent in: when each was released, then when it is due, then its id. A missing time sorts last."""
    last = "\U0010ffff"
    return (str(row.get("releaseAt") or last), str(row.get("dueAt") or last), str(row.get("id") or last))


def resume_blocked(deliveries: Deliveries, control: SpendControl, *, by: str, now: str | None = None, through: Any = None) -> list[dict[str, Any]]:
    """Put back every X Delivery a pause or the budget stopped, now that the guard has lifted: it is ready again and due now, and its next try is the next attempt.

    The account's own Deliveries are read newest first, one page at a time (the account index; nothing lists a table). Resuming clears the pause, and with it the time the pause began, so
    there is no point in the account's history to stop at: the read goes to the end of the account's partition, which holds only that account's Deliveries."""
    now = now or control.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    settings = control.lift_budget_pause()
    if settings["mode"] == OFF or not settings["accountId"] or settings["paused"]:
        return []
    blocked = [row for row in deliveries.for_account(CHANNEL, settings["accountId"]) if row.get("state") == BLOCKED and row.get("blockedReason") in GUARD_CODES]
    if through is not None:   # a person's own token may not write a Delivery: the announcements write door does it with the function's role (PPY-fd1430)
        return through([row["id"] for row in blocked], by, now) if blocked else []
    return [resume_one(deliveries, row, by=by, now=now) for row in blocked]


def resume_one(deliveries: Deliveries, row: dict[str, Any], *, by: str, now: str) -> dict[str, Any]:
    """One blocked Delivery back to ready and due now."""
    back = deliveries.resume(row, by=by, now=now)
    return deliveries.wait_until(back, now, RELEASE, by=by, now=now)
