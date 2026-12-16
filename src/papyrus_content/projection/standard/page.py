"""What a hook is told about the page it is asked to render."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ...story_public_path import id_path
from ...url_paths import encoded_path
from ..model import ItemSummary
from . import components
from .config import SectionConfig, StandardSettings
from .entries import StandardEntry
from .environment import SiteEnvironment
from .head import PageHead
from .hooks import HookSite
from .interface_strings import SWITCHER_LABEL_KEY
from .page_ledger import PageLedger
from .prominence_blocks import Placement
from .spimes import SpimePresentation

def _same_site_page(path: str) -> bool:
    """A path of a page of this site in the primary language (not a file, not under a language prefix the link map would know)."""
    return path.startswith("/") and not path.startswith("//") and not path.rsplit("/", 1)[-1].count(".")


KINDS = ("item", "home", "listing", "tags", "tag", "custom", "showcase", "archive", "not_found", "newsletter_page", "notifications_page", "plugin_page", "thread", "reference_list")


@dataclass(frozen=True)
class ListingView:
    """One page of a listing: ``entries`` is this page's slice, ``featured`` its leading entries."""

    base: str
    label: str
    entries: tuple[StandardEntry, ...]
    all_entries: tuple[StandardEntry, ...]
    page: int
    pages: int
    featured: tuple[StandardEntry, ...] = ()
    section: str | None = None
    tag: str | None = None
    groups: tuple = ()          # ((key, label, entries), ...) when the section sets groupBy, newest group first
    group: str | None = None    # archive pages: the month or year this page lists
    archive_keys: tuple = ()    # archive pages: every key that has a page, newest first
    collection: str | None = None   # the id of the collection this page lists
    drafts: tuple[StandardEntry, ...] = ()   # page 1 of a collection with drafts: the draft entries its selection matches
    root: str = ""              # the base path with a trailing slash ("posts/"), or "" for a site at the root
    lead: tuple[StandardEntry, ...] = ()       # prominence (prominence.py): the Stories on this page that take its lead slot; they are also in ``entries``, in ranked order
    feature: tuple[StandardEntry, ...] = ()    # prominence: the Stories that take a feature slot (empty when nothing is featured: the page is drawn as it always was)

    def url_for_page(self, number: int) -> str:
        prefix = encoded_path("/" + self.root + (f"{self.base}/" if self.base else ""))
        return prefix if number == 1 else f"{prefix}page/{number}/"


@dataclass(frozen=True)
class SectionTab:
    """One entry of the section tabs: the section's label and address, and whether it is the page being shown."""

    label: str
    href: str
    current: bool = False


@dataclass(frozen=True)
class SectionIndexView:
    """Page 1 of a section's listing as a front page: tabs, the section's own words, a lead Story, the latest entries and a Reference grid."""

    section: SectionConfig
    listing: ListingView
    tabs: tuple[SectionTab, ...]
    lead: StandardEntry | None
    latest: tuple[StandardEntry, ...]
    references_html: str = ""
    references_selection: str | None = None
    references_count: int = 0


@dataclass(frozen=True)
class HomeSectionBlock:
    """One block of the home of sections: a section, the address of its index page and its newest entries."""

    section: SectionConfig
    href: str
    entries: tuple[StandardEntry, ...]
    lead: tuple[StandardEntry, ...] = ()       # prominence: the entries of this block that take its lead slot (also in ``entries``)
    feature: tuple[StandardEntry, ...] = ()    # prominence: the entries that take a feature slot


@dataclass(frozen=True)
class StandardPage:
    kind: str
    path: str
    title: str
    description: str
    settings: StandardSettings
    environment: SiteEnvironment
    head: PageHead
    entries: tuple[StandardEntry, ...]          # every listed entry of the site, newest first
    summaries: tuple[ItemSummary, ...]          # every published item, for hooks that build their own model
    entry: StandardEntry | None = None
    fragment: str = ""                          # item pages: the converted article, decorated
    listing: ListingView | None = None
    custom_id: str | None = None
    breadcrumbs: tuple[tuple[str, str], ...] = ()
    tags: dict = field(default_factory=dict)    # tag index: tag -> entries
    showcase: tuple = ()                        # showcase page: the ShowcaseSite records, sorted
    site: HookSite | None = None                # the site-wide view the item-level hooks also get
    preview: bool = False                       # True only while a saved draft is drawn for the preview (`stories preview show`); a hook that draws controls that need the live page (actions, forms) leaves them out
    page_actions: str = ""                      # the page-actions markup core would place (empty when off or when the page has no twin), for hooks that compose their own body
    wiki_stamp: str = ""                        # wiki pages: the review stamp and any superseded notice, placed above the text
    wiki_footer: str = ""                       # wiki pages: "Updated", the data link and the suggest-an-edit form, placed below the text
    section_index: SectionIndexView | None = None    # section front pages: what the generated layout shows (empty fragment unless the index is authored)
    home_sections: tuple[HomeSectionBlock, ...] = ()  # the home of sections: one block per section
    concept_links: tuple[Mapping, ...] = ()     # item pages: the public concept pages the Story's relations reach, most used first: {slug, name, href, stories}
    related_references: tuple[Mapping, ...] = ()   # item pages: the accepted References linked to the Story in any role, minus its citations list, in the shared stars-and-recency order: {referenceId, lineageId, title, url, host, image, summary, medium, acceptedAt, note, role}
    related_stories: tuple[Mapping, ...] = ()   # item pages: the published Stories this one is related to (related_to, either direction), newest first: {itemId, type, section, title, url, image, summary, date}
    thread: Mapping | None = None               # thread pages: the per-thread document the snapshot wrote
    thread_reference: Mapping | None = None     # thread pages: the anchor Reference's record when the snapshot holds it
    ledger: PageLedger = field(default_factory=PageLedger)   # what this page render has placed so far; shared by every include on it
    ranker: Callable | None = field(default=None, repr=False, compare=False)   # the projector's Story ranking; ``ranked`` calls it
    prominencer: Callable | None = field(default=None, repr=False, compare=False)   # the projector's prominence plan; ``prominent`` calls it
    reference_prominencer: Callable | None = field(default=None, repr=False, compare=False)   # the projector's Reference prominence plan; ``prominent_references`` calls it
    # Languages (docs/multilingual-serving.md). ``language`` is the page's BCP 47 tag (also ``<html lang>``); ``strings`` the site's interface strings in it.
    # On a site that serves several languages: ``primary_language``; ``alternates``, the page in every public language it exists in, itself included,
    # ``{tag, name, url}`` with the primary first (empty when it exists in one language); ``link_map``, ``{page path: {tag: path}}`` for every page that
    # exists in more than one language (see ``link_in_language``).
    language: str = ""
    strings: Mapping[str, str] = field(default_factory=dict)
    primary_language: str = ""
    alternates: tuple[Mapping[str, str], ...] = ()
    link_map: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: Item pages of a translation: the original it was translated from (``{tag, name, url}``), else None. Core places the AI-translation line from it
    #: (``components.translation_notice``); a site that composes its own body places the same line.
    translation: Mapping[str, str] | None = None
    #: Home and listing pages of a language edition that has no Story to list yet: the primary language's page of the same listing (``{tag, name, url}``).
    #: Core places the notice from it (``components.untranslated_notice``); a site that composes its own body places the same line.
    untranslated: Mapping[str, str] | None = None
    spime_presentation: SpimePresentation | None = field(default=None, repr=False, compare=False)
    components = components

    def story_spime(self, mode: str = "detailed", *, expanded: bool | None = None) -> str:
        """The current story's public history with an optional initial disclosure state."""
        return self.spime_presentation.render(mode, expanded=expanded) if self.spime_presentation else ""

    def story_updated_date(self, date_format: str = "") -> str:
        """The date of the most recent public editorial change after first publication."""
        return self.spime_presentation.updated(date_format) if self.spime_presentation else ""

    def ranked(self, entries, bucket: str | None = None) -> list[StandardEntry]:
        """``entries`` (newest first, as ``page.entries`` is) in the Story ranking the home page and listings use: the newest rolling bucket first, the
        editors' private stars inside each bucket (``story_order.py``). ``bucket`` is ``day``, ``week`` or ``none`` and defaults to the site's ``listings.bucket``.
        Nothing rated, or a page built without a projector: the list is unchanged. A page that calls it is rendered again when a rating moves the order."""
        return list(entries) if self.ranker is None else self.ranker(entries, bucket)

    def prominent(self, entries, block: str = "listing", *, lead: int | None = None, feature: int | None = None, stream_rows: int | None = None) -> tuple[Placement, ...]:
        """For a hook that builds a listing itself: where each of ``entries`` goes in the standard prominence layout, as :class:`Placement` records in reading order
        (``entry``, ``tier``, ``pattern``, ``row``, ``slot``, ``columns``, ``mirrored``). ``entries`` are the Stories of one block in ranking order (the result of
        :meth:`ranked`); ``block`` is ``home``, ``group``, ``sectionFront`` or ``listing`` and picks the slots of the site's ``listings.prominence``; ``lead``,
        ``feature`` and ``stream_rows`` override its slot counts and its cap for this call.

        Ranking only sorts: the stars set the tier. A five-star Story inside its dwell window is ``lead``, a four-star one inside its window ``feature``, every other
        Story ``minimum``; a featured Story is taken from all of ``entries``, wherever the ranking put it, and appears once. The plan is the one an ``::include`` with
        ``prominence="<block>"`` makes for the same selection. Nothing featured (no ratings, ``mode: "position"``, nothing in its window) returns every entry as a
        ``minimum`` stream placement in the order given. With ``stream_rows`` None nothing is dropped; a number keeps whole rows of the stream up to it.
        A page that calls it is rendered again when a rating changes what is featured or a dwell window ends. The tier names are layout names: draw them as
        sizes and never print a rating (there is none to print)."""
        if self.prominencer is None:
            from .prominence_blocks import build_rows, placements

            return placements(build_rows((), (), tuple(entries), stream_rows=stream_rows))
        return self.prominencer(entries, block, lead, feature, stream_rows)

    def prominent_references(self, references, block: str = "group", *, lead: int | None = None, feature: int | None = None, briefs: int | None = None) -> tuple[Placement, ...]:
        """For a hook that draws its own list of References: where each of ``references`` goes in a newspaper front, as :class:`Placement` records in reading
        order. ``references`` are Reference keys, source addresses (the link of a stock card) or snapshot records, in the block's ranked order; one the site's
        snapshot does not hold is left out, and a Reference named twice is placed once. ``block`` names the slots of the site's ``listings.prominence`` (``home``, ``group``, ``sectionFront`` or ``listing``, as for
        Stories); ``lead`` and ``feature`` override its slot counts and ``briefs`` how many minimum References follow the featured ones.

        An accepted five-star Reference inside its display window is ``lead``, an accepted four-star one inside its window ``feature``, every other Reference
        ``minimum`` (a brief), in the order given. The window counts from the Reference's ``acceptedAt`` (``reference_prominence.py``). Nothing featured (no
        rated Reference among them, ``mode: "position"``, nothing in its window) returns every one as a ``minimum`` placement in the order given, nothing cut.
        Each ``Placement.entry`` is the Reference's public snapshot record (as ``_data/home-page/references.json`` publishes it). A page that calls it is rendered
        again when a rating changes what is featured or a window ends. The tier names are layout names: draw them as sizes."""
        if self.reference_prominencer is None:
            from .prominence_blocks import build_rows, placements

            return placements(build_rows((), (), tuple(reference for reference in references if isinstance(reference, Mapping))))
        return self.reference_prominencer(references, block, lead, feature, briefs)

    def link_in_language(self, path: str) -> tuple[str, bool]:
        """Where a link to ``path`` (a page of this site, in any language) goes from this page: ``(path, leaves_the_language)``. A page that exists in this
        page's language is linked there; one that does not keeps its own address and ``leaves_the_language`` is True, so the site marks the link. The
        translator never chooses the target: the published language groups do."""
        found = self.link_map.get(path)
        if found is None and self.settings.story_address == "id":   # a Story is named by its id: a link with an earlier slug of it finds its page in every language
            reduced = id_path(path)
            found = self.link_map.get(reduced) if reduced is not None else None
        if found is None:
            if not self.primary_language or self.language == self.primary_language or not _same_site_page(path):
                return path, False
            own_root = "/" + (f"{self.settings.base_path}/" if self.settings.base_path else "") + f"{self.settings.language_prefix}/"
            return path, not path.startswith(own_root)   # a page of this language that exists in no other stays; any other page is in another language
        if self.language in found:
            return found[self.language], False
        return path, True

    @property
    def site_name(self) -> str:
        return self.settings.identity.name

    @property
    def skip_link(self) -> str:
        return components.skip_link(strings=self.strings)

    @property
    def language_switcher(self) -> str:
        """The language switcher as core draws it (``components.language_switcher``): the page's ``alternates`` in each language's own name, the current one marked.
        Empty when the page exists in one language or the site sets ``site.languageSwitcher.placement`` to ``none`` (a site that draws its own control from
        ``alternates``). Core places it in the masthead (the default) or above the footer (``placement: "footer"``); a hook that returns its own ``masthead``
        or ``page_body`` places it where it belongs."""
        identity = self.settings.identity
        if identity.language_switcher_placement == "none" or not self.alternates:
            return ""
        return components.language_switcher(self.alternates, self.language, self.strings[SWITCHER_LABEL_KEY], prominence=identity.language_switcher_prominence)

    def article_actions(self) -> str:
        """The shared page actions for this page (View as Markdown, Copy, Open in ..., and with ``pageActions.display: "icons"``
        X, Reddit and Share), exactly as core would place them; empty when the page is not eligible. A hook that returns its own
        ``main`` or ``page_body`` calls this where the actions belong; the script and stylesheet load because the page has actions.
        On the home page, listings, tag, archive and paged list pages it returns the markup only when the site sets
        ``pageActions.everywhere``; each page's own title, canonical address and Markdown twin are used."""
        return self.page_actions

    def form(self, form_id: str) -> str:
        """The markup of a ``forms`` entry, for a hook composing its own page."""
        from .forms import render_form

        return render_form(next(spec for spec in self.settings.forms if spec.id == form_id))

    def render_nav(self) -> str:
        return components.nav(self.settings.nav, self.path, disclosure=self.settings.nav_disclosure)
