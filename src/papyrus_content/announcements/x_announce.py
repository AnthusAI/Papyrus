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

import hashlib
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from papyrus_content import fact_check
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.story_address import NO_SETTINGS

from . import blocked_drafts, check_revision, story_thread
from .decisions import Outcome
from .deliveries import Deliveries, Plan
from .delivery_versions import Versions
from .drafting import Draft, DraftRefused, Llm, RuleLane, draft_announcement
from .eligibility import StoryFacts, Verdict, verdict
from .learned_examples import Read
from .previous_said import Said
from .intake import NO_DELIVERY, Held, floor_refusal
from .post import LINK, tagged_link
from .recovery_window import LEFT_ALONE_WORDS, within_recovery_window
from .records import BLOCKED, DRAFTED, READY, RELEASE, json_list, now_iso
from .review_policy import choose
from .rules import DRY_RUN, OFF, ON, view

CHANNEL = "x"
STORY_PUBLISHED = "story_published"
NO_ACCOUNT = "no_account"
#: The Story has no public address under the site's URL settings (``StoryFacts.no_path``), so no link can be drafted: nothing is drafted, and nothing is guessed.
NO_ADDRESS = "no_address"
#: The name of the line among a Delivery's checks that records what the draft was written under. It is not a check of the words: it is always ``passed``.
INPUTS = blocked_drafts.INPUTS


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


def settings_view(services: XServices) -> dict[str, Any]:
    return view(services.settings(), services.connection())


def inputs_of(story: StoryFacts, guidelines: str, model: str, *, layers: list[dict[str, Any]] | None = None, learned: Read | None = None, matched: Verdict | None = None,
              previous: Said | None = None, origin: str | None = None) -> dict[str, Any]:
    """What a draft is written under: the Story's version, a fingerprint of the guidelines, the guideline layers it read (id, version and hash of each) and the examples it read (the
    Delivery of each), and the site origin its link was built on (the link's base). When the Story, the guidelines, the examples or the origin change, a blocked draft is drafted again
    and a Delivery blocked at send time because its link could not be checked is checked again; otherwise it never is. ``papyrus announcements explain --delivery`` prints this."""
    entry = {"name": INPUTS, "passed": True, "storyVersion": story.version_number, "guidelines": hashlib.sha256(guidelines.encode("utf-8")).hexdigest()[:16], "model": model,
             "guidelineLayers": list(layers or []), "examples": learned.ids if learned else [], "previous": previous.delivery if previous else None,
             "checks": check_revision.current()}
    if origin is not None:
        entry["siteOrigin"] = origin
    if matched is not None and matched.eligible:
        entry.update({"rule": matched.recorded})   # the rule that announced it, as the Announcements list says it
    return entry


def _read(services: XServices) -> Read:
    return services.learned() if services.learned is not None else Read()


def _previous(services: XServices, story: StoryFacts) -> Said | None:
    return services.said(story) if services.said is not None else None


def _layers(services: XServices, story: StoryFacts) -> list[dict[str, Any]]:
    return services.guideline_layers(story) if services.guideline_layers is not None else []


def recorded_inputs(row: Mapping[str, Any]) -> dict[str, Any] | None:
    return next((check for check in json_list(row.get("checks")) if check.get("name") == INPUTS), None)


def failed_problems(row: Mapping[str, Any]) -> list[str]:
    """The problems of the checks that failed, in the words they were recorded in."""
    return [problem for check in json_list(row.get("checks")) if check.get("passed") is False for problem in check.get("problems") or []]


def _checks(draft: Draft | None, inputs: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [*([{**check, "problems": list(check.get("problems") or [])} for check in draft.checks] if draft else []), dict(inputs)]


def _draft(services: XServices, story: StoryFacts, link: str, guidelines: str, learned: Read, previous: Said | None = None) -> tuple[Draft | None, list[str]]:
    """One model call and every check: one post. A site that cannot even try (no writing guidelines) has no draft and says why. The machine never drafts a thread: a thread is a
    person's work (``story_thread.py``), and a Story that has one is never drafted for."""
    if services.llm is None or services.judge is None:
        raise RuntimeError("Drafting needs a model: the X part of the announce agent was built without one.")
    try:
        draft = draft_announcement(story, link, guidelines=guidelines, llm=services.llm, judge=services.judge, rule_lane=services.rule_lane, model=services.model, learned=learned.prompt,
                                   hashtags=services.hashtags(story.lineage_id) if services.hashtags else None, activity=services.activity, previous=previous)
    except DraftRefused as refused:
        return None, [str(refused)]
    return draft, ([] if draft.passed else draft.failures)


def prepare(services: XServices, story: StoryFacts, policy: PolicyState) -> Prepared:
    """Decide whether X gets a Delivery for this Story now, and if so build it (the one model call is here). Writes nothing."""
    settings = settings_view(services)
    if settings["mode"] == OFF:
        return Prepared(held=Held("off", "Announcements are off for this publication, so nothing is announced on X.", CHANNEL))
    matched = verdict(story, settings)
    if not matched.eligible:
        return Prepared(held=Held(matched.reason, matched.words, CHANNEL))
    floor = floor_refusal(story)
    if floor:
        return Prepared(held=Held(floor.code, floor.reason, CHANNEL))
    if not settings["accountId"]:
        return Prepared(held=Held(NO_ACCOUNT, "No X account is connected to this site, so there is no account to post from.", CHANNEL))
    choice = choose(policy, channel=CHANNEL, kind=STORY_PUBLISHED, doubts=story.doubts)
    if not choice.prepares:
        return Prepared(held=Held(NO_DELIVERY, str(choice.reason), CHANNEL))
    if not story.path:
        if story.no_path.startswith(NO_SETTINGS):
            # The deploy gave this run no URL settings, and the page is not in the sitemap either: a missing setting, not a Story that has no page. Say so as a failed run
            # (Today shows it) instead of holding the post quietly; a run that has the settings names even a page that is not live yet.
            raise MissingUrlSettings(f"X qualified for the Story but its address cannot be named: {story.no_path}")
        return Prepared(held=Held(NO_ADDRESS, f"Nothing was drafted for X: {story.no_path}. It is drafted when the Story wakes the announce agent again with its address known.", CHANNEL))
    origin = services.site_origin().rstrip("/")
    link = tagged_link(origin + story.path)
    guidelines = services.guidelines_for(story)
    learned = _read(services)
    previous = _previous(services, story)
    draft, problems = _draft(services, story, link, guidelines, learned, previous)
    checks = _checks(draft, inputs_of(story, guidelines, services.model, layers=_layers(services, story), learned=learned, matched=matched, previous=previous, origin=origin))
    text = draft.post if draft is not None and draft.text else ""
    plan = Plan(channel=CHANNEL, account_id=str(settings["accountId"]), approval=str(choice.approval), approval_policy=choice.policy, text=text, drafted_by="machine", checks=checks,
                state=READY if not problems else DRAFTED)
    return Prepared(plan=plan, problems=problems or None, dry_run=settings["mode"] == DRY_RUN)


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
    link = tagged_link(origin + story.path)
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
    checks = _checks(draft, inputs)
    if problems:
        # Drafted again, and still failing: the new problems and the inputs are recorded so this is not tried again until they change. The Announcement's one flag stands.
        return deliveries._change(row, {"checks": checks}, by=by, note="drafted again after its inputs changed; the checks still fail: " + "; ".join(problems), now=now), "still blocked"
    plan = Plan(channel=CHANNEL, account_id=row["accountId"], approval=row["approval"], approval_policy=row["approvalPolicy"], text=draft.post, drafted_by="machine", checks=checks)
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


def links_elsewhere(words: str, origin: str, path: str) -> bool:
    """Whether the words link this site at an address other than ``path``, the one the site names the Story at (the slug after an id is decoration, so only the rest is compared)."""
    from urllib.parse import urlsplit

    from papyrus_content.story_public_path import id_path

    ours = [urlsplit(url) for url in LINK.findall(words) if url.startswith(origin)]
    if not ours:
        return False
    here = id_path(path) or path.rstrip("/")
    return any((id_path(found.path) or found.path.rstrip("/")) != here for found in ours)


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


class MissingUrlSettings(RuntimeError):
    """The run has no ``SITE_URLS_JSON`` (the wake carried no ``siteUrls``) and the Story's page is not in the sitemap, so its link cannot be named."""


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
            rows = [row for row in self.deliveries.for_announcement(announcement_id(key)) if row["channel"] == CHANNEL]
            if rows:
                return Considered(lineage, existing=max(rows, key=lambda row: int(row["generation"])))
        return Considered(lineage, prepared=prepare(self.services, self.services.story(lineage), self.policy))

    def release_thread(self, row: Mapping[str, Any], *, now: str | None = None, lineage: str | None = None) -> tuple[dict[str, Any], str | None]:
        """The Story published and a person's thread waits as a draft: make it ready under the publication's review (``story_thread.release``). The star rule, the account and the site's rules for
        automatic posts are not asked: writing the thread was the decision to announce. Whether anything goes is the mode, the pause, the budget and the link guard, as for every post. Its link is
        first made the address the site's sitemap lists for the Story (PPY-45c3ed)."""
        canonical, rebuilt = (self._link_readers(lineage) if lineage else (None, None))
        return story_thread.release(self.deliveries, row, choice=choose(self.policy, channel=CHANNEL, kind=STORY_PUBLISHED), text=self.deliveries.text(row) or "", by=self.by, now=now,
                                    canonical_link=canonical, rebuilt_link=rebuilt)

    def _link_readers(self, lineage: str) -> tuple[Callable[[], str | None] | None, str | None]:
        """How to read the Story's canonical link from the live sitemap, and the link rebuilt from the site's settings. (None, None) where the site's address or the Story's page is not known."""
        from . import public_paths
        from .post import tagged_link

        story = self.services.story(lineage)
        origin = (self.services.site_origin() or "").rstrip("/")
        slug = str(getattr(story, "slug", "") or "")
        if not origin or not slug:
            return None, None
        rebuilt_path = str(story.path or "")

        def canonical() -> str | None:
            path = public_paths.canonical_published_path(origin, slug, rebuilt_path, public_id=str(getattr(story, "public_id", "") or ""))
            return tagged_link(origin + path) if path else None

        return canonical, (tagged_link(origin + rebuilt_path) if rebuilt_path else None)

    def finished(self, considered: Considered, outcome: Outcome | None, *, now: str | None = None) -> tuple[list[str], bool]:
        """After the Announcement was written: block and flag a draft that failed, finish a dry run, or look again at what exists. Returns what was done, in words, and whether
        anything was written."""
        said: list[str] = []
        worked = False
        prepared = considered.prepared
        if prepared is not None and prepared.writes and outcome is not None:
            row = after_announce(self.deliveries, prepared, outcome, by=self.by, now=now)
            if row is not None:
                worked = True
                said.append(f"x: {row['state']}" + (f" ({row['blockedReason']})" if row.get("blockedReason") else ""))
        elif prepared is not None and prepared.held is not None:
            said.append(f"x: not announced ({prepared.held.code}): {prepared.held.reason}")
        if considered.existing is not None:
            existing = considered.existing
            if story_thread.is_hand_written(existing):
                # The Story's X announcement is the thread a person wrote before it published: it is released now, whatever the Story's rating, and nothing is drafted for X.
                released, why = self.release_thread(existing, now=now, lineage=considered.lineage)
                if why:
                    said.append("x: " + why)
                elif released.get("state") != existing.get("state"):
                    worked = True
                    said.append(f"x: the thread a person wrote is {released['state']}")
                existing = released
            row = finish(self.deliveries, existing, settings_view(self.services), by=self.by, now=now)
            if blocked_drafts.blocked_for_check(row):
                row, did = revisit(self.services, self.deliveries, row, self.services.story(considered.lineage), by=self.by, now=now)
                worked = worked or did in ("redrafted", "still blocked")
                said.append(f"x: blocked draft, {did}")
            elif blocked_drafts.blocked_for_link(row) and not within_recovery_window(row.get("createdAt"), now):
                said.append(f"x: blocked link check, {LEFT_ALONE_WORDS}")
            elif blocked_drafts.blocked_for_link(row):
                row, did = recheck_link(self.services, self.deliveries, row, self.services.story(considered.lineage), by=self.by, now=now)
                worked = worked or did == "checked again"
                said.append(f"x: blocked link check, {did}")
            elif row.get("state") != existing.get("state"):
                worked = True
                said.append(f"x: {row['state']}")
        return said, worked
