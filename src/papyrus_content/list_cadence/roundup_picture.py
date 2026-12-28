"""A Story's cover picture for the roundup email (PPY-2f14ef): which Stories show one, and which of the site's own renditions the email uses.

The site's image pipeline writes every cover as a set of renditions under ``assets/responsive/<the cover's directory>/<stem>-<width>.<format>`` and, last, the set's description
``<stem>.meta.json`` (``renditions.py``). Both are public files of the site, so the picture is an absolute https address on the site's own domain: never a signed or a private one.

* **Which Stories.** Every Story with a cover shows it, whatever its rating: a reader of the issue sees a picture for each entry. A Story with no cover, or none the site has
  renditions of, has no picture line, and ``picture_problem_of`` says why so the run can raise a flag before the issue goes.
* **Which rendition.** An email cannot rely on WebP or AVIF (Outlook for Windows draws neither), so only the JPEG and PNG renditions count. The smallest one at least ``WANTED_WIDTH``
  pixels wide (the email's 536 pixel column twice over, for a screen with twice the pixels) is used, else the widest the site has. A cover whose set holds only WebP or AVIF is
  converted once to a JPEG that is kept beside the set (``email_copy_of``) and used from then on.
* **How it travels.** As the last line of the Story's block: ``![alt text](https://.../cover-1366.png "1366x768")``. The title is the picture's own pixel size, which an email's
  ``width`` and ``height`` need. A person can delete the line to take the picture out of the issue.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import PurePosixPath
from typing import Any, Callable, Mapping, NamedTuple, Protocol
from urllib.parse import urlsplit

WANTED_WIDTH = 1072
EMAIL_FORMATS = ("jpg", "jpeg", "png")
MODERN_FORMATS = ("webp", "avif")
EMAIL_COPY_QUALITY = 85
EMAIL_COPY_CACHE_CONTROL = "public, max-age=31536000, immutable"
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


class PictureStore(Protocol):
    def get(self, key: str) -> bytes | None: ...

    def put(self, key: str, body: bytes, *, cache_control: str) -> None: ...


class PictureResult(NamedTuple):
    line: str
    problem: str


Convert = Callable[[str, Mapping[str, Any]], Mapping[str, Any] | None]


def email_copy_of(store: PictureStore) -> Convert:
    """A converter that makes the JPEG an email can show from a cover's WebP or AVIF rendition, writes it beside the set (``<stem>-email-<width>.jpg``, once: a later run finds it), and
    answers the rendition's description, or None when the picture could not be read or written."""

    def convert(directory_and_stem: str, modern: Mapping[str, Any]) -> Mapping[str, Any] | None:
        from io import BytesIO

        from PIL import Image

        key = f"{directory_and_stem}-email-{modern['width']}.jpg"
        description = {"format": "jpg", "href": key, "width": modern["width"], "height": modern["height"]}
        try:
            if store.get(key) is not None:
                return description
            data = store.get(str(modern["href"]).lstrip("/"))
            if data is None:
                return None
            with Image.open(BytesIO(data)) as opened:
                flattened = Image.new("RGB", opened.size, (255, 255, 255))
                rgba = opened.convert("RGBA")
                flattened.paste(rgba, mask=rgba.getchannel("A"))
            written = BytesIO()
            flattened.save(written, format="JPEG", quality=EMAIL_COPY_QUALITY)
            store.put(key, written.getvalue(), cache_control=EMAIL_COPY_CACHE_CONTROL)
        except Exception:   # noqa: BLE001 - a picture that cannot be made is a Story without one and a flag, never an issue that is not filled
            return None
        return description

    return convert


def _chosen(found: list[Mapping[str, Any]]) -> Mapping[str, Any]:
    ordered = sorted(found, key=lambda item: item["width"])
    return next((item for item in ordered if item["width"] >= WANTED_WIDTH), ordered[-1])


def _usable(meta: Mapping[str, Any], formats: tuple[str, ...]) -> list[Mapping[str, Any]]:
    return [item for item in meta.get("renditions") or () if str(item.get("format")) in formats and item.get("width") and item.get("height") and item.get("href")]


def picture_result(cover: str, alt: str, title: str, origin: str, *, fetch: FetchMeta = fetch_meta, convert: Convert | None = None) -> PictureResult:
    """The block's picture line for a Story's cover and, when there is none, the reason in words: no cover, a cover the site has no set for, or a set an email cannot show."""
    if not cover.strip():
        return PictureResult("", "the Story has no cover picture")
    source = _source_of(cover, origin)
    if not origin.startswith("https://") or not source:
        return PictureResult("", "the cover is not a picture on the site's own address")
    base = origin.rstrip("/") + "/"
    path = PurePosixPath(source)
    directory_and_stem = f"{RESPONSIVE}/{path.parent.as_posix()}/{path.stem}".replace("/./", "/")
    meta = fetch(f"{base}{directory_and_stem}{META_SUFFIX}")
    if not meta:
        return PictureResult("", "the site has no renditions of the cover")
    found = _usable(meta, EMAIL_FORMATS)
    if found:
        chosen = _chosen(found)
    else:
        modern = _usable(meta, MODERN_FORMATS)
        converted = convert(directory_and_stem, _chosen(modern)) if convert and modern else None
        if not converted:
            return PictureResult("", "the cover has only WebP or AVIF renditions and none could be made into a JPEG" if modern else "the cover's renditions are in no format an email can show")
        chosen = converted
    return PictureResult(f'![{_escape(alt or title)}]({base}{str(chosen["href"]).lstrip("/")} "{chosen["width"]}x{chosen["height"]}")', "")


def picture_of(cover: str, alt: str, title: str, origin: str, *, fetch: FetchMeta = fetch_meta, convert: Convert | None = None) -> str:
    """The block's picture line for a Story's cover, or "" when it has none the site can serve to a mail client."""
    return picture_result(cover, alt, title, origin, fetch=fetch, convert=convert).line
