"""Guidance receipts (PPY-66fe84, epic PPY-439a1a).

The hosted server is stateless and knows no session, so "has this agent read the guidance" is shown the way a write shows it read the record: by quoting
something the read returned. Each guidance read returns ``receipt``, naming what was read and at which version; the picture writes take
``--guidance RECEIPT`` (repeatable). A receipt is plain text, not a secret and not signed: it stops a forgetful agent, not a dishonest one.

A receipt is one or more parts joined by ``+``; each part is ``KIND@VERSION`` with, for image guidance, the section and the image type after colons:

    figure-rules@4+design@3        the figure rules at version 4 and the design system at version 3
    figure-rules@packaged          the packaged general rules (the site saved none of its own)
    design@neutral                 the unbranded default design system (the site stores none)
    image@7:news                   the image guidelines at version 7, resolved for the section news
    style@7:news:cover-photo       the visual style from image guidelines version 7, for the section news and the image type cover-photo
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

KINDS = ("figure-rules", "design", "image", "style")
#: A version is a number, or a word for guidance that has no stored version.
VERSION_WORDS = ("packaged", "neutral", "none", "folder")
_NAME = r"[a-z0-9][a-z0-9_-]*"
_PART = re.compile(rf"^(?P<kind>{'|'.join(KINDS)})@(?P<version>[0-9]+|{'|'.join(VERSION_WORDS)})(?::(?P<section>{_NAME})?)?(?::(?P<type>{_NAME}))?$")
#: The writes that take ``--guidance``: they put a picture on a Story.
WRITES = ("images candidates create", "images apply", "stories save-revision", "stories save-revision-from-files", "figures variants save-revision")
FLAG_RULE = {"type": "string", "repeatable": True, "description": "A guidance receipt a read returned (repeatable), to show the guidance for this picture was read."}


@dataclass(frozen=True)
class Part:
    kind: str
    version: str
    section: str = ""
    image_type: str = ""

    def __str__(self) -> str:
        text = f"{self.kind}@{self.version}"
        if self.section or self.image_type:
            text += f":{self.section}"
        if self.image_type:
            text += f":{self.image_type}"
        return text


class MalformedReceipt(ValueError):
    pass


def parse(text: str) -> list[Part]:
    """The parts of one receipt. Raises MalformedReceipt, saying what a receipt looks like, for anything else."""
    parts = []
    for piece in str(text or "").strip().split("+"):
        match = _PART.match(piece.strip())
        if not match:
            raise MalformedReceipt(f"{text!r} is not a guidance receipt. A receipt is what a guidance read returned under receipt, such as figure-rules@4+design@3 "
                                   "or style@7:news:cover-photo; quote it as it was given.")
        parts.append(Part(match["kind"], match["version"], match["section"] or "", match["type"] or ""))
    return parts


def join(parts: Iterable[Part | None]) -> str:
    return "+".join(str(part) for part in parts if part is not None)


def _version(value: Any, absent: str) -> str:
    return str(value) if isinstance(value, int) and not isinstance(value, bool) else absent


# --- the reads that return a receipt -----------------------------------------------------------------------------------------------------------------

def _design_part(result: dict, arguments: dict) -> Part | None:
    """The design system part of a figure-guidance answer: neutral when asked for, else the version the answer carries (the option's bundle or the fact)."""
    if arguments.get("neutralDefault"):
        return Part("design", "neutral")
    bundle = result.get("figureDesignSystem")
    if isinstance(bundle, dict):
        return Part("design", _version(bundle.get("version"), "none") if bundle.get("stored") else "none")
    if "designSystemVersion" in result:
        return Part("design", _version(result["designSystemVersion"], "none"))
    return None


def _inner(result: dict) -> dict:
    """The operation's own result inside an image or guideline envelope (``{"ok", "op", "result"}``), or the result itself."""
    inner = result.get("result")
    return inner if isinstance(inner, dict) and "op" in result else result


def receipt_for(words: str, arguments: dict, result: Any) -> str | None:
    """The receipt one guidance read returns, from what it already read; None for a command that is not a guidance read or an answer that is not ok."""
    if not isinstance(result, dict) or result.get("ok") is False:
        return None
    if words == "figures rules show":
        rules = Part("figure-rules", _version(result.get("version"), "packaged"))
        design = _design_part(result, arguments) if "figureDesignSystem" in result else None   # the rules alone do not read the design system
        return join([rules, design])
    if words == "figures check":
        rules = Part("figure-rules", _version((result.get("rules") or {}).get("version"), "packaged"))
        return join([rules, _design_part(result, arguments)])
    if words == "figures design show":
        stored = result.get("designSystem")
        return str(Part("design", _version(stored.get("version"), "none") if isinstance(stored, dict) else "none"))
    if words in ("guidelines show", "guidelines resolve") and arguments.get("kind") == "image":
        inner = _inner(result)
        if words == "guidelines show":
            version = inner.get("versionNumber")
        else:
            version = next((layer.get("versionNumber") for layer in inner.get("layers") or () if layer.get("scope") == "publication"), None)
        section = str(arguments.get("section") or inner.get("section") or "")
        return str(Part("image", _version(version, "none"), section))
    if words == "images style resolve":
        inner = _inner(result)
        profile = inner.get("profile") or {}
        section = str(arguments.get("sectionId") or next(((layer.get("source") or {}).get("sectionId") for layer in inner.get("layers") or ()
                                                            if layer.get("layer") == "section"), "") or "")
        return str(Part("style", _version(profile.get("versionNumber"), "none"), section, str(inner.get("imageType") or arguments.get("imageType") or "")))
    if words == "guidelines context show":
        return _context_receipt(result)
    return None


def _context_receipt(pack: dict) -> str | None:
    """What an editorial context pack held: the design system entry and the visual style entry, each with the version of its stored record."""
    scope = pack.get("scope") if isinstance(pack.get("scope"), dict) else {}
    section = str(scope.get("sectionId") or scope.get("section") or "")
    parts: list[Part] = []
    for entry in pack.get("entries") or ():
        version = (entry.get("source") or {}).get("versionNumber")
        if not isinstance(version, int):
            continue
        if entry.get("kind") == "design-system":
            parts.append(Part("design", str(version)))
        elif entry.get("kind") == "visual-style":
            parts.append(Part("image", str(version), section))
    return join(parts) or None


def with_receipt(words: str, arguments: dict, result: Any) -> Any:
    """``result`` with its ``receipt`` added, when the command is a guidance read. A receipt that cannot be computed leaves the answer as it is."""
    try:
        receipt = receipt_for(words, arguments, result)
    except Exception:   # noqa: BLE001 - the receipt is evidence for a later write; the read stands without it
        return result
    return {**result, "receipt": receipt} if receipt else result


def take_guidance(words: str, arguments: dict) -> tuple[dict, list[Part]]:
    """The arguments without ``guidance``, and the parts of the receipts it quoted. Raises MalformedReceipt for a receipt that is not one."""
    if words not in WRITES or "guidance" not in arguments:   # only the picture writes take receipts; another command's own `guidance` argument (a learned rule's words) is its own
        return arguments, []
    rest = {key: value for key, value in arguments.items() if key != "guidance"}
    given = arguments["guidance"]
    quoted = [given] if isinstance(given, str) else list(given or ())
    return rest, [part for text in quoted for part in parse(text)]
