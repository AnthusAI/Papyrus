"""A multi-post X thread, written by a person (PPY-3a265b, PPY-6e1170, PPY-0459bb).

A thread is a person's work: an Article's editor writes it alongside the article (``story_thread.py``), as the Story's one X Delivery. The machine never drafts a thread; the announce agent
announces a Story with a single post unless a person wrote a thread. A hand-written thread is the same Announcement and the same X Delivery as a single post, not a second pipeline: the schedule,
review policy, approval, pause, budget, post spacing, dry run and the link check all apply to it as they do to one post. The thread is a lead, a post for each picture the editor chose
from the article's illustrations with its alt text, any text-only posts, and one last post with the canonical link.

**On the Delivery (PPY-6e1170).** A thread is a list of posts, each ``{text, kind, picture}``, and every save is one new version of the whole list. The words file of a version is the posts'
words joined by a line holding only ``---`` (``SEPARATOR``), derived when the version is written, so the editor, the versions and the hash that guards a send work on them as they do on
any words. The catalog holds no text, so the version's log line (``posts``) records the rest of each post: its kind and the picture it carries (source, dark source, alt text, caption).
A Delivery whose sendable version has ``posts`` is a thread; ``posts_of`` puts words and structure back together. A person edits it with ``threads show`` and ``threads save-revision``
(``validate`` refuses, in plain words and with nothing saved, a link anywhere but the last post, a picture that is not one of the Story's published illustrations or has no alt text, a post
over X's weight, a picture used twice and fewer than two posts). A thread drafted before this, which recorded a check named ``thread`` beside its words, is still read (``legacy_posts``)
and becomes a structured one with the first ``threads save-revision``.

**Light and dark.** An illustration is one picture however many files show it: a ``srcDark`` on the directive, or a second image whose file is the first one's ``.dark`` sibling, is the
same illustration (``illustrations``).

**Sending.** Caducus owns the transport. Papyrus hands it the whole ordered thread in one event (``channel.Broadcaster.submit_thread``), with the verified bytes' description of each picture and the
posts an earlier attempt already confirmed. Caducus reads back each confirmed post. A retry after a confirmed prefix hands over that prefix and Caducus continues after it, so no post is made
twice. When X's answer for a post is ambiguous Caducus stops and says so; Papyrus then blocks the Delivery and raises a flag asking a person to reconcile it (``RECONCILE_CODE``,
``reconcile``) and never posts the rest blindly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Sequence

from papyrus_content.markus_renderer.content_markup import _ATTR_RE, _IMAGE_DIRECTIVE_RE

from .post import LINK, MAXIMUM_WEIGHT, too_long_by, weighted_length
from .records import READY, RELEASE, RecordError, attempt_log, json_list, now_iso
from .rules import money

SEPARATOR = "\n\n---\n\n"
CHECK = "thread"
#: The code a Delivery is blocked under when X's answer for a post of the thread was ambiguous: nothing more is posted until a person has read the account and reconciled it.
RECONCILE_CODE = "thread outcome ambiguous: reconcile it against the account at X"
#: What X allows for a picture's alt text.
ALT_LIMIT = 1000

LEAD, ILLUSTRATION, SUMMARY, LINK_POST = "lead", "illustration", "summary", "link"
_MARKDOWN_IMAGE = re.compile(r"!\[(?P<alt>[^\]\n]*)\]\((?P<src>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
_HEADING = re.compile(r"^#{1,6}\s+(?P<title>.+?)\s*#*\s*$")
_BLANK = re.compile(r"\n[ \t]*\n")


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


def illustrations(body: str, *, cover: str = "", cover_dark: str = "", cover_alt: str = "") -> list[Illustration]:
    """The distinct illustrations of an Article in the order a reader meets them: its own picture (the cover, front matter ``image`` with ``imageDark`` and ``imageAlt``) first, then
    each picture of its body. An image the site does not host (a URL) is not one of its published illustrations; the same picture shown twice, and a picture and its dark counterpart,
    are one. A body picture is an ``::image{...}`` directive, on one line or with its attributes over several (the renderer reads both), or a Markdown image."""
    found: dict[str, Illustration] = {}
    if cover:
        _add(found, cover.lstrip("/"), cover_alt, "", cover_dark.lstrip("/") or None, "", "")
    heading, paragraph = "", ""
    directives = {match.start(): match for match in _IMAGE_DIRECTIVE_RE.finditer(body)}   # a directive may span lines: its attributes are read whole, from the line it starts on
    skip_until, offset = -1, 0
    for line in body.splitlines(keepends=True):
        start, offset = offset, offset + len(line)
        if start < skip_until:
            continue
        text = line.strip()
        directive = directives.get(start)
        if directive:
            skip_until = directive.end()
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


def story_illustrations(story: Any) -> list[Illustration]:
    """The illustrations of a Story as announcing reads it (``eligibility.StoryFacts``): its cover and the pictures of its live version's body."""
    return illustrations(str(getattr(story, "body", "") or ""), cover=str(getattr(story, "cover", "") or ""), cover_dark=str(getattr(story, "cover_dark", "") or ""),
                         cover_alt=str(getattr(story, "cover_alt", "") or ""))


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


LEAD_WITHOUT_PICTURE = ("The lead post has no picture, and only the last post carries the Story's link, so the lead would go out as bare text; give it one of the Story's illustrations (add a picture to the Story first when it has none)")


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
        if index == 0 and not post.picture:
            found_here["picture"].append(LEAD_WITHOUT_PICTURE)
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
    (a person who adds, removes or reorders posts saves the posts with ``threads save-revision``) or break a rule a words-only save can break (a post too long, a link before the last post)."""
    texts = split_posts(text)
    if len(texts) != len(structure):
        raise ThreadRefused([f"{delivery} is a thread of {len(structure)} posts and these words make {len(texts)}; add, remove or reorder posts, or change a picture, by saving the posts "
                             f"(papyrus announcements threads show, then threads save-revision)"])
    posts = with_words(structure, text, delivery)
    problems = problems_of(analyze(posts))
    if problems:
        raise ThreadRefused(problems)
    return structure_of(posts)


def document_of(delivery: str, version: int, posts: Sequence[Post], available: Sequence[Illustration], *, link: str | None = None) -> dict[str, Any]:
    """The thread as a person edits it: the Delivery and version read, the Story's link (``link``, the one the last post must carry; the one it carries when not given), the ``posts`` to
    change, and ``illustrations``, the pictures a post may carry (which post has each now). ``threads save-revision`` reads ``posts``; the rest is for the reader and is ignored."""
    used = {post.picture["source"]: number for number, post in enumerate(posts, 1) if post.picture and post.picture.get("source")}
    return {"delivery": delivery, "version": version, "link": link or canonical_link(posts), "posts": [post.record() for post in posts],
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
