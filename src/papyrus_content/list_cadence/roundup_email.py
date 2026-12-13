"""The roundup email: a list's issue as one message of many entries (PPY-2f14ef; a list's ``template: roundup``).

An issue's words are the Delivery's blocks. The assembler writes one block for each Story, ``[Title](page link) dek and first paragraph`` (``assembler.blurb_of``), and a person
may write a lead block before them or rewrite one. This module reads those words back as an issue and gives the one shape every surface uses: the send (``roundup_facts``,
the facts of the one event Caducus gets, which the site's themed renderer turns into the email), the preview (``papyrus announcements deliveries preview``) and the console.

* The **subject** is made from the list's name, the site's name and the issue's date in the list's own time zone: ``The weekly from Machines on Machines, December 14``.
* The **intro** is a person's: a block before the first entry that is not an entry. With none the intro says how many Stories the issue holds and the period they cover, taken from
  the list's cadence (``from the past week``); nothing about the Stories is claimed, so nothing is out of date when a person reorders them.
* Each **entry** is the Story's title linked to its own page (``story_public_path``: with id addresses the link is the Story's id address), then the words after the link.
  Entries keep the order of the blocks, which is best rated first as the assembler lays them, so the rating shows as position and no star count is written into the mail
  (the Delivery's words carry none, and no star label is public, Ryan 2026-12-10). A block that is not an entry after the first is a person's note and stays where it is.
* A citation marker (``[@source-key]``) in the words is left out of the entry: it points into the Story's own references, which an issue does not carry.
* The footer, the postal address and the reader's manage and unsubscribe links are the site's mail as for any message (``email_render.render_issue``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from papyrus_content.email_render import EmailFooter, EmailTheme, RenderedEmail, render_issue
from papyrus_content.newsletter.confirmation import markus_text

from .settings import PERIODIC

TEMPLATE = "roundup"
ENTRY = re.compile(r"^\[(?P<title>(?:\\.|[^\]\\])+)\]\((?P<url>[^)\s]+)\)\s*(?P<text>.*)$", re.DOTALL)
CITATION = re.compile(r"\s*\[@[^\]]+\]")   # a Story's citation marker ([@source-key]) points into the Story's own references, which an issue does not carry
PERIOD_WORDS = {"weekly": "week", "daily": "day"}


class RoundupError(ValueError):
    """The words or the lists cannot make an issue."""


@dataclass(frozen=True)
class Entry:
    """One block of the issue: a Story (``url`` set) or a person's note (``url`` empty, the title empty and the text the whole block)."""

    title: str
    url: str
    text: str

    def as_dict(self) -> dict[str, str]:
        return {"title": self.title, "url": self.url, "text": self.text}


@dataclass(frozen=True)
class Roundup:
    intro: str          # a person's lead, or "" when there is none
    entries: tuple[Entry, ...]

    @property
    def stories(self) -> int:
        return sum(1 for entry in self.entries if entry.url)


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", r"\1", value)


def parse(words: str) -> Roundup:
    """The issue the Delivery's words are. A block that opens with a link is a Story's entry; one before the first entry is the lead; any other is a person's note."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", words.strip()) if block.strip()]
    lead: list[str] = []
    entries: list[Entry] = []
    for block in blocks:
        found = ENTRY.match(block)
        if found:
            entries.append(Entry(_unescape(found["title"]), found["url"], " ".join(CITATION.sub("", found["text"]).split())))
        elif entries:
            entries.append(Entry("", "", block))
        else:
            lead.append(block)
    if not entries and not lead:
        raise RoundupError("An issue has words: the Delivery has none yet.")
    return Roundup(" ".join(lead), tuple(entries))


def _local(moment: str, entry: Mapping[str, Any]) -> datetime:
    parsed = datetime.fromisoformat(str(moment).replace("Z", "+00:00"))
    return parsed.astimezone(ZoneInfo(entry["timeZone"]))


def subject_of(entry: Mapping[str, Any], site_name: str, release_at: str) -> str:
    """``<list name> from <site>, <Month> <day>``: the date is the issue's release day in the list's own time zone."""
    day = _local(release_at, entry)
    return f"{' '.join(str(entry['name']).split())} from {' '.join(site_name.split())}, {day.strftime('%B')} {day.day}"


def intro_of(roundup: Roundup, entry: Mapping[str, Any]) -> str:
    """A person's lead, or the count of Stories and the period they cover as the list's cadence names it."""
    if roundup.intro:
        return roundup.intro
    count, period = roundup.stories, PERIOD_WORDS[entry["cadence"]]
    return f"{count} {'story' if count == 1 else 'stories'} from the past {period}."


def markus_of(intro: str, roundup: Roundup) -> str:
    """The issue as Markus: the intro, then each entry's title as a linked heading with its words, or a person's note as it is."""
    parts = [intro]
    for entry in roundup.entries:
        if entry.url:
            parts.append(f"## [{markus_text(entry.title)}]({entry.url})" + (f"\n\n{entry.text}" if entry.text else ""))
        else:
            parts.append(entry.text)
    return "\n\n".join(parts) + "\n"


def roundup_lists(lists: Mapping[str, Mapping[str, Any]], audience: Sequence[str]) -> bool:
    """True when the Delivery is an issue: every list it names is a periodic list whose template is ``roundup``."""
    entries = [lists.get(list_id) for list_id in audience]
    return bool(entries) and all(item is not None and item.get("cadence") in PERIODIC and item.get("template") == TEMPLATE for item in entries)


def roundup_facts(row: Mapping[str, Any], words: str, lists: Mapping[str, Mapping[str, Any]], site_name: str, site_url: str) -> dict[str, Any]:
    """What the one Caducus event for an issue says: ``title`` is the subject and ``summary`` the intro (the two facts Caducus requires and carries), and ``roundup`` is the
    issue for the site's renderer: the list's name and the entries. A summary names one list and has one period (``CaducusEmail.audience_as_of``)."""
    (list_id,) = row["audience"]
    entry = lists[list_id]
    issue = parse(words)
    intro = intro_of(issue, entry)
    return {"title": subject_of(entry, site_name, str(row["releaseAt"])), "summary": intro, "url": site_url,
            "roundup": {"list": list_id, "listName": str(entry["name"]), "intro": intro, "entries": [item.as_dict() for item in issue.entries]}}


def message_facts(lists: Callable[[], Mapping[str, Mapping[str, Any]]], site_name: str, site_url: str,
                  other: Callable[[Mapping[str, Any], str], Mapping[str, Any]]) -> Callable[[Mapping[str, Any], str], Mapping[str, Any]]:
    """``CaducusEmail``'s ``facts_of``: an issue of a ``roundup`` list is read as an issue and anything else goes to ``other`` (an every-item alert, ``alert_text.alert_facts``)."""

    def facts_of(row: Mapping[str, Any], words: str) -> Mapping[str, Any]:
        known = lists()
        if roundup_lists(known, row.get("audience") or ()):
            return roundup_facts(row, words, known, site_name, site_url)
        return other(row, words)

    return facts_of


def entries_of(facts: Mapping[str, Any]) -> tuple[str, Roundup]:
    """The intro and the issue a ``roundup`` fact holds, back from the event."""
    issue = facts["roundup"]
    return str(issue["intro"]), Roundup("", tuple(Entry(str(item["title"]), str(item["url"]), str(item["text"])) for item in issue["entries"]))


def render(facts: Mapping[str, Any], *, theme: EmailTheme, site_name: str, site_url: str, manage_url: str, unsubscribe_url: str, postal_address: str | None) -> RenderedEmail:
    """The issue as the site's email: its theme, the footer with the reader's manage and unsubscribe links and the postal address (``render_issue`` refuses without one)."""
    intro, issue = entries_of(facts)
    name = str(facts["roundup"]["listName"])
    return render_issue(
        subject=str(facts["title"]), markus=markus_of(intro, issue), theme=theme, preheader=intro, site_url=site_url, list_name=name,
        footer=EmailFooter(site_name=site_name, site_url=site_url, reason=f"You get this because you subscribed to {name} from {site_name}.",
                           manage_url=manage_url, unsubscribe_url=unsubscribe_url, postal_address=postal_address))
