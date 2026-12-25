"""The send-time gate for an X Story link and its share image.

The link written into the locked words must be the exact address the site's sitemap publishes for the announced Story. Papyrus then reads that URL, checks
the page's canonical link and declared share image, and reads the image itself. Any unknown, unreachable, or mismatched result refuses the send. Network
access is injected for tests; production reads are bounded, HTTPS, and restricted to the configured site origin.
"""
from __future__ import annotations

import hashlib
import html.parser
import ipaddress
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from . import link_reads, public_paths, thread
from papyrus_content.story_address import SiteAddresses

from .eligibility import StoryFacts, load_story
from .post import LINK, tagged_link
from ..share_image_check import sniff_format
from ..story_public_path import same_story_address

PAGE_LIMIT = 1_000_000
#: X's limit for a picture, on a link's card and attached to a post.
MEDIA_LIMIT = 5_000_000
TIMEOUT_SECONDS = 8
USER_AGENT = "Papyrus-announcement-link-check/1"
LINK_BLOCKED_CODE = "link or share image could not be verified"


class LinkGuardRejected(ValueError):
    """The announcement must not be handed to X; ``reason`` is suitable for the newsroom review request."""


@dataclass(frozen=True)
class Resource:
    status: int
    final_url: str
    content_type: str
    body: bytes


@dataclass(frozen=True)
class VerifiedShare:
    canonical_url: str
    #: The page's own share picture, verified; None when the Story has no picture of its own (the post then carries no image and X shows a plain link card).
    image: Mapping[str, Any] | None
    #: A thread: the description of each of its pictures, in the order of the thread, read from the published page and checked byte for byte (``verify_illustrations``).
    media: tuple[Mapping[str, Any], ...] = ()
    #: The Story's own title and description, for a channel whose link card is built from them (LinkedIn does not read the page).
    title: str = ""
    description: str = ""


def _origin(value: str) -> str:
    parts = urllib.parse.urlsplit((value or "").strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
        raise LinkGuardRejected("the publication's configured public origin is not a plain HTTPS site address")
    return f"https://{parts.netloc.lower()}"


def _same_origin(url: str, origin: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    return (parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
            and f"https://{parts.netloc.lower()}" == origin)


class _RedirectsWithinOrigin(urllib.request.HTTPRedirectHandler):
    def __init__(self, origin: str):
        super().__init__()
        self.origin = origin

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        if not _same_origin(target, self.origin):
            raise urllib.error.HTTPError(target, code, "redirect leaves the publication origin", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, target)


def fetch_same_origin(url: str, origin: str, *, limit: int) -> Resource:
    """Fetch one bounded response without allowing an off-origin request or redirect."""
    if not _same_origin(url, origin):
        raise LinkGuardRejected("a page or share image URL leaves the publication's HTTPS origin")
    host = urllib.parse.urlsplit(origin).hostname or ""
    try:
        literal = ipaddress.ip_address(host)
        addresses = [literal]
    except ValueError:
        try:
            addresses = [ipaddress.ip_address(result[4][0].split("%", 1)[0])
                         for result in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
        except (OSError, ValueError) as error:
            raise LinkGuardRejected("the publication origin could not be resolved safely") from error
    if not addresses or any(not address.is_global for address in addresses):
        raise LinkGuardRejected("the publication origin resolves to a non-public address")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,image/jpeg,image/png,image/*;q=0.8"})
    opener = urllib.request.build_opener(_RedirectsWithinOrigin(origin))
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(limit + 1)
            if len(body) > limit:
                raise LinkGuardRejected(f"{url} is larger than the {limit // 1_000_000} MB this check allows")
            return Resource(response.status, response.geturl(), response.headers.get("Content-Type", ""), body)
    except urllib.error.HTTPError as error:
        return Resource(error.code, error.geturl(), error.headers.get("Content-Type", "") if error.headers else "", b"")
    except LinkGuardRejected:
        raise
    except (urllib.error.URLError, OSError, ValueError, socket.error) as error:
        raise LinkGuardRejected(f"the page or share image could not be fetched ({getattr(error, 'reason', error)})") from error


class _PageTags(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonical: str | None = None
        self.image: str | None = None
        self.image_alt: str = ""   # the share image's description (og:image:alt): a thread's post may carry the Story's own picture, which the page shows as its share image
        self.pictures: list[dict[str, str]] = []   # every <img> of the page: its address, its alt text and whether it is the dark one of a light and dark pair

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): value or "" for key, value in attrs}
        if tag.lower() == "img" and values.get("src"):
            self.pictures.append({"src": values["src"], "alt": " ".join(values.get("alt", "").split()), "dark": "papyrus-image-dark" in values.get("class", "").split()})
        if tag.lower() == "link" and "canonical" in values.get("rel", "").lower().split() and not self.canonical:
            self.canonical = values.get("href") or None
        if tag.lower() == "meta":
            key = (values.get("property") or values.get("name") or "").lower()
            if key in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src") and not self.image:
                self.image = values.get("content") or None
            if key in ("og:image:alt", "twitter:image:alt") and not self.image_alt:
                self.image_alt = " ".join((values.get("content") or "").split())


def _clean_page_url(url: str, origin: str) -> str | None:
    parts = urllib.parse.urlsplit(url)
    if not _same_origin(url, origin) or parts.fragment:
        return None
    return urllib.parse.urlunsplit(("https", urllib.parse.urlsplit(origin).netloc, parts.path or "/", "", ""))


def verify_illustrations(page_tags: "_PageTags", planned: list[Mapping[str, Any]], page_url: str, origin: str,
                         fetch_image: Callable[[str, str, int], Resource]) -> tuple[Mapping[str, Any], ...]:
    """The pictures a thread carries, each found on the published page by its alt text (the light one of a pair), fetched from the publication's own origin and checked to be a JPEG or a
    PNG within X's size. The description of each (address, SHA-256 of the bytes, type, size) is what Caducus checks again against the bytes it uploads. A picture the page does not show, or
    that is not a verified image, refuses the send."""
    described: list[Mapping[str, Any]] = []
    for media in planned:
        alt = " ".join(str(media.get("alt") or "").split())
        shown = next((picture for picture in page_tags.pictures if picture["alt"] == alt and not picture["dark"]), None)
        if shown is None and alt and page_tags.image and alt == page_tags.image_alt:
            shown = {"src": page_tags.image}   # the Story's own picture (its cover): the page shows it as its share image, described by og:image:alt
        if shown is None:
            raise LinkGuardRejected(f"the Story page does not show the illustration {media.get('src')}, so it cannot be attached to the thread")
        url = urllib.parse.urljoin(page_url, shown["src"])
        if not _same_origin(url, origin):
            raise LinkGuardRejected(f"the illustration {media.get('src')} is not hosted on the publication's HTTPS origin")
        fetched = fetch_image(url, origin, MEDIA_LIMIT)
        content_type = fetched.content_type.split(";", 1)[0].strip().lower()
        if fetched.status != 200 or not content_type.startswith("image/") or sniff_format(fetched.body) not in ("jpeg", "png"):
            raise LinkGuardRejected(f"the illustration {media.get('src')} is not a verified JPEG or PNG (HTTP {fetched.status}, {content_type or 'unknown type'})")
        described.append({"url": url, "sha256": hashlib.sha256(fetched.body).hexdigest(), "contentType": content_type, "size": len(fetched.body)})
    return tuple(described)


def _story_for_delivery(client: Any, announcement_id: str, *, addresses: SiteAddresses | None,
                        story_loader: Callable[..., StoryFacts]) -> StoryFacts:
    refs = link_reads.stories_of_announcement(client, announcement_id)
    lineages = sorted({str(row.get("objectLineageId") or "") for row in refs if row.get("objectLineageId")})
    if len(lineages) != 1:
        raise LinkGuardRejected(f"the announcement is linked to {len(lineages)} Stories, so Papyrus cannot verify which page belongs in its post")
    return story_loader(client, lineages[0], addresses=addresses)


def verify_delivery(client: Any, row: Mapping[str, Any], text: str, *, site_origin: str, addresses: SiteAddresses | None = None,
                    fetch_page: Callable[[str, str, int], Resource] | None = None,
                    fetch_image: Callable[[str, str, int], Resource] | None = None,
                    fetch_sitemap: Callable[[str], str] | None = None,
                    story_loader: Callable[..., StoryFacts] = load_story, source: str = "x") -> VerifiedShare:
    """Verify the locked words, their Story's canonical page, and the page's share image."""
    origin = _origin(site_origin)
    fetch_page = fetch_page or (lambda url, allowed, limit: fetch_same_origin(url, allowed, limit=limit))
    fetch_image = fetch_image or (lambda url, allowed, limit: fetch_same_origin(url, allowed, limit=limit))
    def read_sitemap(url: str) -> str:
        resource = fetch_same_origin(url, origin, limit=PAGE_LIMIT)
        if resource.status != 200:
            raise LinkGuardRejected(f"the site's sitemap answered with HTTP {resource.status}")
        return resource.body.decode("utf-8", "replace")
    story = _story_for_delivery(client, str(row["announcementId"]), addresses=addresses, story_loader=story_loader)
    slug = str(getattr(story, "slug", "") or "")
    if not slug:
        raise LinkGuardRejected("the published Story has no slug to resolve in the publication sitemap")
    rebuilt = str(story.path or "")
    public_id = str(getattr(story, "public_id", "") or "")
    canonical_path = public_paths.canonical_published_path(origin, slug, rebuilt, fetch=fetch_sitemap or read_sitemap, public_id=public_id)
    if not canonical_path:
        raise LinkGuardRejected("the Story's canonical published URL could not be resolved uniquely from the site's sitemap")
    canonical_url = origin + canonical_path
    expected_post_url = tagged_link(canonical_url, source)
    found = LINK.findall(text or "")
    site_links = [url for url in found if _same_origin(url, origin)]
    if len(site_links) != 1:
        raise LinkGuardRejected(f"the post contains {len(site_links)} links to this publication; exactly one canonical Story link is required")
    submitted_url = site_links[0]
    # On a site that addresses Stories by id the slug after the id is decoration, and the locked words may hold an earlier slug of the same Story: the link
    # still reaches the page (the edge routes by id), so it is accepted, and the page that is checked is the one at the Story's current address.
    submitted_path = urllib.parse.urlsplit(submitted_url).path
    same_story = (submitted_url != expected_post_url and bool(public_id) and same_story_address(submitted_path, canonical_path, public_id)
                  and submitted_url == tagged_link(origin + submitted_path, source))
    if (submitted_url != expected_post_url and not same_story) or found[-1] != submitted_url:
        raise LinkGuardRejected(f"the post URL is not the Story's canonical published URL ({canonical_url})")

    page = fetch_page(expected_post_url if same_story else submitted_url, origin, PAGE_LIMIT)
    if page.status != 200:
        raise LinkGuardRejected(f"the Story URL answered with HTTP {page.status}; nothing was sent")
    if not page.content_type.lower().split(";", 1)[0].strip().startswith("text/html"):
        raise LinkGuardRejected("the Story URL did not return an HTML page")
    if _clean_page_url(page.final_url, origin) != canonical_url:
        raise LinkGuardRejected("the Story URL redirected somewhere other than its canonical published page")
    tags = _PageTags()
    try:
        tags.feed(page.body.decode("utf-8", "replace"))
    except Exception as error:
        raise LinkGuardRejected("the Story page could not be read for its canonical URL and share image") from error
    declared_canonical = urllib.parse.urljoin(page.final_url, tags.canonical or "")
    if not tags.canonical or _clean_page_url(declared_canonical, origin) != canonical_url:
        raise LinkGuardRejected("the Story page's canonical tag does not identify the intended published Story")
    image_url = image = content_type = None
    if tags.image:
        image_url = urllib.parse.urljoin(page.final_url, tags.image)
        if not _same_origin(image_url, origin):
            raise LinkGuardRejected("the Story's share image is not hosted on the publication's HTTPS origin")
        image = fetch_image(image_url, origin, MEDIA_LIMIT)
        content_type = image.content_type.split(";", 1)[0].strip().lower()
        image_format = sniff_format(image.body)
        if image.status != 200 or not content_type.startswith("image/") or image_format not in ("jpeg", "png"):
            raise LinkGuardRejected(f"the Story's share image is not a verified JPEG or PNG (HTTP {image.status}, {content_type or 'unknown type'})")
    media = ()
    if thread.is_thread(row):
        pictures = [{"src": post.picture["source"], "alt": post.picture["alt"]} for post in thread.posts_of(row, text) if post.picture]
        media = verify_illustrations(tags, pictures, page.final_url, origin, fetch_image)
    return VerifiedShare(canonical_url=canonical_url, image={
        "url": image_url,
        "sha256": hashlib.sha256(image.body).hexdigest(),
        "contentType": content_type,
        "size": len(image.body),
    } if image is not None else None, media=media, title=str(getattr(story, "title", "") or ""), description=str(getattr(story, "summary", "") or getattr(story, "dek", "") or ""))
