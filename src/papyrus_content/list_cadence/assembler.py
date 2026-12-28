"""The newsletter assembler agent: on a wake it fills the coming issue's slots (PPY-cb3cc9; definition ``agent_definitions/core/assembler.yaml``).

``announcements/assembly.py`` is the library: slots, pins, drops, refills. This is the agent that calls it. Two facts wake it, both changes to a Story's own record from the Item change
feed, through the site's wake queue and from nowhere else: a Story entering the published stage and a published Story's rating being set, changed or cleared. Its definition says
``foldedBy: agent``, so every one of those wakes waits on ONE quiet-window timer for the agent (``wake_gate.py``): ten Stories qualifying in a minute are one run, and the run takes
every Story that qualified by the time it starts, not the one that woke it.

**What a run does, for each periodic list (over the Delivery's words, or the issue Story's when the list's working document is ``story``)**

1. The coming issue is the one for the list's next send time: its once-only key is ``roundup:<list>:<local period>`` (``records.roundup_key``), the key the list's own tick uses, so the
   tick finds the issue the assembler made and does not draft a second one whole.
2. The Stories that qualified are the published head rows newest first, read from the site's head stage index until a row older than the list's last SENT issue (eligibility is "qualified
   since the last sent Delivery", ``periods.py``), then checked against the list's own rule and the three-star floor (``announce.qualifies``).
3. With none qualified and no issue yet, nothing is made. Otherwise the issue is made once (an Announcement and an email draft with no words, made with the approval the site's announce review and the list's own rung give: ``review_rung``) and ``Assembly.fill``
   adds what is new: best rated first, each with its blurb (the Story's title as a link to its own page, its dek, its first paragraph; a template, not a model). A person's slots, a
   removed Story, a Story already in a slot, a Story under the floor, a link that is not the Story's own and a blurb that repeats the last issue's sentences are all left out and said.
4. An earlier issue of the list that nobody released before its next send time came is cancelled with the reason and its Stories are in this one (``periods.carry_forward``); a Story an
   earlier issue sent (one approved late, while this one was already open) leaves this one, unless a person pinned it.
5. A draft that now has words is ready. Nothing is approved, locked or sent here: the approval is the site's announce review narrowed by the list's rung (the assembler's own rung only says what it may write) and the lock time is the list's.

Below the rung ``draft`` nothing is written: the run says what it would add. A list whose working document is an issue Story (PPY-2c29e5) is filled the same way over the Story's versions (``issue_story.StoryVersions``); its Delivery is rendered from the Story.
The site's pause and rung are the agent policy, checked by the runner before any of this starts; a paused agent starts no run.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Collection, Iterable, Iterator, Mapping, Sequence

from papyrus_content import agent_run_writes as writes
from papyrus_content.announcements import edit_windows, issue_story, records
from papyrus_content import quality_ranking, story_reporting as sr
from papyrus_content.announcements.assembly import TOO_BIG, Assembly, Filled, Pick
from papyrus_content.announcements.intake import QUALITY_FLOOR_STARS
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.delivery_versions import DROPPED
from papyrus_content.announcements.records import EMAIL, RecordError
from papyrus_content.newsletter.confirmation import markus_text
from papyrus_content.run_outcomes import OUTCOME_KEY, REASON_KEY
from papyrus_content.story_address import NO_SETTINGS

from .alert_text import first_paragraph
from . import issue_page, issue_size, landing_page
from .announce import APPROVAL_OF_RUNG, BELOW_DRAFT, NO_ITEMS, ROUNDUP, Candidate, effective_rung, email_plan, local_period, qualifies, settings_of
from .period import next_period_start, period_start
from .read_ahead import WORKERS, ReadAhead, in_batches
from .periods import carry_forward, read_history, window_start
from papyrus_content.newsletter.slot_links import picture_address
from .roundup_picture import email_copy_of, picture_result
from .settings import PERIODIC
from .store import ListState
from .story_issue import issue_title, make_issue

AGENT = "assembler"
RESPONSIBILITY = "newsletter"
TENANT_ENVIRONMENT, BUCKET_ENVIRONMENT = "PAPYRUS_TENANT_ID", "PAPYRUS_SITE_BUCKET"
ROW_PAGE = 250   # head rows to a request: a row without its words is small, so a week of rows (translations too) is a few requests, not a dozen
PICTURE_WORKERS = 16   # the requests for a chunk's cover renditions at once (each is a small file on the site's own host)
INDEX, PUBLISHED = "itemsByHeadStageForRating", "published"   # the published head rows, newest first (rating_agent.py reads the same partition)
#: Why a list was not filled, in the words a person reads, and the run record's reason codes.
APPROVED_WAITS = "the issue is approved for its time and unchanged, so the inserter waits until it returns to draft"
EARLIER_GOING = "the issue before it is going out now, so the next one starts at the next wake"
NO_TIME = "its page has no recorded time of going live or of being rated, so nobody can say it qualified after the last issue"
NOT_DRAFT = "the issue has gone past the point where it can be filled"
NO_STORY_SURVIVED = "no Story qualified for this issue, so it has no words and no landing page words, and it is not sent unless a Story arrives before its lock time"
NO_ISSUE_CODE, NOTHING_NEW_CODE, FILLED_CODE = "no_items_reached_bar", "nothing_new", "filled"


class AssemblerError(ValueError):
    """A wake that is not a Story qualifying, or a run that cannot be set up. Nothing is written."""


@dataclass(frozen=True)
class Qualified:
    """One Story that qualified, as the run read it: what a list's rule sees (``candidate``) and the words a blurb is made of. ``qualified_at`` is when it last became eligible: the
    later of its going live and its rating."""

    candidate: Candidate
    title: str
    dek: str
    paragraph: str
    url: str
    source: str
    qualified_at: str
    picture: str = ""   # the Story's cover as the block's last line (``roundup_picture.picture_result``), or "" when it has none the site can serve
    picture_problem: str = ""   # when ``picture`` is "": why, in words

    @property
    def lineage(self) -> str:
        return self.candidate.story.lineage_id


@dataclass
class Services:
    """Everything the run reaches outside itself for. A test replaces each one."""

    state: Callable[[], ListState]
    announcements: Announcements
    #: ``since -> the Stories that qualified after it``: ``since`` is the time of the list's last sent issue (None: it never sent one), newest first.
    qualified: Callable[[str | None], Iterable[Qualified]]
    #: ``lineages -> {lineage: the Story's rating now}``: asked only about the Stories that are in a slot.
    stars: Callable[[Sequence[str]], Mapping[str, int]]
    account_id: str
    edit_settings: Callable[[], Mapping[str, Any]] = lambda: {}
    #: ``lineages -> {lineage: its same-story group}``: a Story in no group is left out of the answer. The first eligible Story of a group is the issue's, and the others are left out as duplicates.
    groups: Callable[[Sequence[str]], Mapping[str, str]] = lambda lineages: {}
    #: ``lineages -> those of them that were retired``: a retired Story's page is down, so its entry leaves the issue.
    retired: Callable[[Sequence[str]], Collection[str]] = lambda lineages: ()
    #: ``(list, this issue's key, {Story: Reference group}) -> {Story: a twin an earlier issue of the list sent}`` (``issue_story.sent_twins``).
    sent_twins: Callable[[str, str, Mapping[str, str]], Mapping[str, str]] = lambda list_id, key, groups: {}
    #: ``(list, this issue's key, Stories) -> those an earlier issue of the list sent`` (``issue_story.already_sent``): asked only for a list that has sent an issue.
    already_sent: Callable[[str, str, Sequence[str]], Collection[str]] = lambda list_id, key, lineages: ()
    #: ``(list entry, this issue's key, the page's title, now) -> the page's public address``: makes the issue's landing page Story, unpublished, once (a refill finds it), and says where it will be.
    #: None where the site has none (a list without ``issueType`` and ``archiveSection`` has no page either).
    landing_page: Callable[[Mapping[str, Any], str, str, str], str | None] | None = None
    #: ``(list entry, this issue's key, the page's words, now) -> None``: the page Story's new draft (``landing_page.page_markus``). Written only when the words changed.
    write_landing_page: Callable[[Mapping[str, Any], str, str, str], None] | None = None


@dataclass
class ListRun:
    """What the run did for one list."""

    list_id: str
    issue: str | None = None        # the once-only key of the coming issue
    delivery: str | None = None
    added: list[str] | None = None
    left_out: dict[str, str] | None = None
    removed: list[str] | None = None
    refreshed: list[str] | None = None   # the Stories whose entry was written again because the Story changed
    would_add: list[str] | None = None
    version: int | None = None
    note: str = ""
    code: str | None = None         # why nothing was written, as a reason code
    cancelled: list[str] | None = None   # the once-only keys of earlier issues that never went and were cancelled; their Stories are in this one
    entries: list[dict[str, Any]] | None = None   # the issue's slots as they stand after the run (``assemble_now`` asks for them)
    would_trim: list[str] | None = None           # a dry run: the Stories a refill would take out because the issue is over its size limit
    would_keep: list[str] | None = None           # a dry run: the Stories the issue would hold afterwards

    def as_dict(self) -> dict[str, Any]:
        return {("list" if name == "list_id" else name): value for name, value in self.__dict__.items() if value not in (None, "", [], {})}


def blurb_of(story: Qualified) -> str:
    """One block (a Delivery's blocks are split at a blank line): the Story's title as a link to its own page, its dek and its first paragraph, and, for a Story with a
    cover, the cover as the last line (``roundup_picture``), whatever the Story's rating."""
    words = " ".join(part for part in (story.dek.strip(), story.paragraph.strip()) if part)
    block = f"[{markus_text(story.title)}]({story.url})" + (f" {words}" if words else "")
    return f"{block}\n{story.picture}" if story.picture else block


def pick_of(story: Qualified) -> Pick:
    blurb = blurb_of(story)
    return Pick(story=story.lineage, url=story.url, blurb=blurb, stars=story.candidate.stars, source=story.source, picture=picture_address(blurb), shows_picture=True)


def best_rated_newest_first(qualified: Sequence[Qualified]) -> list[Qualified]:
    """The order every list of Stories follows (``quality_ranking.rank``): the most stars first, and a tie goes to the one that qualified last."""
    return quality_ranking.rank(qualified, stars=lambda story: story.candidate.stars, newest=lambda story: story.qualified_at, key=lambda story: story.lineage)


def _utc(moment: datetime) -> str:
    return records.utc(moment)


def _issue_delivery(announcements: Announcements, announcement: Mapping[str, Any], account_id: str) -> dict[str, Any]:
    found = [row for row in announcements.deliveries.live_for_announcement(announcement["id"]) if row["channel"] == EMAIL and row["accountId"] == account_id]
    if len(found) != 1:
        raise AssemblerError(f"The issue {announcement['dedupeKey']} should have one live email Delivery for this site and has {len(found)}.")
    return found[0]


def _make_issue(services: Services, entry: Mapping[str, Any], key: str, list_id: str, rung: str, send_at: str, *, by: str, now: str) -> dict[str, Any]:
    """The coming issue's Announcement and its email draft with no words, once: the once-only key finds one made by an earlier wake or by the list's own tick. A list whose working
    document is a Story also gets the period's issue Story (``story_issue.make_issue``), and its draft's words are the Story's."""
    if entry.get("workingDocument") == "story":
        return make_issue(services.announcements, entry, key, rung, send_at, list_id=list_id, account_id=services.account_id, by=by, now=now, trigger="change", edit_settings=services.edit_settings)[0].announcement
    plan = email_plan("", rung, [list_id], account_id=services.account_id, drafted_by=by, state=records.DRAFTED)
    release, plans = edit_windows.apply(settings_of(services.edit_settings), ROUNDUP, [plan], now=now, release_at=send_at)
    outcome = services.announcements.announce(dedupe_key=key, kind=ROUNDUP, stories=[], plans=plans, created_by=by, trigger="change", release_at=release, now=now, stories_optional=True)
    return outcome.announcement


def review_rung(entry: Mapping[str, Any], announce_rung: str) -> str:
    """The rung whose approval a new issue is made with: the lower of the site's ``announce`` review for this list and the list's own rung, and a list that names none is ``prepare`` (a
    person releases it). The assembler's own rung says what it may write (``draft`` is all its definition uses) and never approves; a list goes without a person only when the
    site's review allows it and a person has set that list's rung."""
    return effective_rung({"rung": entry.get("rung") or "prepare"}, announce_rung)


def assemble(services: Services, *, policy_rung: Callable[[str], str], now: str, by: str = AGENT, only: str | None = None, detail: bool = False, dry_run: bool = False,
             announce_rung: Callable[[str], str] = lambda list_id: "prepare") -> list[ListRun]:
    """One wake: fill the coming issue of each list. Nothing here reads which Story woke the run. ``only`` makes it one list (``assemble_now``), and ``detail`` has each run say the
    entries the issue holds when it ends. With ``dry_run`` nothing is written: the run says what the issue would keep and leave out, and an issue that does not exist yet is not made."""
    assembly = Assembly(services.announcements.deliveries)
    moment = datetime.fromisoformat(records.utc(now).replace("Z", "+00:00"))
    done: list[ListRun] = []
    failures: list[tuple[str, Exception]] = []

    def assemble_list(list_id: str, entry: Mapping[str, Any]) -> None:
        rung = effective_rung(entry, policy_rung(list_id))
        history = read_history(services.announcements.deliveries, services.account_id, list_id)
        since = window_start(entry, history, moment)
        qualified = [story for story in services.qualified(since) if qualifies(entry, story.candidate)[0]]
        send_at = _utc(next_period_start(entry, moment))
        key = records.roundup_key(list_id, local_period(entry, send_at))
        if rung not in APPROVAL_OF_RUNG:
            done.append(ListRun(list_id, issue=key, would_add=[story.lineage for story in qualified], note=BELOW_DRAFT, code="rung_below_draft"))
            return
        announcement = services.announcements.by_dedupe_key(key)
        if dry_run and announcement is None:
            done.append(ListRun(list_id, issue=key, would_add=[story.lineage for story in qualified], note="Dry run: the period has no issue yet, so nothing is compared.", code="dry_run"))
            return
        going = _earlier_issue_going(services.announcements.deliveries, history, moment)
        if going and entry.get("workingDocument") == "story":
            qualified = []   # the period's Story is made now and is empty until the issue before it has gone
        elif going and announcement is None:
            done.append(ListRun(list_id, issue=key, note=EARLIER_GOING, code="earlier_issue_going"))
            return
        if announcement is None:
            if not qualified and entry.get("workingDocument") != "story":
                done.append(ListRun(list_id, issue=key, note=NO_ITEMS, code=NO_ISSUE_CODE))
                return
            announcement = _make_issue(services, entry, key, list_id, review_rung(entry, announce_rung(list_id)), send_at, by=by, now=now)
        # An issue nobody released stays open until the list's next send time has come, so a person can still approve it late; then it is cancelled and its Stories are this issue's.
        cancelled = [] if dry_run else list(carry_forward(services.announcements, history, key, _utc(period_start(entry, next_period_start(entry, moment))), by=by, now=now))
        if entry.get("workingDocument") == "story":
            done.append(_fill_story(services, entry, key, list_id, announcement, qualified, by=by, now=now, earlier=_has_earlier_issue(history), sent_before=bool(history.last_sent_at)))
            done[-1].cancelled = cancelled
            return
        delivery = _issue_delivery(services.announcements, announcement, services.account_id)
        held = [slot["story"] for slot in assembly.slots(delivery["id"])]
        picks = [pick_of(story) for story in best_rated_newest_first(qualified)]
        groups = services.groups([*held, *(pick.story for pick in picks)])
        page_url = None if dry_run else _landing_page_url(services, entry, key, delivery, now)
        fits, closing = _size_and_closing(entry, page_url)
        filled = assembly.fill(delivery["id"], picks, by=by, stars=services.stars(held) if held else {}, last_issue=_last_issue(assembly, services, list_id, delivery["id"]), now=now,
                               groups=groups, retired=services.retired(held) if held else (), sent_twins=_sent_twins(services, list_id, key, picks, groups, earlier=_has_earlier_issue(history)),
                               already_sent=_already_sent(services, list_id, key, held, picks) if history.last_sent_at else (), fits=fits, closing=closing,
                               trim=not services.announcements.deliveries.is_approved(delivery), dry_run=dry_run)
        done.append(_dry_result(list_id, key, delivery, filled) if dry_run else _result(services, list_id, key, delivery, filled, by=by, now=now))
        if not dry_run:
            _flag_stories_without_picture(services, delivery["id"], qualified, filled)
        done[-1].cancelled = cancelled
        if page_url is not None:
            _write_landing_page(services, entry, key, assembly, delivery["id"], filled, qualified, now)
        if detail:
            done[-1].entries = issue_entries(assembly, services.announcements.deliveries, delivery["id"])

    for list_id, entry in sorted(services.state().document["lists"].items()):
        if only is not None and list_id != only:
            continue
        if entry["cadence"] not in PERIODIC:
            continue   # an every-item list has no issue: the announce agent writes its messages
        finished = len(done)
        try:
            assemble_list(list_id, entry)
        except Exception as error:
            del done[finished:]
            failures.append((list_id, error))
    if failures:
        raise failures[0][1] if len(failures) == 1 else AssemblerError("; ".join(f"{list_id}: {error}" for list_id, error in failures) + " (the other lists of this run were finished first)") from failures[0][1]
    return done


def _landing_page_url(services: Services, entry: Mapping[str, Any], key: str, delivery: Mapping[str, Any], now: str) -> str | None:
    """The address of the issue's landing page, which is made (unpublished) when the list names its type and section and the site can make one; None for a list with no page."""
    if services.landing_page is None or not entry.get("issueType") or not entry.get("archiveSection"):
        return None
    return services.landing_page(entry, key, issue_title(entry, delivery["releaseAt"]), now)


def _size_and_closing(entry: Mapping[str, Any], page_url: str | None) -> tuple[Callable[[Sequence[str]], bool], Callable[[int], str | None] | None]:
    """How the issue is measured and what its last block is. With a landing page the room for its closing line (written for a long count and the page's real address) is kept free, so adding it
    afterwards can never pass the size limit; with none the issue is measured as before and has no closing line."""
    fits = issue_size.fits_for(entry)
    if page_url is None:
        return fits, None
    reserve = landing_page.closing_block(99, page_url, str(entry["name"]))
    return (lambda blocks: fits([*blocks, reserve])), (lambda left_out: landing_page.closing_block(left_out, page_url, str(entry["name"])))


def _write_landing_page(services: Services, entry: Mapping[str, Any], key: str, assembly: Assembly, delivery_id: str, filled: Filled, qualified: Sequence[Qualified], now: str) -> None:
    """The landing page's words: the Stories the email carries, each as the email shows it (headline linked to its page, its picture, its summary), then those left out for size in the same form.
    A Story is matched by its identity, never by its address, so one cannot be in both lists, and each is linked by the address the issue holds, which a refill keeps current. Saved as the page
    Story's next draft only when the words changed."""
    if services.write_landing_page is None:
        return
    from .roundup_email import intro_of, parse

    row = assembly.versions.row(delivery_id)
    words = assembly.versions.text(row) or ""
    if not words.strip():
        return
    issue = parse(words)
    by_address = {item.url: item for item in issue.entries if item.url}
    in_email_stories: set[str] = set()
    in_email: list[dict[str, Any]] = []
    for slot in assembly.slots(delivery_id):
        found = by_address.get(slot["url"])
        if found is not None:
            in_email_stories.add(slot["story"])
            in_email.append(_page_entry(found))
    left = [_page_entry(parse(blurb_of(story)).entries[0]) for story in qualified
            if story.lineage not in in_email_stories and (filled.left_out or {}).get(story.lineage) == TOO_BIG]
    services.write_landing_page(entry, key, landing_page.page_markus(intro_of(issue, entry), in_email, left), now)


def _page_entry(item: Any) -> dict[str, Any]:
    shown: dict[str, Any] = {"title": item.title, "url": item.url, "text": item.text}
    if item.picture:
        shown["picture"] = {"src": item.picture.src, "alt": item.picture.alt}
    return shown


def issue_entries(assembly: Assembly, deliveries: Any, delivery_id: str) -> list[dict[str, Any]]:
    """The issue's entries as they stand: each slot's Story, its title (read from the block's own link), its page, its owner and whether a person pinned it, in order."""
    from .roundup_email import parse

    row = assembly.versions.row(delivery_id)
    titles = {entry.url: entry.title for entry in parse(assembly.versions.text(row) or "").entries if entry.url} if assembly.versions.text(row) else {}
    return [{"story": slot["story"], "title": titles.get(slot["url"], ""), "url": slot["url"], "owner": slot["owner"], "pinned": slot["pinned"]} for slot in assembly.slots(delivery_id)]


def _earlier_issue_going(deliveries: Any, history: Any, moment: datetime) -> bool:
    """Whether the issue before this one is about to go by itself: its time has come, and a person approved it or its review lets it go. The list's tick and that issue's own timer come at the
    same moment, so the run may be first; its Stories are on their way, and the next issue does not take them."""
    now = _utc(moment)
    return any(row.get("state") == records.READY and deliveries.releasable({**row, "nextAttemptAt": None}, now)[0] for row in history.unsent)


def _has_earlier_issue(history: Any) -> bool:
    """Whether the list has made an issue before this read (sent, waiting, or the period's own started by an earlier wake). Without one no Story can have a twin an earlier issue sent."""
    return bool(history.last_sent_at or history.unsent or history.first_issue_at)


def _sent_twins(services: Services, list_id: str, key: str, picks: Sequence[Pick], groups: Mapping[str, str], *, earlier: bool) -> Mapping[str, str]:
    """``{Story: a twin an earlier issue sent}`` for the picks that have a group. A list with no earlier issue has none, so nothing is read for it: the check asks, for each Story, the Stories
    on its Reference and the issues that announced them, and a list that never made an issue has no issue to find."""
    if not earlier:
        return {}
    return services.sent_twins(list_id, key, {pick.story: groups[pick.story] for pick in picks if pick.story in groups})


def _already_sent(services: Services, list_id: str, key: str, held: Sequence[str], picks: Sequence[Pick]) -> Collection[str]:
    """The Stories in this issue, or about to be, that an earlier issue of the list sent. An issue approved after its time goes while the next one, which had carried its Stories, is already
    open: those Stories leave the next one, so no reader gets a Story twice."""
    return services.already_sent(list_id, key, list(dict.fromkeys([*held, *(pick.story for pick in picks)])))


def _fill_story(services: Services, entry: Mapping[str, Any], key: str, list_id: str, announcement: Mapping[str, Any], qualified: Sequence[Qualified], *, by: str, now: str, earlier: bool = True,
                sent_before: bool = False) -> ListRun:
    """Fill the period's issue Story: the same fill as a Delivery's (``Assembly``), over the Story's versions. First the Delivery is brought to the Story as it stands (an edit after an
    approval takes the approval back, so the issue is a draft again); an issue that is approved and unchanged is left alone until it returns to draft."""
    deliveries = services.announcements.deliveries
    documents = deliveries.documents
    delivery = _issue_delivery(services.announcements, announcement, services.account_id)
    lineage = issue_story.working_story_of(delivery) or issue_story.issue_lineage(key)
    if not sr.story_versions(deliveries.client, lineage):   # the list was switched to a Story after the period's issue began: the Story is made now and starts as the Delivery's words
        issue_story.ensure_story(deliveries.client, key, title=issue_title(entry, delivery["releaseAt"]), section=None, issue_type=entry["issueType"], by=by, now=now)
        issue_story.adopt(deliveries, documents, delivery, lineage, by=by, now=now)
    delivery = issue_story.sync(deliveries, documents, delivery["id"], by=by, now=now, lineage=lineage)
    assembly = Assembly(versions=documents)
    held = [slot["story"] for slot in assembly.slots(lineage)]
    picks = [pick_of(story) for story in best_rated_newest_first(qualified)]
    if issue_story.paused(deliveries, delivery):
        # The floor outranks an approval: an entry rated under it is taken out (the one change the inserter makes while the issue is approved), which is an edit, so the approval is taken back.
        under = [story for story, stars in (services.stars(held) if held else {}).items() if stars < QUALITY_FLOOR_STARS] + list(services.retired(held) if held else ())
        if not under:
            return ListRun(list_id, issue=key, delivery=delivery["id"], note=APPROVED_WAITS, code="approved")
        picks = []
    groups = services.groups([*held, *(pick.story for pick in picks)])
    filled = assembly.fill(lineage, picks, by=by, stars=services.stars(held) if held else {}, last_issue=_last_issue(assembly, services, list_id, delivery["id"]), now=now,
                           groups=groups, retired=services.retired(held) if held else (), sent_twins=_sent_twins(services, list_id, key, picks, groups, earlier=earlier),
                           already_sent=_already_sent(services, list_id, key, held, picks) if sent_before else (), fits=issue_size.fits_for(entry))
    if filled.saved is not None and filled.saved.status == DROPPED:
        return ListRun(list_id, issue=key, delivery=delivery["id"], note=filled.saved.reason or "", code="dropped")
    delivery = issue_story.sync(deliveries, documents, delivery["id"], by=by, now=now, lineage=lineage)
    if delivery.get("state") == records.DRAFTED and delivery.get("textKey"):
        delivery = deliveries.mark_ready(delivery, by=by, now=now)
    _flag_stories_without_picture(services, delivery["id"], qualified, filled)
    version = int(filled.saved.row["version"]) if filled.wrote else None
    return ListRun(list_id, issue=key, delivery=delivery["id"], added=filled.added, left_out=filled.left_out, removed=filled.removed, refreshed=filled.refreshed, version=version, code=FILLED_CODE if filled.wrote else NOTHING_NEW_CODE)


def _last_issue(assembly: Assembly, services: Services, list_id: str, besides: str) -> str | None:
    from papyrus_content.announcements.assembly import last_issue_of

    return last_issue_of(services.announcements.deliveries, services.account_id, besides=besides, list_id=list_id)


def _dry_result(list_id: str, key: str, delivery: Mapping[str, Any], filled: Filled) -> ListRun:
    """What a dry run says: nothing was written; the Stories the issue would keep, add and take out for size, and the ones it would leave out."""
    note = "Dry run: nothing was written."
    if filled.too_big_for_people:
        note += " The issue is still over its size limit with only the slots a person wrote or pinned, so those need a person's edit."
    return ListRun(list_id, issue=key, delivery=delivery["id"], added=filled.added, left_out=filled.left_out, removed=filled.removed, refreshed=filled.refreshed, would_trim=filled.trimmed, would_keep=filled.kept, note=note, code="dry_run")


def _flag_stories_without_picture(services: Services, delivery_id: str, qualified: Sequence[Qualified], filled: Filled) -> None:
    """One flag for each Story of the issue that has no picture and the reason, raised when the issue is filled, so a person sees it before the send and not in the reader's inbox."""
    from papyrus_content.announcements.attempts import FLAG_RAISER, FLAG_SUBJECT, flag_id
    from papyrus_content.review_requests import raise_review

    left_out = filled.left_out or {}
    for story in qualified:
        if story.picture or story.lineage in left_out:
            continue
        raise_review(
            services.announcements.deliveries.client, subject={"type": FLAG_SUBJECT, "id": delivery_id}, mode="flag", raised_by=FLAG_RAISER, request_id=flag_id(delivery_id, "no picture: " + story.lineage),
            reason=f"The entry for {story.title} has no picture: {story.picture_problem}.",
            ask=f"{story.url}: give the Story a cover picture the site can make renditions of, then refill the issue; the issue goes without the picture if nobody does.")


def _result(services: Services, list_id: str, key: str, delivery: Mapping[str, Any], filled: Filled, *, by: str, now: str) -> ListRun:
    saved = filled.saved
    if saved is not None and saved.status == DROPPED:
        return ListRun(list_id, issue=key, delivery=delivery["id"], note=saved.reason or "", code="dropped")
    if filled.wrote and saved.row.get("state") == records.DRAFTED and (services.announcements.deliveries.text(saved.row) or "").strip():
        services.announcements.deliveries.mark_ready(saved.row, by=by, now=now)   # the draft has its first words: ready at the approval it was made with
    version = int(saved.row["version"]) if filled.wrote else None
    code = FILLED_CODE if filled.wrote else NOTHING_NEW_CODE
    note = "The issue is over its size limit with only the slots a person wrote or pinned: those need a person's edit." if filled.too_big_for_people else ""
    if not (services.announcements.deliveries.text(delivery) or "").strip() and not filled.wrote:
        note = NO_STORY_SURVIVED
    return ListRun(list_id, issue=key, delivery=delivery["id"], added=filled.added, left_out=filled.left_out, removed=filled.removed, refreshed=filled.refreshed, version=version, code=code, note=note)


def summary_of(done: Sequence[ListRun]) -> str:
    if not done:
        return "No list has an issue to assemble."
    parts = []
    for item in done:
        if item.cancelled:
            parts.append(f"{item.list_id}: cancelled {', '.join(item.cancelled)}, which never went, and carried its Stories forward")
        if item.would_add is not None:
            parts.append(f"{item.list_id}: {item.note} ({len(item.would_add)} Stories would be added)")
        elif item.added or item.removed or item.refreshed:
            parts.append(f"{item.list_id}: added {len(item.added or [])}, took out {len(item.removed or [])}" + (f", updated {len(item.refreshed)}" if item.refreshed else "") + (f", left out {len(item.left_out)}" if item.left_out else ""))
        else:
            parts.append(f"{item.list_id}: {item.note or 'nothing to add'}" + (f" ({len(item.left_out)} left out)" if item.left_out else ""))
    return "; ".join(parts)


def declaration(done: Sequence[ListRun]) -> dict[str, str]:
    """What the run's output tells the runner: nothing when it wrote a version, and otherwise ``nothing`` with the reason."""
    if any(item.code == FILLED_CODE or item.cancelled for item in done):
        return {}
    codes = [item.code for item in done if item.code]
    return {OUTCOME_KEY: "nothing", REASON_KEY: codes[0] if len(set(codes)) == 1 else NOTHING_NEW_CODE}


def run_writes(done: Sequence[ListRun]) -> list[dict[str, Any]]:
    """For the run record (``agent_run_writes.py``): each version the run saved. A version is not removed, an editor saves the next one over it."""
    return [writes.not_reversible(item.delivery, "announcements_draft", f"Saved version {item.version} of the issue {item.issue}; the version before it is kept, and an editor's next version replaces it.")
            for item in done if item.version] + [
                writes.not_reversible(key, "announcements_draft", f"Cancelled the earlier issue {key}, which never went, so its Stories carry forward; no operation un-cancels an Announcement.")
                for item in done for key in item.cancelled or ()]


# --- the Stories that qualified: the real reader -----------------------------------------------------------------------------------------------------


def qualified_stories(rows: Iterable[Mapping[str, Any]], since: str | None, *, candidate_of: Callable[[str], Candidate | None], facts_of: Callable[[str], Any],
                      origin: str, picture_result: Callable[..., Any] = picture_result, convert: Callable[..., Any] | None = None) -> Iterator[Qualified]:
    """The Stories that qualified after ``since``. ``rows`` are the published head rows newest first by their last update; a row not updated after ``since`` ends the read, because
    a Story's going live and its rating both update its row. Each Story is read as it is now. A Story whose record gives no time for either is left out: nothing says when it qualified."""
    bound = records.utc(since) if since else None
    base = origin.rstrip("/")
    found: list[tuple[Candidate, Any, str]] = []
    for row in _until_bound(rows, bound):
        lineage = str(row.get("lineageId") or row["id"])
        candidate = candidate_of(lineage)
        if candidate is None or candidate.translation:
            continue
        facts = facts_of(lineage)
        if not facts.path and getattr(facts, "no_path", "") == NO_SETTINGS:
            raise AssemblerError(f"No Story can be linked, so no issue was made: {NO_SETTINGS}.")   # said, never read as a day with no Stories
        if not facts.path:
            continue   # a Story with no page under the site's URL settings has nothing to link to (StoryFacts.no_path says why)
        times = [at for at in (records.utc(facts.rated_at), records.utc(facts.first_published_at)) if at]
        if not times:
            continue
        at = max(times)
        if bound is not None and at <= bound:
            continue
        found.append((candidate, facts, at))
    # Each cover's rendition set is a request to the site's own host: they are all asked for together, so a week's covers take one round trip's time, not one each.
    with ThreadPoolExecutor(max_workers=PICTURE_WORKERS) as pool:
        results = list(pool.map(lambda item: picture_result(getattr(item[1], "cover", ""), getattr(item[1], "cover_alt", ""), item[1].title, base, convert=convert), found))
    for (candidate, facts, at), result in zip(found, results):
        yield Qualified(candidate, facts.title, facts.dek, first_paragraph(facts.body), base + facts.path, facts.body, at, result.line, result.problem)


def _until_bound(rows: Iterable[Mapping[str, Any]], bound: str | None) -> Iterator[Mapping[str, Any]]:
    """The head rows up to the first one not updated after ``bound`` (a row's update time is its going live or its rating, so every later row is older)."""
    for row in rows:
        if bound is not None and (records.utc(row.get("updatedAt")) or "") <= bound:
            return
        yield row


def default_services(environ: Mapping[str, str]) -> Services:
    """The services of a real run: the site's own store and sending account, named by the runner's environment (``procedure_runner.child_environment``). A run that does not have
    them stops, and never guesses where a site's settings are."""
    import boto3

    from papyrus_content.agent_policy.run_gate import SiteCatalogue
    from papyrus_content.announcements.deliveries import Deliveries
    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.site_store import SiteStore

    from .store import ListSettingsStore
    from .story_wake import site_delivery_timers

    tenant, bucket = (environ.get(TENANT_ENVIRONMENT) or "").strip(), (environ.get(BUCKET_ENVIRONMENT) or "").strip()
    if not tenant or not bucket:
        raise AssemblerError(f"The assembler needs the site's tenant and bucket ({TENANT_ENVIRONMENT} and {BUCKET_ENVIRONMENT}) from the runner, so it can read the lists' settings.")
    client, _ = create_authoring_client()
    settings = ListSettingsStore(SiteStore(boto3.client("s3"), bucket, SiteCatalogue(client)))
    return services_for(client, environ, settings=settings, tenant=tenant, deliveries=Deliveries(client, timers=site_delivery_timers(environ, client)))


def services_for(client: Any, environ: Mapping[str, str], *, settings: Any, tenant: str, deliveries: Any, edit_settings: Callable[[], Mapping[str, Any]] | None = None) -> Services:
    """The services over a site's client: ``settings`` reads the lists document (``ListSettingsStore``), ``deliveries`` writes the issue. The runner builds them from its environment
    (``default_services``) and the on-demand run (``assemble_now``) from the caller's own lane, so both run the same assembler over the same records."""
    from papyrus_content.announcements.eligibility import load_story
    from papyrus_content.announcements.handlers import ORIGIN_ENV, Functions
    from papyrus_content.story_address import from_environment

    from .story_wake import issue_types_of, read_candidate

    origin = (environ.get(ORIGIN_ENV) or "").strip()
    if not origin:
        raise AssemblerError(f"Set {ORIGIN_ENV} to the site's public address so a blurb can link to the Story.")
    addresses = from_environment(environ)
    ahead = ReadAhead(client)   # this run's reads of the Stories, a batch of 25 to one request (``read_ahead.py``)

    def facts_of(lineage: str) -> Any:
        return load_story(ahead, lineage, addresses=addresses, doubts=False)   # the assembler does not read a Story's doubts: no editorial check is fetched

    def held(lineages: Sequence[str]) -> Sequence[str]:
        ahead.warm(lineages)
        return lineages

    def qualified(since: str | None) -> Iterator[Qualified]:
        types = issue_types_of(settings.read(tenant).document)
        rows: list[Mapping[str, Any]] = []
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            # Each page of head rows is read ahead while the next page is being asked for: a batch's published copies and versions are fetched as soon as its rows are known.
            pending = []
            for batch in in_batches(worth_reading(client.iterate_newest_first(INDEX, PUBLISHED, page_size=ROW_PAGE), since, tenant)):
                rows.extend(batch)
                pending.append(pool.submit(ahead.warm, [str(row.get("lineageId") or row["id"]) for row in batch]))
            for done in pending:
                done.result()
        yield from qualified_stories(rows, since, candidate_of=lambda lineage: read_candidate(ahead, lineage, types), facts_of=facts_of, origin=origin, convert=picture_converter(environ))

    def groups_of(lineages: Sequence[str]) -> dict[str, str]:
        ahead.warm(lineages, relations=True)
        return story_groups(ahead, lineages)

    def landing_page(entry: Mapping[str, Any], key: str, title: str, now: str) -> str | None:
        return issue_page.make_page(client, addresses, origin, entry, key, title, now)

    def write_landing_page(entry: Mapping[str, Any], key: str, markus: str, now: str) -> None:
        issue_page.write_words(client, key, markus, now)

    return Services(state=lambda: settings.read(tenant), announcements=Announcements(client, deliveries), qualified=qualified,
                    landing_page=landing_page, write_landing_page=write_landing_page,
                    stars=lambda lineages: {lineage: int(facts_of(lineage).stars) for lineage in held(lineages)}, account_id=tenant, edit_settings=edit_settings or Functions(client).read,
                    groups=groups_of, retired=lambda lineages: [lineage for lineage in held(lineages) if facts_of(lineage).retired],
                    sent_twins=lambda list_id, key, groups: issue_story.sent_twins(ahead, Announcements(client, deliveries), list_id, key, groups),
                    already_sent=lambda list_id, key, lineages: issue_story.already_sent(ahead, Announcements(client, deliveries), list_id, key, lineages))


def picture_converter(environ: Mapping[str, str]) -> Callable[..., Any] | None:
    """The converter that makes an email JPEG of a WebP-only cover and keeps it in the site's store, or None when the run was not given the site's bucket."""
    bucket = (environ.get(BUCKET_ENVIRONMENT) or "").strip()
    if not bucket:
        return None
    from pathlib import Path

    from papyrus_content.renditions import PrefixedRenditionStore, S3RenditionStore, base_path_from_static_directory

    static = (environ.get("PAPYRUS_SITE_STATIC_DIR") or "").strip()
    return email_copy_of(PrefixedRenditionStore(S3RenditionStore(bucket), base_path_from_static_directory(Path(static) if static else None)))


def worth_reading(rows: Iterable[Mapping[str, Any]], since: str | None, tenant: str | None) -> Iterator[Mapping[str, Any]]:
    """The published head rows newest first that can possibly be in an issue, judged by the row alone and so with no request: the read ends at a row not updated after ``since`` (the same
    end as ``qualified_stories``), and a translation (its lineage is ``<group>--<language>``) or a Story rated under the floor is passed over. Every Story that survives is read in full."""
    from papyrus_content.item_language import LOCALIZATION_SEPARATOR, bare_group_id
    from papyrus_content.item_stars import effective_rating

    bound = records.utc(since) if since else None
    for row in rows:
        if bound is not None and (records.utc(row.get("updatedAt")) or "") <= bound:
            return
        lineage, group = str(row.get("lineageId") or row.get("id") or ""), bare_group_id(row.get("languageGroupId"), tenant) or ""
        if group and lineage != group and lineage.startswith(f"{group}{LOCALIZATION_SEPARATOR}"):
            continue
        if effective_rating(row)["stars"] < QUALITY_FLOOR_STARS:
            continue
        yield row


#: The rung of an on-demand run: a person's command makes the draft and nothing more, whatever the agent's rung is. A list's own rung can still narrow it.
ON_DEMAND_RUNG = "draft"


def assemble_now(services: Services, list_id: str, *, now: str | None = None, by: str = AGENT, dry_run: bool = False) -> ListRun:
    """The assembler's run for one list, when a person asks for it (``papyrus announcements lists assemble LIST``): the same fill as a wake, at the rung draft, so the coming issue's
    Announcement and its draft email Delivery are made or refilled and nothing is approved or sent. The run says the issue's entries, the Stories left out and why, and the Delivery."""
    lists = services.state().document["lists"]
    if list_id not in lists:
        raise AssemblerError(f"{list_id} is not a list of this site.")
    if lists[list_id]["cadence"] not in PERIODIC:
        raise AssemblerError(f"{list_id} is an every-item list: it has no issue to assemble, its messages are written when a Story goes live.")
    (done,) = assemble(services, policy_rung=lambda _list: ON_DEMAND_RUNG, now=now or records.now_iso(), by=by, only=list_id, detail=True, dry_run=dry_run)
    return done


def story_groups(client: Any, lineages: Sequence[str]) -> dict[str, str]:
    """``{Story: group}`` for Stories based on the same source: the group is the smallest Reference a Story is ``based_on`` (one indexed read of the Story's links each). Stories based on no
    Reference are in no group. Two Stories on one source are one story, and the issue carries the first."""
    from papyrus_content.story_reporting import BASED_ON, story_references

    found = {}
    for lineage in dict.fromkeys(lineages):
        sources = sorted(str(link["referenceLineageId"]) for link in story_references(client, lineage) if link.get("role") == BASED_ON and link.get("referenceLineageId"))
        if sources:
            found[lineage] = sources[0]
    return found


def policy_rung_of(run: Any) -> Callable[[str], str]:
    """The site policy's rung of the newsletter responsibility for one list's issue, as the run was started under it (``agent_policy.resolve``)."""
    from papyrus_content.agent_policy.resolve import effective

    def rung(list_id: str) -> str:
        return effective(run.policy, RESPONSIBILITY, {"channel": EMAIL, "kind": ROUNDUP, "list": list_id}).rung

    return rung


def announce_rung_of(run: Any) -> Callable[[str], str]:
    """The site's review of an issue, as the ``announce`` responsibility says it for the list's email (``review_policy.choose``): its rung, or ``prepare`` when announcing is off or paused."""
    from papyrus_content.announcements import review_policy

    def rung(list_id: str) -> str:
        choice = review_policy.choose(run.policy, channel=EMAIL, kind=ROUNDUP, list_id=list_id)
        return choice.rung if choice.prepares else "prepare"

    return rung


def assemble_issue(story: str = "", version: str = "", change: str = "", what: str = "", stage: str = "", environ: Mapping[str, str] | None = None, services: Services | None = None,
                   now: str | None = None) -> dict[str, Any]:
    """The procedure's work for one wake. The Story that woke it is named in the summary and nothing else: the run fills the coming issue from every Story that qualified.
    Returns the run's output, with ``run_outcome`` and ``run_outcome_reason`` for the runner."""
    from papyrus_content.agent_gate.run_context import from_environment

    environment = os.environ if environ is None else environ
    run = from_environment(environment)
    if run is None or run.responsibility != RESPONSIBILITY:
        raise AssemblerError('The assembler runs only on an agent\'s wake, adopted as the responsibility "newsletter": it needs the policy the runner read for the run.')
    if change not in ("stage_entered", "rated") and change:
        raise AssemblerError(f"The assembler is woken when a Story enters the published stage or its rating changes; this wake is {change!r} ({what!r}).")
    services = services or default_services(environment)
    try:
        done = assemble(services, policy_rung=policy_rung_of(run), announce_rung=announce_rung_of(run), now=now or records.now_iso())
    except RecordError as error:
        raise AssemblerError(str(error)) from error
    return {"story": story, "lists": [item.as_dict() for item in done], "summary": summary_of(done), writes.KEY: run_writes(done), **declaration(done)}
