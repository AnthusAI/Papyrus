"""The one path that decides to announce a Story: floors, then the review policy of each channel (PPY-97c0f2).

``announce_story`` is what a person's command runs after the channels have said which of them qualify and made the words. It makes the
Announcement and its Deliveries through ``Announcements.announce`` and decides two things before it writes anything:

1. **The floors, under every policy.** A Story with no rating, or under three stars, is never announced; a rating of five counts only when a person gave it (a machine never
   supplies a five). Neither is a setting: no review value or override lowers them.
2. **The review policy of each channel** (``review_policy.choose``): the rung of the ``announce`` responsibility, narrowed by list, kind and channel. Each Delivery is
   written with the ``approval`` it gives and the ``approvalPolicy`` that says where it came from. A channel whose rung prepares no Delivery gets none, and the result says why.

Sources are not checked here. A Story is announced only once it is published, and the Story checklist (fact check, reference review, the publish rule) is the one place its
sources are checked. ``story_changed`` returns every Delivery that has not gone to a draft when a newer version of the Story appears, and ``make_ready`` puts a draft back to ready.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from papyrus_content.agent_policy.resolve import PolicyState

from .decisions import Announcements, Outcome
from .deliveries import Plan
from .eligibility import StoryFacts
from .links import StoryRef
from .records import DRAFTED
from .review_policy import ReviewChoice, choose

QUALITY_FLOOR_STARS = 3
MAX_STARS = 5

# Why nothing was announced, as short codes the list and the commands show.
BELOW_FLOOR, MACHINE_FIVE, NO_DELIVERY = "below_floor", "machine_five", "no_delivery"


@dataclass(frozen=True)
class Target:
    """One channel the Announcement may go to, with the words already made for it. The channel rules (does it qualify, how long may it be) are the channel's own."""

    channel: str
    account_id: str
    text: str
    list_id: str | None = None
    audience: Sequence[str] = ()
    image_key: str | None = None
    lock_at: str | None = None


@dataclass(frozen=True)
class Held:
    """Something that was not done, in plain words: ``code`` is the short form, ``channel`` is set when only one channel was left out."""

    code: str
    reason: str
    channel: str | None = None


@dataclass
class Intake:
    outcome: Outcome | None = None
    held: list[Held] = field(default_factory=list)
    choices: dict[str, ReviewChoice] = field(default_factory=dict)   # the review each prepared channel got, by channel

    @property
    def announced(self) -> bool:
        return self.outcome is not None


def floor_refusal(story: StoryFacts) -> Held | None:
    """The two floors no setting lowers. None when the Story clears both."""
    if story.stars < QUALITY_FLOOR_STARS:
        word = "is unrated" if story.stars == 0 else f"has {story.stars} stars"
        return Held(BELOW_FLOOR, f"{story.lineage_id} {word}; nothing under three stars is announced, under any review policy.")
    if story.stars == MAX_STARS:
        from papyrus_content.priming_export import machine_story_actor

        if machine_story_actor(story.rated_by):
            return Held(MACHINE_FIVE, f"{story.lineage_id} has five stars that a person did not give; a machine never supplies a five, so it is not announced.")
    return None


def story_ref(story: StoryFacts) -> StoryRef:
    return StoryRef(story.lineage_id, story.item_id, story.version_number)


def announce_story(
    announcements: Announcements, policy: PolicyState, stories: Sequence[StoryFacts], *, dedupe_key: str, kind: str, targets: Sequence[Target],
    created_by: str, trigger: str, release_at: str | None = None, now: str | None = None,
) -> Intake:
    """Decide to announce ``stories`` on ``targets``. Writes nothing when a floor says no, or when no channel's rung prepares a Delivery."""
    result = Intake()
    for story in stories:
        refused = floor_refusal(story)
        if refused:
            result.held.append(refused)
    if result.held:
        return result
    plans: list[Plan] = []
    for target in targets:
        choice = choose(policy, channel=target.channel, kind=kind, list_id=target.list_id, doubts=[doubt for story in stories for doubt in story.doubts])
        if not choice.prepares:
            result.held.append(Held(NO_DELIVERY, str(choice.reason), target.channel))
            continue
        result.choices[target.channel] = choice
        plans.append(Plan(channel=target.channel, account_id=target.account_id, approval=str(choice.approval), approval_policy=choice.policy, text=target.text,
                          audience=target.audience, image_key=target.image_key, lock_at=target.lock_at))
    result.outcome = announcements.announce(dedupe_key=dedupe_key, kind=kind, stories=[story_ref(story) for story in stories], plans=plans, created_by=created_by, trigger=trigger,
                                            release_at=release_at, now=now)
    return result


def story_changed(announcements: Announcements, announcement: Mapping[str, Any], story: StoryFacts, *, by: str, now: str | None = None) -> list[dict[str, Any]]:
    """A newer version of a Story the Announcement is about: every Delivery that has not gone returns to a draft and waits again, with the policy it was created under."""
    return announcements.story_changed(announcement, story_ref(story), by=by, now=now)


def make_ready(announcements: Announcements, announcement: Mapping[str, Any], *, by: str, now: str | None = None) -> list[dict[str, Any]]:
    """The words of each drafted Delivery are made and checked again: it goes back to ready. Returns the Deliveries now ready."""
    return [announcements.deliveries.mark_ready(row, by=by, now=now) for row in announcements.deliveries.live_for_announcement(announcement["id"]) if row.get("state") == DRAFTED]
