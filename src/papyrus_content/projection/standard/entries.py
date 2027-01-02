"""The extended public entry model: one record per published item, built from summaries only.

Listings, feeds, the sitemap and hooks all read this model, never item bodies, so
a projection of one item stays cheap and a listing's inputs are exactly the
fields it shows.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from ...authors import Author, normalize_authors
from ...quality_floor import meets_floor
from ...content_item_lifecycle import is_story_item_type
from ...story_public_id import public_id_of
from ..model import ItemSummary
from ..public_data import SUMMARY_FIELD_NAMES, clipped, tags_of
from .config import SectionConfig, StandardSettings
from .urls import UrlPolicy

SUMMARY_FIELDS = SUMMARY_FIELD_NAMES
IMAGE_FIELDS = ("image", "cover", "ogImage", "thumbnail")
#: The Night counterpart of the card image: a story whose figure has a Day and Night pair names the Night file here.
DARK_IMAGE_FIELDS = ("imageDark", "coverDark", "thumbnailDark")
UPDATED_FIELDS = ("updated", "modified", "lastmod", "dateModified")
FALSE_VALUES = {"false", "0", "no", "off"}
TRUE_VALUES = {"true", "1", "yes", "on"}


def truthy(value) -> bool:
    return str(value).strip().lower() in TRUE_VALUES


def falsy(value) -> bool:
    return str(value).strip().lower() in FALSE_VALUES


def first_text(front_matter: dict, names) -> str:
    for name in names:
        value = front_matter.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def authors_of(front_matter: dict) -> tuple[Author, ...]:
    return normalize_authors(front_matter.get("authors", front_matter.get("author")))


WRITTEN_DATE_FORMATS = ("%A, %B %d, %Y", "%B %d, %Y", "%A, %b %d, %Y", "%b %d, %Y", "%d %B %Y")


def calendar_date(value) -> str:
    """``YYYY-MM-DD`` of a date-ish value (ISO, or written out as in "Sunday, September 6, 2026"), or an empty string."""
    if isinstance(value, (dt.datetime, dt.date)):
        return value.strftime("%Y-%m-%d")
    text = str(value or "").strip().strip("'\"")
    try:
        return dt.date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        pass
    for date_format in WRITTEN_DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, date_format).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


@dataclass(frozen=True)
class StandardEntry:
    summary: ItemSummary
    section: SectionConfig | None   # the URL group: the declared section, or the group declared for the Item's type
    key: str | None          # page key; None for a link-only item
    url: str | None          # site path; None for a link-only item
    title: str
    summary_text: str
    date: str
    updated: str
    image: str | None
    authors: tuple[str, ...]      # author names, plain strings: site hooks may ``", ".join(entry.authors)``
    type: str
    canonical: str | None
    feed_eligible: bool
    noindex: bool
    listed: bool             # appears in listings, tag pages and feeds' selection
    tags: tuple[str, ...]
    link: str | None         # external target of a link-only item
    derived: dict            # fields a site's ``derive`` hook computed from the item (a tier, a week); open for new shapes
    draft: bool = False      # served and noindexed, but never selected by a listing, a tag page or a feed
    image_dark: str | None = None   # the Night version of ``image`` when the item has one; cards only, never og:image, feeds or public data
    author_details: tuple[Author, ...] = ()   # the same authors with their optional urls; renderers read this
    below_floor: bool = False   # rated under the site's floor (quality_floor.py), or not rated at all: served by its address, never listed, fed, in the sitemap or searched
    published_time: str = ""   # ``date`` with the time and zone when the Story has a time ("2026-11-10T14:03:22Z"), else the same date; the page's machine-readable dates
    modified_time: str = ""    # the time the newest public version went live (or the editor's own ``updated``), never earlier than ``published_time``

    @property
    def slug(self) -> str:
        return self.summary.slug

    @property
    def topic(self) -> str | None:
        """The Item's section as a topic: a declared section's name, or the stored section of an Item whose URL group is its type.

        Selections (``sections``), ``DEPENDS_ON`` and ``seo.jsonLdTypes`` read this; ``section`` is where the page lives.
        """
        if self.section is None or not self.section.is_type:
            return self.section.name if self.section is not None else None
        return local_section(self.summary.section)

    @property
    def item_id(self) -> str:
        return self.summary.item_id

    @property
    def data(self) -> dict:
        return self.summary.front_matter

    @property
    def in_sitemap(self) -> bool:
        return self.key is not None and not self.noindex and not self.below_floor and (self.section is None or self.section.sitemap)

    @property
    def recency(self) -> str:
        """The day every listing orders and ranks by (Ryan, 2026-12-11: an updated Story counts as new): the latest of its date, an ``updated`` the author
        wrote, and, from its second version on, the day the live version was published (``versionPublishedAt``, which an unchanged republish keeps).
        On a language edition it is the day the edition gave the Story from its original (``ItemSummary.ranking_day``)."""
        return self.summary.ranking_day or recency_day(self.date, self.summary.front_matter, self.summary)

    @property
    def sort_key(self) -> tuple:
        return (self.recency, self.date, self.slug)

    def fingerprint(self, *, full: bool = False) -> list:
        """What a listing card renders from. ``full`` is for pages a hook composes: every field, plus the raw front matter."""
        card = [self.key, self.title, self.summary_text, self.date, self.image, [[author.name, author.url] for author in self.author_details], self.link, self.derived]
        if self.image_dark:
            card = card + [self.image_dark]
        if not full:
            return card
        return card + [
            self.item_id, self.updated, self.type, self.canonical, self.feed_eligible, self.noindex, self.listed, self.below_floor,
            list(self.tags), self.topic, self.summary.front_matter, self.derived, self.draft,
        ]


def entry_title(summary: ItemSummary) -> str:
    """The parsed front matter title first: the stored page title comes from a line scan that keeps YAML quote escapes."""
    parsed = str(summary.front_matter.get("title") or "").strip()
    return clipped(parsed or summary.page_title or summary.title or summary.slug.replace("-", " ").title(), 200)


def build_entries(items, settings: StandardSettings, policy: UrlPolicy, derive=None, accept=None) -> list[StandardEntry]:
    entries = []
    for summary in items:
        entry = entry_for_summary(summary, settings, policy, derive, accept)
        if entry is not None:
            entries.append(entry)
    return entries


def is_id_addressed(summary: ItemSummary, section: SectionConfig | None, settings: StandardSettings) -> bool:
    """Whether the item is a Story served at ``/<base>/<id>/<slug>/`` (``urls.storyAddress: "id"``): a Story (not a concept, a page or the home source) of a
    group that has a URL base. Everything else keeps its slug address."""
    return type_is_id_addressed(summary.type, section, settings)


def type_is_id_addressed(item_type: str | None, section: SectionConfig | None, settings: StandardSettings) -> bool:
    """:func:`is_id_addressed` for an Item type, for a caller that has the type and not a projection summary."""
    return (
        settings.story_address == "id"
        and section is not None
        and bool(section.base)
        and is_story_item_type(item_type)
        and item_type not in settings.wiki.types
    )


def item_location(policy: UrlPolicy, section: SectionConfig | None, slug: str, public_id: str | None) -> tuple[str | None, str | None]:
    """Where an item page is stored and the public path it is named at: ``(key, url)``, both ``None`` for a group without pages. ``public_id`` is given only
    for an id-addressed Story (:func:`type_is_id_addressed`). The one computation of a page's address: the projector's entries and ``story_page_path`` use it."""
    if section is not None and not section.pages:
        return None, None
    key = policy.item_key(section, slug, public_id)
    return key, (policy.item_url(section, public_id, slug) if public_id is not None else policy.url_for_key(key))


def story_page_path(settings: StandardSettings, policy: UrlPolicy, *, section_name: str | None, item_type: str | None, slug: str, public_id: str) -> str | None:
    """The public path the projector gives a Story's page, from the site's URL settings alone (no site index, no sitemap), or ``None`` when the Story has no
    page there: a section the site does not declare on a type it gives no base, a group without pages, a showcase item, the home page source, or no slug.
    The same choices :func:`entry_for_summary` makes, from a Story's fields. ``story_address`` (which runs where the projection package is not bundled) is held
    to this answer by ``story_address_test.py``."""
    if not slug or (section_name is None and slug == "index"):
        return None
    if settings.showcase is not None and section_name == settings.showcase.section:
        return None
    section: SectionConfig | None = None
    if settings.sectioned:
        section = settings.group_for(section_name, item_type)
        if section is None and section_name is not None:
            return None
        if section is not None and not section.is_type and slug == "index":
            return None
    by_id = type_is_id_addressed(item_type, section, settings)
    if by_id and not public_id:
        return None   # an id-addressed Story whose id is not known has no address to name
    return item_location(policy, section, slug, public_id if by_id else None)[1]


def _instant(value) -> dt.datetime | None:
    """An absolute time (ISO with a zone) as UTC; None for a date with no time, a time with no zone, or anything else."""
    text = str(value or "").strip().strip("'\"")
    if len(text) <= 10:
        return None
    try:
        instant = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return instant.astimezone(dt.timezone.utc) if instant.tzinfo is not None else None


def _stamp(instant: dt.datetime) -> str:
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_moment(text: str) -> dt.datetime:
    """A published or modified value as a moment for comparison: a date with no time counts from the start of its day, in UTC."""
    instant = _instant(text)
    if instant is not None:
        return instant
    return dt.datetime.combine(dt.date.fromisoformat(text[:10]), dt.time(), tzinfo=dt.timezone.utc)


def page_times(summary: ItemSummary, front_matter: Mapping, date: str) -> tuple[str, str]:
    """``(published, modified)`` for a page's machine-readable dates (JSON-LD and the article meta tags).

    Published is the Story's publication time when it has one that belongs to the publication ``date``, else ``date``. Modified is an editor's own front-matter
    ``updated`` when one is set, else the time the newest public version went live (only a Story with a second version or later has one), else published. It is
    never earlier than published. A Story that only ever had a date keeps the date."""
    published = date
    own = _instant(summary.own_published_at)   # a translation on its edition: its own publication time, not its original's
    at = own or _instant(summary.published_at)
    if own is not None:
        published = _stamp(own)
    elif at is not None and date and abs((at.date() - dt.date.fromisoformat(date)).days) <= 1:
        published = _stamp(at)
    elif at is not None and not date:
        published = _stamp(at)
    written = first_text(front_matter, UPDATED_FIELDS)
    modified = ""
    if written:
        when = _instant(written)
        modified = _stamp(when) if when is not None else calendar_date(written)
    elif (summary.version_number or 1) > 1:
        when = _instant(getattr(summary, "version_published_at", None))
        modified = _stamp(when) if when is not None else ""
    if not published:
        return "", modified
    if not modified or _as_moment(modified) < _as_moment(published):
        modified = published
    return published, modified


def recency_day(date: str, front_matter: Mapping, summary: ItemSummary) -> str:
    """See ``StandardEntry.recency``. A first version's publish time is not an update, so a Story never changed keeps its date."""
    days = [date or "", calendar_date(first_text(front_matter, UPDATED_FIELDS)) or ""]
    if (summary.version_number or 1) > 1:
        days.append(calendar_date(getattr(summary, "version_published_at", None)) or "")
    return max(days)


def publication_day(summary: ItemSummary) -> str:
    return calendar_date(summary.front_matter.get("date")) or calendar_date(summary.published_at)


def summary_recency_day(summary: ItemSummary) -> str:
    """:func:`recency_day` of a Story that has no entry yet."""
    return recency_day(publication_day(summary), summary.front_matter, summary)


def entry_for_summary(summary: ItemSummary, settings: StandardSettings, policy: UrlPolicy, derive=None, accept=None) -> StandardEntry | None:
    if PurePosixPath(summary.output_path).name.startswith(("_", ".")):
        return None
    if accept is not None and not accept(summary):
        return None  # the site's item_filter hook leaves this item out
    if settings.showcase is not None and summary.section == settings.showcase.section:
        return None  # showcase items are data for the logo wall, not pages
    if summary.section is None and summary.slug == "index":
        return None  # the authored home page is an item page of its own, not a listed entry
    section: SectionConfig | None = None
    if settings.sectioned:
        section = settings.group_for(summary.section, summary.type)
        if section is None and summary.section is not None:
            return None  # a section the site does not declare, on a type it gives no base
        if section is not None and not section.is_type and summary.slug == "index":
            return None  # the section's introduction: shown above its listing, not a listed page of its own
    front_matter = summary.front_matter
    has_page = section.pages if section is not None else True
    public_id = public_id_of(summary) if has_page and is_id_addressed(summary, section, settings) else None
    key, url = item_location(policy, section, summary.slug, public_id)
    link = first_text(front_matter, (section.link_field, "url", "sourceUrl", "link")) if (section is not None and not has_page) else None
    listings = settings.listings
    draft = (
        truthy(front_matter.get("draft"))
        or str(front_matter.get("status", "")).strip().lower() == "draft"
        or (bool(listings.draft_field) and str(front_matter.get(listings.draft_field, "")).strip().lower() in listings.draft_values)
    )
    robots = str(front_matter.get("robots", "")).lower()
    noindex = draft or truthy(front_matter.get("noindex")) or "noindex" in robots
    feed_flag = front_matter.get("feed")
    in_selection = summary.type in settings.listings.types and not draft
    section_listed = section.listing if section is not None else True
    feed_eligible = (
        in_selection
        and not (feed_flag is not None and falsy(feed_flag))
        and (section.feed if section is not None else True)
        and key is not None
    )
    date = publication_day(summary)
    updated = calendar_date(first_text(front_matter, UPDATED_FIELDS)) or calendar_date(summary.published_at) or date
    details = authors_of(front_matter)
    image = first_text(front_matter, IMAGE_FIELDS) or None
    published_time, modified_time = page_times(summary, front_matter, date)
    return StandardEntry(
        summary=summary,
        section=section,
        key=key,
        url=url,
        title=entry_title(summary),
        summary_text=clipped(first_text(front_matter, settings.summary_fields or SUMMARY_FIELDS), 300),
        date=date,
        updated=updated,
        image=image,
        authors=tuple(author.name for author in details),
        author_details=details,
        type=summary.type,
        canonical=first_text(front_matter, ("canonical",)) or None,
        feed_eligible=feed_eligible,
        noindex=noindex,
        listed=in_selection and section_listed,
        tags=tags_of(front_matter.get("tags")),
        link=link,
        derived=dict(derive(summary) or {}) if derive is not None else {},
        draft=draft,
        image_dark=(first_text(front_matter, DARK_IMAGE_FIELDS) or None) if image else None,
        published_time=published_time,
        modified_time=modified_time,
    )


def local_section(value: str | None) -> str | None:
    """A stored section as the site names it: a newsroom section id (``<site>#ai-safety``) by its local part (``ai-safety``), so a Story saved with the
    whole id and one saved with the slug are in the same section; any other value as it is."""
    return value.rsplit("#", 1)[-1] or None if value and "#" in value else value


def order_of(entry: "StandardEntry") -> tuple:
    """Front matter ``order`` ascending (entries without one last), then title: a section with ``sort: order``."""
    value = entry.data.get("order")
    number = int(value) if isinstance(value, (int, float)) or str(value).isdigit() else 1000
    return (number, entry.title.casefold())


def newest_first(entries) -> list[StandardEntry]:
    """The most recently updated first (``StandardEntry.recency``), then the newest publish date, then the slug."""
    return sorted(entries, key=lambda entry: (entry.recency, entry.date, entry.slug), reverse=True)


def sorted_by(entries, sort: str = "date", ties: str = "slug-desc") -> list[StandardEntry]:
    """``entries`` in a collection's or include's order: most recently updated first (equal days by slug), by front matter ``order``, or by title."""
    if sort == "order":
        return sorted(entries, key=order_of)
    if sort == "title":
        return sorted(entries, key=lambda entry: entry.title.casefold())
    if ties == "slug-asc":  # the day alone decides; a stable sort keeps the slug order among equal days, also when reversed
        return sorted(sorted(entries, key=lambda entry: entry.slug), key=lambda entry: entry.recency, reverse=True)
    return newest_first(entries)


def apply_floor(entry: StandardEntry | None, settings: StandardSettings, stars: Mapping[str, int]) -> StandardEntry | None:
    """``entry`` as the site's quality floor leaves it: a Story (an entry of a listed type) whose rating is under the floor, or absent, stays served by its
    address and is no longer listed, fed or in the sitemap. Other types are not rated and are never touched; with no floor nothing changes."""
    floor_stars = settings.quality.floor_stars
    if entry is None or floor_stars is None or entry.summary.type not in settings.listings.types or entry.draft:
        return entry
    if meets_floor(stars.get(entry.summary.lineage_id or ""), floor_stars):
        return entry
    return dataclasses.replace(entry, listed=False, feed_eligible=False, below_floor=True)
