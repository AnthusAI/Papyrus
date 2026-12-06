"""Newsletter assembly: slots fill as Stories qualify, editors curate, pinned slots survive a refill (PPY-cb3cc9).

A newsletter issue is not generated whole. It is the text of a Delivery (words in S3, versions, blocks with an owner and a pin: ``delivery_text``), and each Story in it is one **slot**,
one block that links the Story's own page. The machine **fills** slots as Stories qualify during the week; an editor **curates**: rewrites a blurb, reorders, swaps one Story for
another, drops one, pins one. Every one of those is a new version that names the version it replaces (``delivery_versions``), so two writers never silently overwrite each other.

**Who owns a slot.** A slot the machine filled is the machine's and unpinned. A slot a person rewrote, moved to a new place with new words, added by a swap or pinned is theirs and
pinned: a refill (a machine redraft laid over the current version, ``delivery_text.merge_redraft``) never changes it. Reordering words that stand unchanged keeps each block's own owner.

**What an issue remembers beside its words.** Each version's log line carries ``stories`` (the Story page address of each slot and the Story it stands for) and ``removed`` (a record of
each Story that left the issue: who, when, why, and whether a person excluded it or the floor removed it). The records are small facts and no words; every later version carries them
forward, whoever saves it, so an ordinary save by an editor never loses one (``delivery_versions.CARRIED``). A Story an editor removes by deleting its block in an ordinary save is found
the next time anyone reads the issue (its address is no longer in the words) and recorded as excluded by that editor.

**The rules.**

* A refill adds only what is new: a Story already in a slot, a Story a person removed (never added back for this issue, Ryan 2026-11-12) and a Story under the floor are left out, and
  each is said, with its reason.
* The floor outranks pins: a Story in a slot whose rating fell under three stars (``intake.QUALITY_FLOOR_STARS``) is removed even when pinned, and recorded as ``below_floor``, which
  is not an exclusion: rated up again, a later refill may add it back.
* A blurb's links are the site's own Story page or in the Story (``newsletter.slot_links``), whoever writes it.
* A refill does not repeat last issue's words: a blurb that opens the way, or repeats a sentence, of the list's last sent issue is left out and said (``repeats_last_issue``).
* Rendered text is in S3 and never on the row: the catalog row holds only the key and hash of each version.
* At the lock time the version a person approved is the one that goes, not a machine's newer refill (``delivery_lock.decide``); a person's edit after the approval needs approving again.

Nothing here decides when to run. A burst of qualifying Stories is folded by the wake gate (``wake_for``): one timer for the issue, replaced by each new Story, so a quiet issue is refilled once.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from papyrus_content import wake_keys
from papyrus_content.newsletter import slot_links

from . import delivery_text as dt
from .deliveries import Deliveries
from .delivery_versions import DROPPED, Composed, Locked, NotEditable, Saved, StaleVersion, Versions
from .intake import QUALITY_FLOOR_STARS
from .post import LINK
from .records import EMAIL, RecordError, now_iso

_LINKED = re.compile(r"\[[^\]]*\]\([^)]*\)")   # a Markdown link: its text is the Story's title, not a sentence of the blurb
_NOT_WORDS = re.compile(r"[\W_]+", re.UNICODE)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")

EXCLUDED, BELOW_FLOOR = "excluded", "below_floor"
WAKE_AGENT = "assembler"
#: Why a Story was left out of a refill, in the words a person reads.
ALREADY_IN, REMOVED_BY_PERSON, UNDER_FLOOR, BAD_LINK, REPEATS_LAST = "already in the issue", "a person removed it from this issue", "under the three-star floor", "its link is not allowed", "repeats the last issue"


@dataclass(frozen=True)
class Pick:
    """A Story that qualified for the issue and the blurb written for it. ``url`` is the Story's own page on the site, ``source`` the Story's own text (a link in the blurb may be in it)."""

    story: str
    url: str
    blurb: str
    stars: int
    source: str = ""
    links: Sequence[str] = ()


@dataclass
class Filled:
    """What one refill did: the slots it added, the Stories it left out and why, and the save."""

    added: list[str] = field(default_factory=list)
    left_out: dict[str, str] = field(default_factory=dict)
    removed: list[str] = field(default_factory=list)
    saved: Saved | None = None

    @property
    def wrote(self) -> bool:
        return self.saved is not None and self.saved.saved


class AssemblyRefused(RecordError):
    """An edit the issue's rules refuse, in plain words."""

    code = "constraint_conflict"


def _words(sentence: str) -> str:
    return _NOT_WORDS.sub(" ", sentence.lower()).strip()


def repeats_last_issue(blurb: str, last_issue: str | None) -> bool:
    """Whether the blurb repeats a sentence of the last sent issue: compared by words alone, ignoring case, punctuation and links. A Markdown link (the Story's title) is not a sentence."""
    if not last_issue:
        return False
    earlier = {_words(sentence) for sentence in _SENTENCES.split(LINK.sub("", _LINKED.sub("", last_issue))) if sentence.strip()} - {""}
    mine = {_words(sentence) for sentence in _SENTENCES.split(LINK.sub("", _LINKED.sub("", blurb))) if sentence.strip()} - {""}
    return bool(mine & earlier)


def slots_of(head: Mapping[str, Any] | None) -> dict[str, str]:
    """``{Story page address: Story}`` of the issue as its version recorded it."""
    return dict((head or {}).get("stories") or {})


def removed_of(head: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    return [dict(record) for record in (head or {}).get("removed") or []]


def block_of(blocks: Sequence[str], url: str) -> int | None:
    return next((index for index, block in enumerate(blocks) if url in block), None)


def excluded(removed: Sequence[Mapping[str, Any]], story: str) -> bool:
    return any(record["story"] == story and record["kind"] == EXCLUDED for record in removed)


def _noticed(blocks: Sequence[str], stories: Mapping[str, str], removed: list[dict[str, Any]], head: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The records of Stories that left the issue by an editor deleting the block in an ordinary save: the address is in ``stories`` but in no block, and no record names it."""
    kept = list(removed)
    for url, story in stories.items():
        if block_of(blocks, url) is None and not any(record["story"] == story for record in kept):
            kept.append({"story": story, "url": url, "kind": EXCLUDED, "by": (head or {}).get("by"), "at": (head or {}).get("at"), "reason": "removed by an editor"})
    return kept


class Assembly:
    """The fill and the curation of one issue, over the Delivery that holds its words."""

    def __init__(self, deliveries: Deliveries):
        self.deliveries = deliveries
        self.versions = Versions(deliveries)

    # --- reads ----------------------------------------------------------------------------------------------------------------------------

    def slots(self, delivery_id: str) -> list[dict[str, Any]]:
        """The issue's slots in order, each with its Story, its owner and whether it is pinned, and the Stories that left it."""
        row = self.versions.row(delivery_id)
        head = dt.head_entry(row)
        blocks = dt.split_blocks(self.deliveries.text(row) or "")
        flags = dt.flags_of(head, blocks)
        found = []
        for url, story in slots_of(head).items():
            index = block_of(blocks, url)
            if index is not None:
                found.append({"story": story, "url": url, "block": index + 1, "owner": flags[index].owner, "pinned": flags[index].pinned})
        return sorted(found, key=lambda slot: slot["block"])

    def removed(self, delivery_id: str) -> list[dict[str, Any]]:
        row = self.versions.row(delivery_id)
        head = dt.head_entry(row)
        blocks = dt.split_blocks(self.deliveries.text(row) or "")
        return _noticed(blocks, slots_of(head), removed_of(head), head)

    # --- the machine ----------------------------------------------------------------------------------------------------------------------

    def fill(self, delivery_id: str, picks: Sequence[Pick], *, by: str, stars: Mapping[str, int] | None = None, last_issue: str | None = None, now: str | None = None) -> Filled:
        """Add the picks that are new and allowed, and take out the slots whose Story fell under the floor. One version, or none when nothing changed. A refill that finds the Delivery
        has moved on (a person saved, it locked) is dropped and says so: the person's version is newer.

        ``stars`` is the current rating of every Story that is in a slot (a Story that is not in it is not asked about); ``last_issue`` is the words of the list's last sent issue."""
        answer = Filled()
        row = self.versions.row(delivery_id)
        replaces = int(row["version"])

        def compose(current: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
            answer.added, answer.left_out, answer.removed = [], {}, []
            blocks = dt.split_blocks(head_text)
            flags = dt.flags_of(head, blocks)
            stories, removed = dict(slots_of(head)), _noticed(blocks, slots_of(head), removed_of(head), head)
            texts, kept = list(blocks), list(flags)
            for url, story in list(stories.items()):
                index = block_of(texts, url)
                if index is not None and stars is not None and story in stars and stars[story] < QUALITY_FLOOR_STARS:
                    removed.append({"story": story, "url": url, "kind": BELOW_FLOOR, "by": by, "at": now or now_iso(), "reason": UNDER_FLOOR})
                    del texts[index], kept[index]
                    del stories[url]
                    answer.removed.append(story)
            for pick in picks:
                if pick.stars < QUALITY_FLOOR_STARS:
                    answer.left_out[pick.story] = UNDER_FLOOR
                elif excluded(removed, pick.story):
                    answer.left_out[pick.story] = REMOVED_BY_PERSON
                elif block_of(texts, pick.url) is not None:
                    answer.left_out[pick.story] = ALREADY_IN
                elif slot_links.link_problems(pick.blurb, story_url=pick.url, story_text=pick.source, story_links=pick.links):
                    answer.left_out[pick.story] = BAD_LINK
                elif repeats_last_issue(pick.blurb, last_issue):
                    answer.left_out[pick.story] = REPEATS_LAST
                else:
                    texts.append(pick.blurb.strip())
                    kept.append(dt.MACHINE_FLAGS)
                    stories[pick.url] = pick.story
                    removed = [record for record in removed if not (record["story"] == pick.story and record["kind"] == BELOW_FLOOR)]
                    answer.added.append(pick.story)
            return Composed(texts, kept, head.get("imageKey") if head else None, entry_extra={"stories": stories, "removed": removed},
                            force=bool(answer.removed) or removed != removed_of(head))

        try:
            answer.saved = self.versions._write(delivery_id, replaces=replaces, by=by, owner=dt.MACHINE, compose=compose, note="refilled", now=now)
        except (StaleVersion, Locked, NotEditable) as refused:
            answer.added, answer.left_out, answer.removed = [], {}, []
            answer.saved = Saved(self.versions.row(delivery_id), None, DROPPED, f"Dropped: {refused}")
        return answer

    # --- the editor -----------------------------------------------------------------------------------------------------------------------

    def _edit(self, delivery_id: str, *, replaces: int, by: str, note: str, change, now: str | None) -> Saved:
        def compose(row: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
            blocks = dt.split_blocks(head_text)
            flags = dt.flags_of(head, blocks)
            stories, removed = dict(slots_of(head)), _noticed(blocks, slots_of(head), removed_of(head), head)
            texts, kept = change(list(blocks), list(flags), stories, removed)
            return Composed(texts, kept, head.get("imageKey") if head else None, entry_extra={"stories": stories, "removed": removed}, force=removed != removed_of(head))

        return self.versions._write(delivery_id, replaces=replaces, by=by, owner=dt.HUMAN, compose=compose, note=note, now=now)

    @staticmethod
    def _need(blocks: Sequence[str], stories: Mapping[str, str], story: str) -> tuple[str, int]:
        url = next((address for address, name in stories.items() if name == story), None)
        index = block_of(blocks, url) if url else None
        if url is None or index is None:
            raise AssemblyRefused(f"{story} is not in this issue.")
        return url, index

    def drop(self, delivery_id: str, story: str, *, replaces: int, by: str, reason: str, now: str | None = None) -> Saved:
        """An editor takes a Story out of the issue, saying why. A refill never adds it back to this issue."""
        reason = " ".join(reason.split())
        if not reason:
            raise AssemblyRefused("A reason is needed to remove a Story from the issue: say why in one line.")

        def change(texts, flags, stories, removed):
            url, index = self._need(texts, stories, story)
            del texts[index], flags[index], stories[url]
            removed.append({"story": story, "url": url, "kind": EXCLUDED, "by": by, "at": now or now_iso(), "reason": reason})
            return texts, flags

        return self._edit(delivery_id, replaces=replaces, by=by, note=f"removed {story}", change=change, now=now)

    def rewrite(self, delivery_id: str, story: str, blurb: str, *, replaces: int, by: str, url: str, source: str = "", links: Sequence[str] = (), now: str | None = None) -> Saved:
        """An editor rewrites a slot's blurb. The new blurb is theirs and pinned, and its links must be the Story's own page or in the Story."""
        problems = slot_links.link_problems(blurb, story_url=url, story_text=source, story_links=links)
        if problems:
            raise AssemblyRefused(" ".join(problems))
        if url not in blurb:
            raise AssemblyRefused(f"A slot's blurb links the Story's own page ({url}), so the slot stays the Story's.")

        def change(texts, flags, stories, removed):
            address, index = self._need(texts, stories, story)
            texts[index], flags[index] = blurb.strip(), dt.HUMAN_FLAGS
            return texts, flags

        return self._edit(delivery_id, replaces=replaces, by=by, note=f"rewrote the slot of {story}", change=change, now=now)

    def swap(self, delivery_id: str, out: str, pick: Pick, *, replaces: int, by: str, reason: str, now: str | None = None) -> Saved:
        """An editor puts one Story in the place of another: the one that leaves is excluded (with the reason), the one that comes is theirs and pinned."""
        reason = " ".join(reason.split())
        if not reason:
            raise AssemblyRefused("A reason is needed to swap a Story out of the issue: say why in one line.")
        problems = slot_links.link_problems(pick.blurb, story_url=pick.url, story_text=pick.source, story_links=pick.links)
        if problems:
            raise AssemblyRefused(" ".join(problems))

        def change(texts, flags, stories, removed):
            url, index = self._need(texts, stories, out)
            del stories[url]
            removed.append({"story": out, "url": url, "kind": EXCLUDED, "by": by, "at": now or now_iso(), "reason": reason})
            texts[index], flags[index] = pick.blurb.strip(), dt.HUMAN_FLAGS
            stories[pick.url] = pick.story
            return texts, flags

        return self._edit(delivery_id, replaces=replaces, by=by, note=f"swapped {out} for {pick.story}", change=change, now=now)

    def reorder(self, delivery_id: str, order: Sequence[str], *, replaces: int, by: str, now: str | None = None) -> Saved:
        """An editor puts the slots in a new order (every slot named once). The words stand, so each block keeps its own owner and pin; the other blocks keep their places."""
        def change(texts, flags, stories, removed):
            places = [(story, *self._need(texts, stories, story)) for story in order]
            named = [story for story, _, _ in places]
            held = sorted(self._need(texts, stories, story)[1] for story in stories.values())
            if len(set(named)) != len(named) or sorted(index for _, _, index in places) != held:
                raise AssemblyRefused("Name every Story of the issue once to put them in a new order.")
            positions = sorted(index for _, _, index in places)
            moved = [(texts[index], flags[index]) for _, _, index in places]
            for position, (text, flag) in zip(positions, moved):
                texts[position], flags[position] = text, flag
            return texts, flags

        return self._edit(delivery_id, replaces=replaces, by=by, note="reordered the slots", change=change, now=now)

    def pin(self, delivery_id: str, story: str, *, replaces: int, by: str, pinned: bool = True, now: str | None = None) -> Saved:
        """An editor pins a slot so a refill never changes it, or unpins it."""
        def change(texts, flags, stories, removed):
            _, index = self._need(texts, stories, story)
            flags[index] = dt.Flags(dt.HUMAN, pinned)
            return texts, flags

        return self._edit(delivery_id, replaces=replaces, by=by, note=("pinned" if pinned else "unpinned") + f" the slot of {story}", change=change, now=now)


# --- when to run ------------------------------------------------------------------------------------------------------------------------------


def issue_subject(list_id: str, period: str) -> str:
    """The subject a burst of qualifying Stories is folded on: one for each list and period, never one for each Story."""
    return f"issue:{list_id}:{period}"


def wake_for(list_id: str, period: str, story: str, *, at: str, actor_kind: str = "agent") -> dict[str, Any]:
    """The wake request a qualifying Story makes for its list's issue. It is a paid step (a refill writes blurbs), so the wake gate does not start it at once: it sets or replaces the one timer
    for the issue (``wake_gate.WakeGate``), due when the issue has been quiet for the site's window (shorter after a person acts), and the run that fires takes every Story that
    qualified by then. Ten Stories in a minute are one refill."""
    subject = issue_subject(list_id, period)
    return {"wakeKey": wake_keys.change_key(WAKE_AGENT, subject, None, "story_qualified"), "input": {"subject": subject, "story": story, "list": list_id, "period": period},
            "trigger": {"automationId": WAKE_AGENT, "paid": True, "actorKind": actor_kind, "at": at, "subject": {"type": "issue", "id": subject}, "story": None,
                        "summary": f"{story} qualified for the issue of {list_id} for {period}"}}


def last_issue_of(deliveries: Deliveries, account_id: str, *, besides: str | None = None) -> str | None:
    """The words of the account's last sent email Delivery (the last issue), read newest first through the account index; reading stops at the first one sent."""
    from .records import SENT

    for row in deliveries.for_account(EMAIL, account_id):
        if row["id"] != besides and row.get("state") == SENT:
            return deliveries.sent_text(row)
    return None
