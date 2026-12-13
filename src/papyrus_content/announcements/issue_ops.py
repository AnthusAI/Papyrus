"""The operations on an issue Story: what an editor, an admin or an agent does to a weekly issue that is a Story (PPY-2c29e5, PPY-4108ef, PPY-849bf1).

``show`` reads the issue: the entries with their owner and pin, what the inserter left out and why, what a person removed (with who, when and why, and a restore), where the issue stands
(draft or approved for its time), and why it last returned to draft. ``remove`` (a one-line reason is required), ``restore``, ``rewrite`` and ``approve`` change it. Each change is one new
Story version naming the version the caller read (``replaces``), so a stale caller is told who replaced it. The operations are rows of the one operation table, so the console, the
command line and the MCP tools are the same call, and the one gate decides what an agent may do: it may remove, restore and rewrite an entry it may change, never one a person pinned (it
posts a suggestion in the Story's conversation instead), and never approve.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from papyrus_content.images.handlers import Caller, ImageOperationError, Outcome

from . import delivery_text as dt
from . import issue_story
from .assembly import Assembly, AssemblyRefused, UNDER_FLOOR
from .delivery_versions import StaleVersion
from .records import RecordError

KIND_OF_REASON = ((UNDER_FLOOR, "below_floor"), ("a duplicate of", "duplicate"))


def _publication(client: Any) -> str:
    from papyrus_content.editorial_context import hosted_publication

    try:
        return hosted_publication(client)["key"]
    except ValueError as error:
        raise ImageOperationError("service_unavailable", str(error)) from error


def _kind(reason: str) -> str:
    return next((kind for start, kind in KIND_OF_REASON if reason.startswith(start) or start in reason), "other")


def _title(block: str, story: str) -> str:
    import re

    found = re.match(r"\[([^\]]+)\]", block)
    return found.group(1) if found else story


def view(client: Any, deliveries: Any, documents: Any, lineage: str, now: str) -> dict[str, Any]:
    """The issue as the panel and the commands show it. Reads the Story's own version log and the issue's Delivery (found from the Story's once-only key)."""
    from papyrus_content import story_reporting as sr

    row = documents.row(lineage)
    head = dt.head_entry(row) or {}
    blocks = dt.split_blocks(row["_body"])
    flags = dt.flags_of(head, blocks)
    entries = []
    for url, story in (head.get("stories") or {}).items():
        index = next((i for i, block in enumerate(blocks) if url in block), None)
        if index is not None:
            entries.append({"story": story, "title": _title(blocks[index], story), "url": url, "blurb": blocks[index], "owner": flags[index].owner, "pinned": flags[index].pinned, "block": index + 1})
    entries.sort(key=lambda entry: entry["block"])
    removed = Assembly(versions=documents).removed(lineage)
    left_out = [{"story": record["story"], "title": record["story"], "kind": record["kind"] if record["kind"] in ("excluded", "below_floor", "retired") else "other", "reason": record["reason"],
                 "by": record["by"], "at": record["at"]}
                for record in _latest(removed) if record["kind"] != "restored"]
    held = {entry["story"] for entry in entries} | {item["story"] for item in left_out}
    left_out += [{"story": story, "title": story, "kind": _kind(reason), "reason": reason} for story, reason in (head.get("leftOut") or {}).items() if story not in held]
    key = sr.current_story_version(client, lineage)
    issue_key = (issue_story._json(key.get("metadata")).get("issueKey")) if key else None
    delivery = _delivery(deliveries, issue_key)
    approved_row = bool(delivery and issue_story.paused(deliveries, delivery))
    # An approval names a Story version: when the Story has moved on since, the issue is a draft again (the next run or the lock time takes the approval back, ``issue_story.sync``).
    approved = approved_row and issue_story._story_version_of(delivery, int(delivery["approvedVersion"])) == int(row["version"])
    note = "Edited after approval: approve again. The inserter has resumed." if approved_row and not approved else None
    return {"issue": lineage, "key": issue_key, "title": row["_title"], "version": int(row["version"]), "status": "approved" if approved else "draft",
            "approvedBy": delivery.get("approvedBy") if approved else None, "sendsAt": (delivery or {}).get("releaseAt"), "inserter": "paused" if approved else "running",
            "entries": entries, "leftOut": left_out, "note": note}


def _latest(removed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The newest record about each Story, in order: a removal a restore lifted is not shown as a removal."""
    newest: dict[str, dict[str, Any]] = {}
    for record in removed:
        newest[record["story"]] = record
    return list(newest.values())


def _delivery(deliveries: Any, issue_key: str | None) -> dict[str, Any] | None:
    from .decisions import Announcements
    from .records import EMAIL

    if not issue_key:
        return None
    announcement = Announcements(deliveries.client, deliveries).by_dedupe_key(issue_key)
    if announcement is None:
        return None
    found = [row for row in deliveries.live_for_announcement(announcement["id"]) if row["channel"] == EMAIL]
    return found[0] if found else None


def _refused(error: Exception) -> ImageOperationError:
    if isinstance(error, StaleVersion):
        return ImageOperationError("stale_version", str(error), details={"head": error.head, "replacedBy": error.replaced_by})
    if isinstance(error, (AssemblyRefused, RecordError)):
        return ImageOperationError("constraint_conflict", str(error))
    raise error


def _services(client: Any, persist: Callable[..., None]):
    from .deliveries import Deliveries

    documents = issue_story.StoryVersions(client, persist)
    return Deliveries(client, documents=documents), documents


def _by(caller: Caller) -> str:
    return caller.subject or "papyrus-cli"


def handlers(persist_for: Callable[[Any], Callable[..., None]], files: Any = None) -> dict[str, Callable[..., Outcome]]:
    """The operations over the function's own client. ``persist_for(client)`` is the atomic write of an issue Story's next version: in the door and the runner it is ``issue_story_door.through_graphql`` (the site's ``issueStorySave`` mutation: the one write path)."""
    def run(function: Callable[..., Any]):
        def handler(client: Any, arguments: Mapping[str, Any], caller: Caller, policy: Any = None, files_: Any = None, now: str | None = None, timers_: Any = None) -> Outcome:
            from .records import now_iso

            deliveries, documents = _services(client, persist_for(client))
            if files is not None:
                deliveries.files = files
            moment = now or now_iso()
            try:
                function(client, deliveries, documents, arguments, caller, moment)
                return Outcome(view(client, deliveries, documents, arguments["issue"], moment), _publication(client))
            except (AssemblyRefused, RecordError, StaleVersion) as refused:
                raise _refused(refused) from refused
        return handler

    def show(client, deliveries, documents, arguments, caller, now):
        documents.row(arguments["issue"])   # not found raises RecordError

    def remove(client, deliveries, documents, arguments, caller, now):
        Assembly(versions=documents).drop(arguments["issue"], arguments["story"], replaces=int(arguments["replaces"]), by=_by(caller), reason=str(arguments.get("reason") or ""), now=now)

    def restore(client, deliveries, documents, arguments, caller, now):
        Assembly(versions=documents).restore(arguments["issue"], arguments["story"], replaces=int(arguments["replaces"]), by=_by(caller), now=now)

    def rewrite(client, deliveries, documents, arguments, caller, now):
        assembly = Assembly(versions=documents)
        slot = next((slot for slot in assembly.slots(arguments["issue"]) if slot["story"] == arguments["story"]), None)
        if slot is None:
            raise AssemblyRefused(f"{arguments['story']} is not in this issue.")
        if caller.kind == "agent" and slot["owner"] == dt.HUMAN:
            raise AssemblyRefused("A person wrote or pinned this entry, so an agent does not change it: post a suggestion in the Story's conversation instead.")
        assembly.rewrite(arguments["issue"], arguments["story"], str(arguments["blurb"]), replaces=int(arguments["replaces"]), by=_by(caller), url=slot["url"], now=now)

    def approve(client, deliveries, documents, arguments, caller, now):
        if caller.kind != "person":
            raise ImageOperationError("human_required", "An admin approves an issue for its time; an agent cannot.")
        from papyrus_content import story_reporting as sr

        key = issue_story._json(sr.current_story_version(client, arguments["issue"]).get("metadata")).get("issueKey")
        delivery = _delivery(deliveries, key)
        if delivery is None:
            raise AssemblyRefused("This issue has no email Delivery to approve yet.")
        issue_story.approve(deliveries, documents, delivery["id"], by=_by(caller), now=now)

    return {"announcements_issue_show": run(show), "announcements_issue_remove": run(remove), "announcements_issue_restore": run(restore), "announcements_issue_rewrite": run(rewrite),
            "announcements_issue_approve": run(approve)}
