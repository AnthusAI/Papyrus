"""What the account already said about the same subject, so a new draft does not repeat it (PPY-9c6b89, change F of the always-on agent review).

Before it drafts, the drafter reads back through the account's own sent Deliveries, newest first, through the account index (``Deliveries.for_account``), to the previous one about the
same Story or the same concepts, and stops there. There is no fixed number of posts to read: the question is "what did we last say about this?", and the answer is the one Delivery
that was. A Delivery that was not sent (a draft, a blocked one, a withdrawn one) was never said, so it is skipped. It is a pointer read of the account's history, not a store of
its own: nothing is written and nothing is kept.

What the draft is held to: it must not open the way that Delivery did (the hook, its first sentence) and must not repeat any of its sentences. Sentences are compared by their words
alone, ignoring case, punctuation, links and hashtags, so a post that adds a hashtag to the same line is still a repeat.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from . import link_reads
from .deliveries import Deliveries
from .post import LINK
from .records import SENT

_LINKED = re.compile(r"\[[^\]]*\]\([^)]*\)")   # a Markdown link: its text is a Story's title, not a sentence of the writing (a newsletter blurb)
_HASHTAG = re.compile(r"(?<!\w)[#$@]\w+")
_NOT_WORDS = re.compile(r"[\W_]+", re.UNICODE)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")

HOOK, SENTENCE = "hook", "sentence"


@dataclass(frozen=True)
class Said:
    """The account's previous sent Delivery about the same subject: which Delivery, and its words as they went (the link and hashtags are not the writing)."""

    delivery: str
    text: str


def writing_of(text: str) -> str:
    """A post's or blurb's words without its links and hashtags."""
    return re.sub(r"[ \t]{2,}", " ", _HASHTAG.sub("", LINK.sub("", _LINKED.sub("", text)))).strip()


def sentences_of(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCES.split(writing_of(text)) if part.strip()]


def same_words(sentence: str) -> str:
    """A sentence reduced to its words: lower case, no punctuation, one space between words."""
    return _NOT_WORDS.sub(" ", sentence.lower()).strip()


def repeats(text: str, said: Said | None) -> list[dict[str, str]]:
    """What a draft repeats of the previous Delivery: ``[{"kind": "hook" | "sentence", "sentence": ...}]``. The hook is the first sentence; a repeated hook is said once, as the hook."""
    if said is None:
        return []
    earlier = sentences_of(said.text)
    mine = sentences_of(text)
    if not earlier or not mine:
        return []
    earlier_words = {same_words(sentence) for sentence in earlier} - {""}
    found: list[dict[str, str]] = []
    for position, sentence in enumerate(mine):
        words = same_words(sentence)
        if words and words in earlier_words:
            found.append({"kind": HOOK if position == 0 and words == same_words(earlier[0]) else SENTENCE, "sentence": sentence})
    return found


def problems(text: str, said: Said | None) -> list[str]:
    """The plain-words problems of a draft that repeats the account's previous Delivery about the subject."""
    return [(f"The draft opens the way the account's earlier post did: {found['sentence']}" if found["kind"] == HOOK
             else f"The draft repeats a sentence of the account's earlier post: {found['sentence']}") for found in repeats(text, said)]


def read_previous(deliveries: Deliveries, *, channel: str, account_id: str, about: Iterable[str], subject_of: Callable[[dict[str, Any]], set[str]]) -> Said | None:
    """The account's newest sent Delivery whose subject shares anything with ``about`` (Story lineage ids and concept names, lower case), or None.

    ``subject_of`` says what one Delivery was about: the Stories its Announcement announces and their concepts. The account's Deliveries are read newest first, one page at a time,
    and reading stops at the first match; no further page is fetched."""
    wanted = {name.lower() for name in about}
    if not wanted:
        return None
    for row in deliveries.for_account(channel, account_id):
        if row.get("state") != SENT:
            continue
        if {name.lower() for name in subject_of(row)} & wanted:
            text = deliveries.sent_text(row)
            if text:
                return Said(delivery=row["id"], text=text)
    return None


def subject_reader(client: Any, concepts_of: Callable[[str], Iterable[str]] | None) -> Callable[[dict[str, Any]], set[str]]:
    """What a Delivery was about: the lineage of each Story its Announcement announces (through the ``announces`` relation) and, when ``concepts_of`` is given, each one's concepts."""
    def subject(row: dict[str, Any]) -> set[str]:
        names: set[str] = set()
        for link in link_reads.stories_of_announcement(client, row["announcementId"]):
            lineage = str(link["objectLineageId"])
            names.add(lineage)
            if concepts_of is not None:
                names.update(concepts_of(lineage))
        return names

    return subject
