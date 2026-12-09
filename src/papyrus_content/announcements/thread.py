"""An Article announced on X as an illustrated thread (PPY-3a265b).

A Post keeps its one X post. An Article, on a site that turned ``articleThreads`` on, is announced as a thread: a lead that gives the idea (never a link), one post for each distinct
published illustration with its alt text and the one point it helps explain, text-only section summaries where they advance the story, and one last post with the canonical link. It
is the same Announcement and the same X Delivery as a single post, not a second pipeline: the schedule, eligibility, review policy, edit window, approval, pause, budget, post spacing,
dry run and the link check all apply to it as they do to one post.

**On the Delivery (PPY-6e1170).** A thread is a list of posts, each ``{text, kind, picture}``, and every save is one new version of the whole list. The words file of a version is the posts'
words joined by a line holding only ``---`` (``SEPARATOR``), derived when the version is written, so the editor, the versions and the hash that guards a send work on them as they do on
any words. The catalog holds no text, so the version's log line (``posts``) records the rest of each post: its kind and the picture it carries (source, dark source, alt text, caption).
A Delivery whose sendable version has ``posts`` is a thread; ``posts_of`` puts words and structure back together. A person edits it with ``show-thread`` and ``save-thread``
(``validate`` refuses, in plain words and with nothing saved, a link anywhere but the last post, a picture that is not one of the Story's published illustrations or has no alt text, a post
over X's weight, a picture used twice and fewer than two posts). A thread drafted before this, which recorded a check named ``thread`` beside its words, is still read (``legacy_posts``)
and becomes a structured one with the first ``save-thread``.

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
from .post import LINK, MAXIMUM_WEIGHT, compose, live_markup, too_long_by, weighted_length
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

    def picture(self) -> dict[str, Any]:
        return {"source": self.src, "sourceDark": self.src_dark, "alt": self.alt, "caption": self.caption}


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
    """One post of the thread: what it is (``lead``, ``illustration``, ``summary`` or ``link``), its words, and the picture it carries (``picture``: source, sourceDark, alt, caption) or None."""

    kind: str
    text: str
    picture: dict[str, Any] | None = None

    def record(self) -> dict[str, Any]:
        return {"text": self.text, "kind": self.kind, "picture": dict(self.picture) if self.picture else None}


POSTS = "posts"
KINDS = (LEAD, ILLUSTRATION, SUMMARY, LINK_POST)
PICTURE_FIELDS = ("source", "sourceDark", "alt", "caption")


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


def words_of(posts: Sequence[Post]) -> str:
    """The words file of a thread: the posts' words, derived from the posts."""
    return join_posts([post.text for post in posts])


def structure_of(posts: Sequence[Post]) -> list[dict[str, Any]]:
    """What the catalog keeps of a thread beside its words (which are in S3): each post's kind and picture. The version's log line holds it as ``posts``."""
    return [{"kind": post.kind, "picture": dict(post.picture) if post.picture else None} for post in posts]


def plan_of(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """The plan a thread drafted before PPY-6e1170 recorded as a check beside its words, or None. New threads record ``posts`` on each version instead."""
    return next((check for check in json_list(row.get("checks")) if check.get("name") == CHECK), None)


def _sendable(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
    from .delivery_text import sendable_entry

    return sendable_entry(row) if row.get("version") is not None else None


def is_thread(row: Mapping[str, Any]) -> bool:
    """A Delivery is a thread when the version that would go out records ``posts``, or it is an older thread with a recorded plan."""
    entry = _sendable(row)
    return bool(entry and entry.get(POSTS)) or plan_of(row) is not None


class ThreadMismatch(RecordError):
    """The words and the recorded structure of a thread disagree (an older thread that a person's words changed, or a damaged record), so the pictures cannot be placed. Nothing is sent."""


class ThreadRefused(RecordError):
    """A thread that does not meet the rules, with every problem in plain words. Nothing is saved."""

    code = "constraint_conflict"

    def __init__(self, problems: Sequence[str]):
        self.problems = list(problems)
        super().__init__("The thread was not saved: " + "; ".join(self.problems) + ". Nothing was saved.")


def legacy_posts(plan: Mapping[str, Any], text: str, delivery: str = "this Delivery") -> list[Post]:
    """A thread drafted before PPY-6e1170 as structured posts: its words split at the separator, each with the kind and picture its recorded plan names."""
    recorded = plan.get("posts") or []
    texts = split_posts(text)
    if len(texts) != len(recorded):
        raise ThreadMismatch(f"The words of {delivery} have {len(texts)} posts and the thread plan has {len(recorded)}, so the pictures cannot be placed. Nothing was sent.")

    def picture(media: Mapping[str, Any] | None) -> dict[str, Any] | None:
        return None if not media else {"source": media.get("src"), "sourceDark": media.get("srcDark"), "alt": media.get("alt") or "", "caption": media.get("caption") or ""}
    return [Post(entry["kind"], words, picture(entry.get("media"))) for entry, words in zip(recorded, texts)]


def with_words(structure: Sequence[Mapping[str, Any]], text: str, delivery: str = "this Delivery") -> list[Post]:
    """The posts of a version: its words split at the separator, each with the kind and picture the version's log line (``posts``) records."""
    texts = split_posts(text)
    if len(texts) != len(structure):
        raise ThreadMismatch(f"The words of {delivery} have {len(texts)} posts and its record of the thread has {len(structure)}, so the pictures cannot be placed. Nothing was sent.")
    return [Post(str(entry.get("kind") or ""), words, dict(entry["picture"]) if entry.get("picture") else None) for entry, words in zip(structure, texts)]


def posts_in(row: Mapping[str, Any], entry: Mapping[str, Any] | None, text: str) -> list[Post]:
    """The posts of one version (its log line ``entry`` and its words ``text``): structured, or an older thread's words and recorded plan. Refused when the version is no thread."""
    if entry and entry.get(POSTS):
        return with_words(entry[POSTS], text, str(row.get("id")))
    plan = plan_of(row)
    if plan is None:
        raise ThreadMismatch(f"{row.get('id')} is not a thread.")
    return legacy_posts(plan, text, str(row.get("id")))


def posts_of(row: Mapping[str, Any], text: str) -> list[Post]:
    """The thread to send: the posts of the version that goes out, with their kinds and pictures. Refused when the words and the record disagree, or when the last post is not the one with the link."""
    posts = posts_in(row, _sendable(row), text)
    if posts[-1].kind != LINK_POST or not LINK.search(posts[-1].text):
        raise ThreadMismatch(f"The last post of {row.get('id')} must carry the Story's link. Nothing was sent.")
    return posts


# --- the rules a saved thread meets (PPY-6e1170) ---------------------------------------------------------------------------------------------------


def parse_posts(raw: Any, available: Sequence[Illustration] | None = None) -> list[Post]:
    """The posts a person or an agent gives (a list of ``{text, kind, picture}``), checked for their shape and with each picture matched to the Story's illustration it names. Every problem is
    collected and refused together. ``available`` None leaves the pictures as given (the shape is all that is checked)."""
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or not all(isinstance(item, Mapping) for item in raw):
        raise ThreadRefused(["Give the thread as a list of posts, each with text, kind and picture"])
    problems: list[str] = []
    posts: list[Post] = []
    by_source = {picture.src: picture for picture in available or ()}
    for number, item in enumerate(raw, 1):
        unknown = sorted(set(item) - {"text", "kind", "picture", "number"})
        if unknown:
            problems.append(f"Post {number} has {', '.join(repr(name) for name in unknown)}, which a post does not have (a post has text, kind and picture)")
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            problems.append(f"Post {number} has no words")
            text = ""
        kind = item.get("kind")
        if kind not in KINDS:
            problems.append(f"Post {number} is of kind {kind!r}; a post is one of {', '.join(KINDS)}")
        picture = item.get("picture")
        if picture is not None and not isinstance(picture, Mapping):
            problems.append(f"The picture of post {number} is {picture!r}; give source, sourceDark, alt and caption, or null for no picture")
            picture = None
        shaped = None
        if picture is not None:
            bad = sorted(set(picture) - set(PICTURE_FIELDS))
            if bad:
                problems.append(f"The picture of post {number} has {', '.join(repr(name) for name in bad)}, which a picture does not have (it has {', '.join(PICTURE_FIELDS)})")
            source = str(picture.get("source") or "").strip()
            light, _ = _light_of(source)
            shaped = {"source": light if source else None, "sourceDark": (str(picture.get("sourceDark") or "").strip() or None),
                      "alt": _paragraph(str(picture.get("alt") or "")), "caption": _paragraph(str(picture.get("caption") or ""))}
            if available is not None and source:
                known = by_source.get(light)
                if known is None:
                    problems.append(f"The picture of post {number}, {source}, is not one of the Story's published illustrations" + _offered(available))
                else:
                    if shaped["sourceDark"] not in (None, known.src_dark):
                        problems.append(f"The dark picture of post {number}, {shaped['sourceDark']}, is not the dark version of {light}" + (f" ({known.src_dark})" if known.src_dark else " (it has none)"))
                    shaped["sourceDark"] = known.src_dark
        posts.append(Post(str(kind or ""), text.strip(), shaped))
    if problems:
        raise ThreadRefused(problems)
    return posts


def posts_as_given(raw: Any) -> list[Post]:
    """The posts of an unsaved thread for a preview: as given, with no rule applied, so a post with no words yet or a picture not yet chosen is shown with its problems instead of refused. A save
    goes through ``parse_posts`` and ``validate``; a preview only reads. Anything that is not a list of posts is refused as ``parse_posts`` refuses it."""
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or not all(isinstance(item, Mapping) for item in raw):
        raise ThreadRefused(["Give the thread as a list of posts, each with text, kind and picture"])
    posts: list[Post] = []
    for item in raw:
        picture = item.get("picture")
        shaped = None
        if isinstance(picture, Mapping):
            source = str(picture.get("source") or "").strip()
            shaped = {"source": _light_of(source)[0] if source else None, "sourceDark": (str(picture.get("sourceDark") or "").strip() or None),
                      "alt": _paragraph(str(picture.get("alt") or "")), "caption": _paragraph(str(picture.get("caption") or ""))}
        posts.append(Post(str(item.get("kind") or ""), str(item.get("text") or "").strip(), shaped))
    return posts


def _offered(available: Sequence[Illustration]) -> str:
    return "; its illustrations are " + ", ".join(picture.src for picture in available) if available else "; it has none"


def analyze(posts: Sequence[Post], *, link: str | None = None, available: Sequence[Illustration] | None = None) -> dict[str, Any]:
    """Every rule of a thread, kept apart so a preview can show each where it belongs: ``posts`` is one dict for each post, of the problems of its ``length``, its ``words`` and its ``picture`` and ``thread``
    is the rules of the whole (the count, a link anywhere but last, a picture used twice, alt text). ``link`` is the Story's canonical link the last post must carry, when it is known;
    ``available`` the Story's illustrations a picture must be one of, when they are known."""
    per_post: list[dict[str, list[str]]] = [{"length": [], "words": [], "picture": []} for _ in posts]
    whole: dict[str, list[str]] = {"count": [], "link": [], "duplicates": [], "alt": []}
    if len(posts) < 2:
        whole["count"].append("A thread has at least two posts: the lead and the post with the Story's link")
    last = len(posts) - 1
    seen: dict[str, int] = {}
    known = {picture.src for picture in available} if available is not None else None
    for index, post in enumerate(posts):
        number = index + 1
        found_here = per_post[index]
        over = too_long_by(post.text)
        if over:
            found_here["length"].append(f"Post {number} is too long for X by {over} (it weighs {weighted_length(post.text)} of {MAXIMUM_WEIGHT})")
        if not post.text.strip():
            found_here["words"].append(f"Post {number} has no words")
        if any(line.strip() == "---" for line in post.text.splitlines()):
            found_here["words"].append(f"Post {number} has a line holding only ---, which separates posts; take it out")
        if index != last and (LINK.search(post.text) or re.search(r"www\.", post.text)):
            whole["link"].append(f"Post {number} has a link; only the last post carries the Story's link")
        if post.kind == LINK_POST and index != last:
            found_here["words"].append(f"Post {number} is of kind link, which only the last post is")
        if post.picture:
            source, alt = post.picture.get("source"), post.picture.get("alt") or ""
            if not source:
                found_here["picture"].append(f"The picture of post {number} names no source")
            elif known is not None and source not in known:
                found_here["picture"].append(f"The picture of post {number}, {source}, is not one of the Story's published illustrations")
            if not alt:
                whole["alt"].append(f"The picture of post {number}{f', {source},' if source else ''} has no alt text")
            elif len(alt) > ALT_LIMIT:
                whole["alt"].append(f"The alt text of post {number}'s picture is {len(alt)} characters; X allows {ALT_LIMIT}")
            if source:
                if source in seen:
                    whole["duplicates"].append(f"The picture {source} is on post {seen[source]} and on post {number}; a picture is used once")
                else:
                    seen[source] = number
    if posts:
        final = posts[last]
        if final.kind != LINK_POST:
            whole["link"].append(f"The last post (post {last + 1}) is of kind {final.kind or 'none'}; it must be the link post")
        found = LINK.findall(final.text)
        if len(found) != 1:
            whole["link"].append(f"The last post must carry the Story's link once; it has {len(found)}")
        elif link is not None and found[0] != link:
            whole["link"].append(f"The last post's link is {found[0]}, not the Story's canonical link {link}")
    return {"posts": per_post, "thread": whole}


def problems_of(analysis: Mapping[str, Any]) -> list[str]:
    """Every problem of an analysis: the whole thread's first, then each post's, in the order a person reads the thread."""
    return [*(problem for found in analysis["thread"].values() for problem in found), *(problem for post in analysis["posts"] for found in post.values() for problem in found)]


def validate(posts: Sequence[Post], *, link: str | None = None, available: Sequence[Illustration] | None = None) -> list[Post]:
    """The posts, when they meet every rule; otherwise ``ThreadRefused`` with every problem. Nothing is saved by a refusal."""
    problems = problems_of(analyze(posts, link=link, available=available))
    if problems:
        raise ThreadRefused(problems)
    return list(posts)


def restate(structure: Sequence[Mapping[str, Any]], text: str, delivery: str) -> list[dict[str, Any]]:
    """The record of a thread after someone saved only its words: the same kinds and pictures, with the words as the new posts. Refused in words when the words make a different number of posts
    (a person who adds, removes or reorders posts saves the posts with ``save-thread``) or break a rule a words-only save can break (a post too long, a link before the last post)."""
    texts = split_posts(text)
    if len(texts) != len(structure):
        raise ThreadRefused([f"{delivery} is a thread of {len(structure)} posts and these words make {len(texts)}; add, remove or reorder posts, or change a picture, by saving the posts "
                             f"(papyrus announcements show-thread, then save-thread)"])
    posts = with_words(structure, text, delivery)
    problems = problems_of(analyze(posts))
    if problems:
        raise ThreadRefused(problems)
    return structure_of(posts)


def document_of(delivery: str, version: int, posts: Sequence[Post], available: Sequence[Illustration]) -> dict[str, Any]:
    """The thread as a person edits it: the Delivery and version read, the Story's link, the ``posts`` to change, and ``illustrations``, the pictures a post may carry (which post has each
    now). ``save-thread`` reads ``posts``; the rest is for the reader and is ignored."""
    used = {post.picture["source"]: number for number, post in enumerate(posts, 1) if post.picture and post.picture.get("source")}
    return {"delivery": delivery, "version": version, "link": canonical_link(posts), "posts": [post.record() for post in posts],
            "illustrations": [{**picture.picture(), "usedByPost": used.get(picture.src)} for picture in available]}


def document_yaml(document: Mapping[str, Any]) -> str:
    """The document as YAML, a post's words as a block so a person reads and edits them as they are."""
    import yaml

    class Dumper(yaml.SafeDumper):
        pass

    def block(dumper: yaml.SafeDumper, value: str) -> Any:
        multiline = "\n" in value and not any(line != line.rstrip() for line in value.splitlines())
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if multiline else None)

    Dumper.add_representer(str, block)
    return yaml.dump(dict(document), Dumper=Dumper, sort_keys=False, allow_unicode=True, default_flow_style=False, width=1000)


def estimate_words(estimate: Mapping[str, Any]) -> str:
    """What the thread's estimate says, in a sentence: the total, or what price is missing."""
    if estimate.get("unavailable"):
        return f"The thread could not be priced: {estimate['unavailable']}."
    if estimate.get("missing"):
        return "The thread cannot be priced: set the " + ", ".join(f"{name} price" for name in estimate["missing"]) + " in the announcement settings."
    return f"Estimated cost of the thread: ${estimate['total']} for {estimate['posts']} posts and {estimate['uploads']} picture uploads."


def canonical_link(posts: Sequence[Post]) -> str | None:
    """The link a thread carries: the one in its last post."""
    found = LINK.findall(posts[-1].text) if posts else []
    return found[-1] if found else None


# --- the cost ---------------------------------------------------------------------------------------------------------------------------------------


def estimate(posts: Sequence[Post], prices: Mapping[str, Any]) -> dict[str, Any]:
    """What the whole thread would cost at the site's price list: every post at the plain price, the last one at the link price, and each picture's upload. ``total`` is None, and
    ``missing`` names the price, when a price the thread needs is not set."""
    uploads = sum(1 for post in posts if post.picture)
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
            posts.append(Post(ILLUSTRATION, text, pictures[number].picture()))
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
    media = [f"The illustration {post.picture['source']} has no alt text" if not post.picture["alt"] else f"The alt text of {post.picture['source']} is longer than the {ALT_LIMIT} characters X allows"
             for post in posts if post.picture and (not post.picture["alt"] or len(post.picture["alt"]) > ALT_LIMIT)]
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
    return next((picture.index for picture in pictures if post.picture and picture.src == post.picture["source"]), -1)


def _once(story: StoryFacts, link: str, system: str, user: str, pictures: Sequence[Illustration], *, llm: Llm, judge: fact_check.Judge, rule_lane: RuleLane | None, model: str,
          prices: Mapping[str, Any]) -> ThreadDraft:
    posts, structure = _assemble(llm(system, user, SCHEMA) or {}, pictures, link)
    checks = check_posts(posts, link, story, structure, judge=judge, rule_lane=rule_lane, prices=prices)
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
