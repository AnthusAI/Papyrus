"""``projection.json`` settings of the standard Markus front end.

A site opts in by having a top-level ``site`` object. Everything else here is
optional with a working default, so the smallest standard site is::

    {"site": {"name": "Example"}}

and it is a site without sections: articles live at the root, one flat listing
holds them all. Unknown keys are rejected so a typo never silently does nothing.
"""

from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from ...quality_ranking import BUCKETS
from ...markus_renderer.video import PROVIDERS as EMBED_PROVIDERS, VideoRendering
from ...home_page.settings import HomePageSettings, home_page_settings_from_mapping
from .grouping import valid_group_by
from .prominence_config import ProminenceSettings, prominence_settings_from_mapping
from .redirects import RedirectRule, rule_from_mapping
from .select import Selection, selection_from_mapping
from ...quality_floor import QualitySettings, quality_settings_from_mapping
from ...story_types import story_types_from_mapping

STANDARD_KEYS = (
    "site", "urls", "nav", "footer", "seo", "sitemap", "robots", "feeds", "listings",
    "fonts", "icons", "environment", "hooks", "redirects", "pages", "components", "media", "showcase", "static", "forms", "agents", "pageActions",
    "values", "islands", "collections", "notFound", "wiki", "mermaid", "homePage", "storyTypes", "embeds", "brandPack", "layout", "quality",
)
NO_BUCKET = "none"
#: The buckets Stories rank inside (``story_order.py``): the References' two (``day``, ``week``), and ``none`` for plain newest first.
STORY_BUCKETS = (*BUCKETS, NO_BUCKET)
DEFAULT_STORY_BUCKET = "week"
URL_STYLES = ("html", "directory", "clean")
#: ``urls.storyAddress``: a Story's public path ends in its slug (``slug``, the default), or selects the Story by a stable id and carries the slug only as decoration (``id``).
STORY_ADDRESSES = ("slug", "id")
SITEMAP_STYLES = ("single", "index")
FEED_FORMATS = ("rss", "atom")
SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9\-_/]*$")


def embeds_from_mapping(value: object) -> VideoRendering:
    """The ``embeds`` key: ``{"providers": ["youtube", "vimeo"]}``. The providers whose ``::video`` plays; none by default, and with none the feature is not there at all.

    A site that never mentions ``embeds``, or lists no provider, is exactly as it was: core does not read ``::video``. With a provider listed, a ``::video`` of
    a provider that is known but not listed shows as a plain linked credit line.

    A video is the provider's standard iframe, so the provider is contacted when the page loads (YouTube through youtube-nocookie.com)."""
    if value is None:
        return VideoRendering()
    if not isinstance(value, Mapping):
        raise ValueError('embeds must be an object such as {"providers": ["youtube"]}')
    _only(value, {"providers"}, "embeds")
    providers = value.get("providers", [])
    if not isinstance(providers, list) or not all(isinstance(name, str) for name in providers):
        raise ValueError(f"embeds.providers must be a list of provider names from {list(EMBED_PROVIDERS)}; it is empty (nothing plays) by default")
    unknown = [name for name in providers if name not in EMBED_PROVIDERS]
    if unknown:
        raise ValueError(f"embeds.providers names unsupported provider(s) {', '.join(map(repr, unknown))}; allowed: {', '.join(EMBED_PROVIDERS)}")
    return VideoRendering(providers=tuple(dict.fromkeys(providers)))


def _only(mapping: Mapping, allowed: tuple[str, ...] | set[str], where: str) -> None:
    unknown = set(mapping) - set(allowed)
    if unknown:
        raise ValueError(f"Unknown {where} settings: {', '.join(sorted(unknown))}")


def _text(mapping: Mapping, name: str, default: str = "") -> str:
    value = mapping.get(name, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    return value.strip()


def _path_segment(value: str, where: str) -> str:
    value = value.strip("/")
    if value and not SLUG_PATTERN.match(value):
        raise ValueError(f"{where} must be a lowercase path such as 'commentary', got {value!r}")
    return value


RESERVED_PATH_PREFIXES = ("_data", "_plugins", "_papyrus", "_next", "api")


def _unreserved_segment(value: str, where: str) -> str:
    """A page path or listing base that is not one of the paths the platform serves itself.

    ``newsroom`` is also reserved on a site whose edge routes the CMS (``/newsroom*``); projection cannot see the edge, so it names the
    segment in the message and refuses only the prefixes it knows."""
    if str(value).strip("/") in RESERVED_PATH_PREFIXES:
        raise ValueError(
            f"{where} {str(value).strip('/')!r} is reserved: the platform serves {', '.join(RESERVED_PATH_PREFIXES)} itself "
            "(and 'newsroom' is reserved on sites whose edge routes the CMS); choose another path"
        )
    return _path_segment(value, where)


@dataclass(frozen=True)
class SiteIdentity:
    name: str
    short_name: str = ""
    publisher: str = ""
    tagline: str = ""
    description: str = ""
    language: str = "en"
    production_url: str | None = None
    author: str = ""
    date_format: str = ""             # strftime pattern for the dates the core components print ("%B %d, %Y"); empty: ISO dates
    time_zone: str = ""               # IANA zone (``America/New_York``) the dates are read in when a timestamp is shown as a day; empty: the day the timestamp itself writes
    lede_field: str = ""              # front matter field whose text is printed as the article's lede (standfirst) under its title
    notice_label: str = ""            # a short label ("Satire") and sentence about the whole publication, said on every page, Markdown twin, feed entry and in the structured data
    notice_text: str = ""
    notice_prominence: str = "normal"  # "quiet": only the sentence, small and muted at the lowest contrast that passes WCAG AA (the label stays in the machine-readable markers); "normal": label and sentence
    notice_placement: str = "inline"  # "inline": one small line under the masthead; "fixed-footer": a slim bar fixed to the bottom of the viewport
    date_locale: str = ""             # a language edition: the language tag whose long date format (CLDR) the dates print in; empty: the primary language, which uses date_format
    language_switcher_placement: str = "masthead"   # "masthead": in the masthead after the navigation; "footer": a line above the footer; "none": no switcher (page.language_switcher is empty; the site may draw its own from page.alternates)
    language_switcher_prominence: str = "normal"    # "quiet": the Languages icon and the current language's name in muted text, no fill; "normal": a filled control
    alternate_names: tuple[str, ...] = ()   # the site's name in its other public languages (and the primary's, on an edition): schema.org alternateName, so search engines join the editions


@dataclass(frozen=True)
class ArchiveConfig:
    """One listing page per month (or year) that has entries: ``<section base>/<archive base>/<YYYY-MM>/``."""

    by: str = "month"
    base: str = "archive"
    description: str = ""


INDEX_REFERENCE_SELECTIONS = ("recent", "confident", "recommended")


@dataclass(frozen=True)
class SectionIndexConfig:
    """Page 1 of a section's listing as a front page: the description, a lead Story, the latest entries and an optional Reference grid."""

    lead: bool = True
    latest: int | None = None         # None: the section's page size
    references: str | None = None     # a Reference selection ("recent", "confident", "recommended"), or None for no grid
    references_count: int | None = None   # None: homePage.references.defaultCount
    source: str | None = None         # a Markus page file in the static directory that replaces the generated layout


TYPE_GROUP_PREFIX = "type:"


@dataclass(frozen=True)
class SectionConfig:
    """One URL group: a section (``urls.sections``) or an Item type (``urls.types``). A site that declares none is a site without sections.

    A section group is keyed by the Item's ``section`` string (its topic); a type group is keyed by ``Item.type`` and its ``name``
    is ``type:<type>``, so it can never be mistaken for a section. Both have the same settings and the same pages.
    """

    name: str
    base: str
    label: str
    aliases: tuple[str, ...] = ()     # other stored ``section`` values that mean this section (a title kept from before the ids): section groups only
    item_type: str | None = None      # the Item type of a type group; ``None`` for a section
    pages: bool = True
    listing: bool = True              # the section's entries are listed: found by listings, tag pages, feeds and public data
    listing_page: bool = True         # the section has a listing page of its own (False: a collection or a page is its listing)
    feed: bool = True
    sitemap: bool = True
    link_field: str = "url"
    description: str = ""
    page_size: int | None = None      # None: the site's listings.pageSize
    list_empty: bool = False          # keep the listing page when the section has no entries
    group_by: str | None = None       # "week" (Monday start), "month" or "field:<name>": the listing view carries grouped entries
    archive: ArchiveConfig | None = None
    sort: str = "date"                # "date" (newest first) or "order" (front matter order, then title)
    index: SectionIndexConfig | None = None   # page 1 of the listing as a section front page

    @property
    def is_type(self) -> bool:
        return self.item_type is not None

    @property
    def where(self) -> str:
        """Where the group is declared in projection.json, for error messages: ``urls.sections.x`` or ``urls.types.article``."""
        return f"urls.types.{self.item_type}" if self.is_type else f"urls.sections.{self.name}"


@dataclass(frozen=True)
class NotFoundSettings:
    """The 404 page: its title and description in the head, and whether it asks search engines to leave it out."""

    title: str = "Page not found"
    description: str = ""
    noindex: bool = True
    source: str | None = None         # a Markus page file in the static directory that is the body of the 404 page


@dataclass(frozen=True)
class CollectionConfig:
    """A listing defined by a selection (tags, sections) instead of by a CMS section: ``/<base>/``, then ``/<base>/page/N/``."""

    id: str
    base: str
    label: str
    select: Selection
    description: str = ""
    page_size: int | None = None      # None: the site's listings.pageSize
    featured_count: int | None = None # None: the site's listings.featuredCount
    sort: str = "date"                # "date" (newest first), "order" (front matter order, then title) or "title"
    ties: str = "slug-desc"           # sort "date" with equal dates: "slug-desc" or "slug-asc"
    drafts: bool = False              # the view of page 1 also carries the draft entries the selection matches
    sitemap: bool = True
    sitemap_pages: bool = False       # every page of the collection is in the sitemap, not only the first
    list_empty: bool = False


@dataclass(frozen=True)
class CustomPage:
    """A generated page whose body a hook composes (a tracker, a subscribe page), or an authored page file."""

    id: str
    path: str                         # "" is the home page
    title: str
    description: str = ""
    depends_on: tuple[str, ...] = ("*",)
    sitemap: bool = True
    noindex: bool = False
    form: str | None = None           # the id of a ``forms`` entry the default body shows
    source: str | None = None         # a Markus page file in the static directory; see ``includes.py``
    image: str | None = None          # the page's share image, a site path
    image_alt: str = ""               # og:image:alt / twitter:image:alt
    social_title: str = ""            # og:title / twitter:title when it differs from ``title``
    title_key: str = ""               # the interface string that is the page's title in a language that renders it (default ``page.<id>.title``); a section page uses its section's label
    description_key: str = ""         # likewise for the description (default ``page.<id>.description``)
    languages: str = "primary"        # "localize": every public language that has the page's file (``<source stem>.<tag>.md``) renders it under its prefix (docs/plans/edition-authored-pages.md)


@dataclass(frozen=True)
class NavLink:
    label: str
    href: str
    cta: bool = False
    external: bool = False                    # adds rel="noopener"; the target is not changed
    children: tuple["NavLink", ...] = ()      # nav only: a group rendered as <details class="markus-nav-group">


@dataclass(frozen=True)
class FooterColumn:
    title: str
    links: tuple[NavLink, ...]


@dataclass(frozen=True)
class FamilyFooter:
    """``footer.family``: the Anthus family footer (see ``family.py``). Empty strings fall back to the package's defaults."""

    site_id: str = ""
    name: str = ""
    tagline: str = ""
    description: str = ""
    byline: str = ""
    logo: str = ""        # a site path or https URL of an image shown beside the name and description
    logo_alt: str = ""
    contact_url: str = ""  # replaces the href of the registry's "Contact us" community link for this site


@dataclass(frozen=True)
class IslandSettings:
    script: str                # path of the site's island bundle in the static directory, e.g. "assets/islands.js"
    stylesheet: str | None = None
    prerender: str | None = None   # a JSON file of server-rendered island HTML, read at build time and never published


@dataclass(frozen=True)
class SeoSettings:
    default_image: str | None = None
    default_image_alt: str = ""
    home_social_title: str = ""
    image_width: int | None = None
    image_height: int | None = None
    twitter_site: str = ""
    twitter_creator: str = ""
    json_ld_types: tuple[tuple[str, str], ...] = ()
    default_json_ld: str = "Article"
    publisher_name: str = ""
    breadcrumbs_json_ld: bool = True
    based_on_field: str = ""          # front matter field with the URL of the original this page is based on (JSON-LD isBasedOn)
    article_types: tuple[str, ...] = ()   # entry types that are not listed but still report og:type article and Article JSON-LD


@dataclass(frozen=True)
class FeedSettings:
    formats: tuple[str, ...] = ("rss", "atom")
    count: int = 30
    rss_path: str = "feed.xml"
    atom_path: str = "atom.xml"
    title: str = ""


@dataclass(frozen=True)
class ListingSettings:
    page_size: int = 10
    featured_count: int = 0
    flat_path: str = "archive"
    home_count: int = 10
    tags: bool = True
    tag_base: str = "tags"
    types: tuple[str, ...] = ("article",)
    tag_select: Selection = field(default_factory=Selection)  # which entries the tag pages and the tag index cover
    tag_page_size: int | None = None  # None: pageSize and featuredCount; 0: every entry of a tag on one page
    page_suffix: str = " — page {page}"   # appended to the title of page 2 and later of a listing
    tag_title: str = "Tagged {tag}"       # the title and heading of a tag page
    draft_field: str = ""             # a front matter field whose value (draft_values) marks an item as a draft
    draft_values: tuple[str, ...] = ("draft",)
    prominence: ProminenceSettings = field(default_factory=ProminenceSettings)   # which Stories are featured and for how long (prominence.py): stars set prominence, ranking only sorts
    bucket: str = DEFAULT_STORY_BUCKET   # Stories rank by stars inside this rolling window (last 7 days for "week", last day for "day"), newest first; "none" keeps newest first (story_order.py)


@dataclass(frozen=True)
class FontSettings:
    stylesheet: str | None = None
    preconnect: tuple[str, ...] = ("https://fonts.googleapis.com", "https://fonts.gstatic.com")


@dataclass(frozen=True)
class IconSettings:
    icon: str | None = None
    icon_type: str = "image/svg+xml"
    apple_touch: str | None = None
    manifest: str | None = None
    theme_color: str | None = None
    theme_color_dark: str | None = None


@dataclass(frozen=True)
class ShowcaseSettings:
    """A logo wall fed from published items: every item of ``section`` is one site (front matter: name, logo, url, kind, order)."""

    section: str
    path: str = "built-with"
    title: str = "Built with Papyrus"
    description: str = ""
    kinds: tuple[tuple[str, str], ...] = (("anthus", "Built by Anthus"), ("design-partner", "Design partners"), ("customer", "Customers"))


@dataclass(frozen=True)
class FormField:
    name: str
    label: str
    type: str = "text"                      # text, email, textarea, select
    required: bool = False
    options: tuple[tuple[str, str], ...] = ()   # select: (value, label)
    autocomplete: str = ""
    help: str = ""


@dataclass(frozen=True)
class FormSpec:
    """A public form defined as data. ``endpoint`` is ``None`` until the receiving endpoint exists: the form then
    says it is not open yet and cannot be submitted. It never shows success it did not get from the endpoint."""

    id: str
    title: str
    fields: tuple[FormField, ...]
    endpoint: str | None = None
    submit_label: str = "Send"
    honeypot: str = "website"
    closed_notice: str = "This form is not open yet. Please check back soon."
    success_text: str = "Thank you. Your message was sent."
    failure_text: str = "Your message could not be sent. Please try again later."
    conversion_event: str | None = None
    """``"generate_lead"`` reports that GA4 event, once, when the endpoint answers 2xx (never on submit). None reports nothing."""


FORM_FIELD_TYPES = ("text", "email", "textarea", "select")


def _conversion_event(value, form_id: str) -> str | None:
    if value is None:
        return None
    if value != "generate_lead":
        raise ValueError(f"forms.{form_id}.conversionEvent must be 'generate_lead' when set")
    return value


@dataclass(frozen=True)
class WikiSettings:
    """Public wiki pages: the entry types that carry a review stamp and, optionally, the ``forms`` entry that lets a reader
    suggest an edit. ``data_link`` adds a link to the entity's graph JSON when the knowledge snapshot has that entity."""

    types: tuple[str, ...] = ("wiki_page",)
    suggest_form: str | None = None
    data_link: bool = True


@dataclass(frozen=True)
class AgentSettings:
    """Agent-readable representations (see ``markdown.py``); all on by default."""

    markdown: bool = True            # a .md twin of every page, advertised in the head and served on Accept: text/markdown
    llms_txt: bool = True
    llms_full: bool = True           # omitted when the site has more than llms_full_max_items pages
    llms_full_max_items: int = 200
    llms_full_max_bytes: int = 1_000_000
    llms_max_links: int = 200


AI_DESTINATIONS = {
    "chatgpt": ("Open in ChatGPT", "https://chatgpt.com/?q="),
    "claude": ("Open in Claude", "https://claude.ai/new?q="),
    "perplexity": ("Open in Perplexity", "https://www.perplexity.ai/search?q="),
}


@dataclass(frozen=True)
class PageActionSettings:
    """Copy-as-Markdown and related actions on article pages (see ``page_actions.py``)."""

    enabled: bool = True
    placement: str = "header"                 # header (above the article) or aside (after it)
    actions: tuple[str, ...] = ("copy", "view")
    ai: tuple[str, ...] = ()                  # subset of AI_DESTINATIONS; none by default
    prompt: str = "Read {url} and help me with it."
    types: tuple[str, ...] | None = None      # extra entry types that get actions (guides, docs); None = the listed types only
    display: str = "text"                     # text (the original buttons and links) or icons (compact Lucide icon buttons; needed by x, reddit, share)
    everywhere: bool = False                  # opt in: the home page, listings, section and collection fronts, tag, archive and paged list pages carry the actions too


#: The canonical-URL rules of a directory-style site; the TypeScript mirror is in amplify/publication/redirect-rules.ts.
DIRECTORY_HTML_PATTERN = r"^/(?!(?:.*/)?index\.html$)(.+)\.html$"
DIRECTORY_SLASH_PATTERN = r"^/((?:[^/]+/)*[^/.]+)$"


@dataclass(frozen=True)
class StandardSettings:
    identity: SiteIdentity
    url_style: str = "html"
    base_path: str = ""     # urls.basePath without slashes: every generated key and URL lives under it ("" is the root)
    story_address: str = "slug"   # urls.storyAddress: "id" stores a Story at <base>/<id>/index.html and names it at /<base>/<id>/<slug>/ (story_public_id.py)
    #: urls.draftIndex: an id site with previews on also writes a small drafts file, and its index pages carry a script that, only when the address has ``?drafts``,
    #: lists the drafts above the page with a DRAFT pill (PPY-afcd94). On by default with previews (Ryan, 2026-12-14); false is the site's opt-out, because the file names every draft, which some sites want private.
    draft_index: bool = True
    #: Set only on a language edition (``editions.py``), never in projection.json: the language's URL prefix. Its pages live under
    #: ``<basePath>/<prefix>/``; the site's assets stay under the base path, shared by every language.
    language_prefix: str = ""
    #: Set only on a language edition: ``(English path, translated path)`` of each section, type and page whose segments the language translates
    #: (``languages.segments``). The edition's pages under the English path are removed once their translated pages are written; nothing redirects.
    moved_paths: tuple[tuple[str, str], ...] = ()
    sections: tuple[SectionConfig, ...] = ()
    collections: tuple[CollectionConfig, ...] = ()
    not_found: NotFoundSettings = field(default_factory=NotFoundSettings)
    pattern_redirects: tuple[RedirectRule, ...] = ()
    nav: tuple[NavLink, ...] = ()
    nav_disclosure: bool = False
    nav_brand_html: str = ""
    footer_columns: tuple[FooterColumn, ...] = ()
    footer_text: str = ""
    footer_family: FamilyFooter | None = None
    values: tuple[tuple[str, str], ...] = ()    # {{name}} tokens for page blocks
    islands: IslandSettings | None = None
    seo: SeoSettings = field(default_factory=SeoSettings)
    sitemap_style: str = "single"
    sitemap_lastmod: bool = True
    sitemap_tags: bool = True
    sitemap_extra: tuple[str, ...] = ()   # site paths listed in the sitemap that core does not generate (static.copy routes)
    robots_extra: tuple[str, ...] = ()
    feeds: FeedSettings = field(default_factory=FeedSettings)
    listings: ListingSettings = field(default_factory=ListingSettings)
    fonts: FontSettings = field(default_factory=FontSettings)
    icons: IconSettings = field(default_factory=IconSettings)
    guard: bool = True
    hooks_path: str | None = None
    pages: tuple[CustomPage, ...] = ()
    item_depends_on: tuple[str, ...] = ()
    static_copy: tuple[str, ...] = ()   # directories of the static directory published verbatim at the site root
    components_css: bool = True
    item_byline: bool = False
    breadcrumbs: bool = True
    home_link_label: str = "Home"
    summary_fields: tuple[str, ...] = ()
    showcase: ShowcaseSettings | None = None
    forms: tuple[FormSpec, ...] = ()
    agents: AgentSettings = field(default_factory=AgentSettings)
    page_actions: PageActionSettings = field(default_factory=PageActionSettings)
    single_column: bool = False       # layout.column "single": one readable column on every page; the home page has no heading echo or intro under the masthead
    mermaid: bool = True                      # ```mermaid blocks render as diagrams (self-hosted script, loaded only on pages that have one)
    embeds: VideoRendering = field(default_factory=VideoRendering)   # the ``embeds`` key: the providers whose ``::video`` plays (default none: ``::video`` is not core's)
    wiki: WikiSettings = field(default_factory=WikiSettings)
    home_page: HomePageSettings | None = None   # the ``homePage`` key; None means the site has no home-page behaviour
    quality: QualitySettings = field(default_factory=QualitySettings)   # the ``quality`` key: the lowest star rating an item may have to be public (quality_floor.py); no key, no floor
    brand_pack: str = ""   # the ``brandPack`` key: a JSON brand pack in the static directory; the projection links the shared publication theme and writes the pack's small stylesheet (brand.py)

    @property
    def sectioned(self) -> bool:
        return bool(self.sections)

    @property
    def sections_home(self) -> bool:
        """The generated home page is a home of section blocks (``homePage.layout`` is ``sections``)."""
        return self.home_page is not None and self.home_page.layout == "sections"

    @property
    def section_fronts(self) -> bool:
        """The site uses a section index or the home of sections, so it loads the section-fronts stylesheet."""
        return self.sections_home or any(section.index is not None for section in self.sections)

    def section(self, name: str | None) -> SectionConfig | None:
        """The group named ``name`` (a section id, ``type:<type>`` for a type group) or, for a section, one of its ``aliases``."""
        if name is None:
            return None
        return next((section for section in self.sections if section.name == name or (not section.is_type and name in section.aliases)), None)

    def type_group(self, item_type: str | None) -> SectionConfig | None:
        return next((section for section in self.sections if section.is_type and section.item_type == item_type), None)

    def group_for(self, section: str | None, item_type: str | None) -> SectionConfig | None:
        """The URL group of an Item: its section when the site declares it, otherwise the group declared for its type."""
        found = next((group for group in self.sections if not group.is_type and section is not None and (group.name == section or section in group.aliases)), None)
        return found or self.type_group(item_type)

    def collection(self, collection_id: str | None) -> CollectionConfig | None:
        return next((collection for collection in self.collections if collection.id == collection_id), None)

    def edge_rules(self) -> tuple[RedirectRule, ...]:
        """Pattern rules plus, for directory URLs, ``/x.html`` to ``/x/``; compiled into the edge function."""
        rules = list(self.pattern_redirects)
        if self.url_style == "directory":
            # /x.html to /x/ (a directory index file such as /x/index.html is served as it is), then /x to /x/.
            rules.append(RedirectRule(pattern=DIRECTORY_HTML_PATTERN, to="/$1/", status=301, except_paths=("/404.html",)))
            rules.append(RedirectRule(pattern=DIRECTORY_SLASH_PATTERN, to="/$1/", status=301, except_paths=("/404",)))
        return tuple(rules)


def _links(raw, where: str, *, groups: bool = False) -> tuple[NavLink, ...]:
    links = []
    for entry in raw or ():
        _only(entry, {"label", "href", "cta", "external", *({"children"} if groups else set())}, where)
        children = entry.get("children")
        if not entry.get("label") or (not entry.get("href") and not children):
            raise ValueError(f"{where} entries need label and href")
        if children and entry.get("href"):
            raise ValueError(f"{where} entry {entry['label']!r} has children, so it takes no href")
        links.append(
            NavLink(
                str(entry["label"]), str(entry.get("href", "")), bool(entry.get("cta", False)), bool(entry.get("external", False)),
                _links(children, f"{where}.children") if children else (),
            )
        )
    return tuple(links)


def _section_index(raw, owner: str) -> SectionIndexConfig | None:
    if raw is None:
        return None
    where = f"{owner}.index"
    if not isinstance(raw, Mapping):
        raise ValueError(f"{where} must be an object")
    _only(raw, {"lead", "latest", "references", "referencesCount", "source"}, where)
    if not isinstance(raw.get("lead", True), bool):
        raise ValueError(f"{where}.lead must be true or false")
    for name in ("latest", "referencesCount"):
        value = raw.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise ValueError(f"{where}.{name} must be a whole number of at least 1")
    selection = raw.get("references")
    if selection is not None and selection not in INDEX_REFERENCE_SELECTIONS:
        raise ValueError(f"{where}.references must be one of {', '.join(INDEX_REFERENCE_SELECTIONS)} or null")
    source = raw.get("source")
    if source is not None and (not isinstance(source, str) or not source.strip()):
        raise ValueError(f"{where}.source must be a page file in the static directory")
    return SectionIndexConfig(
        lead=raw.get("lead", True), latest=raw.get("latest"), references=selection,
        references_count=raw.get("referencesCount"), source=source.strip() if source else None,
    )


def _check_section_fronts(sections, home_page: HomePageSettings | None) -> None:
    for section in sections:
        if section.index is not None and section.index.references and home_page is None:
            raise ValueError(f"{section.where}.index.references needs homePage in projection.json")
    if home_page is None:
        return
    if home_page.forum is not None:
        thread_base = _unreserved_segment(home_page.forum.thread_base, "homePage.forum.threadBase")
        if any(section.base == thread_base for section in sections):
            raise ValueError(f"homePage.forum.threadBase {thread_base!r} is already the base of a section")
    if home_page.layout == "sections" and not any(section.listing and section.listing_page for section in sections):
        raise ValueError('homePage.layout "sections" needs urls.sections with at least one listed section')
    unknown = [name for name in home_page.home_sections or () if not any(section.name == name and section.listing and section.listing_page for section in sections)]
    if unknown:
        raise ValueError(f"homePage.homeSections names sections that have no listing page: {', '.join(unknown)}")


GROUP_KEYS = {"base", "label", "pages", "listing", "listingPage", "feed", "sitemap", "linkField", "description", "pageSize", "listEmpty", "groupBy", "archive", "sort", "index"}


def _group_from_mapping(name: str, entry, where: str, *, item_type: str | None = None) -> SectionConfig:
    """One ``urls.sections.<section>`` or ``urls.types.<type>`` entry; both take the same settings (a section also takes ``aliases``)."""
    entry = dict(entry or {})
    _only(entry, GROUP_KEYS | ({"aliases"} if item_type is None else set()), where)
    if entry.get("sort", "date") not in ("date", "order"):
        raise ValueError(f"{where}.sort must be 'date' or 'order'")
    group_by = entry.get("groupBy")
    if group_by is not None and not valid_group_by(group_by):
        raise ValueError(f"{where}.groupBy must be 'week', 'month' or 'field:<front matter field>'")
    archive_raw = entry.get("archive")
    archive = None
    if archive_raw is not None:
        _only(archive_raw, {"by", "base", "description"}, f"{where}.archive")
        if archive_raw.get("by", "month") not in ("month", "year"):
            raise ValueError("archive.by must be 'month' or 'year'")
        archive = ArchiveConfig(
            by=archive_raw.get("by", "month"),
            base=_path_segment(str(archive_raw.get("base", "archive")), f"{where}.archive.base"),
            description=str(archive_raw.get("description", "")),
        )
    aliases = entry.get("aliases") or ()
    if isinstance(aliases, str) or not all(isinstance(alias, str) and alias.strip() for alias in aliases):
        raise ValueError(f"{where}.aliases must be a list of the other stored section values (names) this section answers to")
    plain = item_type if item_type is not None else name
    return SectionConfig(
        index=_section_index(entry.get("index"), where),
        name=name,
        item_type=item_type,
        aliases=tuple(aliases),
        base=_unreserved_segment(entry.get("base", plain), f"{where}.base"),
        label=str(entry.get("label") or plain.replace("-", " ").replace("_", " ").title()),
        pages=bool(entry.get("pages", True)),
        listing=bool(entry.get("listing", True)),
        listing_page=bool(entry.get("listingPage", True)),
        feed=bool(entry.get("feed", True)),
        sitemap=bool(entry.get("sitemap", True)),
        link_field=str(entry.get("linkField", "url")),
        description=str(entry.get("description", "")),
        page_size=int(entry["pageSize"]) if entry.get("pageSize") is not None else None,
        list_empty=bool(entry.get("listEmpty", False)),
        group_by=group_by,
        archive=archive,
        sort=str(entry.get("sort", "date")),
    )


def _check_groups(groups) -> None:
    """A section's alias is not another section's name or alias, and a type group does not share a listing base with another group."""
    taken: dict[str, str] = {}
    for group in groups:
        if group.is_type:
            continue
        for stored in (group.name, *group.aliases):
            if stored in taken and taken[stored] != group.name:
                raise ValueError(f"urls.sections: {stored!r} names both {taken[stored]!r} and {group.name!r}")
            taken[stored] = group.name
    for position, group in enumerate(groups):
        if not group.is_type or not group.listing_page:
            continue
        for other in groups:
            if other is not group and other.listing_page and other.base == group.base:
                raise ValueError(f"urls.types.{group.item_type}.base {group.base!r} is already the base of {other.name!r}")


def _single_column(layout) -> bool:
    layout = dict(layout or {})
    _only(layout, {"column"}, "layout")
    column = layout.get("column", "default")
    if column not in ("default", "single"):
        raise ValueError('layout.column must be "default" or "single"')
    return column == "single"


def standard_settings_from_mapping(raw: Mapping) -> StandardSettings:
    site = raw["site"]
    _only(site, {"name", "shortName", "publisher", "tagline", "description", "language", "productionUrl", "author", "componentsCss", "summaryFields", "dateFormat", "timeZone", "ledeField", "notice", "languageSwitcher"}, "site")
    notice = site.get("notice") or {}
    if notice:
        _only(notice, {"label", "text", "placement", "prominence"}, "site.notice")
        if notice.get("prominence", "normal") not in ("normal", "quiet"):
            raise ValueError('site.notice.prominence must be "normal" or "quiet"')
        if notice.get("placement", "inline") not in ("inline", "fixed-footer"):
            raise ValueError('site.notice.placement must be "inline" or "fixed-footer"')
        if not (_text(notice, "label") and _text(notice, "text")):
            raise ValueError("site.notice needs both a label and a text")
    switcher = site.get("languageSwitcher") or {}
    _only(switcher, {"placement", "prominence"}, "site.languageSwitcher")
    if switcher.get("prominence", "normal") not in ("normal", "quiet"):
        raise ValueError('site.languageSwitcher.prominence must be "normal" or "quiet"')
    if switcher.get("placement", "masthead") not in ("masthead", "footer", "none"):
        raise ValueError('site.languageSwitcher.placement must be "masthead", "footer" or "none"')
    name = _text(site, "name")
    if not name:
        raise ValueError("site.name is required")
    identity = SiteIdentity(
        name=name,
        short_name=_text(site, "shortName"),
        publisher=_text(site, "publisher"),
        tagline=_text(site, "tagline"),
        description=_text(site, "description"),
        language=_text(site, "language", "en"),
        production_url=_text(site, "productionUrl").rstrip("/") or None,
        author=_text(site, "author"),
        date_format=_text(site, "dateFormat"),
        time_zone=_text(site, "timeZone"),
        lede_field=_text(site, "ledeField"),
        notice_label=_text(notice, "label"),
        notice_text=_text(notice, "text"),
        notice_placement=str(notice.get("placement", "inline")),
        notice_prominence=str(notice.get("prominence", "normal")),
        language_switcher_placement=str(switcher.get("placement", "masthead")),
        language_switcher_prominence=str(switcher.get("prominence", "normal")),
    )
    if identity.date_format:
        try:
            dt.date(2026, 1, 2).strftime(identity.date_format)
        except ValueError as error:
            raise ValueError(f"site.dateFormat is not a valid strftime pattern: {error}") from error

    if identity.time_zone:
        try:
            ZoneInfo(identity.time_zone)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"site.timeZone is not an IANA time zone name: {identity.time_zone}") from error

    story_types_from_mapping(raw)  # the Story types the newsroom offers (storyTypes): a bad one fails the projection settings, not the editor
    urls = dict(raw.get("urls") or {})
    _only(urls, {"style", "sections", "types", "basePath", "storyAddress", "draftIndex"}, "urls")
    style = urls.get("style", "html")
    if style not in URL_STYLES:
        raise ValueError(f"urls.style must be one of {URL_STYLES}")
    base_path = _path_segment(str(urls.get("basePath") or ""), "urls.basePath")
    story_address = urls.get("storyAddress", "slug")
    if story_address not in STORY_ADDRESSES:
        raise ValueError(f"urls.storyAddress must be one of {STORY_ADDRESSES}, not {story_address!r}")
    draft_index = urls.get("draftIndex", True)
    if not isinstance(draft_index, bool):
        raise ValueError(f"urls.draftIndex must be true or false, not {draft_index!r}")
    sections = []
    for item_type, entry in dict(urls.get("types") or {}).items():
        if not str(item_type).strip() or str(item_type) != str(item_type).strip():
            raise ValueError(f"urls.types needs Item type names such as 'article', got {item_type!r}")
        sections.append(_group_from_mapping(f"{TYPE_GROUP_PREFIX}{item_type}", entry, f"urls.types.{item_type}", item_type=str(item_type)))
    # the type groups come first in every list of groups (the home blocks, the section tabs, llms.txt); the sections follow in their order
    sections.extend(_group_from_mapping(section_name, entry, f"urls.sections.{section_name}") for section_name, entry in dict(urls.get("sections") or {}).items())
    _check_groups(sections)

    static = dict(raw.get("static") or {})
    _only(static, {"copy"}, "static")
    static_copy = tuple(str(name) for name in static.get("copy", ()))
    for name in static_copy:
        if not name or name.startswith("/") or ".." in name.split("/") or name in ("css", "assets"):
            raise ValueError(f"static.copy entries must be relative directories other than css and assets, not {name!r}")

    redirects = dict(raw.get("redirects") or {})
    _only(redirects, {"patterns"}, "redirects")   # Papyrus keeps no list of exact redirects (PPY-461dbb): only the pattern rules the edge function carries
    patterns = tuple(rule_from_mapping(entry) for entry in redirects.get("patterns") or ())

    nav = dict(raw.get("nav") or {})
    _only(nav, {"links", "disclosure", "homeLabel", "brandHtml"}, "nav")
    footer = dict(raw.get("footer") or {})
    _only(footer, {"columns", "text", "family"}, "footer")
    family_raw = footer.get("family")
    family = None
    if family_raw is not None:
        _only(family_raw, {"siteId", "name", "tagline", "description", "byline", "logo", "logoAlt", "contactUrl"}, "footer.family")
        family = FamilyFooter(*(_text(family_raw, key) for key in ("siteId", "name", "tagline", "description", "byline", "logo", "logoAlt", "contactUrl")))
    values = []
    for key, value in dict(raw.get("values") or {}).items():
        if not re.fullmatch(r"\w+", key) or isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError(f"values.{key} must be a string or a number, with a name of letters, digits and underscores")
        values.append((key, str(value)))
    islands_raw = raw.get("islands")
    islands = None
    if islands_raw is not None:
        _only(islands_raw, {"script", "stylesheet", "prerender"}, "islands")
        if not islands_raw.get("script"):
            raise ValueError("islands.script is required")
        islands = IslandSettings(
            str(islands_raw["script"]).lstrip("/"),
            str(islands_raw["stylesheet"]).lstrip("/") if islands_raw.get("stylesheet") else None,
            str(islands_raw["prerender"]).lstrip("/") if islands_raw.get("prerender") else None,
        )
    columns = []
    for column in footer.get("columns") or ():
        _only(column, {"title", "links"}, "footer.columns")
        columns.append(FooterColumn(str(column.get("title", "")), _links(column.get("links"), "footer.columns.links")))

    seo = dict(raw.get("seo") or {})
    _only(seo, {"defaultImage", "defaultImageAlt", "homeSocialTitle", "imageSize", "twitterSite", "twitterCreator", "jsonLdTypes", "defaultJsonLd", "publisherName", "breadcrumbs", "isBasedOnField", "articleTypes"}, "seo")
    size = seo.get("imageSize")
    if size is not None and (len(size) != 2 or not all(isinstance(number, int) for number in size)):
        raise ValueError("seo.imageSize must be [width, height]")
    seo_settings = SeoSettings(
        default_image=seo.get("defaultImage"),
        default_image_alt=str(seo.get("defaultImageAlt", "")),
        home_social_title=str(seo.get("homeSocialTitle", "")),
        image_width=size[0] if size else None,
        image_height=size[1] if size else None,
        twitter_site=_text(seo, "twitterSite"),
        twitter_creator=_text(seo, "twitterCreator"),
        json_ld_types=tuple(sorted(dict(seo.get("jsonLdTypes") or {}).items())),
        default_json_ld=_text(seo, "defaultJsonLd", "Article"),
        publisher_name=_text(seo, "publisherName") or identity.publisher or identity.name,
        breadcrumbs_json_ld=bool(seo.get("breadcrumbs", True)),
        based_on_field=_text(seo, "isBasedOnField"),
        article_types=tuple(str(name) for name in (seo.get("articleTypes") or ())),
    )

    sitemap = dict(raw.get("sitemap") or {})
    _only(sitemap, {"style", "lastmod", "tags", "extra"}, "sitemap")
    sitemap_extra = tuple(str(path) for path in sitemap.get("extra", ()))
    for path in sitemap_extra:
        if not path.startswith("/"):
            raise ValueError(f"sitemap.extra paths start with /, not {path!r}")
    sitemap_style = sitemap.get("style", "single")
    if sitemap_style not in SITEMAP_STYLES:
        raise ValueError(f"sitemap.style must be one of {SITEMAP_STYLES}")
    robots = dict(raw.get("robots") or {})
    _only(robots, {"extra"}, "robots")

    feeds = dict(raw.get("feeds") or {})
    _only(feeds, {"formats", "count", "rssPath", "atomPath", "title"}, "feeds")
    formats = tuple(feeds.get("formats", FEED_FORMATS))
    if not set(formats) <= set(FEED_FORMATS):
        raise ValueError(f"feeds.formats must be a subset of {FEED_FORMATS}")
    feed_defaults = FeedSettings()
    feed_settings = FeedSettings(
        formats=formats,
        count=int(feeds.get("count", feed_defaults.count)),
        rss_path=_text(feeds, "rssPath", feed_defaults.rss_path),
        atom_path=_text(feeds, "atomPath", feed_defaults.atom_path),
        title=_text(feeds, "title") or identity.name,
    )
    if feed_settings.count < 1:
        raise ValueError("feeds.count must be positive")

    listings = dict(raw.get("listings") or {})
    _only(listings, {"pageSize", "featuredCount", "path", "homeCount", "tags", "tagBase", "types", "tagSelect", "tagPageSize", "draft", "pageSuffix", "tagTitle", "bucket", "prominence"}, "listings")
    draft_raw = dict(listings.get("draft") or {})
    _only(draft_raw, {"field", "values"}, "listings.draft")
    listing_defaults = ListingSettings()
    listing_settings = ListingSettings(
        page_size=int(listings.get("pageSize", listing_defaults.page_size)),
        featured_count=int(listings.get("featuredCount", 0)),
        flat_path=_path_segment(str(listings.get("path", listing_defaults.flat_path)), "listings.path"),
        home_count=int(listings.get("homeCount", listing_defaults.home_count)),
        tags=bool(listings.get("tags", True)),
        tag_base=_path_segment(str(listings.get("tagBase", "tags")), "listings.tagBase"),
        types=tuple(listings.get("types", listing_defaults.types)),
        tag_select=selection_from_mapping(listings.get("tagSelect"), "listings.tagSelect"),
        tag_page_size=int(listings["tagPageSize"]) if listings.get("tagPageSize") is not None else None,
        page_suffix=str(listings.get("pageSuffix", listing_defaults.page_suffix)),
        tag_title=str(listings.get("tagTitle", listing_defaults.tag_title)),
        draft_field=str(draft_raw.get("field", "")),
        draft_values=tuple(str(value) for value in draft_raw.get("values", listing_defaults.draft_values)),
        bucket=str(listings.get("bucket", listing_defaults.bucket)),
        prominence=prominence_settings_from_mapping(listings.get("prominence")),
    )
    if listing_settings.bucket not in STORY_BUCKETS:
        raise ValueError(f"listings.bucket must be one of {', '.join(STORY_BUCKETS)}, got {listing_settings.bucket!r}")
    if listing_settings.tag_page_size is not None and listing_settings.tag_page_size < 0:
        raise ValueError("listings.tagPageSize must not be negative (0 puts every entry of a tag on one page)")
    if listing_settings.page_size < 1 or listing_settings.featured_count < 0:
        raise ValueError("listings.pageSize must be positive and featuredCount must not be negative")
    if any(section.page_size is not None and section.page_size < 1 for section in sections):
        raise ValueError("urls.sections.*.pageSize must be positive")

    fonts = dict(raw.get("fonts") or {})
    _only(fonts, {"stylesheet", "preconnect"}, "fonts")
    font_defaults = FontSettings()
    icons = dict(raw.get("icons") or {})
    _only(icons, {"icon", "iconType", "appleTouch", "manifest", "themeColor", "themeColorDark"}, "icons")
    environment = dict(raw.get("environment") or {})
    _only(environment, {"guard"}, "environment")

    collections = []
    for entry in raw.get("collections") or ():
        _only(entry, {"id", "base", "label", "select", "description", "pageSize", "featuredCount", "sort", "ties", "drafts", "sitemap", "sitemapPages", "listEmpty"}, "collections")
        collection_id = str(entry.get("id", ""))
        if not re.fullmatch(r"[a-z][a-z0-9-]*", collection_id) or any(c.id == collection_id for c in collections):
            raise ValueError(f"collections need a unique lowercase id, got {collection_id!r}")
        base = _unreserved_segment(str(entry.get("base", collection_id)), f"collections.{collection_id}.base")
        if not base or any(base == section.base and section.listing_page for section in sections):
            raise ValueError(f"collections.{collection_id}.base must be a path that no section with a listing page uses")
        if any(base == other.base for other in collections):
            raise ValueError(f"collections.{collection_id}.base {base!r} is already the base of another collection")
        if base == str(raw.get("listings", {}).get("tagBase", "tags")).strip("/") and raw.get("listings", {}).get("tags", True):
            raise ValueError(f"collections.{collection_id}.base {base!r} is the tag pages' base")
        if str(entry.get("sort", "date")) not in ("date", "order", "title") or str(entry.get("ties", "slug-desc")) not in ("slug-desc", "slug-asc"):
            raise ValueError(f"collections.{collection_id}: sort is date, order or title; ties is slug-desc or slug-asc")
        collection = CollectionConfig(
            id=collection_id,
            base=base,
            label=str(entry.get("label") or collection_id.replace("-", " ").title()),
            select=selection_from_mapping(entry.get("select"), f"collections.{collection_id}.select"),
            description=str(entry.get("description", "")),
            page_size=int(entry["pageSize"]) if entry.get("pageSize") is not None else None,
            featured_count=int(entry["featuredCount"]) if entry.get("featuredCount") is not None else None,
            sort=str(entry.get("sort", "date")),
            ties=str(entry.get("ties", "slug-desc")),
            drafts=bool(entry.get("drafts", False)),
            sitemap=bool(entry.get("sitemap", True)),
            sitemap_pages=bool(entry.get("sitemapPages", False)),
            list_empty=bool(entry.get("listEmpty", False)),
        )
        if (collection.page_size is not None and collection.page_size < 1) or (collection.featured_count is not None and collection.featured_count < 0):
            raise ValueError(f"collections.{collection_id}: pageSize must be positive and featuredCount must not be negative")
        collections.append(collection)
    not_found_raw = dict(raw.get("notFound") or {})
    _only(not_found_raw, {"title", "description", "noindex", "source"}, "notFound")
    not_found_defaults = NotFoundSettings()
    not_found = NotFoundSettings(
        title=_text(not_found_raw, "title", not_found_defaults.title),
        description=_text(not_found_raw, "description"),
        noindex=bool(not_found_raw.get("noindex", True)),
        source=_text(not_found_raw, "source") or None,
    )
    custom = []
    for entry in raw.get("pages") or ():
        _only(entry, {"id", "path", "title", "description", "dependsOn", "sitemap", "noindex", "form", "source", "image", "imageAlt", "socialTitle", "languages", "titleKey", "descriptionKey"}, "pages")
        if entry.get("languages", "primary") not in ("primary", "localize"):
            raise ValueError(f"pages.{entry.get('id')}.languages must be \"primary\" or \"localize\"")
        custom.append(
            CustomPage(
                id=str(entry["id"]),
                path=_unreserved_segment(str(entry["path"]), "pages.path"),
                title=str(entry["title"]),
                description=str(entry.get("description", "")),
                depends_on=tuple(entry.get("dependsOn", ("*",))),
                sitemap=bool(entry.get("sitemap", True)),
                noindex=bool(entry.get("noindex", False)),
                form=entry.get("form"),
                source=str(entry["source"]) if entry.get("source") else None,
                image=str(entry["image"]) if entry.get("image") else None,
                image_alt=str(entry.get("imageAlt", "")),
                social_title=str(entry.get("socialTitle", "")),
                languages=str(entry.get("languages", "primary")),
                title_key=str(entry.get("titleKey", "")),
                description_key=str(entry.get("descriptionKey", "")),
            )
        )
    components = dict(raw.get("components") or {})
    _only(components, {"itemByline", "breadcrumbs", "itemPagesDependOn"}, "components")

    showcase_raw = raw.get("showcase")
    showcase = None
    if showcase_raw is not None:
        _only(showcase_raw, {"section", "path", "title", "description", "kinds"}, "showcase")
        defaults = ShowcaseSettings(section="x")
        showcase = ShowcaseSettings(
            section=_path_segment(str(showcase_raw["section"]), "showcase.section"),
            path=_path_segment(str(showcase_raw.get("path", defaults.path)), "showcase.path"),
            title=_text(showcase_raw, "title", defaults.title),
            description=_text(showcase_raw, "description"),
            kinds=tuple((str(key), str(label)) for key, label in dict(showcase_raw.get("kinds") or dict(defaults.kinds)).items()),
        )
        if any(section.name == showcase.section for section in sections):
            raise ValueError("showcase.section must not also be declared in urls.sections")
    forms = []
    for form_id, spec in dict(raw.get("forms") or {}).items():
        _only(spec, {"title", "fields", "endpoint", "submitLabel", "honeypot", "closedNotice", "successText", "failureText", "conversionEvent"}, f"forms.{form_id}")
        fields = []
        for field_raw in spec.get("fields") or ():
            _only(field_raw, {"name", "label", "type", "required", "options", "autocomplete", "help"}, f"forms.{form_id}.fields")
            kind = field_raw.get("type", "text")
            if kind not in FORM_FIELD_TYPES:
                raise ValueError(f"forms.{form_id}.fields type must be one of {FORM_FIELD_TYPES}")
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", str(field_raw.get("name", ""))):
                raise ValueError(f"forms.{form_id}.fields needs a simple name")
            fields.append(
                FormField(
                    name=field_raw["name"], label=str(field_raw.get("label", field_raw["name"])), type=kind,
                    required=bool(field_raw.get("required", False)),
                    options=tuple((str(o["value"]), str(o.get("label", o["value"]))) for o in field_raw.get("options") or ()),
                    autocomplete=str(field_raw.get("autocomplete", "")), help=str(field_raw.get("help", "")),
                )
            )
        endpoint = spec.get("endpoint")
        if endpoint is not None and not str(endpoint).startswith(("https://", "/")):
            raise ValueError(f"forms.{form_id}.endpoint must be https or a site path")
        defaults = FormSpec(form_id, "", ())
        forms.append(
            FormSpec(
                id=form_id, title=str(spec.get("title", "")), fields=tuple(fields), endpoint=endpoint,
                submit_label=str(spec.get("submitLabel", defaults.submit_label)), honeypot=str(spec.get("honeypot", defaults.honeypot)),
                closed_notice=str(spec.get("closedNotice", defaults.closed_notice)),
                success_text=str(spec.get("successText", defaults.success_text)), failure_text=str(spec.get("failureText", defaults.failure_text)),
                conversion_event=_conversion_event(spec.get("conversionEvent"), form_id),
            )
        )
        if any(field.name == forms[-1].honeypot for field in forms[-1].fields):
            raise ValueError(f"forms.{form_id}.honeypot collides with a field name")
    known_forms = {form.id for form in forms}
    for custom_page in custom:
        if custom_page.form is not None and custom_page.form not in known_forms:
            raise ValueError(f"pages.{custom_page.id}.form names an unknown form {custom_page.form!r}")
    agents_raw = dict(raw.get("agents") or {})
    _only(agents_raw, {"markdown", "llmsTxt", "llmsFull", "llmsFullMaxItems", "llmsFullMaxBytes", "llmsMaxLinks"}, "agents")
    agent_defaults = AgentSettings()
    agents = AgentSettings(
        markdown=bool(agents_raw.get("markdown", agent_defaults.markdown)),
        llms_txt=bool(agents_raw.get("llmsTxt", agent_defaults.llms_txt)),
        llms_full=bool(agents_raw.get("llmsFull", agent_defaults.llms_full)),
        llms_full_max_items=int(agents_raw.get("llmsFullMaxItems", agent_defaults.llms_full_max_items)),
        llms_full_max_bytes=int(agents_raw.get("llmsFullMaxBytes", agent_defaults.llms_full_max_bytes)),
        llms_max_links=int(agents_raw.get("llmsMaxLinks", agent_defaults.llms_max_links)),
    )
    if (agents.llms_txt or agents.llms_full) and not agents.markdown:
        raise ValueError("agents.llmsTxt and agents.llmsFull link to the Markdown twins; turn agents.markdown on")
    actions_raw = dict(raw.get("pageActions") or {})
    _only(actions_raw, {"enabled", "placement", "actions", "ai", "prompt", "types", "display", "everywhere"}, "pageActions")
    action_defaults = PageActionSettings()
    page_actions = PageActionSettings(
        enabled=bool(actions_raw.get("enabled", True)),
        placement=str(actions_raw.get("placement", action_defaults.placement)),
        actions=tuple(actions_raw.get("actions", action_defaults.actions)),
        ai=tuple(actions_raw.get("ai", ())),
        prompt=str(actions_raw.get("prompt", action_defaults.prompt)),
        types=tuple(str(name) for name in actions_raw["types"]) if actions_raw.get("types") is not None else None,
        display=str(actions_raw.get("display", action_defaults.display)),
        everywhere=bool(actions_raw.get("everywhere", action_defaults.everywhere)),
    )
    if page_actions.types is not None and not all(page_actions.types):
        raise ValueError("pageActions.types lists entry type names")
    if page_actions.placement not in ("header", "aside"):
        raise ValueError("pageActions.placement must be 'header' or 'aside'")
    if not set(page_actions.actions) <= {"copy", "view", "x", "reddit", "share"}:
        raise ValueError("pageActions.actions must be a subset of ['copy', 'view', 'x', 'reddit', 'share']")
    if page_actions.display not in ("text", "icons"):
        raise ValueError("pageActions.display must be 'text' or 'icons'")
    if page_actions.display == "text" and set(page_actions.actions) & {"x", "reddit", "share"}:
        raise ValueError("pageActions.actions 'x', 'reddit' and 'share' need pageActions.display 'icons'")
    if not set(page_actions.ai) <= set(AI_DESTINATIONS):
        raise ValueError(f"pageActions.ai must be a subset of {sorted(AI_DESTINATIONS)}")
    if "{url}" not in page_actions.prompt or len(page_actions.prompt) > 200:
        raise ValueError("pageActions.prompt must contain {url} and stay short: the page body is never sent")
    mermaid_raw = dict(raw.get("mermaid") or {})
    _only(mermaid_raw, {"enabled"}, "mermaid")
    wiki_raw = dict(raw.get("wiki") or {})
    _only(wiki_raw, {"types", "suggestForm", "dataLink"}, "wiki")
    wiki_defaults = WikiSettings()
    wiki = WikiSettings(
        types=tuple(str(name) for name in wiki_raw.get("types", wiki_defaults.types)),
        suggest_form=str(wiki_raw["suggestForm"]) if wiki_raw.get("suggestForm") else None,
        data_link=bool(wiki_raw.get("dataLink", wiki_defaults.data_link)),
    )
    if not all(wiki.types):
        raise ValueError("wiki.types lists entry type names")
    if wiki.suggest_form is not None and wiki.suggest_form not in known_forms:
        raise ValueError(f"wiki.suggestForm names an unknown form {wiki.suggest_form!r}")
    home_page = home_page_settings_from_mapping(raw["homePage"]) if raw.get("homePage") is not None else None
    quality = quality_settings_from_mapping(raw["quality"]) if raw.get("quality") is not None else QualitySettings()
    if home_page is not None:
        home_page = replace(home_page, floor_stars=quality.floor_stars)   # the snapshot task reads the floor from its own settings
    _check_section_fronts(sections, home_page)
    return StandardSettings(
        identity=identity,
        url_style=style,
        base_path=base_path,
        story_address=story_address,
        draft_index=draft_index,
        sections=tuple(sections),
        collections=tuple(collections),
        not_found=not_found,
        pattern_redirects=patterns,
        nav=_links(nav.get("links"), "nav.links", groups=True),
        nav_disclosure=bool(nav.get("disclosure", False)),
        nav_brand_html=str(nav.get("brandHtml") or ""),
        footer_columns=tuple(columns),
        footer_text=_text(footer, "text"),
        footer_family=family,
        values=tuple(values),
        islands=islands,
        seo=seo_settings,
        sitemap_style=sitemap_style,
        sitemap_lastmod=bool(sitemap.get("lastmod", True)),
        sitemap_tags=bool(sitemap.get("tags", True)),
        sitemap_extra=sitemap_extra,
        robots_extra=tuple(robots.get("extra") or ()),
        feeds=feed_settings,
        listings=listing_settings,
        fonts=FontSettings(stylesheet=fonts.get("stylesheet"), preconnect=tuple(fonts.get("preconnect", font_defaults.preconnect if fonts.get("stylesheet") else ()))),
        icons=IconSettings(
            icon=icons.get("icon"),
            icon_type=str(icons.get("iconType", "image/svg+xml")),
            apple_touch=icons.get("appleTouch"),
            manifest=icons.get("manifest"),
            theme_color=icons.get("themeColor"),
            theme_color_dark=icons.get("themeColorDark"),
        ),
        guard=bool(environment.get("guard", True)),
        hooks_path=_text(raw, "hooks") or None,
        pages=tuple(custom),
        item_depends_on=tuple(components.get("itemPagesDependOn", ())),
        static_copy=static_copy,
        components_css=bool(site.get("componentsCss", True)),
        item_byline=bool(components.get("itemByline", False)),
        breadcrumbs=bool(components.get("breadcrumbs", True)),
        home_link_label=_text(nav, "homeLabel", "Home"),
        summary_fields=tuple(site.get("summaryFields") or ()),
        showcase=showcase,
        forms=tuple(forms),
        agents=agents,
        page_actions=page_actions,
        single_column=_single_column(raw.get("layout")),
        mermaid=bool(mermaid_raw.get("enabled", True)),
        embeds=embeds_from_mapping(raw.get("embeds")),
        wiki=wiki,
        home_page=home_page,
        quality=quality,
        brand_pack=_text(raw, "brandPack"),
    )
