"""The issue Story: a list's working document when its ``workingDocument`` is ``story`` (PPY-2c29e5, PPY-4108ef).

A weekly issue is a Story on the board all period. Its body is the blocks of the issue (the same blocks, owners and pins as a Delivery's words, ``delivery_text``) and its title is the
email's subject. Nothing here is a second copy of the words: ``Assembly`` reads and writes the Story's versions through ``StoryVersions`` exactly as it does a Delivery's, and the email
Delivery is **rendered** from the approved Story version at its lock time (``sync``), so the two cannot drift.

**One store, the Story's own version log.** Every save is a new Story version (``story_reporting.save_story_version``) that names the version it started from (``expected_current_id``,
with the atomic write that checks it): two writers against one version leave one winner and the loser is told (``StaleVersion``), reloads and re-applies only its own block change. The owners
and pins of the blocks, the Stories in the slots and the records of Stories taken out ride in the version's metadata under ``issue``, small facts and no words. A version saved any other way
(a person in the Story editor) has no ``issue`` record for its own number, so it is read as a person's save: the blocks it changed are theirs and pinned, the others keep what they were,
and a block they deleted is found as removed by them (``assembly._noticed``).

**One Story per period, found by its key.** The issue's id is made from the once-only key ``roundup:<list>:<period>`` (``issue_lineage``), so the same key finds the same Story and a retry of
the assembler makes no second one; the first row is a conditional create.

**The email follows the Story.** The Delivery's first version carries ``workingStory`` (the Story's lineage) and each version ``storyVersion`` (the Story version it renders). ``sync`` writes
the Delivery a new version when the Story's newest version renders differently, and when the Story moved on after a person approved, the approval is taken back first (an edit after approval
returns the issue to draft). An issue with no entries cannot be approved. After the send the Story is published (``publish_sent``), which replaces the plugin's ``archive_item``.
"""
from __future__ import annotations

import json
from dataclasses import replace
from typing import Any, Callable, Mapping, Sequence

from .. import story_reporting as sr
from ..ids import safe_id
from . import delivery_text as dt
from .deliveries import Conflict, Deliveries
from .delivery_versions import SAVED, UNCHANGED, Composed, Saved, StaleVersion
from .records import DRAFTED, EMAIL, LIVE_STATES, READY, RecordError, now_iso, utc

#: What a Delivery's version log keeps beside its words when the Delivery is rendered from an issue Story.
WORKING_STORY, STORY_VERSION = "workingStory", "storyVersion"
ISSUE = "issue"   # the key of a Story version's metadata that holds the issue's block flags, slots and removals
CREATED_STAGE = "reporting"
EDITED_AFTER_APPROVAL = "edited after approval; approve again"
EMPTY_ISSUE = "An issue with no entries cannot be approved: nothing qualified yet. It is sent only once a person or the inserter has put something in it."


def issue_lineage(key: str) -> str:
    """The lineage of the issue Story of the once-only key ``roundup:<list>:<period>``: the same key is the same Story."""
    return "content-item-" + safe_id(key)


def _json(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        return json.loads(value or "{}")
    return dict(value or {})


def render(title: str, body: str) -> str:
    """The email's words from one version of the issue Story: its title is the subject and its blocks the body."""
    from papyrus_content.newsletter.issue_records import join_words

    return join_words(title, body)


class StoryVersions:
    """The versions of issue Stories in the interface ``Assembly`` uses of a Delivery's versions: ``row``, ``text`` and the conditional ``_write``.

    ``persist(lineage, expected_id, record, expected_updated_at)`` is the atomic write of ``save_story_version``. The runner has no table of its own: its persist is ``issue_story_door.through_door``, which asks the
    site's content-actions function (records door, ``issueStorySave``), the one that holds the tables and the grants. It must raise
    ``ValueError("stale_version...")`` when the current version is not the expected one or has changed since it was read."""

    keeps_words = True   # an issue Story is a Story: its version rows hold words, so a removal records the entry's words and a restore brings them back

    def __init__(self, client: Any, persist: Callable[[str, str, dict[str, Any], str], None]):
        self.client = client
        self.persist = persist

    # --- reads ------------------------------------------------------------------------------------------------------------------------------

    def _entries(self, versions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """The version log of the Story, oldest first, in the shape of a Delivery's: who, when, owner, the flags of each block, the slots and the removals."""
        entries: list[dict[str, Any]] = []
        texts: list[str] = []
        flags: list[dt.Flags] = []
        stories: dict[str, str] = {}
        removed: list[dict[str, Any]] = []
        left_out: dict[str, str] = {}
        previous: int | None = None
        for row in versions:
            number = int(row.get("versionNumber") or 1)
            blocks = dt.split_blocks(row.get("bodyMarkus") or "")
            recorded = _json(row.get("metadata")).get(ISSUE) or {}
            if recorded.get("version") == number:
                owner = str(recorded["owner"])
                flags = [dt.Flags(str(b["owner"]), bool(b["pinned"])) for b in recorded["blocks"]]
                stories, removed = dict(recorded.get("stories") or {}), [dict(record) for record in recorded.get("removed") or []]
                left_out = dict(recorded.get("leftOut") or {})
            else:
                owner = dt.HUMAN   # saved outside the store, by a person in the Story editor: what they changed is theirs
                flags = dt.person_flags(list(zip(texts, flags)), blocks) if previous is not None else [dt.HUMAN_FLAGS] * len(blocks)
            texts = blocks
            entries.append({"number": number, "id": row["id"], "by": row.get("versionCreatedBy") or "unknown", "owner": owner, "at": row.get("versionCreatedAt"), "replaces": previous,
                            "blocks": dt.block_records(texts, flags), "stories": dict(stories), "removed": [dict(record) for record in removed], "leftOut": dict(left_out), "reason": row.get("changeReason")})
            previous = number
        return entries

    def row(self, lineage: str) -> dict[str, Any]:
        """The issue as ``Assembly`` reads a Delivery: its newest version, the log of versions, and its words under ``_body``."""
        versions = sr.story_versions(self.client, lineage)
        working = sr.working_rows(versions)
        if not working:
            raise RecordError(f"There is no issue Story {lineage}.")
        head = working[0]
        ordered = sorted(versions, key=lambda row: int(row.get("versionNumber") or 0))
        return {"id": lineage, "version": int(head.get("versionNumber") or 1), "versions": self._entries(ordered), "state": DRAFTED, "approvedVersion": None, "lockedAt": None,
                "_body": head.get("bodyMarkus") or "", "_head": head["id"], "_updated_at": head.get("updatedAt") or "", "_title": head.get("title") or "", "_front": _json(head.get("metadata")).get("frontMatterYaml")}

    def text(self, row: Mapping[str, Any]) -> str:
        return str(row.get("_body") or "")

    # --- the conditional write ----------------------------------------------------------------------------------------------------------------

    def _write(self, lineage: str, *, replaces: int, by: str, owner: str, compose: Callable[..., Composed], note: str, checks: Sequence[Mapping[str, Any]] = (),
               retry_of: str | None = None, now: str | None = None, preferred_only: bool = False) -> Saved:
        """Save the next version of the issue Story, naming the version it replaces (a stale one is refused with who replaced it) and applying only this writer's change to the version
        that is there. The same contract as ``Versions._write``."""
        now = now or now_iso()
        while True:
            row = self.row(lineage)
            head_number = int(row["version"])
            if int(replaces) != head_number:
                if int(replaces) > head_number:
                    raise RecordError(f"{lineage} is at version {head_number}; there is no version {replaces} to replace.")
                raise StaleVersion(lineage, int(replaces), head_number, dt.replacing(row, int(replaces)))
            head = dt.head_entry(row)
            made = compose(row, head, row["_body"], head_number + 1)
            made = replace(made, entry_extra={**{name: head[name] for name in dt.ASSEMBLY_FACTS if head and name in head}, **made.entry_extra})
            text = dt.join_blocks(made.texts)
            front = made.row_changes.get("frontMatterYaml", row["_front"])   # an adoption names the issue's subject as the Story's title
            blocks = dt.split_blocks(text)
            flags = list(made.flags)
            if not made.force and blocks == dt.split_blocks(row["_body"]) and flags == dt.flags_of(head, blocks):
                return Saved(row, None, UNCHANGED, "Nothing changed: these are the words of the version you read.")
            number = head_number + 1
            record = {"version": number, "owner": owner, "blocks": dt.block_records(blocks, flags), "stories": dict(made.entry_extra.get("stories") or {}),
                      "removed": [dict(item) for item in made.entry_extra.get("removed") or []], "leftOut": dict(made.entry_extra.get("leftOut") or {})}
            try:
                sr.save_story_version(self.client, lineage, front_matter_yaml=front, body_markus=text, actor=by, change_reason=f"{note}: version {number}", now=now,
                                      metadata_updates={ISSUE: record}, expected_current_id=row["_head"],
                                      atomic_persist=lambda lineage_id, current, following: self.persist(lineage_id, current, following, row["_updated_at"]))
            except ValueError as stale:
                if str(stale).startswith("stale_version"):
                    continue   # the Story moved between the read and the write: read it again, and the check above says who replaced the version
                raise
            written = self.row(lineage)
            return Saved(written, dt.head_entry(written), SAVED)


# --- the issue Story of a period --------------------------------------------------------------------------------------------------------------


def ensure_story(client: Any, key: str, *, title: str, section: str | None, issue_type: str, by: str, now: str) -> tuple[str, bool]:
    """The issue Story of ``key`` and whether this call made it. One per period: the id is the key's, the first row is a conditional create (a retry finds it), and it is made as a
    draft of the list's issue type. No words yet: the inserter and the editors write them."""
    from ..content_item_lifecycle import build_new_content_item_version
    from ..story_types import require_story_type

    lineage = issue_lineage(key)
    if sr.story_versions(client, lineage):
        return lineage, False
    require_story_type(issue_type, "The issue Story type")
    item = build_new_content_item_version(lineage_id=lineage, title=title, summary=None, section_key=None, stage=CREATED_STAGE, actor_label=by, now=now, item_type=issue_type)
    slug = safe_id(key.split(":", 2)[-1])
    item = {**item, "slug": slug, "section": section, "sectionStatus": f"{section or ''}#draft", "bodyMarkus": "", "stage": CREATED_STAGE}
    item = sr.with_claimed_public_id(client, item, now)
    metadata = _json(item.get("metadata"))
    metadata["frontMatterYaml"] = f"title: {json.dumps(title)}\n"
    metadata["issueKey"] = key   # the once-only key: from the Story to its Announcement and Delivery
    item["metadata"] = sr.to_aws_json(metadata)
    try:
        client.create_record("Item", sr.compact_dict(item))
    except RuntimeError as exists:
        if "conditional" in str(exists).lower():
            return lineage, False   # another run made it between the check and the create
        raise
    return lineage, True


def entry_count(documents: StoryVersions, lineage: str) -> int:
    """How many entries (slots) the issue holds."""
    row = documents.row(lineage)
    head = dt.head_entry(row) or {}
    blocks = dt.split_blocks(row["_body"])
    return sum(1 for url in (head.get("stories") or {}) if any(url in block for block in blocks))


# --- the Delivery follows the Story -----------------------------------------------------------------------------------------------------------


def working_story_of(row: Mapping[str, Any]) -> str | None:
    """The issue Story a Delivery is rendered from, when it is: its version log names it. None for any other Delivery."""
    head = dt.head_entry(row) if row.get("versions") else None
    return (head or {}).get(WORKING_STORY)


def _story_version_of(row: Mapping[str, Any], number: int | None) -> int | None:
    entry = dt.entry_of(row, number) if number is not None else None
    return int(entry[STORY_VERSION]) if entry and entry.get(STORY_VERSION) is not None else None


def sync(deliveries: Deliveries, documents: StoryVersions, delivery_id: str, *, by: str, now: str | None = None, lineage: str | None = None) -> dict[str, Any]:
    """Make the email Delivery say what the issue Story says now (the lock-time render, and the first thing an approval does).

    A person's approval names a Story version. When the Story has moved on since (a person edited it after the approval, or the floor removed an entry), the approval is taken back first:
    the issue returns to draft and nothing goes until a person approves it again. Then, when the newest Story version renders differently from the Delivery's newest words, the Delivery gets
    them as its next version. Returns the Delivery as it stands. A Delivery that does not follow a Story, or has gone, is returned as it is."""
    from .delivery_versions import Versions

    now = now or now_iso()
    row = deliveries.get(delivery_id)
    lineage = lineage or (working_story_of(row) if row else None)   # a draft with no words yet has no log to name its Story: the caller says
    if row is None or lineage is None or row.get("state") not in (DRAFTED, READY) or row.get("lockedAt"):
        return row or {}
    story = documents.row(lineage)
    head_version = int(story["version"])
    approved = row.get("approvedVersion")
    if approved is not None and row.get("approvedBy") not in (None, "system") and _story_version_of(row, int(approved)) != head_version:
        row = deliveries.retract_approval(row, by=by, now=now)   # an edit after the approval: back to draft, approve again (the history says why)
    words = render(story["_title"], story["_body"])
    if row.get("textKey") and deliveries.text(row) == words and _story_version_of(row, int(row["version"])) == head_version:
        return row

    def compose(current: dict[str, Any], head: dict[str, Any] | None, head_text: str, number: int) -> Composed:
        blocks = dt.split_blocks(words)
        return Composed(blocks, [dt.MACHINE_FLAGS] * len(blocks), head.get("imageKey") if head else None, text=words, force=True,
                        entry_extra={WORKING_STORY: lineage, STORY_VERSION: head_version})

    saved = Versions(deliveries)._write(delivery_id, replaces=int(row["version"]), by=by, owner=dt.MACHINE, compose=compose, note="rendered from the issue Story", now=now)
    return saved.row


def approve(deliveries: Deliveries, documents: StoryVersions, delivery_id: str, *, by: str, now: str | None = None) -> dict[str, Any]:
    """An admin approves the issue as the Story reads now: the Delivery is rendered from the newest Story version and that version is approved. An issue with no entries is refused.
    The inserter is paused while it stands (``paused``); a later edit takes the approval back (``sync``)."""
    now = now or now_iso()
    row = deliveries.get(delivery_id)
    lineage = working_story_of(row) if row else None
    if row is None or lineage is None:
        raise RecordError(f"{delivery_id} is not rendered from an issue Story.")
    if entry_count(documents, lineage) == 0:
        raise RecordError(EMPTY_ISSUE)
    row = sync(deliveries, documents, delivery_id, by=by, now=now)
    if row.get("state") == DRAFTED:
        row = deliveries.mark_ready(row, by=by, now=now)
    return deliveries.approve(row, version=int(row["version"]), by=by, now=now)


def paused(deliveries: Deliveries, row: Mapping[str, Any]) -> bool:
    """Whether the inserter waits: the issue is approved for its time and unchanged. A Delivery that follows no Story is never paused."""
    approved = row.get("approvedVersion")
    return bool(approved is not None and row.get("approvedBy") not in (None, "system") and row.get("state") in LIVE_STATES and deliveries.is_approved(row))


def publish_sent(deliveries: Deliveries, row: Mapping[str, Any], *, by: str, now: str | None = None) -> str | None:
    """After the send: the issue Story is published to the archive (the web page of the issue), and the page's id is recorded on the Delivery as its result. Safe to call twice: a Story
    that is published already is left as it is. Returns the published Story's id, or None for a Delivery that follows no Story."""
    from ..publishing import publish_item

    lineage = working_story_of(row)
    if lineage is None or row.get("channel") != EMAIL:
        return None
    now = now or now_iso()
    client = deliveries.client
    current = sr.current_story_version(client, lineage)
    if current.get("stage") != "published":
        publish_item(client, current["id"], actor=by, now=now, approved_by=row.get("approvedBy") if row.get("approvedBy") != "system" else None)
        current = sr.current_story_version(client, lineage)
    return str(current["id"])


def record_sent_stories(deliveries: Deliveries, row: Mapping[str, Any], *, now: str | None = None) -> list[str]:
    """After an issue is sent: the Announcement ``announces`` each Story the issue carried (the existing relation, indexed both ways), so a later issue can tell a Story, or a twin of it, was
    already sent (``sent_twins``). One upsert per Story at the version looked at; safe to run twice. A Delivery that carries no slots makes none. Returns the Stories."""
    from . import links
    from .link_reads import StoryRef

    sendable = dt.sendable_entry(row) if row.get("versions") else None
    lineage_of_issue = (sendable or {}).get(WORKING_STORY)
    if lineage_of_issue:   # the Story's own log holds the slots, at the Story version the sent words were rendered from
        slots = (dt.entry_of(deliveries.documents.row(lineage_of_issue), int(sendable[STORY_VERSION])) or {}).get("stories") or {}
    else:
        slots = (sendable or {}).get("stories") or {}
    if not slots:
        return []   # an X post or any Delivery that is not an assembled issue carries no slots: nothing is read
    blocks = dt.split_blocks(deliveries.sent_text(row) or "")
    sent = [story for url, story in slots.items() if any(url in block for block in blocks)]
    now = now or now_iso()
    for lineage in sent:
        current = sr.current_story_version(deliveries.client, lineage)
        links.announces(deliveries.client, row["announcementId"], StoryRef(lineage, str(current["id"]), int(current.get("versionNumber") or 1)), now=now)
    return sent


def sent_twins(client: Any, announcements: Any, list_id: str, current_key: str, groups: Mapping[str, str]) -> dict[str, str]:
    """``{Story: a Story of its group that an earlier issue of this list sent}`` for the Stories in ``groups`` (``{Story: its Reference}``). From the Reference, the other Stories based on it
    (one indexed read), and for each the Announcements that announce it (one indexed read): an earlier issue of the list that announced one makes it the twin. Nothing is scanned."""
    from .link_reads import announcements_of_story
    from ..story_reporting import BASED_ON, stories_based_on_reference

    found: dict[str, str] = {}
    prefix = f"roundup:{list_id}:"
    warm = getattr(client, "warm_index", None)   # a run's read-ahead (``list_cadence.read_ahead``) fetches the partitions below 25 to a request, and not one request each
    if warm is not None:
        from .link_reads import BY_OBJECT, CURRENT
        from .records import STORY_KIND

        warm(BY_OBJECT, [f"reference#{reference}#{CURRENT}" for reference in groups.values()])
        warm(BY_OBJECT, [f"{STORY_KIND}#{link.get('storyLineageId')}#{CURRENT}" for reference in dict.fromkeys(groups.values()) for link in stories_based_on_reference(client, reference)
                         if link.get("role") == BASED_ON and link.get("storyLineageId")])
    for story, reference in groups.items():
        for link in stories_based_on_reference(client, reference):
            sibling = str(link.get("storyLineageId") or "")
            if link.get("role") != BASED_ON or not sibling or sibling == story:
                continue
            for announced in announcements_of_story(client, sibling):
                announcement = announcements.get(str(announced.get("subjectId")))
                if announcement and str(announcement.get("dedupeKey") or "").startswith(prefix) and announcement["dedupeKey"] != current_key and announcement.get("state") != "cancelled":
                    found[story] = sibling
                    break
            if story in found:
                break
    return found


def leave_the_next_issue(deliveries: Deliveries, row: Mapping[str, Any], sent: Sequence[str], *, by: str, now: str | None = None) -> None:
    """After an issue is sent: the Stories it carried leave the list's later issue. An issue nobody released is still open after its time, so the next one, already open, holds its Stories too;
    when a person releases the late one, no reader gets a Story twice. The account's Deliveries are read newest first and the read stops at the one that was sent. A person's pinned entry
    stays (``Assembly.fill``)."""
    from .assembly import Assembly

    for later in deliveries.for_account(EMAIL, str(row["accountId"])):
        if later["id"] == row["id"]:
            return
        if list(later.get("audience") or ()) != list(row.get("audience") or ()) or later.get("state") not in (DRAFTED, READY):
            continue
        lineage = working_story_of(later)
        assembly = Assembly(versions=deliveries.documents) if lineage else Assembly(deliveries)
        if assembly.fill(lineage or later["id"], [], by=by, already_sent=sent, now=now).wrote and lineage:
            sync(deliveries, deliveries.documents, later["id"], by=by, now=now)


def already_sent(client: Any, announcements: Any, list_id: str, current_key: str, stories: Sequence[str]) -> list[str]:
    """The Stories in ``stories`` that an earlier issue of this list sent: the issue's Announcement ``announces`` each Story it carried once it went (``record_sent_stories``), one indexed read
    for each Story. Nothing is scanned."""
    from .link_reads import BY_OBJECT, CURRENT, announcements_of_story
    from .records import STORY_KIND

    warm = getattr(client, "warm_index", None)
    if warm is not None:
        warm(BY_OBJECT, [f"{STORY_KIND}#{story}#{CURRENT}" for story in stories])
    prefix = f"roundup:{list_id}:"
    issues: dict[str, bool] = {}   # the Announcements asked about: one issue carries many Stories and is read once

    def earlier(announcement_id: str) -> bool:
        if announcement_id not in issues:
            row = announcements.get(announcement_id) or {}
            issues[announcement_id] = str(row.get("dedupeKey") or "").startswith(prefix) and row["dedupeKey"] != current_key and row.get("state") != "cancelled"
        return issues[announcement_id]

    return [story for story in stories if any(earlier(str(link.get("subjectId"))) for link in announcements_of_story(client, story))]


def adopt(deliveries: Deliveries, documents: StoryVersions, row: Mapping[str, Any], lineage: str, *, by: str, now: str) -> bool:
    """A list was switched to the Story while its period's issue already had a Delivery with words: the Story starts as that issue. Its subject is the Story's title and its blocks keep their
    owners and pins; the entries it holds and the removals people made come with it, so nothing a person wrote or removed is lost. Done once: a Story that holds words is left as it is. Returns
    whether it adopted. The Delivery then follows the Story (``sync``), which takes an approval of the old words back."""
    from papyrus_content.newsletter.issue_records import split_words

    story = documents.row(lineage)
    if dt.split_blocks(story["_body"]) or int(story["version"]) > 1:
        return False
    text = deliveries.text(row) or ""
    head = dt.head_entry(row) if row.get("versions") else None
    if not text.strip() or working_story_of(row) is not None:
        return False
    subject, _ = split_words(text, story["_title"])
    blocks = dt.split_blocks(text)
    flags = dt.flags_of(head, blocks)
    skip = 1 if blocks and blocks[0].startswith("# ") else 0
    texts, kept = blocks[skip:], flags[skip:]
    extra = {"stories": dict((head or {}).get("stories") or {}), "removed": [dict(record) for record in (head or {}).get("removed") or []], "leftOut": dict((head or {}).get("leftOut") or {})}

    def compose(current: dict[str, Any], entry: dict[str, Any] | None, entry_text: str, number: int) -> Composed:
        return Composed(texts, kept, None, entry_extra=extra, force=True, row_changes={"frontMatterYaml": f"title: {json.dumps(subject)}\n"})

    documents._write(lineage, replaces=int(story["version"]), by=by, owner=dt.MACHINE, compose=compose, note="adopted the Delivery's words", now=now)
    return True
