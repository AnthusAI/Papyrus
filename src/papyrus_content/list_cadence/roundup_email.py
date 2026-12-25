"""The roundup email: a list's issue as one message of many entries (PPY-2f14ef; a list's ``template: roundup``).

An issue's words are the Delivery's blocks. The assembler writes one block for each Story, ``[Title](page link) dek and first paragraph`` (``assembler.blurb_of``), and a person
may write a lead block before them or rewrite one. This module reads those words back as an issue and gives the one shape every surface uses: the send (``roundup_facts``,
the facts of the one event Caducus gets, which the site's themed renderer turns into the email), the preview (``papyrus announcements deliveries preview``) and the console.

* The **subject** is made from the list's name, the site's name and the issue's date in the list's own time zone: ``The weekly from Machines on Machines, December 14``. An issue that is a
  Story takes the Story's title once a person has changed it.
* The **intro** is a person's: a block before the first entry that is not an entry. With none the intro says how many Stories the issue holds and the period they cover, taken from
  the list's cadence (``from the past week``); nothing about the Stories is claimed, so nothing is out of date when a person reorders them.
* Each **entry** is the Story's title linked to its own page (``story_public_path``: with id addresses the link is the Story's id address), then the words after the link.
  Entries keep the order of the blocks, which is best rated first as the assembler lays them, so the rating shows as position and no star count is written into the mail
  (the Delivery's words carry none, and no star label is public, Ryan 2026-12-10). A block that is not an entry after the first is a person's note and stays where it is.
* A Story's **picture** is the last line of its block when the Story has four or more stars and a cover (``roundup_picture``); the first Story of the issue shows it across the card and any other floated to the right with its words wrapping around it.
* A citation marker (``[@source-key]``) in the words is left out of the entry: it points into the Story's own references, which an issue does not carry.
* The footer, the postal address and the reader's manage and unsubscribe links are the site's mail as for any message (``email_render.render_issue``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from html import escape

from papyrus_content.email_render import EmailFooter, EmailTheme, RenderedEmail, render_issue
from papyrus_content.email_render.render import render_body
from papyrus_content.newsletter.confirmation import markus_text

from .roundup_picture import PICTURE_LINE
from .settings import PERIODIC

TEMPLATE = "roundup"
ENTRY = re.compile(r"^\[(?P<title>(?:\\.|[^\]\\])+)\]\((?P<url>[^)\s]+)\)\s*(?P<text>.*)$", re.DOTALL)
CITATION = re.compile(r"\s*\[@[^\]]+\]")   # a Story's citation marker ([@source-key]) points into the Story's own references, which an issue does not carry
PERIOD_WORDS = {"weekly": "week", "daily": "day"}
CLOSING_TITLE = re.compile(r"^(?P<left>\d+) more stor(?:y|ies) didn.t fit in this email")   # the assembler's closing line (``landing_page.closing_block``): a pointer to the page, not a Story


class RoundupError(ValueError):
    """The words or the lists cannot make an issue."""


@dataclass(frozen=True)
class Picture:
    """A Story's cover as an email draws it: an https address on the site's own domain, its alt text and its pixel size (``roundup_picture``)."""

    src: str
    alt: str
    width: int
    height: int


@dataclass(frozen=True)
class Entry:
    """One block of the issue: a Story (``url`` set) or a person's note (``url`` empty, the title empty and the text the whole block). A Story's block may end with its cover."""

    title: str
    url: str
    text: str
    picture: Picture | None = None

    def as_dict(self) -> dict[str, Any]:
        found: dict[str, Any] = {"title": self.title, "url": self.url, "text": self.text}
        if self.picture:
            found["picture"] = {"src": self.picture.src, "alt": self.picture.alt, "width": self.picture.width, "height": self.picture.height}
        return found


@dataclass(frozen=True)
class Roundup:
    intro: str          # a person's lead, or "" when there is none
    entries: tuple[Entry, ...]
    title: str = ""     # the issue Story's title (its ``# `` line): a person's subject once they change it from the one it was made with

    @property
    def stories(self) -> int:
        return sum(1 for entry in self.entries if entry.url and not CLOSING_TITLE.match(entry.title))

    @property
    def left_out(self) -> int:
        """How many Stories the closing line says did not fit, or 0 when the issue has none."""
        found = [CLOSING_TITLE.match(entry.title) for entry in self.entries if entry.url]
        return next((int(match["left"]) for match in found if match), 0)


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", r"\1", value)


def parse(words: str) -> Roundup:
    """The issue the Delivery's words are. A block that opens with a link is a Story's entry; one before the first entry is the lead; any other is a person's note."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", words.strip()) if block.strip()]
    title = ""
    if blocks and blocks[0].startswith("# ") and "\n" not in blocks[0]:   # the words of an issue Story open with its title (``issue_story.render``), which is a subject and not an intro
        title = _unescape(blocks.pop(0)[2:].strip())
    lead: list[str] = []
    entries: list[Entry] = []
    for block in blocks:
        found = ENTRY.match(block)
        if found:
            text, picture = found["text"], None
            shown = PICTURE_LINE.search("\n" + text)
            if shown:
                picture = Picture(shown["src"], _unescape(shown["alt"]), int(shown["width"]), int(shown["height"]))
                text = ("\n" + text)[:shown.start()]
            entries.append(Entry(_unescape(found["title"]), found["url"], " ".join(CITATION.sub("", text).split()), picture))
        elif entries:
            entries.append(Entry("", "", block))
        else:
            lead.append(block)
    if not entries and not lead and not title:
        raise RoundupError("An issue has words: the Delivery has none yet.")
    return Roundup(" ".join(lead), tuple(entries), title)


def _local(moment: str, entry: Mapping[str, Any]) -> datetime:
    parsed = datetime.fromisoformat(str(moment).replace("Z", "+00:00"))
    return parsed.astimezone(ZoneInfo(entry["timeZone"]))


def subject_of(entry: Mapping[str, Any], site_name: str, release_at: str) -> str:
    """``<list name> from <site>, <Month> <day>``: the date is the issue's release day in the list's own time zone."""
    day = _local(release_at, entry)
    return f"{' '.join(str(entry['name']).split())} from {' '.join(site_name.split())}, {day.strftime('%B')} {day.day}"


def _own_subject(issue: Roundup, entry: Mapping[str, Any], row: Mapping[str, Any]) -> str:
    """The subject a person wrote: the issue Story's title, unless it is still the one the Story was made with (``story_issue.issue_title``), which names the period and is no subject."""
    from .story_issue import issue_title

    return "" if issue.title == issue_title(entry, str(row["releaseAt"])) else issue.title


def intro_of(roundup: Roundup, entry: Mapping[str, Any]) -> str:
    """A person's lead, or the count of Stories and the period they cover as the list's cadence names it."""
    if roundup.intro:
        return roundup.intro
    count, period, left = roundup.stories, PERIOD_WORDS[entry["cadence"]], roundup.left_out
    if left:
        return f"{count} of the {count + left} stories from the past {period}."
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
    return {"title": _own_subject(issue, entry, row) or subject_of(entry, site_name, str(row["releaseAt"])), "summary": intro, "url": site_url,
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
    return str(issue["intro"]), Roundup("", tuple(Entry(str(item["title"]), str(item["url"]), str(item["text"]), _picture(item.get("picture"))) for item in issue["entries"]))


def _picture(found: Mapping[str, Any] | None) -> Picture | None:
    return Picture(str(found["src"]), str(found["alt"]), int(found["width"]), int(found["height"])) if found else None


LEAD_WIDTH, THUMB_WIDTH, GAP = 536, 168, 20   # the email's card is 600 wide with 32 pixels each side; a smaller picture sits to the right of its words


def _image(picture: Picture, url: str, width: int, *, gap: str = "", attributes: str = "") -> str:
    """The picture as an ``<img>`` that every mail client draws: ``width`` and ``height`` attributes, alt text, no background image, linked to the Story's page."""
    height = max(1, round(width * picture.height / picture.width))
    return (f'<a href="{escape(url)}" style="text-decoration:none;"><img src="{escape(picture.src)}" alt="{escape(picture.alt)}" width="{width}" height="{height}"{attributes} '
            f'style="display:block;border:0;outline:none;text-decoration:none;width:{width}px;max-width:100%;height:auto;{gap}" /></a>')


FLOATED_PICTURE_CLASS = "em-thumb"
FLOATED_PICTURE_STACKS_ON_PHONES = f"\n  .{FLOATED_PICTURE_CLASS} {{ float: none !important; display: block !important; width: 100% !important; max-width: 100% !important; height: auto !important; margin: 16px 0 0 0 !important; }}"
FLOAT_GAP_ABOVE_TITLE = 28   # the title's own space above it, so the picture's top lines up with the title's first line


def _floated_picture(picture: Picture, url: str) -> str:
    """A small picture floated to the right so the words wrap around it and under it. ``align="right"`` and ``hspace`` are what Outlook's Word engine and old clients honour; the same
    float and margins are in the style for the rest. The image comes before the words in the markup, which is what lets text flow beside it."""
    link = _image(picture, url, THUMB_WIDTH, gap=f"float:right;margin:{FLOAT_GAP_ABOVE_TITLE}px 0 8px {GAP}px;", attributes=f' class="{FLOATED_PICTURE_CLASS}" align="right" hspace="{GAP // 2}"')
    return link


def _entry_html(entry: Entry, lead: bool, theme: EmailTheme, site_url: str) -> tuple[str, str]:
    """One entry as ``(html, plain text)``: the words are the same as without a picture. The first Story of the issue shows its picture across the card above its title; any other Story
    floats it to the right with the words wrapping around and under it, inside a one-cell table: a table cell holds its floats, so the next Story never rides up beside a picture that is taller than a short text. A Story with no picture is its words only."""
    markus = markus_of("", Roundup("", (entry,))).strip()
    words, plain = render_body(markus, theme, site_url)
    if not entry.picture or not entry.url:
        return words, plain
    if lead:
        return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 0 0;"><tr><td style="padding:0;">'
                f'{_image(entry.picture, entry.url, LEAD_WIDTH)}</td></tr></table>{words}'), plain
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td valign="top" style="padding:0;">'
            f'{_floated_picture(entry.picture, entry.url)}{words}</td></tr></table>'), plain


def render(facts: Mapping[str, Any], *, theme: EmailTheme, site_name: str, site_url: str, manage_url: str, unsubscribe_url: str, postal_address: str | None) -> RenderedEmail:
    """The issue as the site's email: its theme, the footer with the reader's manage and unsubscribe links and the postal address (``render_issue`` refuses without one)."""
    intro, issue = entries_of(facts)
    name = str(facts["roundup"]["listName"])
    first = next((index for index, item in enumerate(issue.entries) if item.url), None)
    parts = [render_body(intro, theme, site_url)] + [_entry_html(item, index == first, theme, site_url) for index, item in enumerate(issue.entries)]
    body = ("\n".join(html for html, _ in parts), "\n\n".join(plain for _, plain in parts if plain.strip()))
    return render_issue(
        subject=str(facts["title"]), markus=markus_of(intro, issue), body=body, theme=theme, preheader=intro, site_url=site_url, list_name=name, narrow_screen_css=FLOATED_PICTURE_STACKS_ON_PHONES,
        footer=EmailFooter(site_name=site_name, site_url=site_url, reason=f"You get this because you subscribed to {name} from {site_name}.",
                           manage_url=manage_url, unsubscribe_url=unsubscribe_url, postal_address=postal_address))
