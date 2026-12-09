"""An Article announced on X as an illustrated thread (PPY-3a265b).

A Post keeps its one X post. An Article, on a site that turned ``articleThreads`` on, is announced as a thread: a lead that gives the idea (never a link), one post for each distinct
published illustration with its alt text and the one point it helps explain, text-only section summaries where they advance the story, and one last post with the canonical link. It
is the same Announcement and the same X Delivery as a single post, not a second pipeline: the schedule, eligibility, review policy, edit window, approval, pause, budget, post spacing,
dry run and the link check all apply to it as they do to one post.

**On the Delivery.** The words are the posts in order, separated by a line holding only ``---`` (``SEPARATOR``), so the editor, the versions and the hash that guards a send work on them
as they do on any words. What the words do not say is recorded with the draft as the check named ``thread``: each post's kind and the illustration it carries (source, alt text, caption)
and the estimated cost of the whole thread. A Delivery with that check is a thread; one without it is a single post. The count of posts a person leaves in the words must match the
recorded plan, or the send is refused in words.

**Light and dark.** An illustration is one picture however many files show it: a ``srcDark`` on the directive, or a second image whose file is the first one's ``.dark`` sibling, is the
same illustration (``illustrations``).

**Sending.** Caducus owns the transport. Papyrus hands it the whole ordered thread in one event (``channel.Broadcaster.submit_thread``), with the verified bytes' description of each picture and the
posts an earlier attempt already confirmed. Caducus reads back each confirmed post. A retry after a confirmed prefix hands over that prefix and Caducus continues after it, so no post is made
twice. When X's answer for a post is ambiguous Caducus stops and says so; Papyrus then blocks the Delivery and raises a flag asking a person to reconcile it (``RECONCILE_CODE``,
``reconcile``) and never posts the rest blindly.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Mapping, Sequence

from papyrus_content import fact_check
from papyrus_content.markus_renderer.content_markup import _ATTR_RE, _IMAGE_DIRECTIVE_RE
from papyrus_content.model_defaults import DEFAULT_LLM_MODEL

from .drafting import DRAFT_WEIGHT, DraftRefused, Llm, RuleLane, sentences, story_source
from .eligibility import StoryFacts
from .post import LINK, compose, live_markup, too_long_by, weighted_length
from .records import READY, RELEASE, RecordError, attempt_log, json_list, now_iso
from .rules import money
from .x_account import has_media_permission

SEPARATOR = "\n\n---\n\n"
CHECK = "thread"
SETTING = "articleThreads"
#: The code a Delivery is blocked under when X's answer for a post of the thread was ambiguous: nothing more is posted until a person has read the account and reconciled it.
RECONCILE_CODE = "thread outcome ambiguous: reconcile it against the account at X"
#: What X allows for a picture's alt text.
ALT_LIMIT = 1000

LEAD, ILLUSTRATION, SUMMARY, LINK_POST = "lead", "illustration", "summary", "link"
_MARKDOWN_IMAGE = re.compile(r"!\[(?P<alt>[^\]\n]*)\]\((?P<src>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
_HEADING = re.compile(r"^#{1,6}\s+(?P<title>.+?)\s*#*\s*$")
_BLANK = re.compile(r"\n[ \t]*\n")


# --- the setting and what a site needs before it is on ------------------------------------------------------------------------------------------------


def enabled(settings: Mapping[str, Any], story: StoryFacts) -> bool:
    """A Story is announced as a thread when the site turned threads on and the Story is an Article. A Post is never a thread."""
    return settings.get(SETTING) is True and story.story_type == "article"


def setting_refusal(proposed: Mapping[str, Any], scopes: Sequence[str], supported: bool) -> tuple[str, str] | None:
    """Why the proposed settings cannot be saved as they are, as ``(code, words)``, or None. Threads in a dry run need only their price (``settings.validate``). Turning them on for
    real needs the installed Caducus to post a thread and the connected account to be allowed to upload pictures."""
    if proposed.get(SETTING) is not True or proposed.get("mode") != "on":
        return None
    if not supported:
        return ("thread_unsupported", "The installed Caducus release cannot post a thread yet, so Articles cannot be announced as threads with announcements On. Nothing was sent.")
    if not has_media_permission(scopes):
        return ("media_scope_needed", "Reconnect the connected X account and grant it permission to upload media before announcing Articles as illustrated threads. Nothing was sent.")
    return None


# --- the Story's illustrations --------------------------------------------------------------------------------------------------------------------


@dataclass
class Illustration:
    """One published editorial illustration: its source, the dark counterpart when there is one, its alt text and caption, and the words around it that say what it helps explain."""

    index: int
    src: str
    alt: str
    caption: str = ""
    src_dark: str | None = None
    heading: str = ""
    before: str = ""

    def media(self) -> dict[str, Any]:
        return {"src": self.src, "srcDark": self.src_dark, "alt": self.alt, "caption": self.caption}


def _light_of(src: str) -> tuple[str, bool]:
    """The file a source stands for and whether it is the dark one of a pair (``figure.dark.png`` is the dark counterpart of ``figure.png``)."""
    match = re.fullmatch(r"(?P<stem>.+)\.dark(?P<ext>\.[A-Za-z0-9]+)", src)
    return (match["stem"] + match["ext"], True) if match else (src, False)


def _local(src: str) -> bool:
    return bool(src) and not src.lower().startswith(("http://", "https://", "data:", "//"))


def _paragraph(text: str) -> str:
    return " ".join(text.split())


def illustrations(body: str) -> list[Illustration]:
    """The distinct illustrations of an Article's body in the order they appear. An image the site does not host (a URL) is not one of its published illustrations; the same
    picture shown twice, and a picture and its dark counterpart, are one."""
    found: dict[str, Illustration] = {}
    heading, paragraph = "", ""
    for line in body.splitlines():
        text = line.strip()
        directive = _IMAGE_DIRECTIVE_RE.match(text)
        if directive:
            attrs = {m["key"]: next(value for value in (m["dq"], m["sq"], m["bare"]) if value is not None) for m in _ATTR_RE.finditer(directive["attrs"])}
            _add(found, attrs.get("src", ""), attrs.get("alt", ""), attrs.get("caption", ""), attrs.get("srcDark"), heading, paragraph)
            continue
        titled = _HEADING.match(text)
        if titled:
            heading, paragraph = titled["title"], ""
            continue
        for image in _MARKDOWN_IMAGE.finditer(text):
            _add(found, image["src"], image["alt"], "", None, heading, paragraph)
        words = _MARKDOWN_IMAGE.sub("", text).strip()
        if words and not words.startswith("::"):
            paragraph = _paragraph(words)
    return list(found.values())


def _add(found: dict[str, Illustration], src: str, alt: str, caption: str, src_dark: str | None, heading: str, before: str) -> None:
    if not _local(src):
        return
    light, is_dark = _light_of(src)
    existing = found.get(light)
    if existing is not None:
        if is_dark and existing.src_dark is None:
            existing.src_dark = src
        elif src_dark and existing.src_dark is None:
            existing.src_dark = src_dark
        if not existing.alt and alt:
            existing.alt = _paragraph(alt)
        return
    found[light] = Illustration(index=len(found), src=light, alt=_paragraph(alt), caption=_paragraph(caption), src_dark=(src if is_dark else src_dark) or None, heading=heading, before=before)


def sections_of(body: str) -> list[dict[str, str]]:
    """The body's sections as ``{"heading", "text"}``: the words under each heading, without the pictures and directives, so a summary can be written from them."""
    sections: list[dict[str, str]] = []
    heading, lines = "", []

    def close() -> None:
        text = _paragraph(" ".join(lines))
        if text:
            sections.append({"heading": heading, "text": text})

    for line in body.splitlines():
        text = line.strip()
        titled = _HEADING.match(text)
        if titled:
            close()
            heading, lines = titled["title"], []
        elif text and not text.startswith("::") and not _MARKDOWN_IMAGE.fullmatch(text):
            lines.append(text)
    close()
    return sections


# --- the thread as words ---------------------------------------------------------------------------------------------------------------------------


@dataclass
class Post:
    """One post of the thread: what it is (``lead``, ``illustration``, ``summary`` or ``link``), its words, and the illustration it carries (``media``) when it is one."""

    kind: str
    text: str
    media: dict[str, Any] | None = None


def join_posts(texts: Sequence[str]) -> str:
    return SEPARATOR.join(texts)


def split_posts(text: str) -> list[str]:
    """The posts of the words, in order. A text with no separator is one post."""
    return [part.strip() for part in re.split(r"\n[ \t]*\n---[ \t]*\n[ \t]*\n", text.strip()) if part.strip()]


def is_thread_text(text: str) -> bool:
    return len(split_posts(text)) > 1


def _one_post(text: str) -> str:
    """A drafted post with no blank line in it (a blank line is what the words use to separate blocks) and no line that is only the separator."""
    cleaned = _BLANK.sub("\n", str(text or "").strip())
    return "\n".join(line for line in cleaned.splitlines() if line.strip() != "---").strip()


def plan_of(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """The recorded plan of a Delivery that is a thread, or None for a single post."""
    return next((check for check in json_list(row.get("checks")) if check.get("name") == CHECK), None)


def is_thread(row: Mapping[str, Any]) -> bool:
    return plan_of(row) is not None


class ThreadMismatch(RecordError):
    """The words no longer match the recorded plan (a person added or removed a post), so the pictures cannot be placed. Nothing is sent."""


def posts_of(row: Mapping[str, Any], text: str) -> list[Post]:
    """The thread to send: each post of the words with its recorded kind and picture. Refused when the words and the plan disagree, or when the last post is not the one with the link."""
    plan = plan_of(row)
    if plan is None:
        raise ThreadMismatch(f"{row.get('id')} is not a thread.")
    recorded = plan.get("posts") or []
    texts = split_posts(text)
    if len(texts) != len(recorded):
        raise ThreadMismatch(f"The words of {row.get('id')} have {len(texts)} posts and the thread plan has {len(recorded)}; a person added or removed a post, so the pictures cannot be placed. Nothing was sent.")
    posts = [Post(entry["kind"], words, entry.get("media")) for entry, words in zip(recorded, texts)]
    if posts[-1].kind != LINK_POST or not LINK.search(posts[-1].text):
        raise ThreadMismatch(f"The last post of {row.get('id')} must carry the Story's link. Nothing was sent.")
    return posts


# --- the cost ---------------------------------------------------------------------------------------------------------------------------------------


def estimate(posts: Sequence[Post], prices: Mapping[str, Any]) -> dict[str, Any]:
    """What the whole thread would cost at the site's price list: every post at the plain price, the last one at the link price, and each picture's upload. ``total`` is None, and
    ``missing`` names the price, when a price the thread needs is not set."""
    uploads = sum(1 for post in posts if post.media)
    plain, linked, upload = money(prices.get("createPost")), money(prices.get("createPostWithUrl")), money(prices.get("mediaUpload"))
    missing = [name for name, value, needed in (("createPost", plain, len(posts) > 1), ("createPostWithUrl", linked, True), ("mediaUpload", upload, uploads > 0)) if needed and value is None]
    total = None if missing else (plain or Decimal(0)) * (len(posts) - 1) + (linked or Decimal(0)) + (upload or Decimal(0)) * uploads
    return {"posts": len(posts), "uploads": uploads, "total": f"{total:.3f}" if total is not None else None, "missing": missing, "pricesAsOf": prices.get("asOf")}


# --- drafting -----------------------------------------------------------------------------------------------------------------------------------------

SYSTEM = (
    "You write an announcement thread for a publication's X account about an Article that was just published. Use only what the Article says: add no fact, number, name, quotation or claim "
    "that is not in it, and make no claim of firstness, proof or certainty it does not make. Keep every qualifier and attribution it uses (many, some, most, may, officials say): a shorter post "
    "is better than an overstated one. Do not include a link, a mention, a hashtag or a cashtag in any post. Write in the publication's voice, following the guidelines.\n\n"
    "The thread is: `lead`, then `entries`, then `closing`.\n"
    "- `lead` opens with the idea of the Article, in a sentence a reader would stop for. It is never a link and never a summary of the whole piece.\n"
    "- `entries` are the posts in between, in the order a reader should meet them. For each illustration given, one entry with that illustration's number in `illustration` and one claim or point "
    "in `text` that the picture helps explain, said so a reader who sees the picture understands why it is there. Every illustration appears exactly once and the entries keep the "
    "illustrations in the order given. Between them, add an entry with `illustration` -1 (a text-only section summary) only where a section of the Article advances the story and no picture covers it. "
    "Add none just to have more posts: the number of posts follows from the Article.\n"
    "- `closing` is the line before the Article's link, which is added after it: say what the reader will find in the full Article.\n"
    "Each post's words, with the link on the last one, may weigh at most {limit} on X (most letters count 1, emoji and many non-Latin characters count 2). Put no blank line inside a post.\n\n{guidelines}"
)
SCHEMA = {
    "type": "json_schema", "name": "announcement_thread", "strict": True,
    "schema": {"type": "object", "additionalProperties": False, "required": ["lead", "entries", "closing"],
               "properties": {"lead": {"type": "string"}, "closing": {"type": "string"},
                              "entries": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["illustration", "text"],
                                                                      "properties": {"illustration": {"type": "integer"}, "text": {"type": "string"}}}}}},
}


@dataclass
class ThreadDraft:
    """A drafted thread, shaped like ``drafting.Draft`` where the announce agent reads one: ``post`` is the words, ``passed`` and ``failures`` come from the checks."""

    posts: list[Post]
    link: str
    model: str
    checks: list[dict[str, Any]] = field(default_factory=list)
    redrafts: int = 0

    @property
    def text(self) -> str:
        return join_posts([post.text for post in self.posts])

    @property
    def post(self) -> str:
        return self.text

    @property
    def weight(self) -> int:
        """The weight of the heaviest post: each post is held to X's limit by itself, so this is the one that matters."""
        return max(weighted_length(post.text) for post in self.posts)

    hashtags: list[str] = field(default_factory=list)   # a thread proposes none

    @property
    def passed(self) -> bool:
        return all(check["passed"] for check in self.checks)

    @property
    def failures(self) -> list[str]:
        return [message for check in self.checks if not check["passed"] for message in check["problems"]]


def prompt(story: StoryFacts, guidelines: str, pictures: Sequence[Illustration]) -> tuple[str, str]:
    system = SYSTEM.format(limit=DRAFT_WEIGHT, guidelines=guidelines)
    content = {"title": story.title, "dek": story.dek, "summary": story.summary,
               "illustrations": [{"illustration": picture.index, "alt": picture.alt, "caption": picture.caption, "section": picture.heading, "textBefore": picture.before} for picture in pictures],
               "sections": sections_of(story.body)}
    return system, json.dumps(content, ensure_ascii=False)


def _assemble(answer: Mapping[str, Any], pictures: Sequence[Illustration], link: str) -> tuple[list[Post], list[str]]:
    """The posts the model's answer makes, and the problems of its shape (an illustration missing, repeated, out of order or unknown)."""
    problems: list[str] = []
    posts = [Post(LEAD, _one_post(answer.get("lead")))]
    seen: list[int] = []
    for entry in answer.get("entries") or []:
        number, text = entry.get("illustration"), _one_post(entry.get("text"))
        if number == -1:
            posts.append(Post(SUMMARY, text))
        elif isinstance(number, int) and 0 <= number < len(pictures):
            seen.append(number)
            posts.append(Post(ILLUSTRATION, text, pictures[number].media()))
        else:
            problems.append(f"The thread names illustration {number}, which the Article does not have")
    missing = [picture.index for picture in pictures if picture.index not in seen]
    if missing:
        problems.append("The thread leaves out illustration " + ", ".join(str(number) for number in missing))
    if len(seen) != len(set(seen)):
        problems.append("The thread uses an illustration more than once")
    if seen != sorted(seen):
        problems.append("The thread puts the illustrations in a different order than the Article")
    posts.append(Post(LINK_POST, compose(_one_post(answer.get("closing")), link)))
    return posts, problems


def check_posts(posts: Sequence[Post], link: str, story: StoryFacts, structure: Sequence[str], *, judge: fact_check.Judge, rule_lane: RuleLane | None,
                prices: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every check of a thread, all run so a person sees every problem at once: the shape, each post's length, invented markup and links, each picture's alt text, the price list's
    cover of the cost, the editorial rules, and the facts (every sentence of every post against the Article's own text)."""
    checks = [{"name": "structure", "passed": not structure and all(post.text for post in posts), "problems": [*structure, *(f"Post {number} is empty" for number, post in enumerate(posts, 1) if not post.text)]}]
    length = [f"Post {number} is too long for X by {too_long_by(post.text)} characters" for number, post in enumerate(posts, 1) if too_long_by(post.text)]
    checks.append({"name": "length", "passed": not length, "problems": length})
    markup: list[str] = []
    for number, post in enumerate(posts, 1):
        words = LINK.sub("", post.text) if post.kind == LINK_POST else post.text
        markup += [f"Post {number} may not invent {found}: it is not in the Article" for found in live_markup(words, story_source(story))]
        if post.kind != LINK_POST and re.search(r"https?://|www\.", post.text):
            markup.append(f"Post {number} has a link; only the last post carries the Article's link")
        if post.kind == LINK_POST and (post.text.count(link) != 1 or len(LINK.findall(post.text)) != 1 or not post.text.endswith(link)):
            markup.append("The last post carries exactly one link, the Article's, at its end")
    checks.append({"name": "markup", "passed": not markup, "problems": markup})
    media = [f"The illustration {post.media['src']} has no alt text" if not post.media["alt"] else f"The alt text of {post.media['src']} is longer than the {ALT_LIMIT} characters X allows"
             for post in posts if post.media and (not post.media["alt"] or len(post.media["alt"]) > ALT_LIMIT)]
    checks.append({"name": "media", "passed": not media, "problems": media})
    cost = estimate(posts, prices)
    checks.append({"name": "cost", "passed": not cost["missing"], "problems": [f"The thread cannot be priced: set the {', '.join(cost['missing'])} price in the announcement settings"] if cost["missing"] else []})
    if rule_lane is not None:
        problems = rule_lane("\n\n".join(LINK.sub("", post.text).strip() for post in posts))
        checks.append({"name": "rules", "passed": not problems, "problems": problems})
    claims = [{"claim": sentence, "sources": ["story"]} for post in posts for sentence in sentences(LINK.sub("", post.text) if post.kind == LINK_POST else post.text)]
    if claims:
        report = fact_check.check_claims(claims, {"story": story_source(story)}, judge=judge, titles={"story": story.title})
        held = [row for row in report["claims"] if row["verdict"] != fact_check.VERIFIED]
        problems = [f"This claim is not in the Article: {row['claim']}" if row["verdict"] != fact_check.UNCHECKED else f"This claim could not be checked: {row['claim']}" for row in held]
    else:
        problems = ["The draft is empty"]
    checks.append({"name": "facts", "passed": not problems, "problems": problems})
    return checks


def plan_record(posts: Sequence[Post], prices: Mapping[str, Any]) -> dict[str, Any]:
    """The check that makes a Delivery a thread: what each post is and carries, and what the thread would cost. Always passed; it is a record, not a check of the words."""
    return {"name": CHECK, "passed": True, "problems": [], "posts": [{"kind": post.kind, "media": post.media} for post in posts], "estimate": estimate(posts, prices)}


def draft_thread(story: StoryFacts, link: str, *, guidelines: str, llm: Llm, judge: fact_check.Judge, rule_lane: RuleLane | None = None, model: str = DEFAULT_LLM_MODEL,
                 prices: Mapping[str, Any] | None = None) -> ThreadDraft:
    """One model call, then every check; one retry when the only failures are the length or the facts. Returns the draft with its checks; it goes out only when ``passed``."""
    if not guidelines.strip():
        raise DraftRefused("This publication has no writing guidelines, so there is no voice to draft in. Save them with papyrus guidelines save-version --kind writing.")
    pictures = illustrations(story.body)
    system, user = prompt(story, guidelines, pictures)
    prices = prices or {}
    draft = _once(story, link, system, user, pictures, llm=llm, judge=judge, rule_lane=rule_lane, model=model, prices=prices)
    failed = {check["name"] for check in draft.checks if not check["passed"]}
    if not failed or not failed <= {"length", "facts"}:
        return draft
    feedback = {"previousThread": {"lead": draft.posts[0].text, "entries": [{"illustration": _number(post, pictures), "text": post.text} for post in draft.posts[1:-1]]},
                "problems": [problem for check in draft.checks if not check["passed"] for problem in check["problems"]],
                "instruction": "Write the thread again from the same Article: shorter where a post was too long, and keeping the qualifiers and attributions where a claim was not in the Article."}
    second = _once(story, link, system, json.dumps({**json.loads(user), **feedback}, ensure_ascii=False), pictures, llm=llm, judge=judge, rule_lane=rule_lane, model=model, prices=prices)
    second.redrafts = 1
    return second


def _number(post: Post, pictures: Sequence[Illustration]) -> int:
    return next((picture.index for picture in pictures if post.media and picture.src == post.media["src"]), -1)


def _once(story: StoryFacts, link: str, system: str, user: str, pictures: Sequence[Illustration], *, llm: Llm, judge: fact_check.Judge, rule_lane: RuleLane | None, model: str,
          prices: Mapping[str, Any]) -> ThreadDraft:
    posts, structure = _assemble(llm(system, user, SCHEMA) or {}, pictures, link)
    checks = check_posts(posts, link, story, structure, judge=judge, rule_lane=rule_lane, prices=prices)
    checks.append(plan_record(posts, prices))
    return ThreadDraft(posts=posts, link=link, model=model, checks=checks)


# --- sending --------------------------------------------------------------------------------------------------------------------------------------------


def posted_before(row: Mapping[str, Any]) -> list[str]:
    """The posts of this thread that earlier attempts confirmed, in order: what a retry hands over so Caducus continues after them and posts none twice."""
    return [str(post_id) for entry in json_list(row.get("attempts")) for post_id in entry.get("posted") or []]


def reconcile(deliveries: Any, row: Mapping[str, Any], posted: Sequence[str], *, by: str, now: str | None = None) -> dict[str, Any]:
    """A person read the account at X and says which posts of the thread are there, in order (``posted``: the ids of the confirmed prefix, all of it). The attempt that was ambiguous
    records them and the Delivery goes back to ready, so the next attempt continues after them. Refused when ``posted`` is not the whole of what the attempts confirmed and more of
    the thread, in order, so a prefix is never shortened by mistake."""
    log = attempt_log(row)
    if not log:
        raise RecordError(f"{row['id']} has no attempt to reconcile.")
    known = posted_before(row)
    ids = [str(post_id) for post_id in posted]
    if ids[: len(known)] != known:
        raise RecordError(f"The posts named for {row['id']} do not start with the ones already confirmed ({', '.join(known) or 'none'}); a confirmed post is never dropped.")
    last = dict(log[-1])
    last["posted"] = [*(last.get("posted") or []), *ids[len(known):]]
    changed = deliveries._change(row, {"attempts": [*log[:-1], last], "state": READY, "blockedReason": None}, by=by, note=f"thread reconciled by {by}: {len(ids)} posts confirmed", now=now)
    now = now or now_iso()
    return deliveries.wait_until(changed, now, RELEASE, by=by, now=now)
