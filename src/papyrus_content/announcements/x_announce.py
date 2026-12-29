"""X on the Announcement and Delivery records: which Stories qualify, the draft and its checks, a dry run, and a blocked draft that asks once (PPY-efd06c).

X is one channel of an Announcement, not a row shape of its own. When a Story's page goes live or its rating changes, the announce agent asks this module whether the Story qualifies on X
and, if it does, for the one X Delivery to write beside the Story's other Deliveries (``list_cadence/story_wake.py``): the Announcement is made together with its first Delivery, and a later
rating that reaches the floor adds the X Delivery to the Announcement that already exists.

**What decides whether X gets a Delivery, in this order** (the answer is a short code and plain words, never a row):

1. the site's mode (``off`` is the default and makes nothing; X is off everywhere until the owner turns it on);
2. the channel's own rules: published, not retired, a Story, and one of the site's rules (a list) matching its type, section and bar after the rule took effect (``eligibility.verdict``;
   a bar is never under three stars, and an unrated Story or a model's prediction never qualifies, because only the effective human rating counts). The rule that matched is recorded
   with the draft's inputs and the Announcements list says it;
3. the floors under every policy: nothing under three stars, and a five only when a person gave it (``intake.floor_refusal``);
4. the account: a Delivery names its account, so a site with no connected X account gets none;
5. the review policy of the channel (``review_policy.choose``): below ``prepare`` prepares nothing.

**The draft.** One model call from the Story's title, dek and summary under the site's writing guidelines, then every check (``drafting.check_draft``). The post exactly as it will go is the
Delivery's words. A draft that fails a check is a Delivery that is **blocked: check failed** and raises **one** review request for the Announcement (``blocked_drafts.block_and_flag``), and
it is not drafted again until an input changes: the Story's version or the guidelines (``revisit``). The inputs a draft was written under are recorded with its checks.

**A link that could not be checked.** A Delivery blocked at send time because its link or share image could not be verified depends on the site's own configuration, the public origin the link is
built on. The origin is one of the recorded inputs, so a changed or fixed origin is a changed input: on the announce agent's next wake for that Story the Delivery is put back to ready and checked
again (``recheck_link``). Nothing sweeps for such Deliveries; a Story that does not wake never re-checks its Delivery.

**A dry run** builds the Delivery, runs every check and sends nothing: its state is ``dry_run`` and its cost is 0. It never reaches a channel.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from papyrus_content import fact_check
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.story_address import NO_SETTINGS

from . import blocked_drafts, story_thread
from .decisions import Outcome
from .deliveries import Deliveries, Plan
from .delivery_versions import Versions
from .drafting import Draft, DraftRefused, Llm, RuleLane, draft_announcement
from .eligibility import StoryFacts, verdict
from .learned_examples import Read
from .previous_said import Said
from .channel_announce import (MissingUrlSettings, Prepared, after_announce, checks_with_inputs, finish, inputs_of, links_elsewhere,
                               recorded_inputs)
from .intake import NO_DELIVERY, Held, floor_refusal
from .post_shape import X_SHAPE, PostShape
from .recovery_window import LEFT_ALONE_WORDS, within_recovery_window
from .records import BLOCKED, DRAFTED, READY, RELEASE, now_iso
from .review_policy import choose
from .rules import DRY_RUN, OFF, ON, view

CHANNEL = "x"
STORY_PUBLISHED = "story_published"
NO_ACCOUNT = "no_account"
#: The Story has no public address under the site's URL settings (``StoryFacts.no_path``), so no link can be drafted: nothing is drafted, and nothing is guessed.
NO_ADDRESS = "no_address"


@dataclass
class XServices:
    """What the X part of a wake reaches outside itself for. A test replaces each one."""

    #: ``() -> settings document`` (``settings.AnnouncementSettings.read``) and ``() -> the X connection's status`` (``x_account.XAccounts.status``).
    settings: Callable[[], Mapping[str, Any]]
    connection: Callable[[], Mapping[str, Any]]
    #: ``lineage -> the Story's facts as they are now``.
    story: Callable[[str], StoryFacts]
    #: ``() -> the site's public address``; asked only when a link is built, so a site that never drafts needs none.
    site_origin: Callable[[], str]
    #: ``story -> the writing guidelines and announcement rules the draft is written under``.
    guidelines_for: Callable[[StoryFacts], str]
    llm: Llm | None = None
    judge: fact_check.Judge | None = None
    rule_lane: RuleLane | None = None
    #: ``story -> the copy edit of that Story's section`` (``copy_edit_gate.CopyEdit``): the draft's ``rules`` check, which holds a draft that breaks the site's writing rules. None only in a spec.
    rule_lane_for: Callable[[StoryFacts], RuleLane] | None = None
    model: str = ""
    #: ``() -> what people's edits taught for X`` (``learned_examples.load``): the active examples, newest first within the budget. None for a site that has none to read.
    learned: Callable[[], Read] | None = None
    #: ``story -> the guideline layers the draft was written under`` (``{scope, itemId, versionNumber, contentHash}``), recorded so the draft is explainable. None when unknown.
    guideline_layers: Callable[[StoryFacts], list[dict[str, Any]]] | None = None
    #: ``lineage -> the Story's own accepted concepts as hashtags, most-used first`` (``hashtags.story_hashtags``): context for the hashtags the draft proposes. None for a site that has none.
    hashtags: Callable[[str], list[str]] | None = None
    #: ``hashtag -> its posts on X in the last seven days`` (``remote_broadcaster.site_activity``; raises when it cannot count). None where X is not wired: the draft then asks for and posts no hashtag.
    activity: Callable[[str], int] | None = None
    #: ``story -> the account's previous sent Delivery about the same Story or concepts`` (``previous_said.read_previous``), or None when there is none. The draft is told it and may not repeat its hook or sentences.
    said: Callable[[StoryFacts], Said | None] | None = None
    #: What this channel measures a post by and tags its links with (``post_shape``). X unless a channel built on this part says otherwise.
    shape: PostShape = X_SHAPE


def settings_view(services: XServices) -> dict[str, Any]:
    return view(services.settings(), services.connection())


def _read(services: XServices) -> Read:
    return services.learned() if services.learned is not None else Read()


def _previous(services: XServices, story: StoryFacts) -> Said | None:
    return services.said(story) if services.said is not None else None


def _layers(services: XServices, story: StoryFacts) -> list[dict[str, Any]]:
    return services.guideline_layers(story) if services.guideline_layers is not None else []


def rule_lane_of(services: XServices, story: StoryFacts) -> RuleLane | None:
    return services.rule_lane_for(story) if services.rule_lane_for is not None else services.rule_lane


def _draft(services: XServices, story: StoryFacts, link: str, guidelines: str, learned: Read, previous: Said | None = None) -> tuple[Draft | None, list[str]]:
    """One model call and every check: one post. A site that cannot even try (no writing guidelines) has no draft and says why. The machine never drafts a thread: a thread is a
    person's work (``story_thread.py``), and a Story that has one is never drafted for."""
    if services.llm is None or services.judge is None:
        raise RuntimeError("Drafting needs a model: the X part of the announce agent was built without one.")
    try:
        draft = draft_announcement(story, link, guidelines=guidelines, llm=services.llm, judge=services.judge, rule_lane=rule_lane_of(services, story), model=services.model, learned=learned.prompt,
                                   hashtags=services.hashtags(story.lineage_id) if services.hashtags else None, activity=services.activity, previous=previous, shape=services.shape)
    except DraftRefused as refused:
        return None, [str(refused)]
    return draft, ([] if draft.passed else draft.failures)


def prepare(services: XServices, story: StoryFacts, policy: PolicyState) -> Prepared:
    """Decide whether X gets a Delivery for this Story now, and if so build it (the one model call is here). Writes nothing."""
    settings = settings_view(services)
    if settings["mode"] == OFF:
        return Prepared(held=Held("off", f"Announcements are off for this publication, so nothing is announced on {services.shape.display_name}.", services.shape.channel))
    matched = verdict(story, settings)
    if not matched.eligible:
        return Prepared(held=Held(matched.reason, matched.words, services.shape.channel))
    floor = floor_refusal(story)
    if floor:
        return Prepared(held=Held(floor.code, floor.reason, services.shape.channel))
    if not settings["accountId"]:
        return Prepared(held=Held(NO_ACCOUNT, f"No {services.shape.display_name} account is connected to this site, so there is no account to post from.", services.shape.channel))
    choice = choose(policy, channel=services.shape.channel, kind=STORY_PUBLISHED, doubts=story.doubts)
    if not choice.prepares:
        return Prepared(held=Held(NO_DELIVERY, str(choice.reason), services.shape.channel))
    if not story.path:
        if story.no_path.startswith(NO_SETTINGS):
            # The deploy gave this run no URL settings, and the page is not in the sitemap either: a missing setting, not a Story that has no page. Say so as a failed run
            # (Today shows it) instead of holding the post quietly; a run that has the settings names even a page that is not live yet.
            raise MissingUrlSettings(f"{services.shape.display_name} qualified for the Story but its address cannot be named: {story.no_path}")
        return Prepared(held=Held(NO_ADDRESS, f"Nothing was drafted for {services.shape.display_name}: {story.no_path}. It is drafted when the Story wakes the announce agent again with its address known.", services.shape.channel))
    origin = services.site_origin().rstrip("/")
    link = services.shape.tagged_link(origin + story.path)
    guidelines = services.guidelines_for(story)
    learned = _read(services)
    previous = _previous(services, story)
    draft, problems = _draft(services, story, link, guidelines, learned, previous)
    checks = checks_with_inputs(draft, inputs_of(story, guidelines, services.model, layers=_layers(services, story), learned=learned, matched=matched, previous=previous, origin=origin))
    text = draft.post if draft is not None and draft.text else ""
    plan = Plan(channel=services.shape.channel, account_id=str(settings["accountId"]), approval=str(choice.approval), approval_policy=choice.policy, text=text, drafted_by="machine", checks=checks,
                state=READY if not problems else DRAFTED)
    return Prepared(plan=plan, problems=problems or None, dry_run=settings["mode"] == DRY_RUN)


def revisit(services: XServices, deliveries: Deliveries, row: Mapping[str, Any], story: StoryFacts, *, by: str, now: str | None = None, relink: bool = False) -> tuple[dict[str, Any], str]:
    """An X Delivery that was blocked because its checks failed, and the Story woke the agent again. It is drafted again only when an input changed: the Story's version, or the
    guidelines. Otherwise nothing is done (no model call, no second flag). Returns the Delivery as it stands and what was done: ``unchanged``, ``redrafted`` or ``still blocked``.
    ``relink`` is the one other reason: a Delivery blocked because its link could not be verified, whose words link an address other than the one the site names the Story at now
    (``recheck_link``); it is drafted again with the right link whatever else is unchanged."""
    if not (blocked_drafts.blocked_for_check(row) or (relink and blocked_drafts.blocked_for_link(row))):
        return dict(row), "not blocked"
    if not story.path:
        return dict(row), "unchanged: " + story.no_path
    origin = services.site_origin().rstrip("/")
    link = services.shape.tagged_link(origin + story.path)
    guidelines = services.guidelines_for(story)
    learned = _read(services)
    previous = _previous(services, story)
    settings = settings_view(services)
    inputs = inputs_of(story, guidelines, services.model, layers=_layers(services, story), learned=learned,
                       matched=verdict(story, settings), previous=previous, origin=origin)
    earlier = recorded_inputs(row) or {}
    # A draft from before the origin was recorded has none to compare: it is not drafted again for that alone.
    origin_changed = "siteOrigin" in earlier and earlier["siteOrigin"] != origin
    # A draft judged by another version of the checks (or by none recorded) is drafted again: a fix to a check that blocked it wrongly changes none of the other inputs.
    checks_changed = earlier.get("checks") != inputs["checks"]
    if not relink and not origin_changed and not checks_changed and (earlier.get("storyVersion"), earlier.get("guidelines"), earlier.get("examples") or [], earlier.get("previous")) == (
            inputs["storyVersion"], inputs["guidelines"], inputs["examples"], inputs["previous"]):
        return dict(row), "unchanged"
    draft, problems = _draft(services, story, link, guidelines, learned, previous)
    checks = checks_with_inputs(draft, inputs)
    if problems:
        # Drafted again, and still failing: the new problems and the inputs are recorded so this is not tried again until they change. The Announcement's one flag stands.
        return deliveries._change(row, {"checks": checks}, by=by, note="drafted again after its inputs changed; the checks still fail: " + "; ".join(problems), now=now), "still blocked"
    plan = Plan(channel=services.shape.channel, account_id=row["accountId"], approval=row["approval"], approval_policy=row["approvalPolicy"], text=draft.post, drafted_by="machine", checks=checks)
    if row.get("textKey"):
        saved = Versions(deliveries).redraft(row["id"], replaces=int(row["version"]), text=draft.post, by=by, checks=checks, now=now)
        if saved.dropped:
            return saved.row, "still blocked"
        written = saved.row
    else:
        written = deliveries.write_words(row, plan, by=by, now=now)
    if written.get("state") == BLOCKED:
        written = deliveries.resume(written, by=by, now=now)
    if settings_view(services)["mode"] == DRY_RUN and written.get("state") == READY:
        written = deliveries.mark_dry_run(written, by=by, now=now)
    return written, "redrafted"


def recheck_link(services: XServices, deliveries: Deliveries, row: Mapping[str, Any], story: StoryFacts | None = None, *, by: str, now: str | None = None) -> tuple[dict[str, Any], str]:
    """An X Delivery that was blocked at send time because its link or share image could not be verified, and the Story woke the agent again. The check depends on the site's own
    configuration (its public origin), so a changed or fixed origin is an input that changed: the Delivery goes back to ready and due now, and the send step that follows the wake
    runs the check again. A Delivery whose words link an address other than the one the site names its Story at now (the site moved its Stories to id addresses, say) is drafted again with the
    right link first (``revisit(relink=True)``): a check can never pass on a link that is not the Story's. The origin it was blocked under is recorded when it is blocked (``x_runner``); a Delivery from before that was recorded counts as changed. With the origin
    as it was, nothing is done, so a block that is not about the configuration is not tried in a loop. Nothing is checked or sent while announcements are off or paused.
    Returns the Delivery as it stands and what was done: ``unchanged`` or ``checked again``."""
    settings = settings_view(services)
    if settings["mode"] != ON or settings["paused"]:
        return dict(row), "unchanged"
    origin = services.site_origin().rstrip("/")
    if story is not None and story.path and links_elsewhere(deliveries.text(row) or "", origin, story.path):
        if row.get("lockedAt"):   # the locked words are the words that were approved: a machine never rewrites them, a person unlocks them and saves the right link
            return dict(row), "unchanged: its locked words link another address than the Story's page now has; a person unlocks it (papyrus announcements unlock) and saves the right link"
        row, did = revisit(services, deliveries, row, story, by=by, now=now, relink=True)
        if did != "redrafted":
            return row, did
        # The words now link the Story where the site names it: the block was about the old link, so the Delivery is ready and due, and the send step that follows runs the check again.
        now = now or now_iso()
        if blocked_drafts.blocked_for_link(row):
            row = deliveries.resume(row, by=by, now=now)
        row = blocked_drafts.record_origin(deliveries, row, origin, by=by, now=now)
        return deliveries.wait_until(row, now, RELEASE, by=by, now=now), "checked again"
    if blocked_drafts.recorded_origin(row) == origin and blocked_drafts.judged_by_current_checks(row):
        return dict(row), "unchanged"
    now = now or now_iso()
    row = blocked_drafts.record_origin(deliveries, row, origin, by=by, now=now)
    row = deliveries.resume(row, by=by, now=now)
    return deliveries.wait_until(row, now, RELEASE, by=by, now=now), "checked again"


@dataclass
class Considered:
    """What the announce agent decided about X for one Story in one wake: a new Delivery to write (``prepared``), or the Delivery X already has (``existing``), or why there is none."""

    lineage: str
    prepared: Prepared | None = None
    existing: Mapping[str, Any] | None = None

    @property
    def plans(self) -> list[Plan]:
        return [self.prepared.plan] if self.prepared is not None and self.prepared.plan is not None else []


class XAnnouncer:
    """The X part of one announce wake. A Delivery is drafted once, when its channel first qualifies: a Story whose Announcement already has an X Delivery is never drafted for again
    here, whatever woke the agent (a blocked draft is drafted again only by ``revisit``, when an input changed)."""

    def __init__(self, services: XServices, announcements: Any, policy: PolicyState, *, by: str = "announce"):
        self.services, self.announcements, self.policy, self.by = services, announcements, policy, by

    @property
    def deliveries(self) -> Deliveries:
        return self.announcements.deliveries

    def consider(self, lineage: str) -> Considered:
        from .records import announcement_id, story_published_key

        key = story_published_key(lineage)
        if self.announcements.by_dedupe_key(key) is not None:
            rows = [row for row in self.deliveries.for_announcement(announcement_id(key)) if row["channel"] == self.services.shape.channel]
            if rows:
                return Considered(lineage, existing=max(rows, key=lambda row: int(row["generation"])))
        return Considered(lineage, prepared=prepare(self.services, self.services.story(lineage), self.policy))

    def release_thread(self, row: Mapping[str, Any], *, now: str | None = None, lineage: str | None = None) -> tuple[dict[str, Any], str | None]:
        """The Story published and a person's thread waits as a draft: make it ready under the publication's review (``story_thread.release``). The star rule, the account and the site's rules for
        automatic posts are not asked: writing the thread was the decision to announce. Whether anything goes is the mode, the pause, the budget and the link guard, as for every post. Its link is
        first made the address the site's sitemap lists for the Story (PPY-45c3ed)."""
        canonical, rebuilt = (self._link_readers(lineage) if lineage else (None, None))
        return story_thread.release(self.deliveries, row, choice=choose(self.policy, channel=self.services.shape.channel, kind=STORY_PUBLISHED), text=self.deliveries.text(row) or "", by=self.by, now=now,
                                    canonical_link=canonical, rebuilt_link=rebuilt)

    def _link_readers(self, lineage: str) -> tuple[Callable[[], str | None] | None, str | None]:
        """How to read the Story's canonical link from the live sitemap, and the link rebuilt from the site's settings. (None, None) where the site's address or the Story's page is not known."""
        from . import public_paths

        story = self.services.story(lineage)
        origin = (self.services.site_origin() or "").rstrip("/")
        slug = str(getattr(story, "slug", "") or "")
        if not origin or not slug:
            return None, None
        rebuilt_path = str(story.path or "")

        def canonical() -> str | None:
            path = public_paths.canonical_published_path(origin, slug, rebuilt_path, public_id=str(getattr(story, "public_id", "") or ""))
            return self.services.shape.tagged_link(origin + path) if path else None

        return canonical, (self.services.shape.tagged_link(origin + rebuilt_path) if rebuilt_path else None)

    def finished(self, considered: Considered, outcome: Outcome | None, *, now: str | None = None) -> tuple[list[str], bool]:
        """After the Announcement was written: block and flag a draft that failed, finish a dry run, or look again at what exists. Returns what was done, in words, and whether
        anything was written."""
        said: list[str] = []
        worked = False
        channel = self.services.shape.channel
        prepared = considered.prepared
        if prepared is not None and prepared.writes and outcome is not None:
            row = after_announce(self.deliveries, prepared, outcome, by=self.by, now=now)
            if row is not None:
                worked = True
                said.append(f"{channel}: {row['state']}" + (f" ({row['blockedReason']})" if row.get("blockedReason") else ""))
        elif prepared is not None and prepared.held is not None:
            said.append(f"{channel}: not announced ({prepared.held.code}): {prepared.held.reason}")
        if considered.existing is not None:
            existing = considered.existing
            if story_thread.is_hand_written(existing):
                # The Story's X announcement is the thread a person wrote before it published: it is released now, whatever the Story's rating, and nothing is drafted for X.
                released, why = self.release_thread(existing, now=now, lineage=considered.lineage)
                if why:
                    said.append(f"{channel}: " + why)
                elif released.get("state") != existing.get("state"):
                    worked = True
                    said.append(f"{channel}: the thread a person wrote is {released['state']}")
                existing = released
            row = finish(self.deliveries, existing, settings_view(self.services), by=self.by, now=now)
            if blocked_drafts.blocked_for_check(row):
                row, did = revisit(self.services, self.deliveries, row, self.services.story(considered.lineage), by=self.by, now=now)
                worked = worked or did in ("redrafted", "still blocked")
                said.append(f"{channel}: blocked draft, {did}")
            elif blocked_drafts.blocked_for_link(row) and not within_recovery_window(row.get("createdAt"), now):
                said.append(f"{channel}: blocked link check, {LEFT_ALONE_WORDS}")
            elif blocked_drafts.blocked_for_link(row):
                row, did = recheck_link(self.services, self.deliveries, row, self.services.story(considered.lineage), by=self.by, now=now)
                worked = worked or did == "checked again"
                said.append(f"{channel}: blocked link check, {did}")
            elif row.get("state") != existing.get("state"):
                worked = True
                said.append(f"{channel}: {row['state']}")
        return said, worked
