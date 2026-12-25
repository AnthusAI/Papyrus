"""What switching a weekly list from the Delivery to an issue Story would do now (PPY-2c29e5): a dry run that reads and writes nothing.

A list whose ``workingDocument`` is ``delivery`` keeps the period's issue as the Delivery's own words. Switching it to ``story`` makes the issue a Story on the board; the first run after the
switch **adopts** the period's Delivery if one exists (``issue_story.adopt``): the Story starts with its words, its owners, its pins and its removal records, so nothing a person wrote or
removed is lost, and from then on the email is rendered from the Story. This check says what that would produce for the current period, and what stops it, before anyone saves the setting.
It is the same on the command line and in the MCP tools (``announcements_lists_switch_check``).

Blockers stop the switch: a list that is not weekly, an issue type that is not a Story type, settings that fail the list's own checks, an issue that is sending or sent for this period (switch after
it went), a Delivery that follows a Story already. Notes say what the switch carries or changes and need no decision.
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any, Mapping

from papyrus_content.announcements import delivery_text as dt
from papyrus_content.announcements import issue_story, records
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries

from .announce import local_period, qualifies
from .period import next_period_start
from .periods import read_history, window_start
from .settings import ListSettingsError, validate_list

PUBLISHED = "published"


def _blocker(code: str, words: str) -> dict[str, str]:
    return {"code": code, "words": words}


def settings_blockers(entry: Mapping[str, Any], list_id: str, issue_type: str | None) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """The list as it would be saved with the Story as its working document, and what its own checks refuse."""
    proposed = {**copy.deepcopy(dict(entry)), "workingDocument": "story", "issueType": issue_type}
    try:
        return validate_list(list_id, proposed), []
    except ListSettingsError as error:
        return None, [_blocker("settings_refused", error.message)]


def delivery_facts(deliveries: Deliveries, row: Mapping[str, Any]) -> dict[str, Any]:
    """What the period's Delivery holds that the Story would adopt: its subject, its entries, the blocks a person wrote or pinned and who removed what."""
    head = dt.head_entry(row) if row.get("versions") else None
    blocks = dt.split_blocks(deliveries.text(row) or "")
    flags = dt.flags_of(head, blocks)
    people = [flag for flag in flags if flag.owner == dt.HUMAN]
    return {"id": row["id"], "state": row.get("state"), "version": int(row["version"]), "approvedVersion": row.get("approvedVersion"), "lockedAt": row.get("lockedAt"), "blocks": len(blocks),
            "entries": len((head or {}).get("stories") or {}), "personBlocks": len(people), "pinnedBlocks": sum(1 for flag in flags if flag.pinned),
            "removedByPeople": sum(1 for record in (head or {}).get("removed") or [] if record.get("kind") == "excluded"), "followsAStory": issue_story.working_story_of(row)}


def candidates(client: Any, entry: Mapping[str, Any], since: str | None, issue_types: set[str]) -> tuple[list[str], dict[str, str]]:
    """The Stories the inserter would offer this issue and those the list's rule refuses, with why: the published head rows newest first, read until one not updated since the list's last
    sent issue (``assembler.qualified_stories`` reads the same way), each as it is now."""
    from .story_wake import read_candidate

    bound = records.utc(since) if since else None
    offered: list[str] = []
    refused: dict[str, str] = {}
    for row in client.iterate_newest_first("itemsByHeadStageForRating", PUBLISHED):
        if bound is not None and (records.utc(row.get("updatedAt")) or "") <= bound:
            break
        lineage = str(row.get("lineageId") or row["id"])
        candidate = read_candidate(client, lineage, issue_types)
        if candidate is None or candidate.translation:
            continue
        passed, why = qualifies(entry, candidate)
        (offered.append(lineage) if passed else refused.__setitem__(lineage, why))
    return offered, refused


def switch_check(client: Any, state: Any, list_id: str, issue_type: str | None, now: str, deliveries: Deliveries | None = None) -> dict[str, Any]:
    """The dry run. ``state`` is the site's list settings (``ListState``); ``deliveries`` is the site's Deliveries (their words are read through the attachments by default)."""
    lists = state.document["lists"]
    if list_id not in lists:
        raise ListSettingsError("invalid_input", f"{list_id} is not a list of this site.")
    entry = lists[list_id]
    blockers: list[dict[str, str]] = []
    notes: list[str] = []
    if entry.get("workingDocument") == "story":
        notes.append("This list already uses an issue Story: nothing to switch.")
    if entry["cadence"] != "weekly":
        blockers.append(_blocker("not_weekly", "Only a weekly list can use an issue Story: it is published to the archive, and only a weekly issue has an archive page."))
    if not issue_type:
        blockers.append(_blocker("issue_type_needed", "Name the Story type of the issue Story (issueType): a lowercase name such as roundup_issue that the site's Story types hold."))
    proposed, refused_settings = settings_blockers(entry, list_id, issue_type)
    blockers += [b for b in refused_settings if not (not issue_type and b["code"] == "settings_refused")]
    result: dict[str, Any] = {"list": list_id, "version": state.version, "issueType": issue_type, "ok": False, "blockers": blockers, "notes": notes, "period": None, "issue": None, "delivery": None,
                              "adopts": None, "inserter": None}
    if entry["cadence"] not in ("weekly", "daily"):
        return result
    moment = datetime.fromisoformat(records.utc(now).replace("Z", "+00:00"))
    send_at = records.utc(next_period_start(entry, moment))
    key = records.roundup_key(list_id, local_period(entry, send_at))
    deliveries = deliveries or Deliveries(client)
    announcements = Announcements(client, deliveries)
    result["period"] = {"key": key, "sendsAt": send_at, "lineage": issue_story.issue_lineage(key)}
    announcement = announcements.by_dedupe_key(key)
    row = None
    if announcement is not None:
        found = [row for row in deliveries.live_for_announcement(announcement["id"]) if row["channel"] == records.EMAIL]
        row = found[0] if found else None
    result["issue"] = {"announcement": announcement["id"] if announcement else None, "story": bool(client.list_by_index("itemsByLineageAndVersion", issue_story.issue_lineage(key)))}
    if row is not None:
        facts = delivery_facts(deliveries, row)
        result["delivery"] = facts
        if facts["followsAStory"]:
            blockers.append(_blocker("already_a_story", "This period's Delivery is already rendered from an issue Story."))
        if row.get("state") in (records.SENDING, records.SENT):
            blockers.append(_blocker("issue_went", f"This period's issue is {row['state']}: switch after it has gone, so the next period starts as a Story."))
        elif facts["blocks"]:
            result["adopts"] = {"words": f"The Story starts with the Delivery's {facts['blocks']} blocks, {facts['entries']} entries, {facts['personBlocks']} written or pinned by people and "
                                         f"{facts['removedByPeople']} removals by people; each keeps its owner and pin.", **{name: facts[name] for name in ("blocks", "entries", "personBlocks", "pinnedBlocks", "removedByPeople")}}
            if facts["approvedVersion"] is not None:
                notes.append("An admin approved this Delivery. The switch makes the Story's first version from it and takes the approval back: approve the Story again.")
    else:
        notes.append("There is no Delivery for this period yet: the first run after the switch makes the issue Story, its Announcement and its draft, and fills the Story.")
    types = {item["issueType"] for item in lists.values() if item.get("issueType")} | ({issue_type} if issue_type else set())
    since = window_start(entry, read_history(deliveries, str(getattr(client, "tenant_id", "") or ""), list_id), moment)   # the window starts at the list's last sent issue, or one of its own periods back
    offered, refused = candidates(client, entry, since, types) if proposed is not None else ([], {})
    result["inserter"] = {"wouldOffer": offered, "refused": refused, "words": f"{len(offered)} Stories would be offered to the issue; {len(refused)} the list's rule refuses."}
    result["ok"] = not blockers and proposed is not None and entry.get("workingDocument") != "story"
    return result
