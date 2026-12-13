"""Assembling a roundup draft: the items published since the last sent issue, grouped by section, as a Markus Item.

No LLM. The draft is an ``Item`` of the list's ``issueType`` in the list's archive section (so the editor writes it in the
newsroom editor), plus an ``ISSUE#`` row. One draft per list and ISO week: ``ROUNDUP#<listId>`` / ``PERIOD#<yyyy-ww>``.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping
from zoneinfo import ZoneInfo

from papyrus_content.announcements import records
from papyrus_content.announcements.deliveries import Plan
from papyrus_content.announcements.link_reads import StoryRef
from papyrus_content.announcements.eligibility import story_path as site_story_path
from papyrus_content.item_front_matter import front_matter as _front_matter
from papyrus_content.item_language import localization_original
from papyrus_content.item_stars import effective_rating
from papyrus_content.list_cadence.periods import read_history
from papyrus_content.publishing import ItemFields, item_id_for, save_item
from papyrus_content.story_public_id import PublicIdError, story_public_id

from .confirmation import markus_text
from .issue_records import join_words, ledger_token, period_key, split_words
from .issues import IssueService, log
from .selection import Candidate, LeftOut, Selection, eligible_at, select
from .store import iso

APPROVAL_POLICY = "a roundup needs a person's approval (the plugin's rule)"

INTRO_PLACEHOLDER = "Write a short introduction for this issue here, then delete this line."
DEK_FIELDS = ("description", "summary", "excerpt", "blurb", "dek", "deck", "standfirst")
OTHER_SECTION = "More"
LEFT_OUT_HEADING = "Left out"
LEFT_OUT_NOTE = "These are not in this issue, each for the reason shown. Delete this section before sending."
FLOOR_NOTE = " The site's floor of {floor} stars applies."


def archive_section(archive_path: str) -> str:
    """The Item section (and the ``urls.sections`` key) of a list's archive: ``/roundup/`` is ``roundup``."""
    return archive_path.strip("/")


def _dek(front_matter: Mapping[str, Any]) -> str:
    for name in DEK_FIELDS:
        value = front_matter.get(name)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return ""


def _epoch(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()


def period_start(moment: datetime) -> float:
    """The start of the list's current period: Monday 00:00 of the ISO week of ``moment`` in its own zone."""
    monday = (moment - timedelta(days=moment.isoweekday() - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday.timestamp()


def window_start(service: IssueService, list_id: str, now: float, zone: ZoneInfo) -> float:
    """When the list's last sent issue went (its sent attempt's close), else the start of the first period. No number of days is configured anywhere. One read of the account's Deliveries,
    newest first, which stops at the list's last sent one (``list_cadence.periods.read_history``)."""
    sent = _epoch(read_history(service.deliveries, service.account_id, list_id).last_sent_at)
    return sent if sent is not None else period_start(datetime.fromtimestamp(now, tz=zone))


def issue_types(settings: Any) -> set[str]:
    return {entry["issueType"] for entry in settings.lists if entry.get("kind") == "roundup" and entry.get("issueType")}


def declared_types(entry: Mapping[str, Any]) -> list[str]:
    """The Story types a roundup list carries. There is no default of everything: a list that declares none cannot assemble."""
    types = entry.get("types")
    if not isinstance(types, list) or not types or not all(isinstance(name, str) and name for name in types):
        raise ValueError(f"The roundup list {entry.get('id')} must declare the Story types it carries, for example \"types\": [\"article\"].")
    return types


def head_version(content: Any, row: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The current published version of the Story a published row belongs to."""
    lineage = row.get("itemLineageId")
    if not lineage:
        return None
    return next((version for version in content.list_by_index("itemsByLineageAndVersion", lineage) if version.get("versionState") == "current" and version.get("stage") == "published"), None)


def stars_of(content: Any, row: Mapping[str, Any]) -> int:
    """The effective human rating (0: unrated) on the current published version of the Story a published row belongs to."""
    return int(effective_rating(head_version(content, row))["stars"])


def candidates(service: IssueService, group_of: Callable[[Mapping[str, Any]], str | None] = lambda _row: None) -> list[Candidate]:
    """Every published Story of the site that is not an issue or a translation, with its rating and when it became eligible. With no floor no rating is read."""
    excluded = issue_types(service.settings)
    floor = service.settings.floor_stars
    found = []
    for row in service.content.list_published_item_summaries():
        published = _epoch(row.get("publishedAt"))
        if published is None or row.get("type") in excluded or localization_original(row, getattr(service.content, "tenant_id", None)) is not None:
            continue   # a translation is not a Story of its own: the roundup names the original
        head = head_version(service.content, row) if floor is not None else None
        stars = int(effective_rating(head)["stars"])
        found.append(Candidate(row, stars, published, eligible_at(published, _epoch((head or {}).get("starRatedAt")), stars, floor), group_of(row)))
    return found


def select_for(service: IssueService, entry: Mapping[str, Any], since: float, until: float) -> Selection:
    """What the list's next issue holds: the standing rules over the site's Stories that qualified since the list's last sent issue. A Story an earlier issue carried qualified before that
    issue went, so the window alone keeps it out; an unsent earlier issue's Stories are offered again (it is cancelled when the next period's issue is made)."""
    chosen = select(candidates(service), types=declared_types(entry), floor=service.settings.floor_stars, since=since, until=until, sent_ids=set(), sent_groups=set())
    return with_addresses(service.settings, chosen, getattr(service.content, "tenant_id", None))


def section_heading(section: str | None) -> str:
    """A section name as a heading: ``security-notes`` becomes ``Security Notes`` (names with capitals are kept)."""
    if not section:
        return OTHER_SECTION
    words = section.replace("-", " ").replace("_", " ").replace("/", " ").split()
    return " ".join(word.capitalize() if word.islower() else word for word in words) or OTHER_SECTION


def story_address(settings: Any, row: Mapping[str, Any], tenant_id: str | None = None) -> tuple[str | None, str]:
    """The path of a Story's page and, when it has none, why: ``(path, "")`` or ``(None, words)``. It is the address the projector gives the page, worked out from the site's URL settings
    (``settings.addresses``, the ``urls`` block of its projection.json, ``SITE_URLS_JSON``), the same whether or not the page is in the sitemap yet. It is never rebuilt from the section and
    the slug and never read from the sitemap (PPY-8086a8)."""
    try:
        public_id = story_public_id(row, tenant_id)
    except (PublicIdError, ValueError):
        public_id = ""
    return site_story_path(settings.addresses, item_type=str(row.get("type") or ""), section=row.get("section") or None, slug=str(row.get("slug") or ""), public_id=public_id)


def with_addresses(settings: Any, selection: Selection, tenant_id: str | None = None) -> Selection:
    """The selection with every Story that has no public address moved to what was left out, with the reason: a roundup never links a page it cannot name."""
    included: dict[str | None, list[Candidate]] = {}
    left_out = list(selection.left_out)
    for section, slot in selection.included.items():
        for candidate in slot:
            path, why = story_address(settings, candidate.row, tenant_id)
            if path is None:
                left_out.append(LeftOut(candidate, why))
            else:
                included.setdefault(section, []).append(candidate)
    return Selection(included, left_out)


def _item_line(settings: Any, row: Mapping[str, Any], tenant_id: str | None = None) -> str:
    front_matter = _front_matter(row)
    title = " ".join(str(row.get("title") or front_matter.get("title") or str(row.get("slug") or "")).split())
    path, _why = story_address(settings, row, tenant_id)
    dek = _dek(front_matter)
    heading = f"[{markus_text(title)}]({settings.site_origin.rstrip('/') + path})" if path is not None else markus_text(title)   # a Story left out for want of an address is named, not linked
    return f"- {heading}" + (f": {markus_text(dek)}" if dek else "")


def draft_body(settings: Any, selection: Selection, tenant_id: str | None = None) -> str:
    """Markus: an intro placeholder line, then the selected items by section slot, in the shared quality order. What the rules left out follows under its own heading with
    the reason on each line, which the editor deletes before sending: a person sees what was refused and why, and a reader never gets it unless an editor moves it."""
    lines = [INTRO_PLACEHOLDER, ""]
    for section, slot in selection.included.items():
        lines += [f"## {markus_text(section_heading(section))}", ""]
        lines += [_item_line(settings, candidate.row, tenant_id) for candidate in slot]
        lines.append("")
    if selection.left_out:
        note = LEFT_OUT_NOTE + (FLOOR_NOTE.format(floor=settings.floor_stars) if settings.floor_stars is not None else "")
        lines += [f"## {LEFT_OUT_HEADING}", "", note, ""]
        lines += [f"{_item_line(settings, left.candidate.row, tenant_id)} ({markus_text(left.reason)})" for left in selection.left_out]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def date_range(start: float, end: float, zone: ZoneInfo) -> str:
    first, last = datetime.fromtimestamp(start, tz=zone), datetime.fromtimestamp(end, tz=zone)
    left = f"{first:%b} {first.day}" + (f", {first.year}" if first.year != last.year else "")
    return f"{left} to {last:%b} {last.day}, {last.year}"


def story_ref(service: IssueService, candidate: Candidate) -> StoryRef:
    """The Story a candidate is, at the version the roundup looked at: its lineage and its current published version."""
    head = head_version(service.content, candidate.row)
    if head is None:
        raise records.RecordError(f"The Story {candidate.row.get('itemLineageId')} has no current published version to announce.")
    return StoryRef(str(candidate.row["itemLineageId"]), str(head["id"]), int(head.get("versionNumber") or 1))


def assemble(service: IssueService, entry: Mapping[str, Any], *, manual: bool, actor: str) -> dict[str, Any]:
    """Make the issue's Announcement and its email Delivery. The scheduled run is once-only per list and local week and makes nothing for an empty window."""
    settings = service.settings
    now = service.clock()
    zone = ZoneInfo(entry.get("timezone") or "UTC")
    since = window_start(service, entry["id"], now, zone)
    selection = select_for(service, entry, since, now)
    if not selection.count and not manual:
        log("roundup_empty", "-", listId=entry["id"])
        return {"status": "empty"}
    moment = datetime.fromtimestamp(now, tz=zone)
    period = f"issue-{uuid.uuid4().hex[:8]}" if manual else period_key(moment)
    key = records.roundup_key(entry["id"], period)
    title = f"{entry['name']}: {date_range(since, now, zone)}"
    stories = [story_ref(service, candidate) for slot in selection.included.values() for candidate in slot]
    plan = Plan(channel=records.EMAIL, account_id=service.account_id, approval=records.HARD, approval_policy=APPROVAL_POLICY, text=join_words(title, draft_body(settings, selection, getattr(service.content, "tenant_id", None))),
                audience=(entry["id"],), drafted_by=actor, state=records.READY)
    stamp = iso(now)
    outcome = service.announcements.announce(dedupe_key=key, kind="roundup", stories=stories, plans=[plan], created_by=actor, trigger="manual" if manual else "schedule", release_at=stamp, now=stamp,
                                             stories_optional=not stories)
    assert outcome is not None
    (delivery,) = [row for row in outcome.deliveries if row["channel"] == records.EMAIL and row["accountId"] == service.account_id]
    log("roundup_drafted", delivery["id"], listId=entry["id"], items=selection.count, manual=manual)
    return {"status": "created" if outcome.created else "exists", "issueId": delivery["id"], "announcementId": outcome.announcement["id"], "items": selection.count}


def _ours(existing: Mapping[str, Any] | None, token: str) -> bool:
    """Whether an Item at the address is this issue's own archive Story (an earlier archive call made it), not another issue's."""
    if existing is None:
        return False
    try:
        front = str((json.loads(existing.get("metadata") or "{}") or {}).get("frontMatterYaml") or "")
    except (TypeError, ValueError):
        return False
    return f'issue: "{token}"' in front


def archive_item(service: IssueService, row: Mapping[str, Any], entry: Mapping[str, Any]) -> str:
    """Make the issue's Story from the words that went out (the sendable version) and return its id. The same Delivery makes the same Story again (it is saved over itself); another issue of
    the same day takes the next free address."""
    token = ledger_token(row["id"])
    subject, body = split_words(service.deliveries.sent_text(row) or "", entry["name"])
    zone = ZoneInfo(entry.get("timezone") or "UTC")
    sent = _epoch(records.attempt_log(row)[-1].get("closedAt")) if records.attempt_log(row) else None
    local_date = datetime.fromtimestamp(sent if sent is not None else service.clock(), tz=zone).date()
    section = archive_section(entry["archivePath"])
    slug, suffix = local_date.isoformat(), 1
    while True:
        item_id = item_id_for(section, slug)
        existing = service.content.get_record("Item", item_id)
        if existing is None or _ours(existing, token):
            break
        suffix += 1
        slug = f"{local_date.isoformat()}-{suffix}"
    fields = ItemFields(
        type=entry["issueType"], slug=slug, section=section,
        front_matter_yaml=f"title: {json.dumps(subject)}\ndate: {local_date.isoformat()}\nissue: {json.dumps(token)}\n", body_markus=body, aliases=[], id=item_id,
    )
    save_item(service.content, fields, actor="newsletter")
    return item_id
