"""A Story's cover picture for the roundup email (PPY-2f14ef): which Stories show one, and which of the site's own renditions the email uses.

The site's image pipeline writes every cover as a set of renditions under ``assets/responsive/<the cover's directory>/<stem>-<width>.<format>`` and, last, the set's description
``<stem>.meta.json`` (``renditions.py``). Both are public files of the site, so the picture is an absolute https address on the site's own domain: never a signed or a private one.

* **Which Stories.** The site's stars set prominence (five largest, four intermediate, three the minimum slot), so the issue shows a picture for a Story of ``PICTURE_STARS`` and
  up that has a cover, and a three-star Story is text. A Story with no cover, or none the site has renditions of, is text too, with no placeholder.
* **Which rendition.** An email cannot rely on WebP or AVIF (Outlook for Windows draws neither), so only the JPEG and PNG renditions count. The smallest one at least ``WANTED_WIDTH``
  pixels wide (the email's 536 pixel column twice over, for a screen with twice the pixels) is used, else the widest the site has.
* **How it travels.** As the last line of the Story's block: ``![alt text](https://.../cover-1366.png "1366x768")``. The title is the picture's own pixel size, which an email's
  ``width`` and ``height`` need. A person can delete the line to take the picture out of the issue.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import PurePosixPath
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

PICTURE_STARS = 4
WANTED_WIDTH = 1072
EMAIL_FORMATS = ("jpg", "jpeg", "png")
META_SUFFIX = ".meta.json"
META_TIMEOUT = 6   # seconds for one rendition set: a cover whose set does not come in time is text in the issue, and a chunk of Stories is read side by side
RESPONSIVE = "assets/responsive"
PICTURE_LINE = re.compile(r'\n[ \t]*!\[(?P<alt>(?:\\.|[^\]\\])*)\]\((?P<src>https://[^)\s]+)\s+"(?P<width>\d+)x(?P<height>\d+)"\)\s*$')

FetchMeta = Callable[[str], Mapping[str, Any] | None]


def fetch_meta(url: str) -> Mapping[str, Any] | None:
    """The rendition set's description at ``url``, or None when the site has none (a missing file, a failed request or something that is not JSON)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Papyrus-roundup/1"}), timeout=META_TIMEOUT) as response:   # noqa: S310 - https only, checked below
            found = json.loads(response.read())
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _source_of(cover: str, origin: str) -> str:
    """The cover's media path (``assets/<dir>/<file>``) when it is one of the site's own: a relative path, or an address on the site's own host. Anything else is ""."""
    value = cover.strip()
    if "://" in value:
        parts, site = urlsplit(value), urlsplit(origin)
        if parts.scheme != "https" or parts.netloc != site.netloc:
            return ""
        value = parts.path
    value = value.lstrip("/")
    return "" if not value or ".." in value.split("/") else value


def _escape(alt: str) -> str:
    return " ".join(re.sub(r"[\[\]\\]", "", alt).split())


def picture_of(cover: str, alt: str, title: str, origin: str, *, fetch: FetchMeta = fetch_meta) -> str:
    """The block's picture line for a Story's cover, or "" when it has none the site can serve to a mail client."""
    source = _source_of(cover, origin)
    if not origin.startswith("https://") or not source:
        return ""
    base = origin.rstrip("/") + "/"
    path = PurePosixPath(source)
    meta = fetch(f"{base}{RESPONSIVE}/{path.parent.as_posix()}/{path.stem}{META_SUFFIX}".replace("/./", "/"))
    if not meta:
        return ""
    found = [item for item in meta.get("renditions") or () if str(item.get("format")) in EMAIL_FORMATS and item.get("width") and item.get("height") and item.get("href")]
    if not found:
        return ""
    found.sort(key=lambda item: item["width"])
    chosen = next((item for item in found if item["width"] >= WANTED_WIDTH), found[-1])
    return f'![{_escape(alt or title)}]({base}{str(chosen["href"]).lstrip("/")} "{chosen["width"]}x{chosen["height"]}")'
