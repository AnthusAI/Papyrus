"""Saving a Delivery's words: versions, pinned human edits and candidates (docs/announcement-records.md, "Editing window", PPY-e8ec54).

**Every save names the version it replaces.** A save of version ``n + 1`` says it read version ``n``; when the Delivery has moved on it is refused with ``StaleVersion``, whose
message names the version that replaced the one the caller read, who saved it and when (the same answer guidelines and image profiles give). Two saves against one version
therefore leave one winner. A machine redraft is never refused: ``redraft`` drops it and the person's version stays, since theirs is newer.

**A save is a new version, and none is overwritten.** The row is written first, conditional on its ``revision`` (the writer that wins is the only one that then writes the words' file,
so two writers never write one file), and the words second. A crash between them leaves a version whose file is missing; the same call made again finds it and finishes it.

**Pinned blocks.** A block a person changed is ``owner: human, pinned`` (``delivery_text.person_flags``). A machine redraft is laid over the current version
(``delivery_text.merge_redraft``) so every pinned block comes out word for word. Only a person changes or unpins one (``change_pinned``).

**An edit while an attempt is open does not change that attempt, and a person's words after the send are a preferred version too.** The attempt sends the locked version; the
person's edit is saved as the next version, flagged ``preferred`` and named in ``preferredVersion`` (``delivery_examples`` teaches from it; nothing here sends it). **A late edit after the lock is refused** until a person unlocks the Delivery
(``delivery_lock.unlock``).

**Candidates** are texts or pictures kept beside the draft. Adding one changes nothing that goes out, so it is allowed after the lock; choosing one is a save (a new version) and
follows every rule above. The ones not chosen are kept.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Callable, Mapping, Sequence

from . import delivery_text as dt
from . import thread
from .deliveries import Conflict, Deliveries
from .records import (
    BLOCKED, DELIVERY_WITHDRAWN, DRAFTED, DRY_RUN, LIVE_STATES, NONE, READY, SENT, SUPERSEDED, SYSTEM, RecordError, now_iso, open_attempt_of,
)

SAVED, PREFERRED, UNCHANGED, DROPPED = "saved", "preferred", "unchanged", "dropped"
EDITABLE_STATES = (DRAFTED, READY, BLOCKED)


class StaleVersion(Conflict):
    """The Delivery is no longer at the version the caller read. ``replaced_by`` is the line of the log of the version that replaced it (who, when, which), ``head`` is the newest."""

    code = "stale_version"

    def __init__(self, delivery: str, named: int, head: int, replaced_by: Mapping[str, Any] | None):
        self.named, self.head, self.replaced_by = named, head, dict(replaced_by) if replaced_by else None
        if replaced_by:
            who = f"saved by {replaced_by['by']} at {replaced_by['at']}"
            super().__init__(f"{delivery} is at version {head}: version {replaced_by['number']}, {who}, replaced version {named}, the one you read. "
                             f"Read it again and apply your change to version {head}.")
        else:
            super().__init__(f"{delivery} is at version {head}, not {named}. Read it again and apply your change to version {head}.")


class Locked(RecordError):
    """The Delivery is locked for sending, so a late edit is refused: a person unlocks it first."""

    code = "locked"


class NotEditable(RecordError):
    """The Delivery is not in a state whose words are edited: it is withdrawn, superseded or sent, or it is going out and the editor is a machine."""

    code = "not_editable"


class NoSuchBlock(RecordError):
    code = "not_found"


class NotPinned(RecordError):
    code = "constraint_conflict"


class NoSuchCandidate(RecordError):
    code = "not_found"


@dataclass(frozen=True)
class Composed:
    """What a save is to write, worked out from the Delivery as it is read (so a retry after a conflict composes again from the newer row)."""

    texts: Sequence[str]
    flags: Sequence[dt.Flags]
    image_key: str | None
    text: str | None = None                   # the words as given (a person's text is stored as written); the blocks joined when None
    row_changes: Mapping[str, Any] = field(default_factory=dict)
    entry_extra: Mapping[str, Any] = field(default_factory=dict)
    force: bool = False                       # a save that is a version even when nothing about the words changed (choosing a candidate)
    may_be_empty: bool = False                # a refill that took the last Story out of an issue: the version has no words, and the Delivery is a draft that cannot go until it has some
    posts: Sequence[Mapping[str, Any]] | None = None   # a thread: each post's kind and picture (``thread.structure_of``), recorded on the version beside its words


@dataclass(frozen=True)
class Saved:
    """The answer to a save: the Delivery as written (or as it stands), the log line of the new version (None when nothing was saved), and what happened."""

    row: dict[str, Any]
    entry: dict[str, Any] | None
    status: str
    reason: str | None = None

    @property
    def saved(self) -> bool:
        return self.status in (SAVED, PREFERRED)

    @property
    def dropped(self) -> bool:
        return self.status == DROPPED


Compose = Callable[[dict[str, Any], "dict[str, Any] | None", str, int], Composed]


def _kept_plan(row: Mapping[str, Any], checks: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """What a words-only save keeps of a thread drafted before PPY-6e1170: its recorded plan (which post is which, and the picture each carries), because its words do not say it. A save of
    structured posts replaces it."""
    plan = thread.plan_of(row)
    return [plan] if plan is not None and not any(check.get("name") == thread.CHECK for check in checks) else []


class Versions:
    def __init__(self, deliveries: Deliveries):
        self.deliveries = deliveries

    # --- reads --------------------------------------------------------------------------------------------------------------------------------

    def row(self, delivery_id: str) -> dict[str, Any]:
        found = self.deliveries.get(delivery_id)
        if found is None:
            raise RecordError(f"There is no Delivery {delivery_id}.")
        return found

    def text(self, row: Mapping[str, Any]) -> str | None:
        """The words of the Delivery's newest version."""
        return self.deliveries.text(row)

    def listing(self, row: Mapping[str, Any]) -> dict[str, Any]:
        """The Delivery's versions and candidates as a person reads them: who saved each, when, what it replaced and which blocks are pinned. No words and no keys."""
        versions = [{"number": int(e["number"]), "by": e["by"], "owner": e["owner"], "at": e["at"], "replaces": e.get("replaces"), "preferred": bool(e.get("preferred")),
                     "carried": bool(e.get("carried")), "chosenFrom": e.get("chosenFrom"), "contentHash": e["contentHash"], "imageKey": e.get("imageKey"),
                     "blocks": [{"owner": b["owner"], "pinned": bool(b["pinned"])} for b in dt.json_list(e.get("blocks"))]} for e in dt.versions_of(row)]
        candidates = [{"id": c["id"], "state": c["state"], "by": c["by"], "owner": c["owner"], "at": c["at"], "forVersion": c.get("forVersion"), "chosenAs": c.get("chosenAs"),
                       "imageKey": c.get("imageKey"), "hasText": bool(c.get("key"))} for c in dt.candidates_of(row)]
        return {"id": row["id"], "version": int(row["version"]), "approvedVersion": row.get("approvedVersion"), "lockedVersion": row.get("lockedVersion"),
                "lockedAt": row.get("lockedAt"), "preferredVersion": row.get("preferredVersion"), "versions": versions, "candidates": candidates}

    def text_of_version(self, row: Mapping[str, Any], number: int) -> str:
        entry = dt.entry_of(row, number)
        if entry is None:
            raise NoSuchBlock(f"{row['id']} has no version {number}.")
        text = self.deliveries.text_of(row, entry)
        if text is None:
            raise RecordError(f"The words of version {number} of {row['id']} are missing from S3.")
        return text

    def text_of_candidate(self, row: Mapping[str, Any], candidate_id: str) -> str | None:
        found = self._candidate(row, candidate_id)
        return self.deliveries.files.get(row["id"], found["file"]) if found.get("key") else None

    # --- saving -------------------------------------------------------------------------------------------------------------------------------

    def _mode(self, row: Mapping[str, Any], replaces: int, owner: str, preferred_only: bool = False) -> str:
        """Whether an edit may be made now, and as what: a new version (``saved``) or, while an attempt is open, a preferred version. Otherwise the refusal in plain words."""
        state = row.get("state")
        if state in (SUPERSEDED, DELIVERY_WITHDRAWN, DRY_RUN) or row.get("supersededBy"):
            raise NotEditable(f"{row['id']} is {state}; the words of a Delivery that is {state} are not edited.")
        attempt = open_attempt_of(row)
        if attempt:
            if owner == dt.MACHINE:
                raise NotEditable(f"{row['id']} is going out (attempt {attempt['number']} is open); a machine's redraft is not saved against it.")
            mode = PREFERRED
        elif state == SENT:
            if owner == dt.MACHINE:
                raise NotEditable(f"{row['id']} was sent; a machine's redraft is not saved against it. A person saves how it should have read as a preferred version.")
            mode = PREFERRED   # a person saves how it should have read: never sent, no public text changes (a change to what went out is a correction, a new Delivery)
        elif state not in EDITABLE_STATES:
            raise NotEditable(f"{row['id']} is {state}; only a draft, a ready or a blocked Delivery's words are edited.")
        elif row.get("lockedAt"):
            raise Locked(f"{row['id']} was locked at {row['lockedAt']} with version {row['lockedVersion']} for sending; a late edit needs an explicit unlock by a person first.")
        else:
            mode = SAVED
        if preferred_only and mode != PREFERRED:
            raise NotEditable(f"{row['id']} has not gone out and has no attempt open, so there is no preferred version to save: edit its words with an ordinary save.")
        head = int(row["version"])
        if int(replaces) != head:
            if int(replaces) > head:
                raise RecordError(f"{row['id']} is at version {head}; there is no version {replaces} to replace.")
            raise StaleVersion(row["id"], int(replaces), head, dt.replacing(row, int(replaces)))
        return mode

    def _write(self, delivery_id: str, *, replaces: int, by: str, owner: str, compose: Compose, note: str, checks: Sequence[Mapping[str, Any]] = (),
               retry_of: str | None = None, now: str | None = None, preferred_only: bool = False) -> Saved:
        now = now or now_iso()
        while True:
            row = self.row(delivery_id)
            try:
                mode = self._mode(row, replaces, owner, preferred_only)
            except StaleVersion as stale:
                finished = self._finish_earlier(row, stale, by=by, owner=owner, text=retry_of, now=now)
                if finished is not None:
                    return finished
                raise
            head = dt.head_entry(row)
            head_text = self.deliveries.text(row) if head else ""
            number = int(row["version"]) + (1 if head else 0)   # a draft with no words yet is at version 1 and its first words are that version
            made = compose(row, head, head_text or "", number)
            made = replace(made, entry_extra={**{name: head[name] for name in dt.ASSEMBLY_FACTS if head and name in head}, **made.entry_extra})   # what an assembly keeps beside the words rides along every save
            text = made.text if made.text is not None else dt.join_blocks(made.texts)
            if not text.strip() and made.may_be_empty and head is None:
                return Saved(row, None, UNCHANGED, "Nothing changed: the draft has no words yet.")
            if not text.strip() and not made.may_be_empty:
                raise RecordError("A version has words: a Delivery's words are not saved empty.")
            structure = list(made.posts) if made.posts is not None else None
            if structure is None and head and head.get(thread.POSTS):
                structure = thread.restate(head[thread.POSTS], text, row["id"])   # a words-only save of a thread keeps its kinds and pictures, or is refused
            blocks = dt.split_blocks(text)
            flags = list(made.flags)
            if (not made.force and head and blocks == dt.split_blocks(head_text or "") and made.image_key == head.get("imageKey")
                    and flags == dt.flags_of(head, blocks) and (structure or None) == (head.get(thread.POSTS) or None)):
                return Saved(row, None, UNCHANGED, "Nothing changed: these are the words of the version you read.")
            name = dt.version_file(number)
            described = self.deliveries.files.describe(row["id"], text, name)
            entry = dt.version_entry(number, name, described, image_key=made.image_key, by=by, owner=owner, at=now, replaces=int(row["version"]) if head else None, texts=blocks, flags=flags,
                                     preferred=True if mode == PREFERRED else None, **{**dict(made.entry_extra), **({thread.POSTS: structure} if structure else {})})
            changes: dict[str, Any] = {"version": number, "textKey": described["key"], "contentHash": entry["contentHash"], "imageKey": made.image_key,
                                       "versions": dt.with_next_version(row, entry),
                                       "checks": [dict(check) for check in [*checks, *(_kept_plan(row, checks) if not structure else [])]] or None, **dict(made.row_changes)}
            if mode == PREFERRED:
                changes["preferredVersion"] = number
            elif not text.strip():
                changes.update(state=DRAFTED, approvedVersion=None, approvedBy=None, approvedAt=None)
            elif row.get("approval") == NONE and not self.deliveries.released_by_person(row):   # fully automatic: the policy approves the new version at once, as it does a Story's next version
                changes.update(approvedVersion=number, approvedBy=SYSTEM, approvedAt=now)
            try:
                written = self.deliveries._change(row, changes, by=by, note=f"{note}: version {number}" + (" (preferred, an attempt is open)" if mode == PREFERRED else ""), now=now)
            except Conflict:
                continue   # somebody wrote the row between the read and the write: read it again and decide again (a stale or a locked answer, or compose on the newer version)
            self.deliveries.files.put(row["id"], text, now=now, name=name)
            return Saved(written, entry, mode)

    def _finish_earlier(self, row: Mapping[str, Any], stale: StaleVersion, *, by: str, owner: str, text: str | None, now: str) -> Saved | None:
        """A save that crashed after its row was written and before its file was: the same call, made again, finds its own version and writes the file."""
        entry = stale.replaced_by
        if not entry or text is None or entry.get("by") != by or entry.get("owner") != owner or entry.get("preferred"):
            return None
        if entry["sha256"] != dt.sha256(text):
            return None
        if self.deliveries.files.get(row["id"], entry["file"]) is None:
            self.deliveries.files.put(row["id"], text, now=now, name=entry["file"])
        return Saved(dict(row), dict(entry), UNCHANGED, f"This save was already made as version {entry['number']}.")

    def save(self, delivery_id: str, *, replaces: int, text: str | None = None, image_key: Any = dt.KEEP, by: str, owner: str = dt.HUMAN,
             checks: Sequence[Mapping[str, Any]] = (), now: str | None = None, preferred_only: bool = False, posts: Sequence[Mapping[str, Any]] | None = None,
             released: Callable[[dict[str, Any]], Sequence[str]] | None = None, check: Callable[[str], None] | None = None) -> Saved:
        """Save the words (and the picture) as the next version, naming the version read. ``text`` None keeps the words (a change of picture only).

        A person's save marks the blocks it changed as theirs and pinned; a block that is in the version it replaces word for word keeps its flags wherever it moved. A machine's
        (``owner`` machine) is laid over the pinned blocks, which come out unchanged. Refused as ``StaleVersion`` when the Delivery is not at ``replaces``, as ``Locked`` after the
        lock, and (for a machine) as ``NotEditable`` while an attempt is open; for a person an open attempt makes it a preferred version.

        ``released(row)`` names blocks that are pinned on the record but are nobody's words (a thread's seed, ``seed_blocks``): a machine's save is not laid over them. ``check(text)`` is
        called with the words that would be saved, after they are laid over what a person pinned, and refuses (raises) when they break a rule."""
        row_now = self.row(delivery_id)
        followed = (dt.head_entry(row_now) or {}).get("workingStory") if row_now.get("versions") else None
        if followed:
            raise NotEditable(f"{delivery_id} is rendered from the issue Story {followed}: its words are the Story's, so edit the Story (its blocks), not the Delivery.")

        def compose(row: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
            image = (head.get("imageKey") if head else row.get("imageKey")) if image_key is dt.KEEP else image_key
            given = head_text if text is None else text
            texts = dt.split_blocks(given)
            current_texts = dt.split_blocks(head_text)
            current = list(zip(current_texts, dt.flags_of(head, current_texts)))
            if owner == dt.HUMAN:
                if check is not None:
                    check(given)
                return Composed(texts, dt.person_flags(current, texts), image, text=given, posts=posts)
            free = set(released(row)) if released is not None else set()
            current = [(block, dt.MACHINE_FLAGS if block in free else flag) for block, flag in current]
            merged, flags = dt.merge_redraft(current, texts)
            if check is not None:
                check(dt.join_blocks(merged))
            if posts is not None:
                try:
                    thread.with_words(posts, dt.join_blocks(merged), row["id"])
                except thread.ThreadMismatch as changed:
                    raise NotEditable(f"{changed} A person's pinned words changed the shape of the thread, so the machine's redraft of it is not laid over theirs.") from changed
            return Composed(merged, flags, image, posts=posts)

        return self._write(delivery_id, replaces=replaces, by=by, owner=owner, compose=compose, note="saved" if owner == dt.HUMAN else "redrafted", checks=checks,
                           retry_of=text if owner == dt.HUMAN else None, now=now, preferred_only=preferred_only)

    def redraft(self, delivery_id: str, *, replaces: int, text: str, by: str, checks: Sequence[Mapping[str, Any]] = (), now: str | None = None,
                posts: Sequence[Mapping[str, Any]] | None = None) -> Saved:
        """A machine redraft. When the Delivery has moved on (a person saved a version, it locked, it is going out) the redraft is dropped, never saved over theirs: the person's
        version is newer, and nothing is written."""
        try:
            return self.save(delivery_id, replaces=replaces, text=text, by=by, owner=dt.MACHINE, checks=checks, now=now, posts=posts)
        except (StaleVersion, Locked, NotEditable) as refused:
            return Saved(self.row(delivery_id), None, DROPPED, f"Dropped: {refused}")

    # --- a thread as posts (PPY-6e1170) -------------------------------------------------------------------------------------------------------

    def thread_posts(self, row: Mapping[str, Any], version: int | None = None) -> list[thread.Post]:
        """The posts of one version of a thread (the newest by default): structured, or an older thread's words with its recorded plan. Refused in words when the Delivery is no thread."""
        number = int(version) if version is not None else int(row["version"])
        entry = dt.entry_of(row, number)
        if entry is None:
            raise NoSuchBlock(f"{row['id']} has no version {number}.")
        if not entry.get(thread.POSTS) and thread.plan_of(row) is None:
            raise RecordError(f"{row['id']} is a single post, not a thread: its words are saved with papyrus announcements save-revision.")
        return thread.posts_in(row, entry, self.text_of_version(row, number))

    def is_unsent_single_post(self, row: Mapping[str, Any]) -> bool:
        """An X Delivery whose newest words are one post and that has not gone: a thread saved over it makes it a thread."""
        newest = dt.head_entry(row)
        newest_is_single_post = newest is not None and not newest.get(thread.POSTS) and thread.plan_of(row) is None
        return row.get("channel") == "x" and newest_is_single_post and row.get("state") in EDITABLE_STATES

    def carried_link(self, row: Mapping[str, Any]) -> str | None:
        """The Story link the thread of this Delivery carries in its last post. None for an unsent single post, which becomes a thread when a thread is saved over it; a Delivery that is no thread and
        has gone is refused in words."""
        if self.is_unsent_single_post(row):
            return None
        return thread.canonical_link(self.thread_posts(row))

    def relink_thread(self, delivery_id: str, *, replaces: int, link: str, by: str, now: str | None = None) -> Saved:
        """Save the thread as the next version with the Story's link in its last post replaced by ``link``, as a machine's change. Every other word, picture and pin stays as it was: the link is the
        Story's address, not anyone's words, so a pinned link post keeps its pin and only its address changes."""
        def compose(row: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
            posts = thread.posts_in(row, head, head_text)
            carried = thread.canonical_link(posts)
            if carried is None:
                raise RecordError(f"{row['id']} has no Story link in its last post to replace.")
            relinked = [*posts[:-1], replace(posts[-1], text=posts[-1].text.replace(carried, link))]
            text = thread.words_of(relinked)
            texts = dt.split_blocks(text)
            return Composed(texts, dt.flags_of(head, texts), head.get("imageKey") if head else row.get("imageKey"), text=text, posts=thread.structure_of(relinked))

        return self._write(delivery_id, replaces=replaces, by=by, owner=dt.MACHINE, compose=compose, note="relinked to the Story's canonical address", now=now)

    def seed_blocks(self, row: Mapping[str, Any]) -> list[str]:
        """The blocks of a thread's seed: the one post threads create writes when no posts are given (the Story's link alone, version 1). It is nobody's words, so it is never a person's pin,
        though a thread started before PPY-002ba6 recorded it as one; an agent's save replaces it."""
        first = dt.entry_of(row, 1)
        posts = (first or {}).get(thread.POSTS) or []
        if len(posts) != 1 or posts[0].get("kind") != thread.LINK_POST or posts[0].get("picture"):
            return []
        return dt.split_blocks(self.text_of_version(row, 1))

    def save_thread(self, delivery_id: str, *, replaces: int, posts: Any, available: Sequence[thread.Illustration], by: str, owner: str = dt.HUMAN,
                    now: str | None = None, link: str | None = None) -> Saved:
        """Save the whole thread as the next version. ``posts`` is the list as a person or an agent gives it (``thread.parse_posts``); it is refused with every problem, and nothing is saved,
        unless the thread that would be saved meets every rule (``thread.validate``): the Story's link (``link``, its published canonical URL; the link the thread carries when None) once and
        only in the last post, each picture one of ``available`` (the Story's illustrations) with alt text and used once, each post within X's weight, and at least two posts. Adding,
        removing and reordering posts and attaching, replacing or removing a picture are all saves. The words are derived from the posts; a save names the version it replaces and follows
        every rule of an ordinary save (the lock, an open attempt, a stale version), refused in words, never dropped.

        An agent's save (``owner`` machine) replaces what an agent or threads create wrote and keeps a person's pinned posts word for word; the thread that comes out is the one checked, so a
        pinned post that breaks a rule, or that does not fit the posts given, refuses the save and names the post for a person to change."""
        row = self.row(delivery_id)
        self._mode(row, replaces, owner, False)   # a Delivery that cannot be edited, or has moved on, says so before the thread is looked at
        expected = link if link is not None else self.carried_link(row)
        if expected is None and self.is_unsent_single_post(row):
            raise RecordError(f"The Story's address is not known here, so the link of the thread over the single post {row['id']} cannot be checked; nothing was saved.")
        checked = thread.validate(thread.parse_posts(posts, available), link=expected, available=available)
        structure = thread.structure_of(checked)

        def check(text: str) -> None:
            try:
                laid = thread.with_words(structure, text, row["id"])
            except thread.ThreadMismatch as changed:
                raise thread.ThreadRefused([f"A person pinned words in {row['id']} that are not in the posts you gave, and they are kept word for word, so the thread would not be the one you "
                                            f"wrote ({changed}); ask a person to change or unpin them (pins update)"]) from changed
            thread.validate(laid, link=expected, available=available)

        return self.save(delivery_id, replaces=replaces, text=thread.words_of(checked), by=by, owner=owner, posts=structure, now=now, released=self.seed_blocks, check=check)

    def change_pinned(self, delivery_id: str, *, replaces: int, block: int, by: str, text: str | None = None, unpin: bool = False, now: str | None = None) -> Saved:
        """A person changes the words of a pinned block, or unpins it, as the next version. A block that is not pinned is edited with an ordinary save."""
        if text is None and not unpin:
            raise RecordError("Name what to change in the pinned block: its new words, or to unpin it.")
        if text is not None and dt.split_blocks(text) != [text.strip()]:
            raise RecordError("A block is one paragraph: the new words of a block have no blank line in them.")

        def compose(row: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
            texts = dt.split_blocks(head_text)
            flags = dt.flags_of(head, texts)
            if not 1 <= block <= len(texts):
                raise NoSuchBlock(f"{row['id']} version {row['version']} has {len(texts)} block{'s' if len(texts) != 1 else ''}; there is no block {block}.")
            if not flags[block - 1].pinned:
                raise NotPinned(f"Block {block} of {row['id']} is not pinned, so it is edited with an ordinary save.")
            if text is not None:
                texts[block - 1] = text.strip()
            flags[block - 1] = dt.Flags(dt.HUMAN, not unpin)
            return Composed(texts, flags, head.get("imageKey") if head else None)

        return self._write(delivery_id, replaces=replaces, by=by, owner=dt.HUMAN, compose=compose, note="unpinned a block" if unpin and text is None else "changed a pinned block", now=now)

    # --- candidates ---------------------------------------------------------------------------------------------------------------------------

    @staticmethod
    def _candidate(row: Mapping[str, Any], candidate_id: str) -> dict[str, Any]:
        found = next((c for c in dt.candidates_of(row) if c["id"] == candidate_id), None)
        if found is None:
            raise NoSuchCandidate(f"{row['id']} has no candidate {candidate_id}.")
        return found

    def add_candidate(self, delivery_id: str, *, text: str | None = None, image_key: str | None = None, by: str, owner: str, now: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        """Keep another text or picture beside the draft. It changes nothing that goes out, so the lock does not refuse it; a Delivery that has not gone is all it needs."""
        if not (text and text.strip()) and not image_key:
            raise RecordError("A candidate is a text or a picture.")
        now = now or now_iso()
        while True:
            row = self.row(delivery_id)
            if row.get("state") not in LIVE_STATES or row.get("supersededBy"):
                raise NotEditable(f"{row['id']} is {row.get('state')}; a candidate is kept beside a Delivery that has not gone.")
            existing = dt.candidates_of(row)
            number = max((int(c["number"]) for c in existing), default=0) + 1
            name = dt.candidate_file(number)
            texts = dt.split_blocks(text or "")
            flags = [dt.HUMAN_FLAGS if owner == dt.HUMAN else dt.MACHINE_FLAGS] * len(texts)
            described = self.deliveries.files.describe(row["id"], text, name) if text and text.strip() else None
            candidate = {"id": name, "number": number, "file": name, "key": described["key"] if described else None, "sha256": described["sha256"] if described else None,
                         "imageKey": image_key, "by": by, "owner": owner, "at": now, "forVersion": int(row["version"]), "state": dt.OPEN, "blocks": dt.block_records(texts, flags)}
            try:
                written = self.deliveries._change(row, {"candidates": [*existing, candidate]}, by=by, note=f"candidate {name} added", now=now)
            except Conflict:
                continue
            if described:
                self.deliveries.files.put(row["id"], text, now=now, name=name)
            return written, candidate

    def choose_candidate(self, delivery_id: str, candidate_id: str, *, replaces: int, by: str, owner: str = dt.HUMAN, now: str | None = None) -> Saved:
        """Choose one candidate: a new version with its words and its picture (the current ones where it has none). The others are kept. A machine's choice is laid over the
        pinned blocks like any machine save."""
        def compose(row: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
            found = self._candidate(row, candidate_id)
            words = self.deliveries.files.get(row["id"], found["file"]) if found.get("key") else None
            if found.get("key") and words is None:
                raise RecordError(f"The words of candidate {candidate_id} of {row['id']} are missing from S3.")
            given = words if words is not None else head_text
            texts = dt.split_blocks(given)
            flags = dt.flags_of(found, texts) if words is not None else dt.flags_of(head, texts)
            image = found["imageKey"] if found.get("imageKey") else (head.get("imageKey") if head else None)
            if owner == dt.MACHINE:
                current_texts = dt.split_blocks(head_text)
                texts, flags = dt.merge_redraft(list(zip(current_texts, dt.flags_of(head, current_texts))), texts)
                given = None
            states = [{**c, "state": dt.CHOSEN, "chosenAs": number} if c["id"] == candidate_id else {**c, "state": dt.KEPT} for c in dt.candidates_of(row)]
            return Composed(texts, flags, image, text=given, row_changes={"candidates": states}, entry_extra={"chosenFrom": candidate_id}, force=True)

        return self._write(delivery_id, replaces=replaces, by=by, owner=owner, compose=compose, note=f"chose candidate {candidate_id}", now=now)
