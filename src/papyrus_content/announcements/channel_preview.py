"""A draft shown the way its channel will show it, beside the checks that apply to it (PPY-9c6b89).

One working surface for each channel: the newsroom's editor and ``papyrus announcements preview`` read the same answer, so an editor and an agent see the same draft the same way and
are held to the same rules. Nothing here writes, sends or spends: it reads a Delivery's words (or words an editor has typed and not saved), lays the channel's own rules over them
and says what the channel would show.

**What the channel shows.** X shows the post's weight against its limit and the card its link makes (``post.py`` counts the weight). Email shows the subject and the preview line
the reader sees before opening it. A channel with no rendering of its own here shows the words with their line breaks as written, and says so.

**The checks that apply.** The rule files of the publication's writing guidelines that are scoped to this channel, laid over the section's (``guidelines.resolve_guidelines`` for the
channel), decided by a program where a program can (a word to avoid, a pattern, a length: ``guidelines.files.rule_findings``); the rest are named as needing judgement and are never
guessed at. The channel's own limit (X's weight) is a check too. A finding at ``error`` severity fails the draft; ``warn`` is shown and does not.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from papyrus_content.guidelines.files import rule_findings

from . import thread
from .post import LINK, MAXIMUM_WEIGHT, too_long_by, weighted_length
from .records import EMAIL

X = "x"
ANY_LANGUAGE = "*"
GUIDANCE = "guidance"


def resolve_rules(client: Any, section: str | None, language: str | None, channel: str, files: Any = None) -> dict[str, Any]:
    """The site's writing guidelines resolved for the channel (and the section and language, when given): the answer of ``guidelines.resolve_guidelines``. ``files`` is where the
    guideline documents are kept (the guidelines door's S3 files in the service function; the store's own attachments when None)."""
    from papyrus_content.guidelines import GuidelineStore, resolve_guidelines

    return resolve_guidelines(GuidelineStore(client, files), "writing", section, language=language, channel=channel)


def render(channel: str, text: str) -> dict[str, Any]:
    """The draft as the channel shows it."""
    if channel == X and thread.is_thread_text(text):
        return _thread(text)
    if channel == X:
        weight = weighted_length(text)
        links = LINK.findall(text)
        return {"kind": X, "weight": weight, "limit": MAXIMUM_WEIGHT, "over": too_long_by(text), "card": links[-1] if links else None,
                "lines": text.split("\n"),
                "words": f"{weight} of {MAXIMUM_WEIGHT}" + (f", {too_long_by(text)} over" if too_long_by(text) else "")}
    if channel == EMAIL:
        return _email(text)
    return {"kind": "plain", "lines": text.split("\n"), "words": "This channel has no preview of its own: the words are shown with their line breaks."}


def _thread(text: str) -> dict[str, Any]:
    """A thread as X shows it: each post by itself, in order, with its weight against the limit; the card is the last post's link."""
    posts = thread.split_posts(text)
    shown = [{"number": number, "text": post, "weight": weighted_length(post), "over": too_long_by(post)} for number, post in enumerate(posts, 1)]
    links = LINK.findall(posts[-1])
    over = [entry["number"] for entry in shown if entry["over"]]
    return {"kind": X, "thread": True, "posts": shown, "limit": MAXIMUM_WEIGHT, "over": sum(entry["over"] for entry in shown), "card": links[-1] if links else None,
            "lines": text.split("\n"), "words": f"A thread of {len(posts)} posts, each at most {MAXIMUM_WEIGHT}" + (f"; over the limit: post {', '.join(str(number) for number in over)}" if over else "")}


def _email(text: str) -> dict[str, Any]:
    """The subject and the preview line a reader sees: the first heading (its link is the Story's) and the first paragraph after it."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text.strip()) if block.strip()]
    heading = re.match(r"^#+\s*\[(?P<title>.*)\]\((?P<url>[^)]+)\)\s*$", blocks[0]) if blocks else None
    if heading:
        subject, url = re.sub(r"\\(.)", r"\1", heading["title"]), heading["url"]
        rest = blocks[1:]
    else:
        first = (blocks[0].splitlines()[0] if blocks else "").lstrip("# ").strip()
        subject, url, rest = first, None, blocks[1:] if len(blocks[0].splitlines()) == 1 else blocks
    preview = " ".join(re.sub(r"\\(.)", r"\1", rest[0]).split()) if rest else ""
    return {"kind": EMAIL, "subject": subject, "preview": preview, "url": url, "lines": text.split("\n"),
            "words": f"Subject: {subject}" + (f". Preview: {preview}" if preview else "")}


def rules_applied(document: Mapping[str, Any], text: str, *, language: str | None = None) -> dict[str, Any]:
    """The channel's rule files (``document["guidelineFiles"]``, already resolved for the channel) laid over the words: what each decidable rule finds, and what needs judgement."""
    applied, findings, not_checked = [], [], []
    for rule in document.get("guidelineFiles") or []:
        applied.append({"name": rule["name"], "severity": rule.get("severity"), "scope": rule.get("scope") or "publication"})
        if rule.get("severity") == GUIDANCE:
            continue
        wrote = str(rule.get("language") or ANY_LANGUAGE)
        if wrote != ANY_LANGUAGE and (language is None or wrote.split("-")[0].lower() != language.split("-")[0].lower()):
            not_checked.append({"guideline": rule["name"], "reason": f"written for {wrote}; the draft's language is not known here"})
            continue
        if not any(rule.get(key) for key in ("avoid", "pattern")) and rule.get("maxLength") is None:
            not_checked.append({"guideline": rule["name"], "reason": "needs judgement"})
            continue
        findings += rule_findings(rule, name=rule["name"], scope=str(rule.get("scope") or "publication"), severity=str(rule.get("severity")), text=text, file="draft")
    return {"applied": applied, "findings": findings, "notChecked": not_checked}


def preview(channel: str, text: str, document: Mapping[str, Any], *, language: str | None = None) -> dict[str, Any]:
    """The draft as the channel shows it, with every check that applies to it and whether it passes. ``document`` is the writing guidelines resolved for the channel."""
    shown = render(channel, text)
    checks: list[dict[str, Any]] = []
    if channel == X:
        over = shown["over"]
        problems = ([f"Post {entry['number']} is too long for X by {entry['over']} characters" for entry in shown["posts"] if entry["over"]] if shown.get("thread")
                    else [f"Too long for X by {over} characters"] if over else [])
        checks.append({"name": "length", "passed": over == 0, "problems": problems})
    writing = LINK.sub("", text).strip() if channel == X else text
    rules = rules_applied(document, writing, language=language)
    errors = [finding for finding in rules["findings"] if finding["severity"] == "error"]
    checks.append({"name": "rules", "passed": not errors, "problems": [f"{finding['guideline']}: {finding['message']}" for finding in errors]})
    return {"channel": channel, "rendering": shown, "checks": checks, "rules": rules, "passed": all(check["passed"] for check in checks)}
