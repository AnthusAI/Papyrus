"""The operations on an issue Story: what an editor, an admin or an agent does to a weekly issue that is a Story (PPY-2c29e5, PPY-4108ef, PPY-849bf1).

``show`` reads the issue: the entries with their owner and pin, what the inserter left out and why, what a person removed (with who, when and why, and a restore), where the issue stands
(draft or approved for its time), and why it last returned to draft. ``remove`` (a one-line reason is required), ``restore``, ``rewrite`` and ``approve`` change it. Each change is one new
Story version naming the version the caller read (``replaces``), so a stale caller is told who replaced it. The operations are rows of the one operation table, so the console, the
command line and the MCP tools are the same call, and the one gate decides what an agent may do: it may remove, restore and rewrite an entry it may change, never one a person pinned (it
posts a suggestion in the Story's conversation instead), and never approve.

An issue whose words are its Delivery's own (a list whose working document is ``delivery``) is read and steered by the same operations: ``issue`` is then the Delivery's id. It is
approved and sent as any Delivery is, so ``approve`` is for an issue Story only.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from papyrus_content.images.handlers import Caller, ImageOperationError, Outcome

from . import delivery_text as dt
from . import issue_story
from .assembly import Assembly, AssemblyRefused, UNDER_FLOOR
from .delivery_versions import StaleVersion
from .records import RecordError

KIND_OF_REASON = ((UNDER_FLOOR, "below_floor"), ("a duplicate of", "duplicate"), ("already sent", "already_sent"), ("repeats the last issue", "already_sent"))
RECORDED_KINDS = ("excluded", "below_floor", "retired", "already_sent")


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


def titles_of(client: Any, lineages: list[str]) -> dict[str, str]:
    """Each Story's title now, by its lineage, 25 Stories to a request. A Story that is not found has none and is shown by its id."""
    found = client.index_many("itemsByLineageAndVersion", lineages, fields="id lineageId title versionNumber") if lineages else {}
    return {lineage: str(max(rows, key=lambda row: int(row.get("versionNumber") or 0)).get("title") or lineage) for lineage, rows in found.items() if rows}


def is_delivery(issue: str) -> bool:
    return issue.startswith("announcement-") and "#" in issue


def _contents(client: Any, assembly: Assembly, issue: str, row: Mapping[str, Any], text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """What the issue holds and what was left out, from the newest version's log line and words: the same for an issue Story and a Delivery."""
    head = dt.head_entry(row) or {}
    blocks = dt.split_blocks(text)
    flags = dt.flags_of(head, blocks)
    entries = []
    for url, story in (head.get("stories") or {}).items():
        index = next((i for i, block in enumerate(blocks) if url in block), None)
        if index is not None:
            entries.append({"story": story, "title": _title(blocks[index], story), "url": url, "blurb": blocks[index], "owner": flags[index].owner, "pinned": flags[index].pinned, "block": index + 1})
    entries.sort(key=lambda entry: entry["block"])
    removed = assembly.removed(issue)
    left_out = [{"story": record["story"], "kind": record["kind"] if record["kind"] in RECORDED_KINDS else "other", "reason": record["reason"],
                 "by": record["by"], "at": record["at"]}
                for record in _latest(removed) if record["kind"] != "restored"]
    held = {entry["story"] for entry in entries} | {item["story"] for item in left_out}
    left_out += [{"story": story, "kind": _kind(reason), "reason": reason} for story, reason in (head.get("leftOut") or {}).items() if story not in held]
    titles = titles_of(client, list(dict.fromkeys([item["story"] for item in left_out] + [story for item in left_out if (story := _named(item["reason"]))])))
    for item in left_out:
        item["title"] = titles.get(item["story"], item["story"])
        twin = _named(item["reason"])
        if twin and twin in titles:
            item["reason"] = item["reason"].replace(twin, titles[twin], 1)
    return entries, left_out


def _named(reason: str) -> str | None:
    """The Story a duplicate's reason names (``assembly.DUPLICATE_OF``), which a person reads by its title."""
    import re

    found = re.match(r"a duplicate of (\S+), which ", reason)
    return found.group(1) if found else None


def delivery_view(client: Any, deliveries: Any, row: Mapping[str, Any]) -> dict[str, Any]:
    """An issue whose words are its Delivery's own, as the panel and the commands show it."""
    from .records import READY, SENT

    announcement = deliveries.client.get_record("AnnouncementDecision", row["announcementId"]) or {}
    entries, left_out = _contents(client, Assembly(deliveries), row["id"], row, deliveries.text(row) or "")
    approved = row.get("state") == READY and row.get("approvedVersion") is not None and int(row["approvedVersion"]) == int(row["version"])
    status = "sent" if row.get("state") == SENT else "approved" if approved else "draft"
    return {"issue": row["id"], "key": announcement.get("dedupeKey"), "title": ", ".join(row.get("audience") or ()), "version": int(row["version"]), "status": status,
            "approvedBy": row.get("approvedBy") if approved else None, "sendsAt": row.get("releaseAt"), "inserter": "running" if _open(row) else "paused", "entries": entries, "leftOut": left_out,
            "note": None}


def _open(row: Mapping[str, Any]) -> bool:
    """Whether the issue's words can still change: it has not gone, was not stopped and is not locked."""
    from .records import DRAFTED, READY

    return row.get("state") in (DRAFTED, READY) and not row.get("lockedAt")


def view(client: Any, deliveries: Any, documents: Any, issue: str, now: str) -> dict[str, Any]:
    """The issue as the panel and the commands show it: an issue Story (its own version log, and its Delivery found from its once-only key) or a Delivery that is an issue."""
    from papyrus_content import story_reporting as sr

    if is_delivery(issue):
        return delivery_view(client, deliveries, _issue_row(deliveries, issue))
    lineage, row = issue, documents.row(issue)
    entries, left_out = _contents(client, Assembly(versions=documents), lineage, row, row["_body"])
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


def _issue_row(deliveries: Any, issue: str) -> dict[str, Any]:
    """The Delivery named as an issue. One that never held a Story in a slot (an alert, an X post) is not an issue; one that follows an issue Story is steered there."""
    row = deliveries.get(issue)
    if row is None:
        raise ImageOperationError("not_found", f"There is no Delivery {issue}.")
    story = issue_story.working_story_of(row)
    if story:
        raise ImageOperationError("constraint_conflict", f"{issue} is rendered from the issue Story {story}: name the Story as the issue.")
    if not any("stories" in entry for entry in dt.versions_of(row)):
        raise ImageOperationError("not_found", f"{issue} is not an issue of a newsletter: no Story was ever put in it.")
    return row


def _assembly(deliveries: Any, documents: Any, issue: str) -> Assembly:
    """The issue's working document, to change it."""
    if is_delivery(issue):
        row = _issue_row(deliveries, issue)
        if not _open(row):
            raise AssemblyRefused(f"This issue is {'locked for sending' if row.get('lockedAt') else row.get('state')}: its entries do not change now.")
        return Assembly(deliveries)
    return Assembly(versions=documents)


def _refused(error: Exception) -> ImageOperationError:
    if isinstance(error, StaleVersion):
        return ImageOperationError("stale_version", str(error), details={"head": error.head, "replacedBy": error.replaced_by})
    if isinstance(error, (AssemblyRefused, RecordError)):
        return ImageOperationError("constraint_conflict", str(error))
    raise error


def _services(client: Any, persist: Callable[..., None], files: Any = None, timers: Any = None):
    from .deliveries import Deliveries

    documents = issue_story.StoryVersions(client, persist)
    return Deliveries(client, files, timers, documents=documents), documents


def _by(caller: Caller) -> str:
    return caller.subject or "papyrus-cli"


def handlers(persist_for: Callable[[Any], Callable[..., None]], files: Any = None) -> dict[str, Callable[..., Outcome]]:
    """The operations over the function's own client. ``persist_for(client)`` is the atomic write of an issue Story's next version: in the door and the runner it is ``issue_story_door.through_graphql`` (the site's ``issueStorySave`` mutation: the one write path)."""
    def run(function: Callable[..., Any]):
        def handler(client: Any, arguments: Mapping[str, Any], caller: Caller, policy: Any = None, files_: Any = None, now: str | None = None, timers_: Any = None) -> Outcome:
            from .records import now_iso

            deliveries, documents = _services(client, persist_for(client), files_ or files, timers_)
            moment = now or now_iso()
            try:
                function(client, deliveries, documents, arguments, caller, moment)
                return Outcome(view(client, deliveries, documents, arguments["issue"], moment), _publication(client))
            except (AssemblyRefused, RecordError, StaleVersion) as refused:
                raise _refused(refused) from refused
        return handler

    def show(client, deliveries, documents, arguments, caller, now):
        if not is_delivery(arguments["issue"]):
            documents.row(arguments["issue"])   # not found raises RecordError

    def remove(client, deliveries, documents, arguments, caller, now):
        _assembly(deliveries, documents, arguments["issue"]).drop(arguments["issue"], arguments["story"], replaces=int(arguments["replaces"]), by=_by(caller), reason=str(arguments.get("reason") or ""), now=now)

    def restore(client, deliveries, documents, arguments, caller, now):
        _assembly(deliveries, documents, arguments["issue"]).restore(arguments["issue"], arguments["story"], replaces=int(arguments["replaces"]), by=_by(caller), now=now)

    def rewrite(client, deliveries, documents, arguments, caller, now):
        assembly = _assembly(deliveries, documents, arguments["issue"])
        slot = next((slot for slot in assembly.slots(arguments["issue"]) if slot["story"] == arguments["story"]), None)
        if slot is None:
            raise AssemblyRefused(f"{arguments['story']} is not in this issue.")
        assembly.rewrite(arguments["issue"], arguments["story"], str(arguments["blurb"]), replaces=int(arguments["replaces"]), by=_by(caller), url=slot["url"], now=now)

    def approve(client, deliveries, documents, arguments, caller, now):
        from papyrus_content import story_reporting as sr

        if is_delivery(arguments["issue"]):
            raise AssemblyRefused("This issue is a Delivery: release it (papyrus announcements release), as any Delivery is.")
        key = issue_story._json(sr.current_story_version(client, arguments["issue"]).get("metadata")).get("issueKey")
        delivery = _delivery(deliveries, key)
        if delivery is None:
            raise AssemblyRefused("This issue has no email Delivery to approve yet.")
        issue_story.approve(deliveries, documents, delivery["id"], by=_by(caller), now=now)

    return {"announcements_issue_show": run(show), "announcements_issue_remove": run(remove), "announcements_issue_restore": run(restore), "announcements_issue_rewrite": run(rewrite),
            "announcements_issue_approve": run(approve)}
