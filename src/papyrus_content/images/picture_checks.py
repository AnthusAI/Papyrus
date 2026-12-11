"""What the stored bytes of a picture say about it, whatever the caller claimed: its type from the first bytes, whether it decodes, how large it is and how it is shaped.

``inspect_picture`` is the one place a picture brought in with an upload slot is judged (``images/uploads.py``); the upload function has already checked the length and the
SHA-256 the slot named. The limits are ``papyrus_content/picture_limits.py``, with the measurement behind them.
"""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass

from papyrus_content.picture_limits import MAX_PICTURE_BYTES, MAX_PICTURE_PIXELS, MAX_PICTURE_SIDE
from papyrus_content.story_images import DARK_ASPECT_TOLERANCE, _svg_dimensions

#: The pictures a Story may carry (``story_images.ALLOWED_TYPES_TEXT``), by the extension the stored file is named with.
EXTENSION_BY_TYPE = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp", "image/avif": "avif", "image/svg+xml": "svg"}
TYPES_TEXT = "PNG, JPEG, GIF, WebP, AVIF or SVG"
_SVG_START = re.compile(r"\s*(?:<\?xml[^>]*\?>\s*)?(?:<!--.*?-->\s*)*(?:<!DOCTYPE[^\[>]*(?:\[.*?\])?\s*>\s*)?<svg[\s>]", re.DOTALL | re.IGNORECASE)

class PictureProblem(Exception):
    """The picture cannot be used. The message says why in plain words and names what was wrong (the type, the size limit, the decoding, the shape)."""


@dataclass(frozen=True)
class Inspected:
    media_type: str
    width: int
    height: int

def sniff_type(data: bytes) -> str | None:
    """The picture's type from its first bytes, never from a name or a header the caller sent."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and any(brand in data[8:32] for brand in (b"avif", b"avis")):
        return "image/avif"
    if _SVG_START.match(data[:2048].decode("utf-8", errors="ignore")):
        return "image/svg+xml"
    return None

def _svg_size(data: bytes) -> tuple[int, int]:
    text = data.decode("utf-8", errors="replace")
    if re.search(r"<!(?:DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise PictureProblem("The SVG declares a document type or entities, which a picture may not.")
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise PictureProblem(f"The SVG does not decode: {error}.") from error
    if not root.tag.endswith("svg"):
        raise PictureProblem("The SVG does not decode: its root is not an svg element.")
    size = _svg_dimensions(data)
    if size is None:
        raise PictureProblem("The SVG gives no width and height or viewBox, so its shape cannot be read.")
    return max(1, round(size[0])), max(1, round(size[1]))

def _raster_size(data: bytes) -> tuple[int, int]:
    import warnings

    from PIL import Image, UnidentifiedImageError

    try:
        with warnings.catch_warnings(), Image.open(io.BytesIO(data)) as image:
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            width, height = image.size
            if width > MAX_PICTURE_SIDE or height > MAX_PICTURE_SIDE:
                raise PictureProblem(f"The picture is {width} by {height} pixels; a side may be at most {MAX_PICTURE_SIDE} pixels.")
            if width * height > MAX_PICTURE_PIXELS:
                raise PictureProblem(f"The picture is {width * height / 1_000_000:.0f} million pixels; the limit is {MAX_PICTURE_PIXELS // 1_000_000} million, "
                                     "which is what the site's picture renditions can hold.")
            image.load()
            return width, height
    except PictureProblem:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise PictureProblem(f"The picture does not decode: {error}.") from error

def inspect_picture(data: bytes, claimed_type: str) -> Inspected:
    """Judge stored bytes against the type the slot was asked for. Raises PictureProblem naming the first thing wrong."""
    if not data or len(data) > MAX_PICTURE_BYTES:
        raise PictureProblem(f"The picture is {len(data) / (1024 * 1024):.1f} MB; the size limit is {MAX_PICTURE_BYTES // (1024 * 1024)} MB.")
    found = sniff_type(data)
    if found is None:
        raise PictureProblem(f"The stored file is not a {TYPES_TEXT} picture; its type, read from its first bytes, is not one a Story picture may be.")
    if found != claimed_type:
        raise PictureProblem(f"The stored file is {found}, not the {claimed_type} the upload slot was asked for.")
    width, height = _svg_size(data) if found == "image/svg+xml" else _raster_size(data)
    return Inspected(found, width, height)

def shape_problem(light: Inspected, dark: Inspected) -> str | None:
    """Why a dark twin cannot go with its light picture: its aspect ratio differs by more than the renderer's tolerance (0.5%)."""
    light_ratio, dark_ratio = light.width / light.height, dark.width / dark.height
    if abs(light_ratio - dark_ratio) / light_ratio > DARK_ASPECT_TOLERANCE:
        return (f"The dark twin is {dark.width} by {dark.height} and the light picture {light.width} by {light.height}: the shapes differ by more than "
                f"{DARK_ASPECT_TOLERANCE * 100:.1f}%, so they are not the same picture in two colour schemes.")
    return None
