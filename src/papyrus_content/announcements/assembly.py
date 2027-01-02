"""Newsletter assembly: slots fill as Stories qualify, editors curate, pinned slots survive a refill (PPY-cb3cc9).

A newsletter issue is not generated whole. It is the text of a Delivery (words in S3, versions, blocks with an owner and a pin: ``delivery_text``), and each Story in it is one **slot**,
one block that links the Story's own page. The machine **fills** slots as Stories qualify during the week; an editor **curates**: rewrites a blurb, reorders, swaps one Story for
another, drops one, pins one. Every one of those is a new version that names the version it replaces (``delivery_versions``), so two writers never silently overwrite each other.

**Who owns a slot.** A slot the machine filled is the machine's and unpinned. A slot a person rewrote, moved to a new place with new words, added by a swap or pinned is theirs and
pinned: a refill (a machine redraft laid over the current version, ``delivery_text.merge_redraft``) never changes it. Reordering words that stand unchanged keeps each block's own owner.

**What an issue remembers beside its words.** Each version's log line carries ``stories`` (the Story page address of each slot and the Story it stands for) and ``removed`` (a record of
each Story that left the issue: who, when, why, and whether a person excluded it or the floor removed it). The records are small facts and no words; every later version carries them
forward, whoever saves it, and the version it supersedes lets them go (``delivery_text.with_next_version``), so an ordinary save by an editor never loses one (``delivery_text.ASSEMBLY_FACTS``). A Story an editor removes by deleting its block in an ordinary save is found
the next time anyone reads the issue (its address is no longer in the words) and recorded as excluded by that editor.

**The rules.**

* A refill adds only what is new: a Story already in a slot, a Story a person removed (never added back for this issue, Ryan 2026-11-12) and a Story under the floor are left out, and
  each is said, with its reason.
* The floor outranks pins: a Story in a slot whose rating fell under three stars (``intake.QUALITY_FLOOR_STARS``) is removed even when pinned, and recorded as ``below_floor``, which
  is not an exclusion: rated up again, a later refill may add it back.
* A blurb's links are the site's own Story page or in the Story (``newsletter.slot_links``), whoever writes it.
* A refill does not repeat last issue's words: a blurb that opens the way, or repeats a sentence, of the list's last sent issue is left out and said (``repeats_last_issue``, which is ``previous_said.repeats``).
* Rendered text is in S3 and never on the row: the catalog row holds only the key and hash of each version.
* At the lock time the version a person approved is the one that goes, not a machine's newer refill (``delivery_lock.decide``); a person's edit after the approval needs approving again.

Nothing here decides when to run: the assembler agent (``list_cadence/assembler.py``) is woken by the Stories that qualify, and the wake gate folds a burst of them into one run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Collection, Mapping, Sequence

from papyrus_content.newsletter import slot_links

from . import delivery_text as dt
from . import previous_said
from .deliveries import Deliveries
from .delivery_versions import DROPPED, Composed, Locked, NotEditable, Saved, StaleVersion, Versions
from .intake import QUALITY_FLOOR_STARS
from .records import EMAIL, RecordError, now_iso


EXCLUDED, BELOW_FLOOR, RETIRED, ALREADY_SENT, RESTORED = "excluded", "below_floor", "retired", "already_sent", "restored"
#: Why a Story was left out of a refill, in the words a person reads.
DUPLICATE_OF = "a duplicate of {story}, which is in the issue"
DUPLICATE_SENT = "a duplicate of {story}, which an earlier issue sent"
SENT_BEFORE = "already sent in an earlier issue"
TOO_BIG = "the issue's email is full"   # left out because adding it would pass the list's size limit (list_cadence.issue_size); the issue's landing page still lists it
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
    picture: str = ""   # the address of the Story's cover picture in the blurb (its last line), which the link rule allows
    shows_picture: bool = False   # whether a Story of this rating shows its cover, so a cover that could not be read this time does not leave an entry that already has it


@dataclass
class Filled:
    """What one refill did: the slots it added, the Stories it left out and why, and the save."""

    added: list[str] = field(default_factory=list)
    left_out: dict[str, str] = field(default_factory=dict)
    removed: list[str] = field(default_factory=list)
    trimmed: list[str] = field(default_factory=list)
    readdressed: list[str] = field(default_factory=list)
    refreshed: list[str] = field(default_factory=list)   # Stories whose machine-written entry was written again, because the Story's headline, summary, rating or cover changed
    too_big_for_people: bool = False
    kept: list[str] = field(default_factory=list)
    saved: Saved | None = None

    @property
    def wrote(self) -> bool:
        return self.saved is not None and self.saved.saved


class AssemblyRefused(RecordError):
    """An edit the issue's rules refuse, in plain words."""

    code = "constraint_conflict"


def repeats_last_issue(blurb: str, last_issue: str | None) -> bool:
    """Whether the blurb repeats a sentence of the last sent issue: compared by words alone (``previous_said.repeats``), ignoring case, punctuation, links and a Markdown link's text."""
    return bool(last_issue) and bool(previous_said.repeats(blurb, previous_said.Said("last-issue", str(last_issue))))


def slots_of(head: Mapping[str, Any] | None) -> dict[str, str]:
    """``{Story page address: Story}`` of the issue as its version recorded it."""
    return dict((head or {}).get("stories") or {})


def removed_of(head: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    return [dict(record) for record in (head or {}).get("removed") or []]


def same_story_page(old: str, new: str) -> bool:
    """Whether two addresses are one Story's page under two slugs: the same site, the same section and the same public id, only the slug after it differing. A link a person set to somewhere else is not."""
    from urllib.parse import urlsplit

    before, after = urlsplit(old), urlsplit(new)
    first, second = [part for part in before.path.split("/") if part], [part for part in after.path.split("/") if part]
    return before.netloc == after.netloc and len(first) >= 2 and len(second) >= 2 and first[:2] == second[:2]


def link_problems_of(pick: Pick) -> Sequence[str]:
    return slot_links.link_problems(pick.blurb, story_url=pick.url, story_text=pick.source, story_links=pick.links, story_picture=pick.picture)


def written_by_machine(flags: dt.Flags) -> bool:
    return flags.owner == dt.MACHINE and not flags.pinned


def current_entry(pick: Pick, entry: str) -> str:
    """The Story's entry as the machine would write it now, with the cover ``entry`` already shows when this run could not read one."""
    blurb, held_picture = pick.blurb.strip(), slot_links.picture_line(entry)
    return f"{blurb}\n{held_picture}" if pick.shows_picture and not pick.picture and held_picture else blurb


def block_of(blocks: Sequence[str], url: str) -> int | None:
    return next((index for index, block in enumerate(blocks) if url in block), None)


def entry_headed_by(blocks: Sequence[str], url: str) -> int | None:
    """The block whose headline links ``url``. Another Story's entry may link the same page further down in its summary, and that is not this Story's entry."""
    return next((index for index, block in enumerate(blocks) if slot_links.links_in(block)[:1] == [url]), None)


def best_rated_first(texts: Sequence[str], flags: Sequence[dt.Flags], stories: Mapping[str, str], picks: Sequence[Pick], stars: Mapping[str, int]) -> tuple[list[str], list[dt.Flags]]:
    """The issue with the machine's entries in rating order, a tie in the order of ``picks``. They trade places only with each other: an entry a person rewrote, moved or pinned, a lead and a note
    keep their places."""
    rating = {**stars, **{pick.story: pick.stars for pick in picks}}
    place_among_picks = {pick.story: place for place, pick in enumerate(picks)}
    machine_places = {index: story for url, story in stories.items() if (index := entry_headed_by(texts, url)) is not None and written_by_machine(flags[index])}
    ranked_places = sorted(machine_places, key=lambda index: (-rating.get(machine_places[index], 0), place_among_picks.get(machine_places[index], len(picks)), index))
    ordered_texts, ordered_flags = list(texts), list(flags)
    for place, ranked_place in zip(sorted(machine_places), ranked_places):
        ordered_texts[place], ordered_flags[place] = texts[ranked_place], flags[ranked_place]
    return ordered_texts, ordered_flags


def worse_ranked_to_displace(pick: Pick, texts: Sequence[str], flags: Sequence[dt.Flags], stories: Mapping[str, str], picks: Sequence[Pick], stars: Mapping[str, int],
                            fits: Callable[[Sequence[str]], bool]) -> list[str]:
    """The machine's entries ranked under ``pick`` (rated lower, or rated the same and later in ``picks``, which has the newest first among equals) that must leave a full issue for it to fit,
    the worst ranked first; none when even all of them would not make the room."""
    rating = {**stars, **{other.story: other.stars for other in picks}}
    place_among_picks = {other.story: place for place, other in enumerate(picks)}

    def ranked_under_the_pick(story: str) -> bool:
        stars_of_story = rating.get(story, pick.stars)
        return stars_of_story < pick.stars or (stars_of_story == pick.stars and place_among_picks.get(story, -1) > place_among_picks[pick.story])

    remaining = dict(stories)
    displaced: list[str] = []
    ordered_texts, ordered_flags = best_rated_first(texts, flags, stories, picks, stars)
    for index in reversed(range(len(ordered_texts))):
        headed = next((url for url in remaining if entry_headed_by(ordered_texts, url) == index), None)
        if headed is None or not written_by_machine(ordered_flags[index]) or not ranked_under_the_pick(remaining[headed]):
            continue
        displaced.append(remaining.pop(headed))
        del ordered_texts[index], ordered_flags[index]
        if fits([*ordered_texts, pick.blurb.strip()]):
            return displaced
    return []


def excluded(removed: Sequence[Mapping[str, Any]], story: str) -> bool:
    """Whether a person's removal of the Story stands: the newest record about it says excluded (a later ``restored`` record lifts it; nothing is deleted)."""
    about = [record for record in removed if record["story"] == story]
    return bool(about) and about[-1]["kind"] == EXCLUDED


def _noticed(blocks: Sequence[str], stories: Mapping[str, str], removed: list[dict[str, Any]], head: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The records of Stories that left the issue by an editor deleting the block in an ordinary save: the address is in ``stories`` but in no block, and no record names it."""
    kept = list(removed)
    for url, story in stories.items():
        if block_of(blocks, url) is None and not any(record["story"] == story for record in kept):
            kept.append({"story": story, "url": url, "kind": EXCLUDED, "by": (head or {}).get("by"), "at": (head or {}).get("at"), "reason": "removed by an editor"})
    return kept


class Assembly:
    """The fill and the curation of one issue, over the Delivery that holds its words."""

    def __init__(self, deliveries: Deliveries | None = None, versions: Any = None):
        """``versions`` is the store of the issue's words: a Delivery's (``Versions``, the default) or an issue Story's (``issue_story.StoryVersions``). Both give ``row``, ``text`` and the
        conditional ``_write``, so slots, pins and removals behave the same in both."""
        if versions is None and deliveries is None:
            raise ValueError("An assembly works over a Delivery's versions or an issue Story's.")
        self.deliveries = deliveries
        self.versions = versions if versions is not None else Versions(deliveries)

    # --- reads ----------------------------------------------------------------------------------------------------------------------------

    def slots(self, delivery_id: str) -> list[dict[str, Any]]:
        """The issue's slots in order, each with its Story, its owner and whether it is pinned, and the Stories that left it."""
        row = self.versions.row(delivery_id)
        head = dt.head_entry(row)
        blocks = dt.split_blocks(self.versions.text(row) or "")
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
        blocks = dt.split_blocks(self.versions.text(row) or "")
        return _noticed(blocks, slots_of(head), removed_of(head), head)

    # --- the machine ----------------------------------------------------------------------------------------------------------------------

    def fill(self, delivery_id: str, picks: Sequence[Pick], *, by: str, stars: Mapping[str, int] | None = None, last_issue: str | None = None, now: str | None = None,
             groups: Mapping[str, str] | None = None, retired: Collection[str] = (), sent_twins: Mapping[str, str] | None = None,
             already_sent: Collection[str] = (), fits: Callable[[Sequence[str]], bool] | None = None, closing: Callable[[int], str | None] | None = None,
             trim: bool = True, dry_run: bool = False) -> Filled:
        """Add the picks that are new and allowed, and take out the slots whose Story fell under the floor. One version, or none when nothing changed. A refill that finds the Delivery
        has moved on (a person saved, it locked) is dropped and says so: the person's version is newer.

        ``stars`` is the current rating of every Story that is in a slot (a Story that is not in it is not asked about); ``last_issue`` is the words of the list's last sent issue.
        ``sent_twins`` is ``{Story: a Story of its group that an earlier issue sent}``: a pick with one is left out as a duplicate of it, sent in an earlier issue (the same rule across issues).
        ``retired`` names the Stories in slots that were retired: their page is down, so each leaves the issue, even when pinned, recorded as ``retired`` (not an exclusion by a person).
        ``already_sent`` names the Stories an earlier issue of the list sent: each is left out, and one the machine put in a slot leaves it (a person's pinned slot stays, it is their choice).
        ``groups`` is ``{Story: its same-story group}`` for the picks and the Stories in slots: at most one entry per group, the first eligible wins (a Story already in a slot, or an earlier
        pick of this fill), and the later one is left out as a duplicate of it, said (PPY-849bf1).

        A machine-written entry follows its Story: when the headline, the summary, the rating or the cover changed since the entry was written, the entry is written again from the pick, where it
        stands. An entry a person rewrote, moved or pinned keeps their words, and so does every entry of an issue a person approved (``trim`` off).

        The machine's entries stand best rated first at the end of every refill, whatever order their Stories qualified in and whenever they were rated (``best_rated_first``).

        ``fits`` says whether an issue made of these blocks is within the list's size limit. Picks come best rated first; one that would pass the limit takes the room of the machine's worse ranked
        entries (rated lower, or rated the same and older), the worst ranked leaving first as ``TOO_BIG``. The first pick that still does not fit is left out as ``TOO_BIG``, and so is every later one that would be added (a smaller, worse
        Story never takes the place of a better one that did not fit). A slot a person wrote, moved or pinned always stays, and so does every slot of an issue a person approved (``trim`` off).

        ``closing`` says, given how many Stories were left out for size, the issue's last block (the line that points to the issue's landing page), or None for no block. It is the machine's: the version
        remembers it (``closing``) and a refill takes the last block out again before it fills and puts the new one back, so it is always the last block and never counted among the Stories.

        An issue that is already over the limit (a draft that grew before size filling, or after a person's edit) is **trimmed** when ``trim`` is on and ``fits`` is given: the machine's own unpinned slots
        leave it, the worst ranked first (the order of ``picks``, best first; a Story that is no longer a pick ranks last), until the issue fits, and each is left out as ``TOO_BIG`` so the landing page lists it.
        A slot a person wrote, moved by hand or pinned is never trimmed; when those alone are over the limit the answer says so (``too_big_for_people``). The caller turns ``trim`` off for an issue a person has
        approved, which a machine does not touch. With ``dry_run`` the run composes what it would write and saves nothing: ``kept`` and ``left_out`` say what the issue would hold and leave out."""
        answer = Filled()
        row = self.versions.row(delivery_id)
        replaces = int(row["version"])

        def compose(current: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
            answer.added, answer.left_out, answer.removed, answer.trimmed, answer.readdressed, answer.refreshed, answer.too_big_for_people = [], {}, [], [], [], [], False
            blocks = dt.split_blocks(head_text)
            flags = dt.flags_of(head, blocks)
            stories, removed = dict(slots_of(head)), _noticed(blocks, slots_of(head), removed_of(head), head)
            texts, kept = list(blocks), list(flags)
            had_closing = (head or {}).get("closing")
            if had_closing and texts and texts[-1].strip() == str(had_closing).strip():
                del texts[-1], kept[-1]   # the machine's last block comes off first, so the fill measures and orders the issue without it
            for url, story in list(stories.items()):
                index = block_of(texts, url)
                if index is not None and story in retired:
                    removed.append({"story": story, "url": url, "kind": RETIRED, "by": by, "at": now or now_iso(), "reason": "the Story was retired"})
                    del texts[index], kept[index]
                    del stories[url]
                    answer.removed.append(story)
                elif index is not None and stars is not None and story in stars and stars[story] < QUALITY_FLOOR_STARS:
                    removed.append({"story": story, "url": url, "kind": BELOW_FLOOR, "by": by, "at": now or now_iso(), "reason": UNDER_FLOOR})
                    del texts[index], kept[index]
                    del stories[url]
                    answer.removed.append(story)
                elif index is not None and story in already_sent and not kept[index].pinned:
                    removed.append({"story": story, "url": url, "kind": ALREADY_SENT, "by": by, "at": now or now_iso(), "reason": SENT_BEFORE})
                    del texts[index], kept[index]
                    del stories[url]
                    answer.removed.append(story)
            current_address = {pick.story: pick.url for pick in picks}
            for url, story in list(stories.items()):
                index, address = block_of(texts, url), current_address.get(story)
                if index is None or address is None or address == url:
                    continue
                if not written_by_machine(kept[index]) and not same_story_page(url, address):
                    continue
                texts[index] = texts[index].replace(url, address)
                stories = {(address if held_url == url else held_url): held_story for held_url, held_story in stories.items()}
                answer.readdressed.append(story)
            for pick in picks if trim else ():
                index = entry_headed_by(texts, pick.url)
                if index is None or stories.get(pick.url) != pick.story or not written_by_machine(kept[index]) or link_problems_of(pick) or repeats_last_issue(pick.blurb, last_issue):
                    continue
                current_words = current_entry(pick, texts[index])
                if texts[index] != current_words:
                    texts[index] = current_words
                    answer.refreshed.append(pick.story)
            held_groups = {groups[story]: story for story in stories.values() if groups and story in groups}
            full = a_better_pick_did_not_fit = False
            if trim and fits is not None and texts and not fits(texts):
                rank = {pick.story: place for place, pick in enumerate(picks)}
                machine_slots = [(url, story) for url, story in stories.items() if (index := block_of(texts, url)) is not None and written_by_machine(kept[index])]
                worst_first = sorted(machine_slots, key=lambda slot: (rank.get(slot[1], len(picks)), block_of(texts, slot[0]) or 0), reverse=True)
                for url, story in worst_first:
                    if fits(texts):
                        break
                    index = block_of(texts, url)
                    del texts[index], kept[index]
                    del stories[url]
                    answer.trimmed.append(story)
                    answer.left_out[story] = TOO_BIG
                    full = True
                answer.too_big_for_people = not fits(texts)
            held_stories = set(stories.values())
            for pick in picks:
                if pick.story in already_sent and block_of(texts, pick.url) is None and not excluded(removed, pick.story) and pick.stars >= QUALITY_FLOOR_STARS:
                    answer.left_out[pick.story] = SENT_BEFORE
                    continue
                if sent_twins and pick.story in sent_twins and block_of(texts, pick.url) is None and not excluded(removed, pick.story) and pick.stars >= QUALITY_FLOOR_STARS:
                    answer.left_out[pick.story] = DUPLICATE_SENT.format(story=sent_twins[pick.story])
                    continue
                twin = held_groups.get(groups[pick.story]) if groups and pick.story in groups else None
                if twin is not None and twin != pick.story and block_of(texts, pick.url) is None and not excluded(removed, pick.story) and pick.stars >= QUALITY_FLOOR_STARS:
                    answer.left_out[pick.story] = DUPLICATE_OF.format(story=twin)
                    continue
                if pick.stars < QUALITY_FLOOR_STARS:
                    answer.left_out[pick.story] = UNDER_FLOOR
                elif excluded(removed, pick.story):
                    answer.left_out[pick.story] = REMOVED_BY_PERSON
                elif block_of(texts, pick.url) is not None or pick.story in held_stories:
                    answer.left_out[pick.story] = ALREADY_IN
                elif link_problems_of(pick):
                    answer.left_out[pick.story] = BAD_LINK
                elif repeats_last_issue(pick.blurb, last_issue):
                    answer.left_out[pick.story] = REPEATS_LAST
                else:
                    if fits is not None and (full or not fits([*texts, pick.blurb.strip()])):
                        displaced = worse_ranked_to_displace(pick, texts, kept, stories, picks, stars or {}, fits) if trim and not a_better_pick_did_not_fit else []
                        if not displaced:
                            full = a_better_pick_did_not_fit = True
                            answer.left_out[pick.story] = TOO_BIG
                            continue
                        for url, story in [(url, story) for url, story in stories.items() if story in displaced]:
                            index = entry_headed_by(texts, url)
                            del texts[index], kept[index]
                            del stories[url]
                            held_stories.discard(story)
                            if groups and held_groups.get(groups.get(story)) == story:
                                del held_groups[groups[story]]
                            answer.left_out[story] = TOO_BIG
                        answer.trimmed.extend(displaced)
                    texts.append(pick.blurb.strip())
                    kept.append(dt.MACHINE_FLAGS)
                    stories[pick.url] = pick.story
                    if groups and pick.story in groups:
                        held_groups[groups[pick.story]] = pick.story
                    removed = [record for record in removed if not (record["story"] == pick.story and record["kind"] == BELOW_FLOOR)]
                    if pick.story in answer.trimmed:
                        answer.trimmed.remove(pick.story)
                        del answer.left_out[pick.story]
                    else:
                        answer.added.append(pick.story)
            if trim:
                texts, kept = best_rated_first(texts, kept, stories, picks, stars or {})
            # What the refill left out and why is kept with the version (small facts, no words), so the issue shows it beside what it holds. A Story already in a slot is not "left out".
            left = {story: why for story, why in answer.left_out.items() if why != ALREADY_IN}
            last = closing(sum(1 for why in left.values() if why == TOO_BIG)) if closing is not None else None
            if last is not None and texts:
                texts.append(last.strip())
                kept.append(dt.MACHINE_FLAGS)
            answer.kept = list(stories.values())
            extra = {"stories": stories, "removed": removed, "leftOut": left, **({"closing": last.strip() if last else None} if closing is not None else {})}
            return Composed(texts, kept, head.get("imageKey") if head else None, entry_extra=extra, may_be_empty=True,
                            force=bool(answer.removed) or bool(answer.trimmed) or bool(answer.readdressed) or bool(answer.refreshed) or removed != removed_of(head) or left != dict((head or {}).get("leftOut") or {})
                            or (closing is not None and (last.strip() if last and texts else None) != (str(had_closing).strip() if had_closing else None)))

        if dry_run:
            head = dt.head_entry(row)
            compose(row, head, self.versions.text(row) or "", replaces + 1)
            return answer
        try:
            answer.saved = self.versions._write(delivery_id, replaces=replaces, by=by, owner=dt.MACHINE, compose=compose, note="refilled", now=now)
        except (StaleVersion, Locked, NotEditable) as refused:
            answer.added, answer.left_out, answer.removed, answer.trimmed, answer.readdressed, answer.refreshed = [], {}, [], [], [], []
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
            removed.append({"story": story, "url": url, "kind": EXCLUDED, "by": by, "at": now or now_iso(), "reason": reason,
                            **({"text": texts[index]} if getattr(self.versions, "keeps_words", False) else {})})   # a Story holds its words, so a restore brings them back; a Delivery's log holds none
            del texts[index], flags[index], stories[url]
            return texts, flags

        return self._edit(delivery_id, replaces=replaces, by=by, note=f"removed {story}", change=change, now=now)

    def restore(self, delivery_id: str, story: str, *, replaces: int, by: str, now: str | None = None) -> Saved:
        """An editor brings back a Story a person removed. A new record says it was restored (the removal stays in the history); the entry comes back with the words it had, as the editor's and
        pinned. An issue Story's record holds those words; a Delivery's log holds none, so they are read from its newest earlier version that had the entry."""
        earlier = "" if getattr(self.versions, "keeps_words", False) else self._words_before(delivery_id, story)

        def change(texts, flags, stories, removed):
            record = next((record for record in reversed(removed) if record["story"] == story), None)
            if record is None or record["kind"] != EXCLUDED:
                raise AssemblyRefused(f"{story} was not removed by a person, so there is nothing to restore: the inserter's own rules decide it.")
            if block_of(texts, record["url"]) is not None:
                raise AssemblyRefused(f"{story} is already in this issue.")
            texts.append(record.get("text") or earlier or f"[{story}]({record['url']})")
            flags.append(dt.HUMAN_FLAGS)
            stories[record["url"]] = story
            removed.append({"story": story, "url": record["url"], "kind": RESTORED, "by": by, "at": now or now_iso(), "reason": "restored"})
            return texts, flags

        return self._edit(delivery_id, replaces=replaces, by=by, note=f"restored {story}", change=change, now=now)

    def _words_before(self, delivery_id: str, story: str) -> str:
        """The entry's words in the newest version of the Delivery that had it, or "" when none did."""
        row = self.versions.row(delivery_id)
        url = next((record["url"] for record in reversed(self.removed(delivery_id)) if record["story"] == story), None)
        for entry in reversed(dt.versions_of(row)) if url else ():
            blocks = dt.split_blocks(self.deliveries.text_of(row, entry) or "")
            index = block_of(blocks, url)
            if index is not None:
                return blocks[index]
        return ""

    def _cover_of(self, delivery_id: str, story: str) -> str:
        """The address of the cover picture the Story's slot holds now (the picture line the assembler put last in its block), or "" when it has none: an edit may keep it, never add another."""
        row = self.versions.row(delivery_id)
        head = dt.head_entry(row)
        blocks = dt.split_blocks(self.versions.text(row) or "")
        url = next((address for address, name in slots_of(head).items() if name == story), None)
        index = block_of(blocks, url) if url else None
        return slot_links.picture_address(blocks[index]) if index is not None else ""

    def rewrite(self, delivery_id: str, story: str, blurb: str, *, replaces: int, by: str, url: str, source: str = "", links: Sequence[str] = (), now: str | None = None) -> Saved:
        """An editor rewrites a slot's blurb. The new blurb is theirs and pinned, and its links must be the Story's own page or in the Story; the slot's cover picture may stay."""
        problems = slot_links.link_problems(blurb, story_url=url, story_text=source, story_links=links, story_picture=self._cover_of(delivery_id, story))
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
        problems = link_problems_of(pick)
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
        """An editor puts the slots in a new order (every slot named once). The words stand and each block keeps its pin. A block a person moved becomes the person's (a choice a refill must not undo); the blocks that keep their places keep their owner."""
        def change(texts, flags, stories, removed):
            places = [(story, *self._need(texts, stories, story)) for story in order]
            named = [story for story, _, _ in places]
            held = sorted(self._need(texts, stories, story)[1] for story in stories.values())
            if len(set(named)) != len(named) or sorted(index for _, _, index in places) != held:
                raise AssemblyRefused("Name every Story of the issue once to put them in a new order.")
            positions = sorted(index for _, _, index in places)
            moved = [(texts[index], flags[index], index) for _, _, index in places]
            for position, (text, flag, previous_position) in zip(positions, moved):
                texts[position] = text
                flags[position] = flag if position == previous_position else dt.Flags(dt.HUMAN, flag.pinned)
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


def last_issue_of(deliveries: Deliveries, account_id: str, *, besides: str | None = None, list_id: str | None = None) -> str | None:
    """The words of the account's last sent email Delivery (the last issue; of one list when ``list_id`` is given, the list in a Delivery's audience), read newest first through the account
    index; reading stops at the first one sent."""
    from .records import SENT

    for row in deliveries.for_account(EMAIL, account_id):
        if row["id"] != besides and row.get("state") == SENT and (list_id is None or list_id in (row.get("audience") or ())):
            return deliveries.sent_text(row)
    return None
