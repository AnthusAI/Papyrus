"""The standard Markus front end: ``MarkusSiteProjector`` configured by ``projection.json``.

A site that has a top-level ``site`` object in ``projection.json`` gets this
projector instead of the bare one. It adds, from settings alone: the extended
public entry model, a URL policy, the environment guard, the head builder, a
sitemap, robots.txt, a 404 page, RSS and Atom feeds, listings (flat or by
section, paginated, with tag pages), accessible components and named hooks.

Dependency rule (what the engine re-renders when something changes):

* an item page depends on its own content, the shared settings and, only if the
  site says so (``components.itemPagesDependOn``), on the entries of other sections;
* a listing page depends on the fingerprints of exactly the entries it shows, its
  page number and page count, and the shared settings;
* feeds and the sitemap depend on their own bytes, which are a function of the
  selection, so a change outside the selection writes nothing.
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import hashlib
import itertools
import json
import math
import re
from collections.abc import Callable, Collection, Mapping
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Any
from types import SimpleNamespace

from ...home_page.ordering import RANK_FIELD
from ...markus_export import EXPORTED_TYPES
from ...markus_renderer.convert import convert_text_in_process
from ...markus_renderer.shell import BodyParts, SiteChrome, render_page
from ...markus_renderer.video import csp_text as video_csp_text
from ...renditions import PrefixedRenditionStore, RenditionCatalog

from ...item_language import AUTHORED_EDITION, translation_kind
from ...quality_ranking import BUCKETS, rank, rank_in_buckets
from ...story_from_reference import url_key
from ...story_public_id import ID_SEGMENT_KEY_SHAPE, check_unique
from ...story_public_path import id_path
from ..model import ItemSummary, ProjectedItem, SiteIndex
from ..site_relations import EMPTY as EMPTY_RELATIONS, SiteRelations
from ..plugins import plugin_static_files
from ..engine import content_error_types
from ..projector import (
    HOME_PAGE_PATH,
    PROJECTION_SETTINGS_FILE,
    VENDOR_CSS_PATH,
    MarkusProjectorSettings,
    MarkusSiteProjector,
    digest_of,
    read_static_files,
    settings_from_mapping,
)
from ..public_data import clipped, entry_for, hidden_from_public_data, owns_public_data_key, public_data_files, public_data_inputs, public_static_files
import inspect

from . import spimes
from ...markus_renderer.external_links import mark_outside_links, site_hosts
from ..history_paths import DIRECTORY as HISTORY_DIRECTORY, history_directory, is_history_payload
from . import alexa_pages, blocks, card_images, components, draft_index, forum_pages, front_layout, home_page_blocks, home_page_components, home_page_lists, includes, knowledge_blocks, newsletter_pages, notifications_pages, page_twin
from .config import STANDARD_KEYS, CollectionConfig, CustomPage, SectionConfig, StandardSettings, standard_settings_from_mapping
from .entries import SUMMARY_FIELDS, StandardEntry, apply_floor, build_entries, entry_for_summary, entry_title, first_text, is_id_addressed, newest_first, order_of, sorted_by, summary_recency_day
from .environment import SiteEnvironment, resolve_environment
from .feeds import feed_files, feed_selection
from .story_order import rank_entries
from .head import HeadBuilder, PageHead
from .share_preview import item_share_preview
from .home_page import HomePageSource
from .knowledge import DATA_PREFIX, KnowledgeSource
from .knowledge_lookup import KnowledgeLookup
from .brand import PUBLICATION_CSS_PATH, TOKENS_CSS_PATH, build_brand, read_pack
from .markdown import markdown_with_notice, FRONT_MATTER, static_twin_key, LLMS_FULL_KEY, LLMS_KEY, entry_line, entry_twin_path, home_markdown, item_markdown, listing_markdown, llms_full_txt, llms_txt, md_key, md_path, section_index_markdown, sections_home_markdown
from . import wiki
from .page_actions import SCRIPT_PATH as PAGE_ACTIONS_SCRIPT, STYLESHEET_PATH as PAGE_ACTIONS_STYLESHEET, render_page_actions, stylesheet_text as page_actions_stylesheet_text
from .page_ledger import PageLedger
from .home_page_blocks import LEAD_CLASS
from . import prominence, prominence_config, reference_prominence
from .prominence_blocks import Placed, brief_cap, build_rows, front_html, place, placements, style_html, tiers_of
from .forms import FORM_SCRIPT_PATH, render_form
from .fragments import MARKUS_ARTICLE_CLOSE_PATTERN, MARKUS_HEADER_PATTERN, first_image_of, lede_of, with_date_format, with_lede, with_listing
from .family import family_footer
from .grouping import group_entries, group_label
from .hooks import NO_HOOKS, HookSite, Hooks, load_hooks
from .page import HomeSectionBlock, ListingView, SectionIndexView, SectionTab, StandardPage
from .showcase import logo_wall, showcase_sites
from .sitemap import SITEMAP_KEYS, SitemapUrl, robots_text, sitemap_files
from .alexa_pages import ALEXA_PLUGIN
from .newsletter_pages import NEWSLETTER_PLUGIN
from .notifications_pages import NOTIFICATIONS_PLUGIN
from .urls import LEGACY_NEWSLETTER_SHELL_KEY, NOT_FOUND_KEY, UrlPolicy, slugify_tag
from .editions import LanguageView, alternate_names_of, edition_nav_hrefs, site_names, edition_settings, language_groups, language_name
from .interface_strings import CONCEPT_KEYS, LANGUAGE_NAME_KEY, SKIP_LINK_KEY, SWITCHER_LABEL_KEY, InterfaceStringsIncomplete, missing_keys, read_interface_strings, required_keys

NOT_FOUND_KEYS = ("notFound.title", "notFound.heading", "notFound.text", "notFound.back")   # an edition renders its own 404 when its strings have all four


def copy_directories(static_directory: Path | None, names, files: dict[str, bytes]) -> list[str]:
    """Add every file under the named directories of the static directory to ``files`` at its relative path."""
    added: list[str] = []
    if static_directory is None:
        return added
    for name in names:
        root = static_directory / name
        if not root.is_dir():
            raise ValueError(f"static.copy names {name!r}, which is not a directory of the static directory")
        for path in sorted(root.rglob("*")):
            key = path.relative_to(root).as_posix()
            if path.is_file() and key not in files:
                files[key] = path.read_bytes()
                added.append(key)
    return added


def _stream_cap(attributes: dict) -> int | None:
    """The include's own ``streamRows`` cap, if it has one."""
    return int(attributes["streamRows"]) if "streamRows" in attributes else None


#: A link in a Story's body to a path of the site (``<a href="/articles/<id>/<slug>/?x#y">``): the path, then the query and fragment with the closing quote.
STORY_LINK = re.compile(r'(<a\b[^>]*?\shref=")(/[^"?#]*)((?:[?#][^"]*)?")')
ARTICLE_OPEN_PATTERN = re.compile(r'^\s*<article class="markus-document"[^>]*>')
COMPONENTS_CSS_PATH = "css/markus-components.css"

KNOWLEDGE_CSS_PATH = "css/papyrus-knowledge.css"
LINKS_CSS_PATH = "css/papyrus-links.css"   # citations and links that leave the site: linked on every page, before the site's own stylesheets
HOME_PAGE_CSS_PATH = "css/papyrus-home-page.css"
SECTION_FRONTS_CSS_PATH = "css/papyrus-section-fronts.css"
NAV_SCRIPT_PATH = "_plugins/papyrus-nav-v1.js"
LANGUAGE_SWITCHER_SCRIPT_PATH = "_plugins/papyrus-language-switcher-v1.js"
ISLANDS_RUNTIME_PATH = "_plugins/papyrus-islands-v1.js"
MERMAID_SCRIPT_PATH = "_plugins/papyrus-mermaid-v1.js"
MERMAID_LIBRARY_PATH = "_plugins/mermaid-11.17.2.min.js"   # the vendored library; the loader fetches it from the site's own origin
MERMAID_BLOCK = '<pre><code class="language-mermaid">'
ASSET_DIRECTORY = Path(__file__).parent / "assets"
VIDEO_CSP_PATH = "_config/content-security-policy.txt"   # the policy fragment the site's edge needs for the video frames, generated from ``embeds``


def own_page_actions_stylesheet(standard: StandardSettings) -> bool:
    """The icon form of the page actions on a site that does not link the whole component stylesheet gets its own small one.
    Every other site, and the text form, render exactly as before."""
    settings = standard.page_actions
    return settings.enabled and settings.display == "icons" and standard.agents.markdown and not standard.components_css


#: The pages core generates that carry the page actions when ``pageActions.everywhere`` is on (items and authored pages always could).
EVERYWHERE_KINDS = ("home", "listing", "tags", "tag", "archive", "showcase", "thread", "reference_list")



def _cited_address_keys(front_matter: Mapping[str, Any]) -> set[str]:
    """The address keys (``url_key``) of the sources in a Story's own ``citations:`` list, so the rail never repeats what the list already shows."""
    entries = front_matter.get("citations") if isinstance(front_matter, Mapping) else None
    if not isinstance(entries, Mapping):
        return set()
    keys = {url_key(str(entry.get(name) or "")) for entry in entries.values() if isinstance(entry, Mapping) for name in ("URL", "url")}
    return {key for key in keys if key}


class StandardMarkusProjector(MarkusSiteProjector):
    def __init__(
        self,
        settings: MarkusProjectorSettings,
        static_files: dict[str, bytes],
        standard: StandardSettings,
        *,
        hooks: Hooks = NO_HOOKS,
        environment: SiteEnvironment | None = None,
        **kwargs,
    ) -> None:
        files = dict(static_files)
        static_directory = kwargs.pop("static_directory", None)
        #: ``{tag: {key: text}}`` from the site's ``strings/<tag>.json`` (interface_strings.py): the words of the chrome in each language.
        self._interface_strings: Mapping[str, Mapping[str, str]] = kwargs.pop("interface_strings", None) or {}
        self._given_renditions = kwargs.get("renditions")
        self._editions = {}
        self._own_sites = []
        self._view_cache = None
        if "css/markus-vendor.css" not in settings.chrome.stylesheets:
            files.pop("css/markus-vendor.css", None)  # a site that does not link Markus's stylesheet does not publish it
        self._passthrough = frozenset(copy_directories(static_directory, standard.static_copy, files))
        files[LINKS_CSS_PATH] = (ASSET_DIRECTORY / "papyrus-links.css").read_bytes()
        if standard.components_css:
            files[COMPONENTS_CSS_PATH] = (ASSET_DIRECTORY / "markus-components.css").read_bytes()
            files[KNOWLEDGE_CSS_PATH] = (ASSET_DIRECTORY / "papyrus-knowledge.css").read_bytes()
        if standard.home_page is not None:
            files[HOME_PAGE_CSS_PATH] = (ASSET_DIRECTORY / "papyrus-home-page.css").read_bytes()
            if standard.home_page.references.paging is not None:   # a site that has not opted in to paged Reference lists publishes no script for them
                files[home_page_lists.SCRIPT_PATH] = (ASSET_DIRECTORY / "papyrus-reference-list.js").read_bytes()
        self._brand = None
        if standard.brand_pack:
            self._brand = build_brand(read_pack(static_directory, standard.brand_pack))
            files[TOKENS_CSS_PATH] = (ASSET_DIRECTORY / "papyrus-tokens.css").read_bytes()
            files[PUBLICATION_CSS_PATH] = (ASSET_DIRECTORY / "papyrus-publication.css").read_bytes()
            files.update(self._brand.files)
            for own in ("css/markus-vendor.css", "css/site-theme.css"):
                files.pop(own, None)   # a branded site is styled by the shared theme and its brand file, not by Markus's themed stylesheet or a site stylesheet
        if standard.section_fronts:
            files[SECTION_FRONTS_CSS_PATH] = (ASSET_DIRECTORY / "papyrus-section-fronts.css").read_bytes()
        if standard.nav_disclosure:
            files[NAV_SCRIPT_PATH] = (ASSET_DIRECTORY / "papyrus-nav.js").read_bytes()
        if standard.identity.language_switcher_placement != "none":
            files[LANGUAGE_SWITCHER_SCRIPT_PATH] = (ASSET_DIRECTORY / "papyrus-language-switcher.js").read_bytes()   # Escape and a click outside close the list
        if standard.page_actions.enabled and standard.agents.markdown:
            files[PAGE_ACTIONS_SCRIPT] = (ASSET_DIRECTORY / "papyrus-page-actions.js").read_bytes()
            if own_page_actions_stylesheet(standard):
                files[PAGE_ACTIONS_STYLESHEET] = page_actions_stylesheet_text((ASSET_DIRECTORY / "markus-components.css").read_text(encoding="utf-8")).encode("utf-8")
        if standard.embeds.enabled:
            files[VIDEO_CSP_PATH] = (video_csp_text(standard.embeds) + "\n").encode("utf-8")
        if standard.mermaid:
            files[MERMAID_SCRIPT_PATH] = (ASSET_DIRECTORY / "papyrus-mermaid.js").read_bytes()
            files[MERMAID_LIBRARY_PATH] = (ASSET_DIRECTORY / "mermaid.min.js").read_bytes()
        if any(form.endpoint for form in standard.forms):
            files[FORM_SCRIPT_PATH] = (ASSET_DIRECTORY / "papyrus-form.js").read_bytes()
        prerendered_bytes = b""
        if standard.islands is not None:
            files[ISLANDS_RUNTIME_PATH] = (ASSET_DIRECTORY / "papyrus-islands.js").read_bytes()
            for path in (standard.islands.script, standard.islands.stylesheet):
                if path and path not in files:
                    source = static_directory / path if static_directory is not None else None
                    if source is None or not source.is_file():
                        raise ValueError(f"islands names {path!r}, which is not a file of the static directory")
                    files[path] = source.read_bytes()
            if standard.islands.prerender:
                # Build input, not site content: read it, keep it out of the published files.
                path = standard.islands.prerender
                source = static_directory / path if static_directory is not None else None
                if path in files:
                    prerendered_bytes = files.pop(path)
                elif source is not None and source.is_file():
                    prerendered_bytes = source.read_bytes()
                else:
                    raise ValueError(f"islands.prerender names {path!r}, which is not a file of the static directory")
        super().__init__(settings, files, **kwargs)
        if standard.base_path and self._renditions is not None:
            self._renditions = PrefixedRenditionStore(self._renditions, standard.base_path)   # never the language prefix: every language shows the same pictures   # renditions live under urls.basePath, like pages
        self._static_directory = static_directory
        self._hook_sites: list[HookSite] = []
        self._pipeline_cache = None
        self._page_text_cache: dict[str, str] = {}
        self._prerendered = blocks.parse_prerendered(prerendered_bytes) if prerendered_bytes else {}
        self._knowledge = KnowledgeSource()
        self._knowledge_lookup = KnowledgeLookup(self._knowledge)
        self._knowledge_items: object = None
        self._home_page = HomePageSource(rated=standard.home_page is not None and standard.home_page.references.rated)
        self._paged_cache: tuple[object, dict] = (None, {})
        if "convert_text" not in kwargs:
            self._convert_text = self._convert_with_wiki_directives
        self.standard = standard
        self._embeds = standard.embeds
        if standard.home_page is not None and standard.home_page.references.paging is not None:
            taken = [custom.id for custom in standard.pages if custom.path.split("/")[0] == home_page_lists.LIST_DIRECTORY]
            if taken:
                raise ValueError(f"pages {', '.join(taken)}: the path {home_page_lists.LIST_DIRECTORY!r} is where paged Reference lists are written (homePage.references.paging is set)")
        self.hooks = hooks
        self.environment = environment or resolve_environment(standard)
        self.policy = UrlPolicy(standard)
        self.head = HeadBuilder(standard, self.environment)
        self._plan_cache: tuple[object, dict, object, object] | None = None
        #: ``key -> (page id, item ids it lists)`` of the generated listing pages, kept beside the plan (``listing_keys_of``, ``index_page_keys``).
        self._plan_meta: dict[str, tuple[str, frozenset[str]]] = {}
        self._shared_fingerprint = digest_of(
            [dataclasses.asdict(standard), self.environment.fingerprint(), repr(settings.chrome), hooks.fingerprint, self.version, prerendered_bytes.decode("utf-8", "replace"),
             *([sorted((tag, sorted(strings.items())) for tag, strings in self._interface_strings.items())] if self._interface_strings else [])]
        )

    @property
    def projectable_types(self) -> tuple[str, ...]:
        """Item types the site lists (``listings.types``) or gives a URL base (``urls.types``) beyond the ``article`` and ``page`` every site projects."""
        declared = (*self.standard.listings.types, *(group.item_type for group in self.standard.sections if group.is_type))
        return tuple(dict.fromkeys(name for name in declared if name not in EXPORTED_TYPES))

    @classmethod
    def from_static_directory(cls, static_directory, *, renditions=None, plugins=(), environ=None):  # type: ignore[override]
        settings_path = static_directory / PROJECTION_SETTINGS_FILE if static_directory is not None else None
        raw = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path and settings_path.is_file() else {}
        if "site" not in raw:
            raise ValueError("projection.json has no 'site' object; the standard front end is opt-in by having one.")
        standard = standard_settings_from_mapping(raw)
        base_raw = {key: value for key, value in raw.items() if key not in STANDARD_KEYS}
        settings = dataclasses.replace(settings_from_mapping(base_raw), plugins=plugins)
        return cls(
            settings,
            read_static_files(static_directory, settings.theme),
            standard,
            static_directory=static_directory,
            hooks=load_hooks(static_directory, standard.hooks_path),
            environment=resolve_environment(standard, environ),
            renditions=renditions,
            interface_strings=read_interface_strings(static_directory),
        )

    # ------------------------------------------------------------------ language editions (editions.py, docs/multilingual-serving.md)

    _languages_reader: Callable[[], Any] | None = None
    _serving: Any = None
    #: Set on every edition once the site's languages are known: the language this projector renders (the primary's on the site's own projector).
    _edition_tag: str | None = None
    #: The language view of the site version being rendered, set by the site's projector on itself and on each edition before it renders.
    _view: LanguageView | None = None

    def use_languages(self, reader: Callable[[], Any]) -> None:
        """Where the site's languages come from (``PublishedContentSource.serving_languages``): read once, when a projection first needs them. A projector
        without a reader (a site whose content is a directory) has one language, ``site.language``, and renders every item."""
        self._languages_reader = reader
        self._serving = None
        self._editions: dict[str, "StandardMarkusProjector"] = {}
        self._own_sites: list[tuple[object, str, SiteIndex]] = []
        self._view_cache: tuple[object, LanguageView] | None = None

    #: Where the words the site's own data gives each language come from (``PublishedContentSource.entity_label_strings``): the section names and descriptions
    #: in each language, read once with the languages. They lay over the language's interface strings file, so a section's name in Spanish is data, not a copy in Git.
    _labels_reader: Callable[[tuple[str, ...], tuple[str, ...]], Mapping[str, Mapping[str, str]]] | None = None

    def use_labels(self, reader: Callable[[tuple[str, ...], tuple[str, ...]], Mapping[str, Mapping[str, str]]]) -> None:
        self._labels_reader = reader

    def _serving_languages(self):
        if self._languages_reader is None:
            return None
        if self._serving is None:
            serving = self._languages_reader()
            self._editions = self._build_editions(serving)
            self._edition_tag = serving.primary
            self._serving = serving
        return self._serving

    def _build_editions(self, serving) -> dict[str, "StandardMarkusProjector"]:
        """One projector per public language other than the primary. Refuses a site that serves several languages with a ``site.language`` other than
        its primary language, a prefix that is already a path of the site, and a public language whose interface strings are incomplete."""
        others = [tag for tag in serving.public if tag != serving.primary]
        if not others:
            return {}
        if self.standard.identity.language != serving.primary:
            raise ValueError(f"projection.json site.language is {self.standard.identity.language!r} but the site's primary language is {serving.primary!r} "
                             "(the editorial check settings' languages.primary): they name the same language; make them the same.")
        taken = {section.base.split("/")[0] for section in self.standard.sections if section.base} | {custom.path.split("/")[0] for custom in self.standard.pages if custom.path}
        taken |= set(self.standard.static_copy) | {"assets", "css", "_data", "_plugins", self.standard.listings.tag_base, self.standard.listings.flat_path}
        primary_strings = self._interface_strings.get(serving.primary, {})
        section_ids = tuple(dict.fromkeys(match.group(1) for key in primary_strings if (match := re.fullmatch(r"section\.(.+)\.label", key))))   # the sections the primary language names
        labels = self._labels_reader(tuple(others), section_ids) if self._labels_reader is not None else {}
        strings = {**self._interface_strings, **{tag: {**self._interface_strings.get(tag, {}), **labels.get(tag, {})} for tag in others}}
        required = required_keys(self.standard, primary_strings, edition_nav_hrefs(self.standard))
        primary_missing = [key for key in (LANGUAGE_NAME_KEY, SKIP_LINK_KEY, *((SWITCHER_LABEL_KEY,) if SWITCHER_LABEL_KEY in required else ()), *(key for key in CONCEPT_KEYS if key in required)) if not (primary_strings.get(key) or "").strip()]
        problems = [f"{serving.primary}: {', '.join(primary_missing)}"] if primary_missing else []
        for tag in others:
            prefix = serving.prefix(tag)
            if prefix in taken:
                raise ValueError(f"languages.prefixes: /{prefix}/ for {tag} is already a path of this site; choose another prefix.")
            missing = missing_keys(strings.get(tag, {}), required)
            if missing:
                problems.append(f"{tag}: {', '.join(missing)}")
        if problems:
            raise InterfaceStringsIncomplete(
                "A public language needs its interface strings complete (strings/<tag>.json in the site's static directory): " + "; ".join(problems)
                + ". Complete them, or leave the language out of languages.public until they are.")
        names = site_names(self.standard, serving.primary, strings, tuple(others))
        self.standard = dataclasses.replace(self.standard, identity=dataclasses.replace(self.standard.identity, alternate_names=alternate_names_of(names, self.standard.identity.name)))
        self.head = HeadBuilder(self.standard, self.environment)
        editions: dict[str, StandardMarkusProjector] = {}
        for tag in others:
            child = StandardMarkusProjector(
                dataclasses.replace(self._settings, plugins=(), public_data=None),
                {},
                edition_settings(self.standard, tag, serving.prefix(tag), strings[tag], serving.segments_of(tag), names, self._static_directory),
                hooks=self.hooks,
                environment=self.environment,
                renditions=self._given_renditions,
                interface_strings=strings,
                static_directory=self._static_directory,
            )
            child.version = self.version
            child._home_page = self._home_page   # the References and threads an edition's authored pages list are the site's, not the language's
            child._edition_tag = tag
            child._is_edition = True
            child._primary_edition = self
            editions[tag] = child
        return editions

    def _tag_of(self, summary: ItemSummary) -> str | None:
        """The language edition a summary belongs to. A summary read back from projection state written before summaries had a language is a page of
        the primary edition: no localization was projected before they did (item_state.py)."""
        return summary.language or self._serving.primary

    def _edition_for(self, summary: ItemSummary) -> "StandardMarkusProjector | None":
        """The projector that renders ``summary``: itself on a one-language site; the edition of its language; None for a language that is not public."""
        serving = self._serving_languages()
        if serving is None:
            return self
        tag = self._tag_of(summary)
        if tag == serving.primary:
            return self
        return self._editions.get(tag)

    def _own_site(self, site: SiteIndex, tag: str) -> SiteIndex:
        """The site as one edition sees it: the published items in its language only. Kept per site version, so each edition's caches hold."""
        for items, found_tag, found in self._own_sites:
            if items is site.items and found_tag == tag:
                return found
        own = self._edition_view(site, tag)
        self._own_sites.append((site.items, tag, own))
        del self._own_sites[: -2 * (len(self._editions) + 1)]
        return own

    def _edition_view(self, site: SiteIndex, tag: str) -> SiteIndex:
        """``site`` as the ``tag`` edition lists it. A translation stands where its original stands: it takes the original's publication date (its bucket,
        and the date its card shows unless it has a date of its own), the day the original was last updated and the original's private stars, so an edition
        ranks its Stories in the order the primary language does (``story_order.py``) and an update or a rating of the original moves the translation with
        it. An independently authored edition is a Story of its own, so its own update moves it too."""
        items = tuple(summary for summary in site.items if self._tag_of(summary) == tag)
        primary = self._serving.primary if self._serving is not None else None
        if tag == primary:
            return dataclasses.replace(site, items=items)
        originals = {summary.language_group_id: summary for summary in site.items if self._tag_of(summary) == primary and summary.language_group_id}
        stars = dict(site.story_stars)
        standing = []
        for summary in items:
            original = originals.get(summary.language_group_id or "")
            if original is None:
                standing.append(summary)
                continue
            original_day = summary_recency_day(original)
            authored = summary.translation_kind == AUTHORED_EDITION
            changes: dict = {"ranking_day": max(original_day, summary_recency_day(summary)) if authored else original_day}
            if original.published_at:
                changes["published_at"] = original.published_at
                changes["own_published_at"] = summary.published_at
            if original.front_matter.get("date") and not summary.front_matter.get("date"):
                changes["front_matter"] = {**summary.front_matter, "date": original.front_matter["date"]}
            rating = site.story_stars.get(original.lineage_id or "")
            if rating and summary.lineage_id:
                stars[summary.lineage_id] = rating
            standing.append(dataclasses.replace(summary, **changes))
        return dataclasses.replace(site, items=tuple(standing), story_stars=stars)

    def _editions_of(self, site: SiteIndex) -> list[tuple["StandardMarkusProjector", SiteIndex]]:
        """Every edition with the site as it sees it, the primary first; on a one-language site, this projector and the site unchanged."""
        serving = self._serving_languages()
        if serving is None:
            self._check_public_ids(site)
            return [(self, site)]
        self._full_site = site   # before the view: an edition's listings are kept by what the primary language has (`_kept_empty`)
        view = self._language_view(site)
        found = [(self, self._own_site(site, serving.primary))]
        found += [(edition, self._own_site(site, tag)) for tag, edition in self._editions.items()]
        for edition, own in found:
            edition._view = view
            edition._check_segments_against_slugs(own)
        self._check_public_ids(site)
        self._full_site = site
        return found

    def _primary_page_path(self, custom: CustomPage) -> str:
        """An authored page's path in the primary language: what joins the editions' localizations of one page (its path is translated in an edition)."""
        owner = self._primary_edition or self
        return next((page.path for page in owner.standard.pages if page.id == custom.id), custom.path)

    def _canonical_base(self, base: str, section: str | None) -> str:
        """A listing's base in the primary language: what joins the editions' listings of one section (the Concepts are ``wiki/`` there, ``concepts/`` elsewhere)."""
        owner = self._primary_edition or self
        configured = owner.standard.section(section) if section else None
        return configured.base if configured is not None and configured.base else base

    def _language_view(self, site: SiteIndex) -> LanguageView:
        if self._view_cache is not None and self._view_cache[0] is site.items:
            return self._view_cache[1]
        serving = self._serving
        editions = {serving.primary: self, **self._editions}
        bases: dict[str, list[str]] = {}
        empty: dict[str, list[str]] = {}
        paths: dict[str, dict[str, str]] = {}
        for tag, edition in editions.items():
            own = self._own_site(site, tag)
            listed = [entry for entry in edition._entries(own) if entry.listed]
            found = [("", "", listed)] + [(self._canonical_base(base, section), base, members) for base, _label, section, members in edition._listing_groups(listed)]
            found += [(self._primary_page_path(custom), custom.path, [custom]) for custom in edition.standard.pages if custom.languages == "localize" and custom.path]   # an authored page a language renders is an alternate of the others
            for base, own_base, members in found:
                bases.setdefault(base, []).append(tag)
                if own_base != base:
                    paths.setdefault(base, {})[tag] = own_base
                if not members and edition is not self:   # a language edition keeps the page of every listing the site has, with a notice until it has a Story
                    empty.setdefault(base, []).append(tag)

        def item_url(tag: str, summary: ItemSummary) -> str | None:
            entry = editions[tag]._entry(summary)
            return entry.url if entry is not None and entry.key else None

        view = LanguageView(
            primary=serving.primary,
            public=tuple(editions) if len(editions) > 1 else (serving.primary,),
            names={tag: language_name(self._interface_strings, tag) for tag in editions},
            groups=language_groups(site.items, tuple(editions), serving.primary),
            item_url=item_url,
            listing_bases={base: tuple(tags) for base, tags in bases.items()},
            empty_bases={base: tuple(tags) for base, tags in empty.items()},
            listing_paths=paths,
            roots={tag: edition.policy.root for tag, edition in editions.items()},
            by_id=self.standard.story_address == "id",
        )
        self._view_cache = (site.items, view)
        return view

    # The engine's interface (``SiteProjector``): each call is answered by the edition(s) it concerns, on the site as that edition sees it.

    def item_page_paths(self, summary: ItemSummary) -> tuple[str, ...]:
        edition = self._edition_for(summary)
        if edition is None:
            return ()
        own = edition._own_item_page_paths(summary)
        return own + edition._pre_switch_keys(summary, own)

    def item_pages(self, item: ProjectedItem, site: SiteIndex) -> dict[str, bytes]:
        edition = self._edition_for(item.summary)
        if edition is None:
            return {}
        own = dict(self._editions_of(site))[edition]
        pages = edition._own_item_pages(item, own)
        paths = edition._own_item_page_paths(item.summary)
        for source, copy in zip(paths, edition._pre_switch_keys(item.summary, paths)):
            if source in pages:
                pages[copy] = pages[source]   # the same page: its canonical link already names the id address
        return pages

    def _pre_switch_keys(self, summary: ItemSummary, own: tuple[str, ...]) -> tuple[str, ...]:
        """The frozen slug-only page of a Story published before its site switched to id addresses (Ryan, 2026-12-11): ``summary.legacy_key`` and, when the
        Story has a Markdown twin, the twin beside it, in the order of ``own`` (page, twin). The same page is served there, never a redirect; the set was
        recorded once at the switch, so a Story first published after it has none and a later slug edit adds none. Nothing on a site addressed by slug."""
        if not self.id_addresses or not own or not summary.legacy_key or summary.legacy_key in own:
            return ()
        twin = md_key(summary.legacy_key) if len(own) > 1 and own[1].endswith(".md") else None
        return (summary.legacy_key,) + ((twin,) if twin else ())

    def pre_switch_page_key(self, summary: ItemSummary) -> tuple[str, str] | None:
        """``(the slug-only page key, the id page key)`` of a published Story on its language's edition: where the site's own URL policy stored it with
        ``storyAddress: "slug"``, and where it stores it addressed by id. None for a page the site does not address by id. Used once, at the switch, by
        ``record-pre-switch-addresses``: the key comes from the projector, never from a path written by hand."""
        import dataclasses

        from .entries import entry_for_summary
        from .urls import UrlPolicy

        edition = self._edition_for(summary)
        if edition is None:
            return None
        as_id = dataclasses.replace(edition.standard, story_address="id")
        as_slug = dataclasses.replace(edition.standard, story_address="slug")
        by_id = entry_for_summary(summary, as_id, UrlPolicy(as_id))
        by_slug = entry_for_summary(summary, as_slug, UrlPolicy(as_slug))
        if by_id is None or by_slug is None or not by_id.key or not by_slug.key or by_id.key == by_slug.key:
            return None
        return by_slug.key, by_id.key

    @property
    def draft_previews_on(self) -> bool:
        """Whether an unpublished Story is served at its own id address as a draft preview: every id-address site, always (Ryan, 2026-12-14: no setting)."""
        return self.id_addresses

    @property
    def draft_index_on(self) -> bool:
        """Whether the index pages offer ``?drafts`` and the drafts file is written: previews are on and ``urls.draftIndex`` is true."""
        return self.draft_previews_on and self.standard.draft_index

    @property
    def draft_manifest_key(self) -> str:
        return self.policy.asset_key(draft_index.MANIFEST_KEY)

    def draft_card(self, item: ProjectedItem) -> dict | None:
        """The line the drafts file holds for a draft: its title, dek and id address. None for a Story with no page here."""
        paths = self.item_page_paths(item.summary)
        return draft_index.card(item, self.policy.url_for_key(paths[0])) if paths else None

    def draft_manifest(self, cards: list[dict]) -> bytes:
        return draft_index.manifest(cards)

    def draft_item_pages(self, item: ProjectedItem, site: SiteIndex) -> dict[str, bytes]:
        """The draft preview of an unpublished Story: its page drawn as it would publish (``item_pages``, against the site with this version in it), only the
        HTML page at its id address, marked as a draft (``draft_marking.mark_draft``: the DRAFT overlay, noindex, no canonical). No Markdown twin and no
        history files. Nothing on a site whose previews are off, or for a Story with no page here."""
        from .draft_marking import mark_draft
        from ..source import with_saved_version

        if not self.draft_previews_on:
            return {}
        paths = self.item_page_paths(item.summary)
        if not paths:
            return {}
        pages = self.item_pages(item, with_saved_version(site, item.summary))
        key = paths[0]
        return {key: mark_draft(pages[key], item.summary.item_id)} if key in pages else {}

    def item_article(self, item: ProjectedItem, site: SiteIndex) -> dict | None:
        """The article of one item on ``site``, drawn by the same build as its public page (``{"markup", "bodyClass", "stylesheets"}``), or None when the site has no page for it. Nothing is written."""
        edition = self._edition_for(item.summary)
        if edition is None:
            return None
        own = dict(self._editions_of(site))[edition]
        return edition._own_item_article(item, own)

    _is_edition = False
    _primary_edition: "StandardMarkusProjector | None" = None
    #: The whole site (every language) of the projection call being answered, set by ``_editions_of``.
    _full_site: SiteIndex | None = None

    def _listing_alternates_digest(self, key: str) -> list:
        """The other languages of a home or section listing page (they are in its ``hreflang`` and switcher), for its input digest."""
        view = self._view
        if view is None or not view.multilingual:
            return []
        relative = self.policy.relative_key(key) or ""
        if relative == "index.html":
            base = ""
        elif relative.endswith("/index.html") and "/page/" not in f"/{relative}":
            base = relative[: -len("/index.html")]
        else:
            return []
        return [[alternate.tag, alternate.url, alternate.name, alternate.indexed] for alternate in view.listing_alternates(base)]

    def _edition_sitemaps(self) -> list[tuple[str, list[SitemapUrl]]]:
        """``(root, urls)`` of every language edition: one sitemap per language, all in the site's sitemap index (written by the primary edition)."""
        found = []
        for tag, edition in getattr(self, "_editions", {}).items():
            if self._full_site is None:
                continue
            own = self._own_site(self._full_site, tag)
            entries = edition._entries(own)
            listed = [entry for entry in entries if entry.listed]
            if not entries:
                continue   # a language with nothing published has no sitemap
            edition._use_site(own)
            found.append((edition.policy.root, edition._sitemap_urls(own, entries, listed, {})))
        return found

    def listing_inputs(self, site: SiteIndex) -> dict[str, str]:
        return {key: digest for edition, own in self._editions_of(site) for key, digest in edition._own_listing_inputs(own).items()}

    def listing_pages(self, site: SiteIndex, keys: Collection[str] | None = None) -> dict[str, bytes]:
        return {key: body for edition, own in self._editions_of(site) for key, body in edition._own_listing_pages(own, keys).items()}

    def shared_inputs(self, site: SiteIndex) -> str:
        editions = self._editions_of(site)
        if len(editions) == 1 and editions[0][1] is site:
            return self._own_shared_inputs(site)
        return digest_of([edition._own_shared_inputs(own) for edition, own in editions])

    def owns_page_key(self, key: str) -> bool:
        self._serving_languages()
        return self._own_owns_page_key(key) or any(edition._own_owns_page_key(key) for edition in getattr(self, "_editions", {}).values())

    def superseded_page_keys(self, site: SiteIndex) -> dict[str, str]:
        """``{old key: the key that replaced it}`` for the pages an edition wrote at the address it had before its path segments were translated
        (``languages.segments``): ``es/articles/index.html`` is ``es/articulos/index.html`` now. A key is listed only when the page that replaced it is one
        this site's projection writes now, so nothing renders the old key any more. The paged Reference lists of a translated authored page move with it
        (``reference-lists/findings/...`` is ``reference-lists/hallazgos/...``). Item pages are not listed: their old keys are removed through the item's state."""
        found: dict[str, str] = {}
        for edition, own in self._editions_of(site):
            if edition is self:
                continue
            pairs = sorted(edition.standard.moved_paths, key=lambda pair: len(pair[1]), reverse=True)
            if not pairs:
                continue
            expected = set(edition._own_listing_inputs(own)) | {key for summary in own.items for key in edition._own_item_page_paths(summary)}
            directory = f"{home_page_lists.LIST_DIRECTORY}/"
            for key in expected:
                relative = edition.policy.relative_key(key)
                if relative is None:
                    continue
                for english, now in pairs:
                    if relative == now or relative.startswith(now + "/"):
                        found[edition.policy.key(english + relative[len(now):])] = key
                        break
                    old_slug, new_slug = home_page_lists.page_slug(english), home_page_lists.page_slug(now)
                    if relative.startswith(f"{directory}{new_slug}/"):
                        found[edition.policy.key(f"{directory}{old_slug}/" + relative[len(directory) + len(new_slug) + 1:])] = key
                        break
        return found

    def index_page_keys(self, site: SiteIndex) -> list[str]:
        return sorted({key for edition, own in self._editions_of(site) for key in edition._own_index_page_keys(own)})

    def listing_keys_of(self, site: SiteIndex, item_id: str) -> list[str]:
        return sorted({key for edition, own in self._editions_of(site) for key in edition._own_listing_keys_of(own, item_id)})

    def dependent_item_ids(self, before: SiteIndex, after: SiteIndex, item_id: str) -> list[str]:
        """The other published items whose pages change because ``item_id`` was published, renamed or taken down: the other languages of its language
        group, whose alternates (switcher, ``hreflang``) list it. As many as the group has languages; none on a one-language site."""
        if self._serving_languages() is None or len(self._serving.public) < 2:
            return []
        self._editions_of(before)
        view_before = self._language_view(before)
        self._editions_of(after)
        view_after = self._language_view(after)
        groups = {summary.language_group_id for site in (before, after) for summary in site.items if summary.item_id == item_id and summary.language_group_id}
        changed = []
        for group in sorted(groups):
            for summary in view_after.groups.get(group, {}).values():
                if summary.item_id == item_id:
                    continue
                if view_before.group_digest(summary) != view_after.group_digest(summary):
                    changed.append(summary.item_id)
        return changed

    # ------------------------------------------------------------------ knowledge snapshot

    def attach_store(self, writer) -> None:
        """Read the knowledge snapshot (``_data/knowledge/``) from the site store the projection writes to, under ``urls.basePath``.

        A directory set with :meth:`use_knowledge_directory` is kept, so the two calls work in either order."""
        self._knowledge.attach_store(lambda key: writer.get(self.policy.asset_key(key)))
        self._home_page.attach_store(lambda key: writer.get(self.policy.asset_key(key)))

    def use_knowledge_directory(self, directory) -> None:
        """Read the knowledge snapshot from a local directory (``index.json``, ``clusters.json``, ``entities/``) instead of the store."""
        self._knowledge.use_directory(directory)

    def attach_reference_ratings(self, reader) -> None:
        """Read the editors' private ratings of the References with ``reader`` (``home_page/ratings.py``); a site that does not size by stars never calls it."""
        self._home_page.attach_ratings(reader)

    def use_reference_ratings(self, ratings) -> None:
        """Use ``ratings`` (``{public key: stars}``) instead of the reader's until called with None: the snapshot task passes the ones it has just built."""
        self._home_page.use_ratings(ratings)

    def use_home_page_directory(self, directory) -> None:
        """Read the home-page snapshot (``references.json``) from a local directory instead of the store."""
        self._home_page.use_directory(directory)

    _story_stars: Mapping[str, int] = {}
    #: The UTC day Story buckets are counted back from (``story_order.py``): today for a real run, set by a test to fix it.
    clock: Callable[[], dt.date] = staticmethod(lambda: dt.datetime.now(dt.timezone.utc).date())
    _as_of: dt.date = dt.date.min

    def _ranked(self, entries, bucket: str | None = None) -> list[StandardEntry]:
        """``entries`` (newest first) in the Story ranking of ``story_order.py``: the newest bucket first, the editors' stars inside it. Unchanged when nothing is rated."""
        return rank_entries(entries, self._story_stars, bucket or self.standard.listings.bucket, self._as_of)

    def _ranking_inputs(self, listed) -> list | None:
        """What a hook that calls ``page.ranked`` reads beyond the entries' own fingerprints: the Story order (it moves with a rating and with the day) and the ratings.
        ``None`` when no hook is handed the page or no listed Story is rated, where the ranking changes nothing."""
        if not self.hooks.sees_the_site:
            return None
        rated = sorted((entry.item_id, self._story_stars[entry.item_id]) for entry in listed if self._story_stars.get(entry.item_id))
        pool = self._prominence_pool(listed)
        if not rated and not pool:
            return None
        return [[entry.item_id for entry in self._ranked(listed)], rated, *([pool] if pool else [])]

    def _prominence_pool(self, listed) -> list:
        """The Stories a hook that calls ``page.prominent`` may be given a slot (every Story inside its dwell window, with its tier), by item id. A rating that moves a Story into
        or out of a slot, and the day a window ends, change it, so such a page is rendered again. Empty (and so no change to any digest) when nothing is rated five or four."""
        settings = self.standard.listings.prominence
        if not settings.signals or not self._story_stars:
            return []
        today = self._day()
        pool = []
        for entry in listed:
            stars = self._story_stars.get(entry.summary.lineage_id or "")
            if prominence.in_dwell(entry, stars, today, settings.dwell_days):
                pool.append([entry.item_id, prominence.tier_of(stars)])
        return sorted(pool)

    def _day(self) -> dt.date:
        """The UTC day rolling buckets count back from: the day of this projection run, or today when a caller asks before any run has started (the keys of a paged
        list's files, which the snapshot task needs before it projects anything)."""
        return self._as_of if self._as_of != dt.date.min else (self._primary_edition or self).clock()

    def _use_site(self, site: SiteIndex) -> None:
        """A new site index is a new projection run: the snapshot files are read again, and so are the editors' private Story ratings."""
        self._story_stars = site.story_stars
        self._relations = site.relations
        self._as_of = (self._primary_edition or self).clock()   # one projection day for every edition: its rolling buckets count back from the primary's day
        if site.items is not self._knowledge_items:
            self._knowledge.reset()
            self._home_page.reset()
            self._knowledge_items = site.items

    _relations: SiteRelations = EMPTY_RELATIONS
    _surf_memo: tuple[object, dict, dict] | None = None

    def _surf_lookups(self, site: SiteIndex) -> tuple[dict, dict]:
        """``({entityKey: published wiki entry}, {concept slug: how many Stories link it})`` for this site index, built once."""
        if self._surf_memo is None or self._surf_memo[0] is not site.items:
            pages: dict[str, StandardEntry] = {}
            for summary in site.items:
                slug = summary.front_matter.get("entityKey")
                if isinstance(slug, str):
                    entry = self._entry(summary)
                    if entry is not None and entry.url and not entry.draft and wiki.is_wiki_entry(entry, self.standard):
                        pages[slug] = entry
            uses: dict[str, int] = {}
            here = {summary.item_id for summary in site.items}   # Stories of this site only: an edition counts its own, and an English count never includes translations
            for item_id, slugs in site.relations.concepts.items():
                for slug in slugs if item_id in here else ():
                    uses[slug] = uses.get(slug, 0) + 1
            self._surf_memo = (site.items, pages, uses)
        return self._surf_memo[1], self._surf_memo[2]

    def _concept_links(self, site: SiteIndex, summary: ItemSummary) -> tuple[dict, ...]:
        """The public concept pages this Story's ``mentions`` and ``related_to`` relations reach, most used first and then by name:
        ``{"slug", "name", "href", "stories"}``. Empty on a wiki page and where the Story has none."""
        pages, uses = self._surf_lookups(site)
        found = [
            {"slug": slug, "name": pages[slug].title, "href": pages[slug].url, "stories": uses.get(slug, 0)}
            for slug in site.relations.concepts.get(summary.item_id, ())
            if slug in pages   # on a language edition, only a Concept that has a page in this language (no chip leads out of the language)
        ]
        return tuple(sorted(found, key=lambda link: (-link["stories"], link["name"].casefold())))

    def _related_stories(self, site: SiteIndex, summary: ItemSummary) -> tuple[dict, ...]:
        """The published Stories this one is related to (``related_to`` between Stories, either direction), newest first: ``{"itemId", "type", "section",
        "title", "url", "image", "summary", "date"}``. Never the Story itself, and never one that is not published (the relation read only knows the
        published ones). A hook draws articles and posts as it likes."""
        by_id = {found.item_id: found for found in site.items}
        found = []
        for item_id in site.relations.related.get(summary.item_id, ()):
            other = by_id.get(item_id)
            entry = self._entry(other) if other is not None and item_id != summary.item_id else None
            if entry is not None and entry.url and not entry.draft:
                found.append(entry)
        return tuple(
            {"itemId": entry.item_id, "type": entry.type, "section": entry.summary.section, "title": entry.title, "url": entry.url, "image": entry.image,
             "summary": entry.summary_text, "date": entry.date}
            for entry in newest_first(found)
        )

    def _related_references(self, site: SiteIndex, summary: ItemSummary) -> tuple[dict, ...]:
        """The References linked to this Story in any role (``site_relations.py``), minus every one its own citations list already has, in the shared order of
        ``quality_ranking`` (stars inside the site's listing bucket, newest accepted first). Empty where the Story has none or the client reads no relations."""
        entries = site.relations.references.get(summary.item_id, ())
        if not entries:
            return ()
        cited = _cited_address_keys(summary.front_matter)
        left = [dict(entry) for entry in entries if url_key(str(entry.get("url") or "")) not in cited]
        stars, bucket = site.relations.reference_stars, self.standard.listings.bucket
        if bucket in BUCKETS:
            return tuple(rank_in_buckets(left, stars=lambda entry: stars.get(str(entry["referenceId"])), moment=lambda entry: entry.get("acceptedAt"), bucket=bucket, as_of=self._day(),
                                         newest=lambda entry: str(entry.get("acceptedAt") or ""), key=lambda entry: str(entry["referenceId"])))
        return tuple(rank(left, stars=lambda entry: stars.get(str(entry["referenceId"])), newest=lambda entry: str(entry.get("acceptedAt") or ""), key=lambda entry: str(entry["referenceId"])))

    def _citation_pages(self, site: SiteIndex, summary: ItemSummary):
        """``entry -> path`` of our own page for a cited source: the newest published Story (never this page) based on the accepted Reference at
        that address, else ``None`` (the page then links out). A seam for the Reference pages (PPY-13fb8aa8) sits after the Story lookup."""
        based_on = site.relations.based_on
        if not based_on:
            return None
        by_id = {found.item_id: found for found in site.items}

        def page_for(entry: Mapping[str, Any]) -> str | None:
            key = url_key(str(entry.get("URL") or entry.get("url") or ""))
            for item_id in based_on.get(key, ()) if key else ():
                story = by_id.get(item_id)
                found = self._entry(story) if story is not None and item_id != summary.item_id else None
                if found is not None and found.url and not found.draft:
                    return found.url
            return None   # the Reference's own page comes here once Reference pages exist

        return page_for

    _unrenderable: list[dict] | None = None

    @contextlib.contextmanager
    def tolerating_unrenderable(self):
        """While held, a listing whose introducing Story cannot be rendered is written without it and the Story is collected (the yielded list)."""
        previous, self._unrenderable = self._unrenderable, []
        try:
            yield self._unrenderable
        finally:
            self._unrenderable = previous

    def _convert_with_wiki_directives(self, text: str) -> str:
        from ...markus_renderer.wiki_directives import papyrus_registry

        registry = papyrus_registry(lambda name, attributes: knowledge_blocks.render_directive(name, attributes, self._knowledge))
        return convert_text_in_process(text, theme=self._settings.theme, registry=registry)

    def _shared(self) -> str:
        """The fingerprint every page renders from: the build, plus the knowledge snapshot when the site has one."""
        snapshot = self._knowledge.digest()
        return digest_of([self._shared_fingerprint, snapshot]) if snapshot else self._shared_fingerprint

    def _knowledge_inputs(self, found: list[dict]) -> list:
        used = [attributes for attributes in found if knowledge_blocks.is_knowledge_block(attributes)]
        return [self._knowledge.digest(knowledge_blocks.entity_keys(used))] if used else []

    def _placed_references(self, found: list[dict], *, as_of: dt.date | None) -> list:
        """What the ``references`` includes among ``found`` place, include by include in document order, as JSON-able data: the public record of each
        Reference a page shows (without ``rank``, which no card prints and every insertion shifts) and, for a paged list, the key that starts its first
        chunk (the "Load more" link names that chunk; the chunks digest their own records).

        The selection is the render's own: ``select_references`` with one ledger for the page, and a paged list's first page claimed as ``render_paged``
        claims it (from the same rolling day ``_paged_list`` uses). A page's digest therefore changes exactly when what it shows changes: a video's new
        picture rewrites the lists that show that video, a Reference no list on a page places never makes that page stale, and a day on which a Reference
        crosses into an older rolling window rewrites a page only when its order moved."""
        document = self._home_page.references()
        labels = {section.name: section.label for section in self.standard.sections}
        settings = self.standard.home_page
        ledger = PageLedger()
        placed: list = []
        for attributes in found:
            if not home_page_blocks.is_home_page_include(attributes):
                continue
            following = None
            if home_page_blocks.is_paged(attributes):
                candidates = home_page_blocks.candidates_of(document, attributes, labels, self._day())
                count = home_page_blocks.count_of(attributes, settings)
                chosen = candidates[:count]
                for record in chosen:
                    ledger.claim(home_page_blocks.LEDGER_PREFIX + record["key"])
                following = candidates[count]["key"] if len(candidates) > count else None
            else:
                chosen = home_page_blocks.select_references(document, attributes, ledger, home_page_blocks.count_of({}, settings), labels, as_of)
            placed.append([[{name: value for name, value in record.items() if name != RANK_FIELD} for record in chosen], following])
        return placed

    def _home_page_inputs(self, found: list[dict]) -> list:
        inputs = []
        if any(home_page_blocks.is_home_page_include(attributes) for attributes in found):
            placed = self._placed_references(found, as_of=self._as_of)
            inputs.append(["references", placed])
            pool = self._reference_pool(found, placed)
            if pool:
                inputs.append(["referenceTiers", pool])
        if any(home_page_blocks.is_threads_include(attributes) for attributes in found):
            inputs.append(["threads", self._home_page.threads_digest()])
            if self._forum() is not None:
                inputs.append(["threadBase", self._forum().thread_base])
        if inputs:
            inputs.append(self._home_page_stylesheet_token())
        return inputs

    def _reference_pool(self, found: list[dict], placed: list) -> list:
        """The References a page shows that are inside a display window today, with their tier (``reference_prominence.window_pool``), for a page whose
        include asks for ``prominence`` or whose hooks see the site (and so may call ``page.prominent_references``): the day a window ends, or a rating that moves
        a Reference into one, draws the page again though what it lists did not change. Empty, so no digest moves, when nothing shown is in a window."""
        if not (self.hooks.sees_the_site or any(home_page_blocks.prominence_kind(attributes) for attributes in found)):
            return []
        records = [record for records, _following in placed for record in records]
        return reference_prominence.window_pool(records, self.standard.listings.prominence, self._day())

    def _prominent_references(self, references, block: str, lead, feature, briefs):
        """``page.prominent_references``: the placements of ``references`` (keys or snapshot records, in the block's ranked order) by the editors' stars."""
        if block not in prominence_config.BLOCK_KINDS:
            raise ValueError(f"page.prominent_references block must be one of {', '.join(prominence_config.BLOCK_KINDS)}, got {block!r}")
        snapshot = [record for record in (self._home_page.references() or {}).get("references") or [] if isinstance(record, dict) and record.get("key")]
        by_key = {str(record["key"]): record for record in snapshot}
        by_address: dict[str, dict] = {}
        for record in snapshot:   # the first (newest) record of an address names it; the snapshot keeps one record per Reference
            by_address.setdefault(str(record.get("url") or ""), record)
        records, seen = [], set()
        for reference in references:
            name = str(reference.get("key") or "") if isinstance(reference, Mapping) else str(reference)
            record = by_key.get(name) or (None if isinstance(reference, Mapping) else by_address.get(name))
            if record is not None and record["key"] not in seen:
                seen.add(record["key"])
                records.append({name_: value for name_, value in record.items() if name_ != RANK_FIELD})
        settings = self.standard.listings.prominence
        placed = reference_prominence.place_references(records, block, settings, self._day(), lead=lead, feature=feature, briefs=briefs)
        return placements(reference_prominence.plan_of(placed))

    def _home_page_stylesheet_token(self) -> str:
        """The version token of ``papyrus-home-page.css`` alone: a short hash of that file, empty when the site has no ``homePage``."""
        content = self._static_files.get(HOME_PAGE_CSS_PATH)
        return hashlib.sha256(content).hexdigest()[:12] if content is not None else ""

    def _forum(self):
        home_page = self.standard.home_page
        return home_page.forum if home_page is not None else None

    def _thread_linker(self):
        """How a thread include links a thread: to the site's thread page; an edition has none of its own and links to the primary language's (a link that leaves the language)."""
        if self._forum() is not None:
            return self._thread_href
        owner = self._primary_edition
        return owner._thread_href if owner is not None and owner._forum() is not None else None

    def _thread_href(self, key: str) -> str:
        return self.policy.path(forum_pages.thread_site_path(self._forum().thread_base, key))

    def _public_threads(self) -> list[tuple[str, dict, dict | None]]:
        """``(page key, thread document, anchor Reference record)`` for every thread that ``threads.json`` lists and whose file exists; empty without ``homePage.forum``."""
        forum = self._forum()
        if forum is None:
            return []
        records = {str(record.get("key")): record for record in (self._home_page.references() or {}).get("references") or [] if isinstance(record, dict)}
        found = []
        for key in forum_pages.thread_keys(self._home_page.threads()):
            thread = self._home_page.thread(key)
            if thread is None or thread.get("key") != key:
                continue
            anchor = thread.get("anchor") if isinstance(thread.get("anchor"), dict) else {}
            reference = records.get(str(anchor.get("key"))) if anchor.get("kind") == "reference" else None
            found.append((self.policy.key(forum_pages.thread_site_key(forum.thread_base, key)), thread, reference))
        return found

    def thread_page_keys(self, thread_key: str) -> tuple[str, ...]:
        """The page key and Markdown twin key of one thread; empty when the site has no ``homePage.forum``."""
        forum = self._forum()
        if forum is None or not forum_pages.is_thread_key(thread_key):
            return ()
        page_key = self.policy.key(forum_pages.thread_site_key(forum.thread_base, thread_key))
        twin = md_key(page_key) if self.standard.agents.markdown else None
        return (page_key, twin) if twin else (page_key,)

    def _list_owners(self) -> list["StandardMarkusProjector"]:
        """This projector and each language edition: every one of them writes its own pages, paged Reference lists among them (``es/reference-lists/...``)."""
        self._serving_languages()
        return [self, *getattr(self, "_editions", {}).values()]

    def home_page_reader_keys(self) -> frozenset[str]:
        """The keys of the listing pages, in every language edition, whose authored source places a home-page include (``kind="references"`` or ``kind="threads"``).

        Only these pages read the home-page snapshot, so only these are rewritten when it changes (``papyrus system pages write-home-page-snapshot``). An
        edition's pages list the same References, so they change with it: the chunk files it no longer writes are removed in the same run."""
        return frozenset(key for owner in self._list_owners() for key in owner._own_home_page_reader_keys())

    def _own_home_page_reader_keys(self) -> frozenset[str]:
        keys: set[str] = set()
        for custom in self.standard.pages:
            if custom.source and self._reads_home_page(custom.source, f"pages.{custom.id}"):
                keys.add(self.policy.listing_key(custom.path))
        if self.standard.not_found.source and self._reads_home_page(self.standard.not_found.source, "notFound"):
            keys.add(NOT_FOUND_KEY)
        for section in self.standard.sections:   # a section front that shows a Reference grid (index.references) or places one in its own page file
            index = section.index
            if index is not None and (index.references or (index.source and self._reads_home_page(index.source, f"{section.where}.index"))):
                keys.add(self.policy.listing_key(section.base, 1))
        keys.update(self._own_reference_list_keys())   # the files of paged Reference lists change with the snapshot, and there are more or fewer of them
        if self._forum() is not None:
            self._home_page.reset()
            for _page_key, thread, _reference in self._public_threads():
                keys.update(self.thread_page_keys(thread["key"]))
            keys.update(self.policy.key(name) for name in (LLMS_KEY, *SITEMAP_KEYS))   # they list the thread pages
        if self.standard.agents.markdown:
            keys.update(twin for twin in (md_key(key) for key in list(keys)) if twin)   # a page's Markdown twin lists the same data, so it is rewritten with the page
            if keys and self.standard.agents.llms_full:
                keys.add(self.policy.key(LLMS_FULL_KEY))   # and llms-full.txt carries the twins of the authored pages
        return frozenset(keys)

    # ------------------------------------------------------------------ paged Reference lists

    def _paged_list(self, custom: CustomPage, attributes: dict) -> home_page_lists.PagedList:
        """The layout of one paged list of an authored page, from the snapshot as it is now (memoised until the snapshot is read again)."""
        document = self._home_page.references()
        if self._paged_cache[0] is not document:
            self._paged_cache = (document, {})
        memo = self._paged_cache[1]
        key = (custom.id, json.dumps(attributes, sort_keys=True), self._day())   # a rolling bucket orders by the day, so the layout is per day
        if key not in memo:
            settings = self.standard.home_page
            labels = {section.name: section.label for section in self.standard.sections}
            candidates = home_page_blocks.candidates_of(document, attributes, labels, self._day())
            memo[key] = home_page_lists.build(
                candidates, attributes, page_path=f"/{custom.path}/" if custom.path else "/", page_title=custom.title,
                count=home_page_blocks.count_of(attributes, settings), page_size=settings.references.paging.page_size, path=self.policy.path,
            )
        return memo[key]

    def _paged_lists_of(self, custom: CustomPage, found: list[dict]) -> list[home_page_lists.PagedList]:
        """The paged lists an authored page places, in document order."""
        lists = [self._paged_list(custom, attributes) for attributes in found if home_page_blocks.is_home_page_include(attributes) and home_page_blocks.is_paged(attributes)]
        home_page_lists.check_unique(lists, custom.source or custom.id)
        return lists

    def reference_list_keys(self) -> frozenset[str]:
        """The keys of every file of every paged list (a page and a data file for each chunk) of every language edition, from the snapshot as it is now."""
        return frozenset(key for owner in self._list_owners() for key in owner._own_reference_list_keys())

    def _paged_lists(self) -> list[home_page_lists.PagedList]:
        if self.standard.home_page is None or self.standard.home_page.references.paging is None:
            return []
        self._home_page.reset()
        found: list[home_page_lists.PagedList] = []
        for custom in self.standard.pages:
            if not custom.source:
                continue
            _text, includes = self._page_includes(custom.source, f"pages.{custom.id}")
            found.extend(self._paged_lists_of(custom, includes))
        return found

    def _own_reference_list_keys(self) -> frozenset[str]:
        keys: set[str] = set()
        for paged in self._paged_lists():
            for chunk in paged.chunks:
                page_key = self.policy.listing_key(paged.address.page_base(chunk.name))
                keys.add(page_key)
                keys.add(self.policy.key(paged.address.data_key(chunk.name)))
                if self.standard.agents.markdown:
                    keys.add(md_key(page_key))
        return frozenset(keys)

    def reference_list_prefixes(self) -> tuple[str, ...]:
        """The object-key prefix every paged-list file is under, one per language edition (``reference-lists/``, ``es/reference-lists/``), below ``urls.basePath``."""
        return tuple(dict.fromkeys(owner.policy.key(f"{home_page_lists.LIST_DIRECTORY}/") for owner in self._list_owners()))

    def stale_reference_list_files(self, keys: Collection[str]) -> set[str]:
        """The keys among ``keys`` that are files of a paged list this site still has, in any language edition, and that no chunk of it is written at any more.

        A chunk is named by the Reference that starts it (``home_page/chunks.py``), so a list that changes leaves the files of the chunks that went. Nothing
        renders them, nothing links to them (the page that did is rewritten with the list), and no redirect is kept for them. A file under a list the site no
        longer has is not named here: it is not known to be a chunk."""
        chunk_file = re.compile(r"c[0-9a-f]{10}(\.json|/index\.html|/index\.md)")
        written = self.reference_list_keys()
        directories: set[str] = set()
        for owner in self._list_owners():
            directories.update(owner.policy.key(paged.address.directory) + "/" for paged in owner._paged_lists())
        found: set[str] = set()
        for key in keys:
            if key in written:
                continue
            for candidate in directories:
                if key.startswith(candidate) and chunk_file.fullmatch(key[len(candidate):]):
                    found.add(key)
                    break
        return found

    def _paged_list_for_include(self, attributes: dict, page: StandardPage, source: str) -> home_page_lists.PagedList | None:
        if not home_page_blocks.is_paged(attributes):
            return None
        custom = next((found for found in self.standard.pages if found.id == page.custom_id), None) if page.kind == "custom" else None
        if custom is None:
            raise ValueError(f"{source}: ::include references paged=\"true\" works on a page of the site's `pages` list, not on this kind of page")
        return self._paged_list(custom, attributes)

    def _reads_home_page(self, source: str, owner: str) -> bool:
        _text, found = self._page_includes(source, owner)
        return any(home_page_blocks.is_home_page_include(attributes) or home_page_blocks.is_threads_include(attributes) for attributes in found)

    def _item_include(self, attributes: dict, source: str, site: SiteIndex, *, wiki_page: bool = False) -> str:
        """The includes an item page may place: the knowledge blocks, and, on a wiki page (a topic page), listings of other entries and the index of a Concept."""
        if attributes.get("name") == knowledge_blocks.CONCEPT_INDEX and knowledge_blocks.is_knowledge_block(attributes):
            knowledge_blocks.check(attributes, source)
            if not wiki_page:
                raise ValueError(f"{source}: ::include {knowledge_blocks.CONCEPT_INDEX} belongs on a wiki page")
            return self._concept_index(site, attributes["key"])
        if knowledge_blocks.is_knowledge_block(attributes):
            return knowledge_blocks.render_block(attributes, self._knowledge, source)
        if attributes.get("kind") != "listing" or not wiki_page:
            raise ValueError(f"{source}: ::include is not available here")
        includes.check(attributes, self.standard, source)
        self._require_listing_dependency(attributes, source)
        listed = [entry for entry in self._entries(site) if entry.listed]
        page = self._page("item", PageHead(title="", path="/"), site, entries=tuple(listed)) if self.hooks.card is not None else None
        return self._listing_markup(attributes, includes.listing_groups(attributes, listed, self.standard) if includes.is_group(attributes) else includes.listing_entries(attributes, listed, self.standard), page)

    def _require_listing_dependency(self, attributes: dict, source: str) -> None:
        """An item page re-renders when the entries it depends on change; a listing in an item names them or fails the build."""
        selection, _sort, _ties = includes._listing_selection(attributes, self.standard)
        wanted = set(selection.sections) or {"*"}
        declared = set(self._dependencies())
        if "*" not in declared and not wanted <= declared:
            raise ValueError(
                f"{source}: ::include listing in an item page reads {', '.join(sorted(wanted))}; "
                f"components.itemPagesDependOn must name {'those sections' if '*' not in wanted else '* (or the listing must name sections)'}"
            )

    def _listing_markup(self, attributes: dict, chosen, page) -> str:
        if includes.is_group(attributes):
            return self._group_markup(attributes, chosen, page)
        placed = chosen if isinstance(chosen, Placed) else Placed(entries=tuple(chosen))
        if front_layout.is_front(attributes):
            if not placed.entries:
                return ""
            rows = self._rows(placed.lead, placed.feature, placed.stream, page, attributes, includes.prominence_kind(attributes), placed.stream_rows)
            return f'{self._layout_rules(page)}<div class="{front_layout.LAYOUT_CLASS}">{rows}</div>'
        if not placed.plain:
            # prominence: the standard rows (a lead, features, the stream).
            return self._rows(placed.lead, placed.feature, placed.stream, page, attributes, includes.prominence_kind(attributes) or "listing", placed.stream_rows)
        if self._rated_prominence(attributes):
            # A rated site's block with nothing in a display window: every Story is a minimum card, never drawn larger than the stars allow.
            return self._rows((), (), placed.entries, page, attributes, includes.prominence_kind(attributes) or "listing", placed.stream_rows)
        chosen = placed.entries
        cards = [self._card(entry, page, attributes.get("card"), position, len(chosen)) for position, entry in enumerate(chosen)]
        counted = attributes.get("counts") == "true" and bool(cards)
        data = f' data-count="{len(cards)}"' if counted else ""
        if "tag" in attributes:
            classes = " ".join(name for name in (attributes.get("class", ""), LEAD_CLASS if counted else "") if name)
            css = f' class="{components.esc(classes)}"' if classes else ""
            return f'<{attributes["tag"]}{css}{data}>' + "".join(cards) + f'</{attributes["tag"]}>' if cards else ""
        if attributes.get("layout") == "bare":
            return "".join(cards)
        lead = f' class="markus-card-grid {LEAD_CLASS}"' if counted else ' class="markus-card-grid"'
        return f"<div{lead}{data}>" + "\n".join(cards) + "</div>"

    def _rated_prominence(self, attributes: dict) -> bool:
        """True when an include asks for ``prominence`` on a site whose Stories are rated and whose prominence uses the stars: its blocks are always drawn in the
        prominence rows, so a block with no Story in a display window shows every Story as a minimum card instead of the larger cards of a plain listing. A site
        with no ratings (or ``mode: "position"``) keeps the plain listing."""
        return bool(includes.prominence_kind(attributes)) and self.standard.listings.prominence.signals and bool(self._story_stars)

    def _group_markup(self, attributes: dict, groups, page) -> str:
        """One element per group of a ``sections="N"`` listing (``layout="front"``: drawn in the front layout, ``front_layout.py``): its header (optional), its cards best first, and ``data-count`` / the lead class so a layout can fill its row."""
        tag = attributes.get("tag", "section")
        front = front_layout.is_front(attributes)
        parts = [self._layout_rules(page)] if front and groups else []
        for index, group in enumerate(groups):
            count = len(group.entries)
            label, href = self._group_label(group.topic)
            classes = " ".join(name for name in (front_layout.LAYOUT_CLASS if front else "", "papyrus-group", attributes.get("class", ""), LEAD_CLASS) if name)
            head = onward = ""
            if front:
                head = front_layout.group_head_html(label, href) if attributes.get("heading") == "true" else ""
                onward = front_layout.group_more_html(attributes.get("more", "").replace("{section}", label), href)
            elif attributes.get("heading") == "true":
                more = attributes.get("more", "").replace("{section}", label)
                link = f'<a class="papyrus-group-more" href="{components.esc(href)}">{components.esc(more)}</a>' if more and href else ""
                head = f'<header class="papyrus-group-head"><h2 class="papyrus-group-title">{components.esc(label)}</h2>{link}</header>'
            anchor = f' id="section-{components.esc(group.topic)}"' if front else ""   # a table of contents can link to it
            featured = {id(entry) for entry in (*group.lead, *group.feature)}
            if front or featured or self._rated_prominence(attributes):
                stream = tuple(entry for entry in group.entries if id(entry) not in featured)
                cards = self._rows(group.lead, group.feature, stream, page, attributes, includes.prominence_kind(attributes) or "group", _stream_cap(attributes))
            else:
                cards = "".join(self._card(entry, page, attributes.get("card"), position, count) for position, entry in enumerate(group.entries))
            parts.append(
                f'<{tag}{anchor} class="{components.esc(classes)}" data-section="{components.esc(group.topic)}" data-label="{components.esc(label)}" '
                f'data-index="{index}" data-count="{count}">{head}{cards}{onward}</{tag}>'
            )
        return "".join(parts)

    def _rows(self, lead, feature, stream, page, attributes: dict | None, block: str, stream_rows: int | None = None) -> str:
        """A block of the prominence plan drawn as a newspaper front (``prominence_blocks.front_html``), preceded by the layout rules and their script once on a
        page. Each card is the site's card hook (told its ``tier`` when it takes one) or the default card, which says its tier in a class and ``data-tier`` and
        draws a ``minimum`` Story as a brief. A generated page (no include ``attributes``) sends its side column the block kind's ``briefs`` candidates; an
        include's own selection already did (``includes``)."""
        settings = self.standard.listings.prominence
        if attributes is None and (lead or feature):
            cap = brief_cap(settings, block)
            stream = tuple(stream) if cap is None else tuple(stream)[:cap]
        plan = build_rows(lead, feature, stream, stream_rows=stream_rows, max_columns=settings.max_columns)
        variant = attributes.get("card") if attributes else None
        html = front_html(plan, lambda entry, tier, index, count: self._card(entry, page, variant, index, count, tier, front_layout.CARD if front_layout.is_front(attributes) else None), block=block)
        if page is None or not page.ledger.prominence_style:
            if page is not None:
                page.ledger.prominence_style = True
            html = style_html() + html
        return html

    def _layout_rules(self, page) -> str:
        """The rules of the front layout, after the prominence rules they build on, once on a page."""
        if page is not None and page.ledger.front_layout:
            return ""
        before = "" if page is not None and page.ledger.prominence_style else style_html()
        if page is not None:
            page.ledger.front_layout = page.ledger.prominence_style = True
        return before + front_layout.style_html()

    def _top(self, attributes: dict, page: StandardPage, source: str) -> str:
        """The head of an index page (``front_layout.top_html``): the lead, the site's side blocks and the posts panel, each left out when it has nothing."""
        entries = list(page.entries)
        found = [list(self._listing_chosen(listing, entries, page.ledger).entries) for listing in front_layout.top_listings(attributes)]
        rules = self._layout_rules(page)
        lead = "".join(self._card(entry, page, "lead", 0, 1, layout=front_layout.lead_card(attributes)) for entry in found[0])
        posts = "".join(self._card(entry, page, "cover", index, len(found[1]), layout=front_layout.CARD) for index, entry in enumerate(found[1])) if len(found) > 1 else ""
        side = self._top_side(attributes, page, source)
        html = front_layout.top_html(attributes, lead, side, posts, len(found[1]) if len(found) > 1 else 0)
        return rules + html if html else ""

    def _top_side(self, attributes: dict, page: StandardPage, source: str) -> str:
        """The markup of a top's side blocks, drawn by the site's ``block`` hook."""
        names = front_layout.side_names(attributes)
        if names and self.hooks.block is None:
            raise ValueError(f"{source}: ::include top side={attributes['side']!r}: the site has no block hook")
        return "".join(self.hooks.block(name, {key: attributes[key] for key in ("section",) if key in attributes}, page) or "" for name in names)

    def _featured_in(self, ranked, kind: str) -> Placed:
        """The featured Stories of a block of ``ranked`` Stories (no limit), for the generated pages. Plain when nothing is featured."""
        return place(ranked, kind, self._story_stars, self.standard.listings.prominence, self._day())

    def _prominent(self, ranked_entries, block: str, lead, feature, stream_rows):
        """``page.prominent``: the placements of ``ranked_entries`` as an include of the same block kind plans them."""
        if block not in prominence_config.BLOCK_KINDS:
            raise ValueError(f"page.prominent block must be one of {', '.join(prominence_config.BLOCK_KINDS)}, got {block!r}")
        settings = self.standard.listings.prominence
        placed = place(
            ranked_entries, block, self._story_stars, settings, self._day(), lead=lead, feature=feature, stream_rows=stream_rows, capped=stream_rows is not None,
        )
        return placements(build_rows(placed.lead, placed.feature, placed.stream, stream_rows=stream_rows, max_columns=settings.max_columns))

    def _group_label(self, topic: str) -> tuple[str, str]:
        """The label of a section's group and, for a declared section that has a listing page, where its "More" link goes (else empty)."""
        for section in self.standard.sections:
            if section.item_type is None and (section.name == topic or topic in section.aliases):
                href = self.policy.path(f"/{section.base}/") if section.listing_page else ""
                return section.label, href
        return topic, ""

    def _listing_chosen(self, attributes: dict, entries: list, ledger: PageLedger):
        """What a listing include places on a page: its entries (a ``Placed``, which also says what is featured), or its groups for ``sections="N"``, in the page's ledger order."""
        if includes.is_group(attributes):
            return includes.listing_groups(attributes, entries, self.standard, self._story_stars, self._as_of, ledger)
        return includes.listing_placement(attributes, entries, self.standard, self._story_stars, self._as_of, ledger)

    # ------------------------------------------------------------------ the index of a Concept page

    def _interface_text(self, key: str) -> str:
        """One of this edition's interface strings (``strings/<tag>.json``): a missing one is a build error naming it, never an English fallback."""
        text = (self._interface_strings.get(self.standard.identity.language, {}).get(key) or "").strip()
        if not text:
            raise ValueError(f"the interface string {key!r} is missing for language {self.standard.identity.language!r} (strings/{self.standard.identity.language}.json); a Concept page needs it")
        return text

    def _concept_stories(self, site: SiteIndex, slug: str, entries: list[StandardEntry] | None = None) -> Placed:
        """The Stories a Concept page lists, placed as a listing block: the Stories tagged with the Concept (``SiteRelations.concept_stories``) that this edition lists (so a
        translation edition lists its own translations and a Story with no translation there is absent), ranked as the news index ranks them (stars inside the rolling
        bucket, newest first) and given the prominence a ``listing`` block gives: an in-window five-star Story leads, a four-star one is a feature, every other Story is a
        brief. Nothing caps the briefs: every Story is a candidate and the browser shows as many whole briefs as fit."""
        ids = set(site.relations.concept_stories.get(slug, ()))
        if not ids:
            return Placed()
        entries = [entry for entry in (self._entries(site) if entries is None else entries) if entry.listed and entry.item_id in ids and not wiki.is_wiki_entry(entry, self.standard)]
        ranked = rank_entries(entries, self._story_stars, self.standard.listings.bucket, self._as_of)
        return place(ranked, "listing", self._story_stars, self.standard.listings.prominence, self._as_of, briefs=None)

    def _concept_reference_keys(self, site: SiteIndex, slug: str) -> frozenset[str]:
        return frozenset(site.relations.concept_references.get(slug, ())) if self.standard.home_page is not None else frozenset()

    def _concept_reference_attributes(self, keys: frozenset[str]) -> dict:
        """The References include a Concept page draws: every tagged Reference (no count), ranked like the Stories (stars inside the rolling bucket, newest first) and
        sized by the ``listing`` prominence rule."""
        bucket = self.standard.listings.bucket
        return {"select": "recent", "prominence": "listing", "card": "tile", "count": str(len(keys)), **({"bucket": bucket} if bucket and bucket != "none" else {})}

    def concept_page_item_ids(self, site: SiteIndex, item_id: str) -> list[str]:
        """The published wiki pages (in every language) of the Concepts the Story ``item_id`` is tagged with: the pages whose index a new rating of that Story can change.
        Item pages are not part of a listing refresh, so the story-stars task renders these itself, a few pages and never a scan."""
        slugs = set(site.relations.concepts.get(item_id, ()))
        return [summary.item_id for summary in site.items if slugs and summary.type in self.standard.wiki.types and summary.front_matter.get("entityKey") in slugs]

    def reference_page_path(self, key: str) -> str | None:
        """The path of the site's own page for the public Reference ``key``, or None while the site has none (the card then links out to the source). The seam for
        the public Reference pages: when one exists a Concept page's Reference card links to it and adds a "Read the original" link."""
        return None

    def _concept_references(self, keys: frozenset[str]) -> Mapping | None:
        """The public snapshot of References, each given its own page path where :meth:`reference_page_path` has one."""
        document = self._home_page.references()
        if not document or not keys or not any(self.reference_page_path(key) for key in keys):
            return document
        records = [{**record, home_page_components.PAGE_PATH: path} if record.get("key") in keys and (path := self.reference_page_path(record["key"])) else record
                   for record in document.get("references") or []]
        return {**document, "references": records}

    def _concept_index(self, site: SiteIndex, slug: str) -> str:
        """The index of a Concept page, in this order and nothing else: the Stories tagged with the Concept, then the References tagged with it. A section with nothing
        draws nothing (no heading, no empty box: the quality-floor rule), and a Concept with neither draws nothing at all (Ryan, 2026-12-13: no sentence, no wrapper).
        The headings are interface strings."""
        entries = self._entries(site)
        placed = self._concept_stories(site, slug, entries)
        keys = self._concept_reference_keys(site, slug)
        page = self._page("item", PageHead(title="", path="/"), site, entries=tuple(entry for entry in entries if entry.listed))
        sections = []
        if placed.entries:
            stories = self._listing_markup({"prominence": "listing"}, placed, page)
            sections.append(self._concept_section("stories", self._interface_text("concept.stories"), stories))
        if keys:
            labels = {section.name: section.label for section in self.standard.sections}
            references = home_page_blocks.render(
                self._concept_reference_attributes(keys), self._concept_references(keys), page.ledger, self.standard.home_page, labels, self.policy.path,
                as_of=self._as_of, prominence=self.standard.listings.prominence, only_keys=keys,
            )
            if references:
                sections.append(self._concept_section("references", self._interface_text("concept.references"), references))
        return f'<section class="papyrus-concept-index" data-concept="{components.esc(slug)}">{"".join(sections)}</section>' if sections else ""

    @staticmethod
    def _concept_section(name: str, heading: str, markup: str) -> str:
        identifier = f"papyrus-concept-{name}-h"
        return f'<section class="papyrus-concept-{name}" aria-labelledby="{identifier}"><h2 id="{identifier}">{components.esc(heading)}</h2>{markup}</section>'

    def _concept_index_markdown(self, site: SiteIndex, slug: str) -> str:
        """The Markdown twin of a Concept page's index: the Stories as links, then the References as links, each under its heading, in the order the page reads them (the
        lead, the features, then the briefs, each in its ranked order). Empty, so the include line is dropped, when the Concept has neither."""
        placed = self._concept_stories(site, slug)
        keys = self._concept_reference_keys(site, slug)
        parts = []
        if placed.entries:
            reading = placed.entries if placed.plain else (*placed.lead, *placed.feature, *placed.stream)
            parts.append(f"## {self._interface_text('concept.stories')}\n\n" + "\n".join(entry_line(entry, self.environment.origin) for entry in reading))
        records = self._concept_reference_records(keys)
        if records:
            parts.append(f"## {self._interface_text('concept.references')}\n\n" + "\n".join(home_page_blocks.markdown_lines(records)))
        return "\n\n".join(parts)

    def _concept_reference_records(self, keys: frozenset[str]) -> list[Mapping]:
        """The tagged References that are public, in the order a Concept page reads them: ranked, with the lead and the features first on a site that rates its References."""
        if not keys:
            return []
        labels = {section.name: section.label for section in self.standard.sections}
        document = self._home_page.references()
        chosen = home_page_blocks.select_references(document, self._concept_reference_attributes(keys), PageLedger(), len(keys), labels, self._as_of, keys)
        settings = self.standard.listings.prominence
        if not chosen or not settings.signals or not reference_prominence.rated((document or {}).get("references") or []):
            return chosen
        placed = reference_prominence.place_references(chosen, "listing", settings, self._as_of, briefs=len(chosen))
        return list(placed.entries) if placed.plain else [*placed.lead, *placed.feature, *placed.stream]

    def _concept_index_inputs(self, site: SiteIndex) -> list:
        """(A list of zero or one input, so a site where no Concept lists anything keeps the digest it had.) What the index of every Concept page draws, for the digest the item pages render from: each listed Story (item id and version) in its ranked place with the tier a
        rating and a dwell window give it, and each tagged Reference's public record in its ranked place with the tier of its own. A new tag, a changed rating, a window that
        ends, an edited Story or Reference and a changed heading each change it, so the Concept pages are drawn again; nothing is added where no Concept lists anything."""
        relations = site.relations
        slugs = sorted(set(relations.concept_stories) | set(relations.concept_references))
        if not slugs:
            return []
        labels = {section.name: section.label for section in self.standard.sections}
        found = []
        entries = self._entries(site)
        for slug in slugs:
            placed = self._concept_stories(site, slug, entries)
            keys = self._concept_reference_keys(site, slug)
            records: list = []
            if keys:
                records = [{name: value for name, value in record.items() if name != RANK_FIELD}
                           for record in home_page_blocks.select_references(
                               self._home_page.references(), self._concept_reference_attributes(keys), PageLedger(), len(keys), labels, self._as_of, keys)]
            pool = reference_prominence.window_pool(records, self.standard.listings.prominence, self._day()) if records else []
            if placed.entries or records:
                found.append([slug, [[entry.item_id, entry.summary.version_number] for entry in placed.entries], placed.tiers, records, pool])
        return [["concept-index", found]] if found else []

    # ------------------------------------------------------------------ model

    def _entries(self, site: SiteIndex) -> list[StandardEntry]:
        built = build_entries(site.items, self.standard, self.policy, self.hooks.derive, self.hooks.item_filter)
        for entry in built:
            self._remember_address(entry)
        floored = (apply_floor(entry, self.standard, site.story_stars) for entry in built)
        return newest_first([entry for entry in floored if entry is not None])

    def _entry(self, summary: ItemSummary) -> StandardEntry | None:
        entry = entry_for_summary(summary, self.standard, self.policy, self.hooks.derive, self.hooks.item_filter)
        if entry is not None:
            self._remember_address(entry)
        return entry

    def _remember_address(self, entry: StandardEntry) -> None:
        """A Story at its id address is stored under a key that has no slug; the path that names it does (``/articles/<id>/<slug>/``). The key's path is
        remembered, by the primary projector for every edition, so ``canonical_path`` can answer for a key alone."""
        if entry.key and entry.url and self.standard.story_address == "id" and entry.url != self.policy.url_for_key(entry.key):
            (self._primary_edition or self)._named_addresses[entry.key] = entry.url

    @cached_property
    def _named_addresses(self) -> dict[str, str]:
        return {}

    _story_links_cache: tuple[object, object, dict[str, dict[str, str]]] | None = None

    def _story_links(self, site: SiteIndex) -> dict[str, dict[str, str]]:
        """What a link in a Story's body is resolved with, once per version of the site: ``{id path: {language: current path}}`` for every Story
        (``/<base>/<id>/`` in the primary language and in each translation), by the id path every slug of a Story is routed by."""
        cache = self._story_links_cache
        if cache is not None and cache[0] is site.items and cache[1] is self._view:
            return cache[2]
        addresses: dict[str, dict[str, str]] = {}
        view = self._view
        if view is not None and view.multilingual:
            for members in view.groups.values():
                urls = {tag: url for tag in view.public if (member := members.get(tag)) is not None and (url := view.item_url(tag, member))}
                for url in urls.values():
                    if (reduced := id_path(url)) is not None:
                        addresses[reduced] = urls
        language = self.standard.identity.language
        for entry in self._entries(site):   # this edition's own pages: a Story that has no language group, and a site that serves one language
            if entry.key and entry.url and entry.section is not None and is_id_addressed(entry.summary, entry.section, self.standard):
                if (reduced := id_path(entry.url)) is not None:
                    addresses.setdefault(reduced, {language: entry.url})
        self._story_links_cache = (site.items, view, addresses)
        return addresses

    def _with_current_story_links(self, fragment: str, site: SiteIndex) -> str:
        """Each link in a Story's body to a Story at its id address (``/<base>/<id>/<slug>/``, any slug) is made to name that Story's current slug, in this
        page's language when the Story has been translated into it (else the original's page). Only the id is read: no redirect is looked up and a link
        of any other shape stays as written. The body's text is never edited: only the page rendered from it changes."""
        if 'href="/' not in fragment:
            return fragment
        addresses = self._story_links(site)
        language = self.standard.identity.language
        primary = self._view.primary if self._view is not None else language

        def current(match: re.Match[str]) -> str:
            path = match.group(2)
            reduced = None if path.startswith("//") else id_path(path)
            urls = addresses.get(reduced) if reduced is not None else None
            if not urls:
                return match.group(0)
            target = urls.get(language) or urls.get(primary) or next(iter(urls.values()))
            return f"{match.group(1)}{target}{match.group(3)}" if target != path else match.group(0)

        return STORY_LINK.sub(current, fragment)

    def _feed_guids(self, selection) -> dict[str, tuple[str, bool]] | None:
        """The identity of each feed entry on a site that addresses its Stories by id: its id address without the slug, not a permalink, so a slug edit never
        changes it. ``None`` on any other site, whose identity is the entry's URL."""
        if not self.id_addresses:
            return None
        return {entry.key: (self.policy.url_for_key(entry.key), False) for entry in selection if entry.key}

    @property
    def id_addresses(self) -> bool:
        """Whether the Stories of this site are stored and addressed by their public id (``urls.storyAddress: "id"``)."""
        return self.standard.story_address == "id"

    def _image_url_root(self) -> str | None:
        """Under ``urls.basePath`` images are addressed from the base path (``/articles/assets/responsive/...``), as the stylesheets are; at the root they stay relative to the page.

        A site that addresses its Stories by id is always root-absolute: a Story is stored at ``<base>/<id>/index.html`` but read at ``<base>/<id>/<slug>/`` (the
        edge rewrites, never redirects), so a path relative to the stored key resolves one level too shallow from the address a reader sees."""
        return "/" + self.policy.asset_root if self.standard.base_path or self.standard.language_prefix or self.id_addresses else None

    def _pipeline(self):
        pipeline = super()._pipeline()
        if pipeline is None or self.hooks.image_pipeline is None:
            return pipeline
        if self._pipeline_cache is None:
            self._pipeline_cache = self.hooks.image_pipeline(pipeline)
        return self._pipeline_cache

    def _rendition_records(self) -> list[dict]:
        """The rendition records of the site store, read afresh (images are uploaded while a projector is kept warm)."""
        pipeline = self._pipeline()
        if pipeline is None or self._renditions is None:
            return []
        return RenditionCatalog(self._renditions, pipeline).all_records()

    def _hook_site(self, site: SiteIndex) -> HookSite:
        for found in self._hook_sites:
            if found.items is site.items:
                return found
        found = HookSite(site.items, static_directory=self._static_directory, records=self._rendition_records, knowledge=self._knowledge_lookup)
        self._hook_sites.append(found)
        del self._hook_sites[:-4]
        return found

    @staticmethod
    def _authored_home(site: SiteIndex) -> bool:
        return any(MarkusSiteProjector._is_home_source(summary) and not PurePosixPath(summary.output_path).name.startswith(("_", ".")) for summary in site.items)

    def _full(self) -> bool:
        return self.hooks.renders_listings

    def _fingerprints(self, entries, *, full: bool | None = None) -> list:
        return [entry.fingerprint(full=self._full() if full is None else full) for entry in entries]

    # ------------------------------------------------------------------ page blocks

    def _tweet_rendering(self):
        from ...markus_renderer.tweet import TweetRendering

        language = self.standard.identity.language
        return TweetRendering(language=language, strings=self._interface_strings.get(language, {}))

    def _link_words(self):
        from ...markus_renderer.external_links import LinkWords

        language = self.standard.identity.language
        return LinkWords(language=language, strings=self._interface_strings.get(language, {}))

    def _own_hosts(self) -> frozenset[str]:
        from ...markus_renderer.external_links import own_hosts

        return own_hosts(self.standard.identity.production_url, self.environment.origin)

    def _fragment(self, text: str, depth: int, source: str = "", *, transform=None, trusted: bool = False, include=None, implicit_band: bool = False) -> str:
        """Tokens and page blocks are handled before Markus; a page with none is converted exactly as before.

        ``trusted`` (a page file of the static directory) allows ``::raw``; ``include`` places ``::include`` blocks.
        """
        with site_hosts(self._own_hosts()):   # the cards an include draws know which addresses are the site's own
            return self._standard_fragment(text, depth, source, transform=transform, trusted=trusted, include=include, implicit_band=implicit_band)

    def _standard_fragment(self, text: str, depth: int, source: str, *, transform, trusted: bool, include, implicit_band: bool) -> str:
        values = dict(self.standard.values)
        text = blocks.substitute(text, values, source)
        if not blocks.uses_blocks(text):
            return super()._fragment(text, depth, transform=transform)
        front = FRONT_MATTER.match(text)
        body = text[front.end():] if front else text

        def convert(markdown: str) -> str:
            fragment = super(StandardMarkusProjector, self)._fragment(markdown, depth, transform=transform)
            return MARKUS_ARTICLE_CLOSE_PATTERN.sub("", ARTICLE_OPEN_PATTERN.sub("", fragment, count=1), count=1).strip()

        return mark_outside_links(blocks.render(body, source, convert, include, trusted=trusted, implicit_band=implicit_band), self._own_hosts())

    @staticmethod
    def _with_wiki_title(fragment: str, title) -> str:
        """The front matter ``title`` of a wiki page as the Markus header, ahead of the text, when the fragment has none.

        Markus draws that header itself for a page converted whole, but a page with blocks (every generated wiki page) is converted in pieces
        without its front matter, so its title would otherwise be a heading written in the body. It is the header Markus draws, so a site that
        draws its own heading takes it away like any other (``article_body``)."""
        text = str(title).strip() if isinstance(title, str) else ""
        if not text or MARKUS_HEADER_PATTERN.search(fragment):
            return fragment
        return f'<header class="markus-header"><h1>{components.esc(text)}</h1></header>' + fragment

    def preflight_fragment(self, text: str, depth: int, source: str = "", item_type: str = "") -> str:
        """``_fragment`` as the publish check renders a body: ``::include`` blocks are placed (knowledge blocks) or only checked (listings,
        which need the site's entries), and a wiki page (by its ``item_type``) needs no ``::band``, as ``item_pages`` renders it. So a body that
        renders when projected also passes the check, and an include the site does not know is refused."""
        return self._fragment(
            text, depth, source, include=lambda attributes: self._preflight_include(attributes, source),
            implicit_band=item_type in self.standard.wiki.types or spimes.has_story_include(text),
        )

    def _preflight_include(self, attributes: dict, source: str) -> str:
        if spimes.check_include(attributes, source):
            return ""
        if knowledge_blocks.is_knowledge_block(attributes):
            return knowledge_blocks.render_block(attributes, self._knowledge, source)   # the Concept index is drawn by the projector with the site's entries: only checked here
        if attributes.get("kind") != "listing":
            raise ValueError(f"{source}: ::include is not available here")
        includes.check(attributes, self.standard, source)
        return ""

    def _twin(self, text: str, source: str, concept_index: Callable[[dict], str] | None = None) -> str:
        return blocks.twin(text, dict(self.standard.values), source, concept_index)

    # ------------------------------------------------------------------ item pages

    def _own_item_page_paths(self, summary: ItemSummary) -> tuple[str, ...]:
        if PurePosixPath(summary.output_path).name.startswith(("_", ".")):
            return ()
        if self._is_home_source(summary):
            return self._with_markdown((self.policy.key(HOME_PAGE_PATH),), noindex=False)
        entry = self._entry(summary)
        return self._with_markdown((entry.key,), noindex=entry.noindex) if entry is not None and entry.key else ()

    def item_history_directory(self, summary: ItemSummary) -> str:
        return history_directory(self.policy.asset_root, summary.lineage_id or summary.item_id, summary.language or self.standard.identity.language)

    @property
    def history_root(self) -> str:
        return self.policy.asset_key(f"{HISTORY_DIRECTORY}/")

    def _with_markdown(self, keys: tuple[str, ...], *, noindex: bool) -> tuple[str, ...]:
        twin = md_key(keys[0]) if self.standard.agents.markdown and not noindex else None
        return keys + ((twin,) if twin else ())

    def _item_page(self, item: ProjectedItem, site: SiteIndex):
        """The page of one item as the projector draws it, before it is rendered: ``(paths, page, spime, entry, head)``, or None when the item has no page here.
        The publish path renders it into the page files (``_own_item_pages``) and the draft preview takes its article (``_own_item_article``): one build, so both
        use the same templates and hooks."""
        self._use_site(site)
        summary = item.summary
        paths = self._own_item_page_paths(summary)
        if not paths:
            return None
        key = paths[0]
        text = item.source_text if self.hooks.source is None else self.hooks.source(summary, item.source_text, self._hook_site(site))
        transform = self.hooks.item_transform(summary) if self.hooks.item_transform is not None else None
        is_wiki = wiki.is_wiki_entry(self._entry(summary), self.standard)
        spime = None
        if site.load_spime and not is_wiki and not self._is_home_source(summary):
            language = self.standard.identity.language
            spime = spimes.SpimePresentation(
                lambda: site.load_spime(summary), self._convert_text, self._interface_strings.get(language, {}), language,
                self.standard.identity.date_format, self.standard.identity.date_locale, self.item_history_directory(summary),
                self.standard.identity.time_zone,
            )
        def story_include(attributes):
            if spimes.check_include(attributes, summary.output_path):
                if spime is None:
                    return ""
                if attributes["kind"] == "story-updated":
                    return spime.updated()
                expanded = attributes.get("expanded")
                return spime.render(attributes.get("mode", "detailed"), expanded=None if expanded is None else expanded == "true")
            return self._item_include(attributes, summary.output_path, site, wiki_page=is_wiki)

        self._citation_page_for = self._citation_pages(site, summary)
        try:
            fragment = self._fragment(
                text, key.count("/"), summary.output_path, transform=transform,
                include=story_include,
                implicit_band=is_wiki or spimes.has_story_include(text),
            )
        finally:
            self._citation_page_for = None
        if is_wiki:
            fragment = self._with_wiki_title(fragment, summary.front_matter.get("title"))
        if self.hooks.item_decorator is not None:
            keywords = {"site": self._hook_site(site)} if "site" in inspect.signature(self.hooks.item_decorator).parameters else {}
            fragment = self.hooks.item_decorator(fragment, summary, **keywords)
        if self.standard.identity.lede_field:
            fragment = with_lede(fragment, summary.front_matter.get(self.standard.identity.lede_field))
        fragment = with_date_format(fragment, self.standard.identity.date_format, self.standard.identity.date_locale)
        if self.id_addresses:
            fragment = self._with_current_story_links(fragment, site)
        entries = tuple(self._entries(site)) if self._depends_on_entries() else ()
        if self._is_home_source(summary):
            title = entry_title(summary) if summary.front_matter.get("title") else (summary.page_title or summary.title or self.standard.identity.name)
            head = PageHead(
                title=title,
                path=self.policy.path("/"),
                description=clipped(first_text(summary.front_matter, self.standard.summary_fields or SUMMARY_FIELDS), 300) or lede_of(fragment) or self.standard.identity.description,
                image=first_image_of(fragment),
            )
            return paths, self._page("home", head, site, entries=entries, fragment=fragment), spime, None, head
        entry = self._entry(summary)
        head = item_share_preview(entry, self.standard, self.policy, opening=lede_of(fragment), body_image=first_image_of(fragment)).head
        crumbs = head.breadcrumbs
        concept_links = () if is_wiki else self._concept_links(site, summary)
        page = self._page("item", head, site, entry=entry, entries=entries, fragment=fragment, crumbs=crumbs, spime_presentation=spime, concept_links=concept_links, related_stories=() if is_wiki else self._related_stories(site, summary), related_references=() if is_wiki else self._related_references(site, summary))
        if is_wiki and 'class="home-page-references"' in fragment:   # a Concept page's index drew Reference cards: the page carries their stylesheet
            page.ledger.home_page_used = True
        return paths, page, spime, entry, head

    def _own_item_pages(self, item: ProjectedItem, site: SiteIndex) -> dict[str, bytes]:
        built = self._item_page(item, site)
        if built is None:
            return {}
        paths, page, spime, entry, head = built
        pages = {paths[0]: self._render(page)}
        if entry is None:
            if len(paths) > 1:
                pages[paths[1]] = self._home_markdown(head.title, head.description, item.source_text, page, item.summary.output_path).encode("utf-8")
            return pages
        if len(paths) > 1:
            canonical = entry.canonical or self.head.absolute(entry.url)
            pages[paths[1]] = self._item_twin(entry, item.source_text, canonical, site).encode("utf-8")
        if spime is not None:
            pages.update(spime.files)
        return pages

    def _own_item_article(self, item: ProjectedItem, site: SiteIndex) -> dict | None:
        """The article of an item: what the page holds inside ``<main>`` (breadcrumbs and the item's own markup), and the stylesheets the page loads with their versions."""
        self._drawing_preview = True
        try:
            built = self._item_page(item, site)
            if built is None:
                return None
            page = built[1]
            return self._article_of(page)
        finally:
            self._drawing_preview = False

    def _article_of(self, page: StandardPage) -> dict:
        chrome = self._chrome(page)
        own_versions = dict(chrome.stylesheet_versions)
        suffix = f"?v={components.esc(self.version)}"
        return {"markup": "\n".join(part for part in (self._breadcrumbs_html(page), self._main_html(page)) if part), "bodyClass": chrome.body_class,
                "stylesheets": [f"{chrome.asset_root}{sheet}" + (f"?v={components.esc(own_versions[sheet])}" if sheet in own_versions else suffix) for sheet in chrome.stylesheets]}

    def _without_notice_home_markdown(self, title: str, description: str, source_text: str, page: StandardPage, source: str = "") -> str:
        """The home twin: the home source with its page directives rendered as the page shows them (see :meth:`_page_twin`)."""
        return home_markdown(title, description, self._page_twin(source_text, source, page))

    def _dependencies(self, page_id: str = "item") -> tuple[str, ...]:
        """Which entries a page also depends on: ``*``, section names or ``@root``; empty for none.

        ``page_id`` is ``item``, ``home``, ``listing:<section>`` (``listing:flat`` for the flat listing), ``tags``,
        ``tag``, ``custom:<id>`` or ``not_found``. A hooks module's ``DEPENDS_ON`` is a list for all pages or a dict
        keyed by those ids (``"*"`` is the fallback key).
        """
        declared = self.hooks.depends_on
        if page_id == "reference_list":   # the files of a paged list read no Story unless the hooks module says so (DEPENDS_ON["reference_list"] or a plain list)
            declared = declared.get(page_id, ()) if isinstance(declared, dict) else (declared or ())
            declared = (declared,) if isinstance(declared, str) else tuple(declared)
            return tuple(dict.fromkeys((*declared, *self.standard.item_depends_on))) if declared else ()
        if isinstance(declared, dict):
            declared = declared.get(page_id, declared.get("*", ("*",)))
            declared = (declared,) if isinstance(declared, str) else tuple(declared)
        if declared is None:
            declared = ("*",) if self.hooks.sees_the_site else ()
        return tuple(dict.fromkeys((*declared, *self.standard.item_depends_on)))

    def _depends_on_entries(self) -> bool:
        return bool(self._dependencies())

    def _dependency_digest(self, entries: list[StandardEntry], page_id: str = "item") -> list:
        wanted = self._dependencies(page_id)
        if not wanted:
            return []
        selected = [
            entry for entry in entries
            if "*" in wanted or (entry.topic or "@root") in wanted
        ]
        return self._fingerprints(selected, full=True)

    def _page_inputs(self, site: SiteIndex):
        return self.hooks.page_inputs(self._hook_site(site)) if self.hooks.page_inputs is not None else None

    def _own_shared_inputs(self, site: SiteIndex) -> str:
        self._use_site(site)
        entries = self._entries(site) if self._depends_on_entries() else []
        inputs = self._page_inputs(site)
        return digest_of([self._shared(), self._dependency_digest(entries), self._authored_home(site), inputs, site.relations.digest_input(), *self._concept_index_inputs(site)])

    # ------------------------------------------------------------------ generated pages

    def _plan(self, site: SiteIndex) -> dict[str, tuple[str, Callable[[], bytes]]]:
        """``key -> (input digest, renderer)`` for every generated page; cached per site index."""
        self._use_site(site)
        full_items = self._full_site.items if self._full_site is not None else None   # the primary's plan also lists every edition's sitemap
        if self._plan_cache is not None and self._plan_cache[0] is site.items and self._plan_cache[2] is full_items and self._plan_cache[3] is self._view:   # an empty edition's items are one shared tuple: the language view is what tells its versions apart
            return self._plan_cache[1]
        entries = self._entries(site)
        listed = [entry for entry in entries if entry.listed]
        summaries = site.items
        plan: dict[str, tuple[str, Callable[[], bytes]]] = {}
        meta: dict[str, tuple[str, frozenset[str]]] = {}
        shared = self._shared()

        page_inputs = self._page_inputs(site)
        ranking = self._ranking_inputs(listed)

        def add(key: str, page_id: str, digest_input, build_page: Callable[[], StandardPage], markdown: bool = True, members=()) -> None:
            listed_ids = frozenset(entry.item_id for entry in members)
            meta[key] = (page_id, listed_ids)
            dependency = self._dependency_digest(entries, page_id)
            alternates = self._listing_alternates_digest(key)
            digest = digest_of([shared, key, digest_input, dependency, page_inputs, ranking, *([alternates] if alternates else [])])
            plan[key] = (digest, lambda: self._render(build_page()))
            twin = md_key(key) if markdown and self.standard.agents.markdown else None
            if twin:
                meta[twin] = (page_id, listed_ids)
                plan[twin] = (digest_of([digest, "markdown"]), lambda: self._markdown_for(build_page()).encode("utf-8"))

        # home (a language edition always has one; with no Story yet it says so and links to the primary language's home)
        if not self._authored_home(site) and not any(custom.path == "" for custom in self.standard.pages):
            home_placed = place(self._ranked(listed), "home", self._story_stars, self.standard.listings.prominence, self._day(), limit=self.standard.listings.home_count)
            home_entries = home_placed.entries
            home_blocks: tuple[HomeSectionBlock, ...] = ()
            home_digest: list = [self._fingerprints(home_entries), self._section_links(), *([home_placed.tiers] if home_placed.tiers else [])]
            if self.standard.sections_home:
                home_blocks = self._home_section_blocks(listed)
                home_entries = tuple(entry for block in home_blocks for entry in block.entries)
                home_placed = Placed()
                home_digest = [
                    self._fingerprints(home_entries), self._section_links(), [(block.section.name, block.href) for block in home_blocks], self.standard.home_page.per_section,
                    self.standard.home_page.home_lead, *[tiers for block in home_blocks if (tiers := tiers_of(block.lead, block.feature))],
                ]
            add(
                self.policy.key(HOME_PAGE_PATH),
                "home",
                home_digest,
                lambda: self._page(
                    "home",
                    PageHead(title=self.standard.identity.name, path=self.policy.path("/"), description=self.standard.identity.description, social_title=self.standard.seo.home_social_title),
                    site, entries=tuple(listed),
                    listing=ListingView("", self.standard.home_link_label, home_entries, tuple(listed), 1, 1, root=self.policy.root, lead=home_placed.lead, feature=home_placed.feature),
                    home_sections=home_blocks,
                ),
                members=home_entries,
            )

        # listings: one flat listing, or one per section that has something to list
        listing_groups = list(self._listing_groups(listed))
        for base, label, section_name, members in listing_groups:
            section_config = self.standard.section(section_name)
            index = section_config.index if section_config is not None else None
            for view in self._paginate(base, label, members, section_name, first_page=index.latest if index is not None else None, block="sectionFront" if index is not None else "listing"):
                key = self.policy.listing_key(base, view.page)
                if index is not None and view.page == 1:
                    add(
                        key,
                        f"listing:{section_name}",
                        self._section_index_inputs(section_config, view, entries, summaries, listing_groups),
                        self._section_index_builder(section_config, view, site, listed, listing_groups),
                        members=view.entries,
                    )
                    continue
                intro = self._intro(summaries, section_name) if view.page == 1 else None
                add(
                    key,
                    f"listing:{section_name or 'flat'}",
                    [self._fingerprints(view.entries), view.page, view.pages, len(view.featured), self._intro_fingerprint(intro), *self._tier_inputs(view)],
                    self._listing_builder("listing", view, site, listed, intro),
                    members=view.entries,
                )

        # collections: listings selected by tag or section, not by CMS section
        for collection in self.standard.collections:
            members = sorted_by(collection.select.select(entries), collection.sort, collection.ties)
            if collection.sort == "date":
                members = self._ranked(members)
            if not members and not collection.list_empty:
                continue
            drafts = tuple(sorted_by(collection.select.select(entries, drafts=True), collection.sort, collection.ties)) if collection.drafts else ()
            for view in self._paginate(collection.base, collection.label, members, None, collection=collection, drafts=drafts, block="listing" if collection.sort == "date" else None):
                add(
                    self.policy.listing_key(collection.base, view.page),
                    f"listing:{collection.id}",
                    [self._fingerprints(view.entries, full=True), view.page, view.pages, len(view.featured), self._fingerprints(view.drafts, full=True), *self._tier_inputs(view)],
                    self._listing_builder("listing", view, site, listed),
                    members=(*view.entries, *view.drafts),
                )

        # archives: one page per month (or year) that has entries
        for section_config in self.standard.sections:
            archive = section_config.archive
            if archive is None or not section_config.listing:
                continue
            members = [entry for entry in listed if entry.section and entry.section.name == section_config.name]
            for view in self._archive_views(section_config, members):
                add(
                    self.policy.listing_key(view.base),
                    f"archive:{section_config.name}",
                    [self._fingerprints(view.entries), list(view.archive_keys), view.group],
                    lambda view=view, section_config=section_config: self._page(
                        "archive",
                        PageHead(
                            title=f"{view.label}: {self._archive_label(view.group, section_config.archive.by)}",
                            path=self.policy.path(f"/{view.base}/"),
                            description=section_config.archive.description or section_config.description or self.standard.identity.description,
                        ),
                        site, entries=tuple(listed), listing=view,
                    ),
                    members=view.entries,
                )

        # tags
        tags = self._tag_map(self._tag_entries(listed))
        if self.standard.listings.tags and tags:
            add(
                self.policy.listing_key(self.policy.tag_base()),
                "tags",
                [sorted((tag, len(found)) for tag, found in tags.items())],
                lambda: self._tag_index_page(tags, site, listed),
            )
            for tag, found in tags.items():
                slug = slugify_tag(tag)
                if not slug:
                    continue
                for view in self._paginate(self.policy.tag_base(slug), tag, self._ranked(found), None, tag=tag, block="listing"):
                    key = self.policy.listing_key(view.base, view.page)
                    add(key, "tag", [self._fingerprints(view.entries), view.page, view.pages, *self._tier_inputs(view)], self._listing_builder("tag", view, site, listed), members=view.entries)

        # showcase (logo wall)
        wall = self.standard.showcase
        if wall is not None:
            sites = showcase_sites(summaries, wall)
            add(
                self.policy.listing_key(wall.path),
                "showcase",
                [[site.fingerprint() for site in sites]],
                lambda: self._page(
                    "showcase",
                    PageHead(title=wall.title, path=self.policy.path(f"/{wall.path}/"), description=wall.description or self.standard.identity.description),
                    site, entries=tuple(listed), showcase=tuple(sites),
                ),
            )

        # custom pages, and authored page files
        for custom in self.standard.pages:
            selected = [entry for entry in entries if "*" in custom.depends_on or (entry.topic and entry.topic in custom.depends_on)]
            authored = self._page_includes(custom.source, f"pages.{custom.id}") if custom.source else None
            digest_input = [self._fingerprints(selected, full=True) if self.hooks.page_body else []]
            if authored is not None:
                text, found = authored
                digest_input = [hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], includes.include_inputs(found, entries, self.standard, self._story_stars, self._as_of), self._showcase_inputs(summaries, found), *self._knowledge_inputs(found), *self._home_page_inputs(found)]
            path = self.policy.path(f"/{custom.path}/" if custom.path else "/")
            if authored is not None:
                self._add_list_files(plan, self._paged_lists_of(custom, authored[1]), shared, entries, listed, site, page_inputs)
            add(
                self.policy.listing_key(custom.path),
                f"custom:{custom.id}",
                digest_input,
                lambda custom=custom, path=path: self._custom_page(
                    custom, PageHead(title=custom.title, path=path, description=custom.description or self.standard.identity.description, noindex=custom.noindex, image=custom.image, image_alt=custom.image_alt, social_title=custom.social_title),
                    site, listed,
                ),
                markdown=not custom.noindex,
            )

        # public thread pages (homePage.forum)
        for page_key, thread, reference in self._public_threads():
            anchor_digest = hashlib.sha256(json.dumps(reference, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16] if reference else ""
            add(
                page_key,
                "thread",
                [self._home_page.thread_digest(thread["key"]), anchor_digest],
                lambda thread=thread, reference=reference: forum_pages.thread_page(self, site, listed, thread, reference, self._forum().thread_base),
            )

        if self._is_edition:   # a language edition has no plugin pages and no sitemap files (below); its 404 is its own, in its language, when its strings have the words
            words = self._interface_strings.get(self.standard.identity.language, {})
            if all(words.get(key) for key in NOT_FOUND_KEYS):
                add(
                    self.policy.key(NOT_FOUND_KEY), "not_found", [words[key] for key in NOT_FOUND_KEYS],
                    lambda: self._not_found_page(PageHead(title=words["notFound.title"], path=f"/{self.policy.root}{NOT_FOUND_KEY}", noindex=True), site, listed), markdown=False,
                )
            selection = feed_selection(entries, self.standard) if listed else []
            for key, body in (feed_files(selection, self.standard, self.environment, self._feed_guids(selection)) if listed else {}).items():
                plan[key] = (hashlib.sha256(body).hexdigest()[:16], lambda body=body: body)
            self._check_page_keys_are_not_id_addresses(plan)
            self._plan_cache = (site.items, plan, full_items, self._view)
            self._plan_meta = meta
            return plan

        # 404
        not_found = self.standard.not_found
        not_found_input: list = []
        if not_found.source:
            text, found = self._page_includes(not_found.source, "notFound")
            not_found_input = [hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], includes.include_inputs(found, entries, self.standard, self._story_stars, self._as_of), self._showcase_inputs(summaries, found), *self._knowledge_inputs(found), *self._home_page_inputs(found)]
        add(
            NOT_FOUND_KEY,
            "not_found",
            not_found_input,
            lambda: self._not_found_page(
                PageHead(title=not_found.title, path="/404.html", description=not_found.description, noindex=not_found.noindex), site, listed,
            ),
        )

        # the newsletter plugin's human pages: real static pages with the full chrome, never listed anywhere (docs/newsletter.md)
        if NEWSLETTER_PLUGIN in self._settings.plugins:
            identity = self.standard.identity
            paths = {name: self.policy.path(newsletter_pages.site_path(name)) for name in newsletter_pages.PAGE_NAMES}
            for name in newsletter_pages.PAGE_NAMES:
                body = newsletter_pages.fragment(name, site=identity.name, home=self.policy.path("/"), paths=paths)
                add(
                    self.policy.key(newsletter_pages.site_key(name)),
                    f"newsletter:{name}",
                    [body],
                    lambda name=name, body=body: self._page(
                        "newsletter_page", newsletter_pages.head(name, paths[name], identity.description), site, entries=tuple(listed), fragment=body,
                    ),
                    markdown=False,
                )

        # the notifications plugin's reader pages: real static pages with the full chrome, never listed anywhere (docs/notifications.md)
        if NOTIFICATIONS_PLUGIN in self._settings.plugins:
            identity = self.standard.identity
            paths = {name: self.policy.path(notifications_pages.site_path(name)) for name in notifications_pages.PAGE_NAMES}
            for name in notifications_pages.PAGE_NAMES:
                body = notifications_pages.fragment(name, site=identity.name, home=self.policy.path("/"), paths=paths)
                add(
                    self.policy.key(notifications_pages.site_key(name)),
                    f"notifications:{name}",
                    [body],
                    lambda name=name, body=body: self._page(
                        "notifications_page", notifications_pages.head(name, paths[name], identity.description), site, entries=tuple(listed), fragment=body,
                    ),
                    markdown=False,
                )

        # the alexa plugin's privacy and terms pages: real static pages with the full chrome, linked from the skill manifest
        if ALEXA_PLUGIN in self._settings.plugins:
            identity = self.standard.identity
            paths = {name: self.policy.path(alexa_pages.site_path(name)) for name in alexa_pages.PAGE_NAMES}
            family = self.standard.footer_family
            for name in alexa_pages.PAGE_NAMES:
                body = alexa_pages.fragment(name, site=identity.name, home=self.policy.path("/"), paths=paths, contact_url=family.contact_url if family is not None else "")
                add(
                    self.policy.key(alexa_pages.site_key(name)),
                    f"alexa:{name}",
                    [body],
                    lambda name=name, body=body: self._page(
                        "plugin_page", alexa_pages.head(name, paths[name], identity.description), site, entries=tuple(listed), fragment=body,
                    ),
                    markdown=False,
                )

        # sitemap, feeds
        sitemap = sitemap_files(self.standard.sitemap_style, self.environment, self._sitemap_urls(site, entries, listed, plan), lastmod=self.standard.sitemap_lastmod, root=self.policy.root,
                                languages=self._edition_sitemaps())
        selection = feed_selection(entries, self.standard)
        for key, body in {**sitemap, **feed_files(selection, self.standard, self.environment, self._feed_guids(selection))}.items():
            plan[key] = (hashlib.sha256(body).hexdigest()[:16], lambda body=body: body)
        self._add_llms_files(plan, site, entries, listed)
        self._check_page_keys_are_not_id_addresses(plan)
        self._plan_cache = (site.items, plan, full_items, self._view)
        self._plan_meta = meta
        return plan

    # ------------------------------------------------------------------ which pages list what (the page-refresh operations)

    INDEX_PAGE_IDS = ("home", "listing:", "archive:", "tags", "tag")

    def _own_index_page_keys(self, site: SiteIndex) -> list[str]:
        """The keys of the home page, every list page and every section page (and their Markdown twins), read from the plan the site is projected with.

        Covers paging, archives and tag pages. An authored home (a Story or page file) is not in the plan, so its key is added."""
        self._plan(site)
        keys = {key for key, (page_id, _members) in self._plan_meta.items() if page_id == "home" or page_id.startswith(self.INDEX_PAGE_IDS[1:])}
        return self._with_home(sorted(keys), site)

    def _own_listing_keys_of(self, site: SiteIndex, item_id: str) -> list[str]:
        """The keys of the index pages that list this item: the home page, and every list, section, archive and tag page (twins included) that shows it."""
        self._plan(site)
        keys = {key for key, (page_id, members) in self._plan_meta.items() if item_id in members and page_id != "not_found"}
        return self._with_home(sorted(keys), site)

    def _with_home(self, keys: list[str], site: SiteIndex) -> list[str]:
        home = self._with_markdown((self.policy.key(HOME_PAGE_PATH),), noindex=False)
        return sorted({*keys, *home})

    # ------------------------------------------------------------------ agent-readable files

    def _llms_groups(self, listed: list[StandardEntry], entries: list[StandardEntry]) -> list[tuple[str, list[StandardEntry]]]:
        limit = self.standard.agents.llms_max_links
        visible = [entry for entry in listed if (entry.key or entry.link) and not entry.noindex]
        if self.standard.sectioned:
            groups = [
                (section.label, [entry for entry in visible if entry.section and entry.section.name == section.name][:limit])
                for section in self.standard.sections
            ]
        else:
            groups = [("Articles", visible[:limit])]
        pages = [entry for entry in entries if not entry.listed and not entry.below_floor and entry.key and not entry.noindex]
        pages += [
            SimpleNamespace(title=custom.title, key=self.policy.listing_key(custom.path), link=None, summary_text=custom.description or "", date="")
            for custom in self._authored_pages()
        ]
        pages += [
            SimpleNamespace(title=title, key=None, link=(self.environment.origin or "") + path, summary_text="", date="")
            for title, path, _text in self._static_twin_documents()
        ]
        threads = [
            SimpleNamespace(title=str(thread.get("title") or "Conversation"), key=page_key, link=None, summary_text="", date="")
            for page_key, thread, _reference in self._public_threads()
        ]
        return [*groups, ("Pages", pages[:limit]), *([("Conversations", threads[:limit])] if threads else [])]

    def _add_list_files(self, plan, found_lists, shared: str, entries, listed, site: SiteIndex, page_inputs) -> None:
        """Two files per chunk of each paged list, both from one render of the chunk's page (so the site's hooks draw the cards of both).

        A chunk's digest is its own Reference records, its neighbours' names and the build: inserting a Reference rewrites the chunk it lands in, and the
        neighbour whose link changes, and nothing else (``home_page/chunks.py``). Neither file reads a Story unless the hooks module asks (``reference_list`` in ``DEPENDS_ON``)."""
        dependency = self._dependency_digest(entries, "reference_list")
        token = self._home_page_stylesheet_token()
        for paged in found_lists:
            rendered: dict[int, tuple[bytes, bytes]] = {}

            def render(index: int, paged=paged, rendered=rendered) -> tuple[bytes, bytes]:
                if index not in rendered:
                    chunk = paged.chunks[index]
                    with site_hosts(self._own_hosts()):
                        fragment = home_page_lists.chunk_page_fragment(paged, index, home_page_lists.chunk_items(paged, chunk, self.policy.path))
                    head = PageHead(
                        title=f"{paged.page_title}: more References", path=paged.address.page_href(chunk.name),
                        description=f"References that follow the first page of {paged.page_title}.",
                    )
                    page = self._page("reference_list", head, site, entries=tuple(listed), fragment=fragment)
                    page.ledger.home_page_used = True
                    html_text, cards = home_page_lists.cut_cards(self._render(page).decode("utf-8"))
                    rendered[index] = (html_text.encode("utf-8"), home_page_lists.data_file(paged, index, cards))
                return rendered[index]

            for index, chunk in enumerate(paged.chunks):
                base = paged.address.page_base(chunk.name)
                digest = digest_of([shared, base, home_page_lists.chunk_signature(paged, index), dependency, page_inputs, token])
                page_key = self.policy.listing_key(base)
                plan[page_key] = (digest, lambda index=index, render=render: render(index)[0])
                twin = md_key(page_key) if self.standard.agents.markdown else None
                if twin:
                    plan[twin] = (digest_of([digest, "markdown"]), lambda index=index, paged=paged: self._chunk_markdown(paged, index).encode("utf-8"))
                plan[self.policy.key(paged.address.data_key(chunk.name))] = (digest_of([digest, "data"]), lambda index=index, render=render: render(index)[1])

    def _without_notice_chunk_markdown(self, paged: home_page_lists.PagedList, index: int) -> str:
        """The twin of a chunk's page: its title and canonical address, then the Reference list with the links back and on."""
        facts = SimpleNamespace(title=f"{paged.page_title}: more References", authors=(), author_details=(), date="", updated="", summary_text="")
        return item_markdown(facts, home_page_blocks.render_chunk_markdown(paged, index, self._twin_url), self.head.absolute(paged.address.page_href(paged.chunks[index].name)))

    def _authored_pages(self) -> list[CustomPage]:
        """The ``pages`` entries written as a file (``source``) that have a Markdown twin: not ``noindex``."""
        return [custom for custom in self.standard.pages if custom.source and not custom.noindex]

    def _without_notice_authored_markdown(self, custom: CustomPage, page: StandardPage) -> str:
        """The twin of an authored page: its title, description and canonical URL, then what the page file shows (see :meth:`_page_twin`)."""
        path = self.policy.path(f"/{custom.path}/" if custom.path else "/")
        facts = SimpleNamespace(title=custom.title, authors=(), author_details=(), date="", updated="", summary_text=custom.description or "")
        return item_markdown(facts, self._page_twin(self._page_text(custom.source, f"pages.{custom.id}"), custom.source, page), self.head.absolute(path))

    def _authored_twin_page(self, custom: CustomPage, site: SiteIndex, listed) -> StandardPage:
        """The page an authored page's include data is read from when the twin is written without rendering the page (``llms-full.txt``)."""
        path = self.policy.path(f"/{custom.path}/" if custom.path else "/")
        head = PageHead(title=custom.title, path=path, description=custom.description or self.standard.identity.description)
        return self._page("custom", head, site, entries=tuple(listed), custom_id=custom.id)

    def _twin_url(self, path: str) -> str:
        return (self.environment.origin or "") + path

    def _page_twin(self, text: str, source: str, page: StandardPage) -> str:
        """The Markdown of a page file: ``::band`` and ``::column`` dropped, a button as a link, an island as its summary, and every ``::include``
        as the list of titles and links it places. The includes read the same data, in the same order, as the page does."""
        ledger = PageLedger()
        return page_twin.render(text, dict(self.standard.values), source, lambda attributes: self._include_markdown(attributes, page, source, ledger), self._twin_url)

    def _include_markdown(self, attributes: dict, page: StandardPage, source: str, ledger: PageLedger) -> str:
        kind = includes.check(attributes, self.standard, source)
        if kind == "listing":
            return "\n".join(entry_line(entry, self.environment.origin) for entry in includes.listing_entries(attributes, list(page.entries), self.standard, self._story_stars, self._as_of, ledger))
        if kind == "top":
            lead, *posts = [self._include_markdown(listing, page, source, ledger) for listing in front_layout.top_listings(attributes)]
            side = page_twin.markup_markdown(self._top_side(attributes, page, source), self._twin_url)
            return "\n\n".join(part for part in (lead, side, *posts) if part)
        if kind == "showcase":
            wall = self.standard.showcase
            sites = showcase_sites(page.summaries, wall) if wall is not None else []
            return "\n".join(f"- [{site.name}]({site.url})" + (f": {site.description}" if site.description else "") for site in sites)
        if kind == "form":
            return ""
        if kind == "references":
            labels = {section.name: section.label for section in self.standard.sections}
            return home_page_blocks.render_markdown(
                attributes, self._home_page.references(), ledger, self.standard.home_page, labels, self._twin_url,
                paged_list=self._paged_list_for_include(attributes, page, source), as_of=self._as_of,
            )
        if kind == "threads":
            return home_page_blocks.render_threads_markdown(
                attributes, self._home_page.threads(), ledger, self.standard.home_page,
                (lambda key: self._twin_url(self._thread_href(key))) if self._forum() is not None else None,
                {section.name: section.label for section in self.standard.sections},
            )
        return page_twin.markup_markdown(self._include(attributes, page, source), self._twin_url)

    def _static_twin_documents(self) -> list[tuple[str, str, str]]:
        """``(title, twin path, text)`` for each ``sitemap.extra`` route whose Markdown twin the site publishes by hand (``static.copy``)."""
        found = []
        for route in self.standard.sitemap_extra:
            key = static_twin_key(route)
            relative = self.policy.relative_key(key) if key is not None else None
            if relative is None or relative not in self._passthrough or relative not in self._static_files:
                continue
            text = self._static_files[relative].decode("utf-8")
            heading = re.search(r"^# (.+)$", text, re.M)
            found.append((heading.group(1).strip() if heading else route, "/" + key, text))
        return found

    def _llms_full_entries(self, entries: list[StandardEntry]) -> list[StandardEntry]:
        return [entry for entry in entries if entry.key and not entry.noindex and not entry.below_floor]

    def _add_llms_files(self, plan, site: SiteIndex, entries, listed) -> None:
        agents = self.standard.agents
        if not agents.markdown or self.environment.guarded:
            return
        origin = self.environment.origin
        full_entries = self._llms_full_entries(entries)
        static_documents = self._static_twin_documents()
        authored_pages = self._authored_pages()
        full_enabled = agents.llms_full and 0 < len(full_entries) + len(authored_pages) + len(static_documents) <= agents.llms_full_max_items
        authored = [self._authored_markdown(custom, self._authored_twin_page(custom, site, listed)) for custom in authored_pages] if full_enabled else []
        if agents.llms_txt:
            optional = []
            if self.standard.section_fronts:
                optional.extend(self._section_front_links(listed))
            if "rss" in self.standard.feeds.formats:
                optional.append(("RSS feed", self.policy.path(self.standard.feeds.rss_path)))
            if "atom" in self.standard.feeds.formats:
                optional.append(("Atom feed", self.policy.path(self.standard.feeds.atom_path)))
            optional.append(("Sitemap", self.policy.path("sitemap-index.xml" if self.standard.sitemap_style == "index" else "sitemap.xml")))
            if full_enabled:
                optional.append(("Full content of this site in one file", self.policy.path(LLMS_FULL_KEY)))
            body = self._noticed(llms_txt(self.standard.identity, self._llms_groups(listed, entries), optional, origin)).encode("utf-8")
            plan[self.policy.key(LLMS_KEY)] = (hashlib.sha256(body).hexdigest()[:16], lambda body=body: body)
        if full_enabled:
            identity = self.standard.identity
            versions = [[entry.item_id, entry.summary.version_number] for entry in full_entries]
            digest = digest_of([self._shared_fingerprint, versions, agents.llms_full_max_bytes, authored, [text for _title, _path, text in static_documents]])

            def render() -> bytes:
                documents = (
                    self._item_twin(entry, site.load_item(entry.item_id).source_text, entry.canonical or self.head.absolute(entry.url), site)
                    for entry in full_entries
                )
                return llms_full_txt(identity, itertools.chain(documents, authored, (text for _title, _path, text in static_documents)), agents.llms_full_max_bytes).encode("utf-8")

            plan[self.policy.key(LLMS_FULL_KEY)] = (digest, render)

    def _without_notice_markdown_for(self, page: StandardPage) -> str:
        identity = self.standard.identity
        origin = self.environment.origin
        description = page.description or identity.description
        view = page.listing
        if page.kind == "home" and self.standard.sections_home:
            blocks_for_twin = [(block.section.label, md_path(self.policy.listing_key(block.section.base)), block.entries) for block in page.home_sections]
            return sections_home_markdown(identity.name, description, blocks_for_twin, origin)
        if page.kind == "home" and view is not None:
            return listing_markdown(identity.name, description, view.entries, origin)
        if page.kind == "listing" and page.section_index is not None:
            return self._section_index_markdown(page)
        if page.kind in ("listing", "tag", "archive") and view is not None:
            title = page.title
            return listing_markdown(
                title, description, view.entries, origin, page=view.page, pages=view.pages,
                page_md=lambda number: md_path(self.policy.listing_key(view.base, number)),
            )
        if page.kind == "tags":
            entries = [f"- [{tag}]({(origin or '') + md_path(self.policy.listing_key(self.policy.tag_base(slugify_tag(tag))))}) ({len(found)})" for tag, found in page.tags.items()]
            return "\n".join([f"# {page.title}", "", *entries]).rstrip() + "\n"
        if page.kind == "showcase":
            wall = [
                f"- [{site.name}]({site.url})" + (f" ({site.kind})" if site.kind else "") + (f": {site.description}" if site.description else "")
                for site in page.showcase
            ]
            return "\n".join([f"# {page.title}", "", *([f"> {description}", ""] if description else []), *wall]).rstrip() + "\n"
        if page.kind == "thread" and page.thread is not None:
            anchor_line = forum_pages.anchor_markdown_line(page.thread.get("anchor") or {}, self.head.absolute)
            return forum_pages.thread_markdown(page.thread, self.head.absolute(page.path), anchor_line)
        custom = next((c for c in self.standard.pages if c.id == page.custom_id and c.source), None) if page.kind == "custom" else None
        if custom is not None:
            return self._authored_markdown(custom, page)
        return "\n".join([f"# {page.title}", "", *([f"> {description}", ""] if description else [])]).rstrip() + "\n"

    def _section_index_markdown(self, page: StandardPage) -> str:
        fronts = page.section_index
        section, view = fronts.section, page.listing
        origin = self.environment.origin
        if section.index.source:
            facts = SimpleNamespace(title=page.title, authors=(), author_details=(), date="", updated="", summary_text=page.description or "")
            return item_markdown(facts, self._page_twin(self._page_text(section.index.source, f"{section.where}.index"), section.index.source, page), self.head.absolute(page.path))
        references = ""
        if section.index.references:
            labels = {configured.name: configured.label for configured in self.standard.sections}
            references = home_page_blocks.render_markdown(
                {**self._reference_attributes(section), "heading": "References"}, self._home_page.references(), PageLedger(), self.standard.home_page, labels, self._twin_url,
            )
        return section_index_markdown(
            page.title, page.description or self.standard.identity.description, view.entries, origin, references=references,
            page=view.page, pages=view.pages, page_md=lambda number: md_path(self.policy.listing_key(view.base, number)),
        )

    def _section_front_links(self, listed: list[StandardEntry]) -> list[tuple[str, str]]:
        """``llms.txt`` links to the Markdown twins of the section front pages that exist."""
        links = []
        if self.standard.sections_home and not any(custom.path == "" for custom in self.standard.pages):
            links.append(("Home of sections", md_path(self.policy.key(HOME_PAGE_PATH))))
        for base, label, name, _members in self._listing_groups(listed):
            section = self.standard.section(name)
            if section is not None and section.index is not None:
                links.append((f"{label} front page", md_path(self.policy.listing_key(base))))
        return links

    def _section_links(self) -> list:
        return [(section.label, section.base) for section in self.standard.sections if section.listing and section.listing_page]

    def _kept_empty(self, base: str, section: str | None) -> bool:
        """True where a language edition keeps a listing that has no Story yet: the primary language has that listing (docs/multilingual-serving.md). A listing
        the primary language does not have (nothing published in it, so no page) has no counterpart to say so, and is not kept."""
        owner = self._primary_edition
        if owner is None or owner._full_site is None:
            return False
        own = owner._own_site(owner._full_site, owner._serving.primary)
        listed = [entry for entry in owner._entries(own) if entry.listed]
        return self._canonical_base(base, section) in {found for found, _label, _section, _members in owner._listing_groups(listed)}

    def _listing_groups(self, listed: list[StandardEntry]):
        if not self.standard.sectioned:
            if listed or self._kept_empty(self.standard.listings.flat_path, None):
                yield self.standard.listings.flat_path, "Archive", None, self._ranked(listed)
            return
        for section in self.standard.sections:
            if not section.listing or not section.listing_page:
                continue
            members = [entry for entry in listed if entry.section and entry.section.name == section.name]
            members = sorted(members, key=order_of) if section.sort == "order" else self._ranked(members)
            if members or section.list_empty or self._kept_empty(section.base, section.name):
                yield section.base, section.label, section.name, members

    def _paginate(
        self, base: str, label: str, members: list[StandardEntry], section: str | None, *, tag: str | None = None, collection: CollectionConfig | None = None, drafts=(),
        first_page: int | None = None, block: str | None = None,
    ):
        """The pages of a listing. ``block`` (``sectionFront`` or ``listing``) asks for prominence: the featured Stories of all ``members`` go on page 1 (``ListingView.lead``
        and ``.feature``) and nowhere else, and the pages are cut from the rest, so no Story shows twice. A listing where nothing is featured is paged as it always was."""
        settings = self.standard.listings
        configured = self.standard.section(section)
        placed = None
        if block is not None and not (configured is not None and (configured.group_by or configured.sort == "order")):
            found = self._featured_in(members, block)
            placed = None if found.plain else found
        size = configured.page_size if configured is not None and configured.page_size else settings.page_size
        featured_count = settings.featured_count
        if collection is not None:
            size = collection.page_size or size
            featured_count = collection.featured_count if collection.featured_count is not None else featured_count
        if tag is not None and settings.tag_page_size is not None:
            size, featured_count = settings.tag_page_size or max(len(members), 1), 0
        first = featured_count + size
        if first_page is not None:
            first = first_page
            featured_count = min(featured_count, first)
        paged = members
        if placed is not None:
            taken = {id(entry) for entry in (*placed.lead, *placed.feature)}
            paged = [entry for entry in members if id(entry) not in taken]
            featured_count = 0   # the featured slot of the page is the newspaper front
            briefs = brief_cap(self.standard.listings.prominence, block)
            if briefs is not None:
                first = min(first, briefs)   # page 1 is the front: its side column's candidates; page 2 starts with the next Story, so none is skipped
        remaining = max(0, len(paged) - first)
        pages = 1 + math.ceil(remaining / size)
        for number in range(1, pages + 1):
            if number == 1:
                shown = paged[:first]
                if placed is not None:
                    keep = {id(entry) for entry in (*shown, *placed.lead, *placed.feature)}
                    shown = [entry for entry in members if id(entry) in keep]
                featured = tuple(shown[:featured_count])
            else:
                start = first + (number - 2) * size
                shown = paged[start : start + size]
                featured = ()
            by = configured.group_by if configured is not None else None
            groups = tuple(group_entries(shown, by)) if by else ()
            yield ListingView(
                base, label, tuple(shown), tuple(members), number, pages, featured, section, tag, groups,
                collection=collection.id if collection is not None else None, drafts=tuple(drafts) if number == 1 else (),
                root=self.policy.root, lead=placed.lead if placed is not None and number == 1 else (), feature=placed.feature if placed is not None and number == 1 else (),
            )

    @staticmethod
    def _archive_label(key: str, by: str) -> str:
        return group_label(key, "month") if by == "month" else key

    def _archive_views(self, section: "SectionConfig", members: list[StandardEntry]):
        archive = section.archive
        width = 7 if archive.by == "month" else 4
        keys = sorted({entry.date[:width] for entry in members if len(entry.date) >= width}, reverse=True)
        for key in keys:
            found = tuple(entry for entry in members if entry.date[:width] == key)
            by = section.group_by
            groups = tuple(group_entries(found, by)) if by else ()
            yield ListingView(
                f"{section.base}/{archive.base}/{key}", section.label, found, tuple(members), 1, 1, (), section.name, None,
                groups, key, tuple(keys), root=self.policy.root,
            )

    def _tag_entries(self, listed: list[StandardEntry]) -> list[StandardEntry]:
        """The entries the tag pages and the tag index cover: every listed entry unless ``listings.tagSelect`` narrows it."""
        select = self.standard.listings.tag_select
        return select.select(listed) if (select.sections or select.tags or select.all_tags or select.not_tags or select.types or select.not_types) else listed

    def _tag_map(self, listed: list[StandardEntry]) -> dict[str, list[StandardEntry]]:
        merged: dict[str, tuple[str, list[StandardEntry]]] = {}
        for entry in listed:
            for tag in entry.tags:
                slug = slugify_tag(tag)
                if not slug:
                    continue
                label, found = merged.setdefault(slug, (tag, []))
                found.append(entry)
        return {label: found for label, found in sorted(merged.values(), key=lambda pair: slugify_tag(pair[0]))}

    def _intro(self, summaries, section_name: str | None) -> ItemSummary | None:
        """The authored ``index`` item of a declared section: its body is shown above that section's listing."""
        if section_name is None:
            return None
        for summary in summaries:
            group = self.standard.section(summary.section)
            if group is not None and group.name == section_name and summary.slug == "index" and not PurePosixPath(summary.output_path).name.startswith(("_", ".")):
                return summary
        return None

    @staticmethod
    def _intro_fingerprint(intro: ItemSummary | None) -> list:
        return [] if intro is None else [intro.item_id, intro.version_number, intro.front_matter]

    def _listing_builder(self, kind: str, view: ListingView, site: SiteIndex, listed: list[StandardEntry], intro: ItemSummary | None = None):
        def build() -> StandardPage:
            suffix = self.standard.listings.page_suffix.format(page=view.page) if view.page > 1 else ""
            title = (self.standard.listings.tag_title.format(tag=view.label) if kind == "tag" else view.label) + suffix
            configured = self.standard.section(view.section)
            collection = self.standard.collection(view.collection)
            description = (collection.description if collection is not None else configured.description if configured is not None else "") or self.standard.identity.description
            fragment = ""
            if intro is not None:
                try:
                    fragment = self._fragment(site.load_item(intro.item_id).source_text, view.url_for_page(view.page).count("/") - 1, intro.output_path)
                except content_error_types() as error:
                    if self._unrenderable is None:
                        raise
                    # The Story that introduces this listing cannot be rendered: the listing is written without its introduction, and the Story is reported.
                    if all(found["itemId"] != intro.item_id for found in self._unrenderable):
                        self._unrenderable.append({"itemId": intro.item_id, "slug": intro.slug, "error": f"{type(error).__name__}: {error}"[:500]})
                    fragment = ""
                title = entry_title(intro)
                description = clipped(first_text(intro.front_matter, self.standard.summary_fields or SUMMARY_FIELDS), 300) or lede_of(fragment) or description
            head = PageHead(title=title, path=view.url_for_page(view.page), description=description)
            return self._page(kind, head, site, entries=tuple(listed), listing=view, fragment=fragment)

        return build

    def _home_section_blocks(self, listed: list[StandardEntry]) -> tuple[HomeSectionBlock, ...]:
        """One block per section that has a listing page, in ``urls.sections`` order or the order ``homePage.homeSections`` gives."""
        settings = self.standard.home_page
        members_of = {name: members for _base, _label, name, members in self._listing_groups(listed) if name}
        order = settings.home_sections or tuple(section.name for section in self.standard.sections)
        found = []
        for name in order:
            if name not in members_of:
                continue
            section = self.standard.section(name)
            placed = place(members_of[name], "group", self._story_stars, self.standard.listings.prominence, self._day(), limit=settings.per_section) if section.sort != "order" else Placed(entries=tuple(members_of[name][: settings.per_section]))
            found.append(HomeSectionBlock(section, self.policy.path(f"/{section.base}/"), placed.entries, placed.lead, placed.feature))
        return tuple(found)

    def _section_tabs(self, listing_groups, current: str) -> tuple[SectionTab, ...]:
        return tuple(SectionTab(label, self.policy.path(f"/{base}/"), name == current) for base, label, name, _members in listing_groups if name)

    @staticmethod
    def _tier_inputs(view: ListingView) -> list:
        """The featured Stories of a page, for its digest: a rating that moves a Story into or out of a slot, or a dwell window that ends, changes the page even when the order does
        not. Empty for a page where nothing is featured, so that page keeps the digest it had."""
        tiers = tiers_of(view.lead, view.feature)
        return [tiers] if tiers else []

    def _section_index_inputs(self, section: SectionConfig, view: ListingView, entries, summaries, listing_groups) -> list:
        index = section.index
        inputs: list = [
            self._fingerprints(view.entries), view.pages, len(view.featured), dataclasses.asdict(index),
            [(base, label) for base, label, name, _members in listing_groups if name],
            *self._tier_inputs(view),
        ]
        if index.references:
            inputs.append(["references", self._placed_references([{**self._reference_attributes(section), "heading": "References"}], as_of=None)])
            inputs.append(self._home_page_stylesheet_token())
        if index.source:
            text, found = self._page_includes(index.source, f"{section.where}.index")
            inputs.append([hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], includes.include_inputs(found, entries, self.standard, self._story_stars, self._as_of), self._showcase_inputs(summaries, found), *self._knowledge_inputs(found), *self._home_page_inputs(found)])
        return inputs

    def _reference_attributes(self, section: SectionConfig) -> dict:
        count = section.index.references_count or self.standard.home_page.references.default_count
        return {"kind": "references", "select": section.index.references, "count": str(count), "section": section.name}

    def _section_index_builder(self, section: SectionConfig, view: ListingView, site: SiteIndex, listed: list[StandardEntry], listing_groups):
        def build() -> StandardPage:
            index = section.index
            head = PageHead(title=view.label, path=view.url_for_page(1), description=section.description or self.standard.identity.description)
            page = self._page("listing", head, site, entries=tuple(listed), listing=view)
            owner = f"{section.where}.index"
            lead = view.entries[0] if index.lead and view.entries and not (view.lead or view.feature) else None
            latest = view.entries[1:] if lead is not None else view.entries
            references_html = ""
            if index.references and index.source is None:
                labels = {configured.name: configured.label for configured in self.standard.sections}
                references_html = home_page_blocks.render(
                    {**self._reference_attributes(section), "heading": "References"}, self._home_page.references(), page.ledger, self.standard.home_page, labels,
                )
            fronts = SectionIndexView(section, view, self._section_tabs(listing_groups, section.name), lead, tuple(latest), references_html, index.references)
            fragment = self._authored_fragment(index.source, owner, self.policy.listing_key(view.base), page) if index.source else ""
            return dataclasses.replace(page, section_index=fronts, fragment=fragment)

        return build

    def _tag_index_page(self, tags, site, listed) -> StandardPage:
        head = PageHead(title="Tags", path=self.policy.path(f"/{self.policy.tag_base()}/"), description=self.standard.identity.description)
        return self._page("tags", head, site, entries=tuple(listed), tags=tags)

    def _sitemap_urls(self, site, entries, listed, plan) -> list[SitemapUrl]:
        newest = max((entry.updated for entry in entries), default="")
        urls = [SitemapUrl(self.policy.path("/"), newest)] if listed or not self._is_edition else []   # an edition's page with nothing in it is noindex
        for entry in entries:
            if entry.in_sitemap:
                urls.append(SitemapUrl(entry.url, entry.updated))
        groups = list(self._listing_groups(listed))
        for base, _label, _section, members in groups:
            if not members and self._is_edition:
                continue
            urls.append(SitemapUrl(self.policy.path(f"/{base}/"), max((entry.updated for entry in members), default="")))
        for collection in self.standard.collections:
            if not collection.sitemap:
                continue
            members = collection.select.select(entries)
            if not members and not collection.list_empty:
                continue
            updated = max((entry.updated for entry in members), default="")
            for view in self._paginate(collection.base, collection.label, sorted_by(members, collection.sort, collection.ties), None, collection=collection, block="listing" if collection.sort == "date" else None):
                if view.page == 1 or collection.sitemap_pages:
                    urls.append(SitemapUrl(view.url_for_page(view.page), updated))
        for section_config in self.standard.sections:
            if section_config.archive is not None and section_config.listing and section_config.sitemap:
                members = [entry for entry in listed if entry.section and entry.section.name == section_config.name]
                for view in self._archive_views(section_config, members):
                    urls.append(SitemapUrl(self.policy.path(f"/{view.base}/"), max(entry.updated for entry in view.entries)))
        if self.standard.sitemap_tags and self.standard.listings.tags:
            tags = self._tag_map(self._tag_entries(listed))
            if tags:
                urls.append(SitemapUrl(self.policy.path(f"/{self.policy.tag_base()}/"), ""))
                urls.extend(SitemapUrl(self.policy.path(f"/{self.policy.tag_base(slugify_tag(tag))}/"), max(entry.updated for entry in found)) for tag, found in tags.items() if slugify_tag(tag))
        if self.standard.showcase is not None:
            urls.append(SitemapUrl(self.policy.path(f"/{self.standard.showcase.path}/"), ""))
        for custom in self.standard.pages:
            if custom.sitemap and not custom.noindex:
                urls.append(SitemapUrl(self.policy.path(f"/{custom.path}/" if custom.path else "/"), ""))
        for _page_key, thread, _reference in self._public_threads():
            urls.append(SitemapUrl(self.policy.path(forum_pages.thread_site_path(self._forum().thread_base, thread["key"])), ""))
        urls.extend(SitemapUrl(path, "") for path in self.standard.sitemap_extra)
        unique = {}
        for url in urls:
            unique.setdefault(url.path, url)
        return list(unique.values())

    def _own_listing_inputs(self, site: SiteIndex) -> dict[str, str]:
        inputs = {key: digest for key, (digest, _render) in self._plan(site).items()}
        inputs.update(self._public_data_inputs(site))
        return inputs

    def _own_listing_pages(self, site: SiteIndex, keys: Collection[str] | None = None) -> dict[str, bytes]:
        pages = {key: render() for key, (_digest, render) in self._plan(site).items() if keys is None or key in keys}
        pages.update(self._public_data_pages(site, keys))
        return pages

    def _public_data_entries(self, site: SiteIndex):
        settings = self._settings.public_data
        if settings is None:
            return []
        return [
            self._public_entry(entry, settings)
            for entry in self._entries(site)
            if entry.listed and entry.key and not entry.noindex and not hidden_from_public_data(entry.summary)
        ]

    def _public_entry(self, entry: StandardEntry, settings):
        found = entry_for(entry.summary, entry.key, settings, date=entry.date, image=self.head.og_image(entry.image, default_fallback=False), publication=self.standard.feeds.title)
        return dataclasses.replace(found, url=entry.url) if self.id_addresses and entry.url else found   # a Story at its id address is named with its slug

    def _public_data_inputs(self, site):
        settings = self._settings.public_data
        if settings is None:
            return {}
        return {self.policy.key(key): digest for key, digest in public_data_inputs(self._public_data_entries(site), settings).items()}

    def _public_data_pages(self, site, keys):
        settings = self._settings.public_data
        if settings is None:
            return {}
        files = {self.policy.key(key): body for key, body in public_data_files(self._public_data_entries(site), settings).items()}
        return files if keys is None else {key: body for key, body in files.items() if key in keys}

    # ------------------------------------------------------------------ ownership, static files

    def _own_owns_page_key(self, key: str) -> bool:
        if key.startswith(self.history_root) and is_history_payload(key):
            return True
        if key == NOT_FOUND_KEY or key == self.policy.key(LEGACY_NEWSLETTER_SHELL_KEY):
            return True   # the legacy shell (before the newsletter pages were projected) is owned only so the reconcile removes it
        relative = self.policy.relative_key(key)
        if relative is None or relative in self._passthrough:
            return False
        key = relative
        if key == HOME_PAGE_PATH or key in SITEMAP_KEYS or key in (self.standard.feeds.rss_path, self.standard.feeds.atom_path):
            return True
        if key in (LLMS_KEY, LLMS_FULL_KEY) or (key.endswith(".md") and not key.startswith(("css/", "assets/", "_"))):
            return True
        forum = self._forum()
        if forum is not None and key.startswith(f"{forum.thread_base}/") and key.endswith((".html", ".md")):
            return True    # a thread page, and its twin, goes when the thread stops being public
        if key.startswith(DATA_PREFIX):
            return False   # the knowledge snapshot belongs to `papyrus knowledge snapshot write`; reconcile leaves it alone
        if owns_public_data_key(key):
            return True
        if key.startswith(f"{home_page_lists.LIST_DIRECTORY}/") and key.endswith(".json"):
            return True    # the data files of paged Reference lists go when their chunk does (the pages are .html and owned below)
        return key.endswith(".html") and not key.startswith(("css/", "assets/", "_"))

    @cached_property
    def _spime_stylesheet(self) -> tuple[bytes, str]:
        body = (ASSET_DIRECTORY / "papyrus-spime.css").read_bytes()
        return body, hashlib.sha256(body).hexdigest()[:16]

    @cached_property
    def _spime_script(self) -> tuple[bytes, str]:
        body = (ASSET_DIRECTORY / "papyrus-spime.js").read_bytes()
        return body, hashlib.sha256(body).hexdigest()[:16]

    def item_assets(self, pages: Mapping[str, bytes]) -> dict[str, bytes]:
        """Install the assets an article references, including the crawler rules for its history."""
        assets = {}
        href = f'<link rel="stylesheet" href="{components.esc(self.policy.asset_path(spimes.STYLESHEET))}?v='.encode()
        if any(href in body for key, body in pages.items() if key.endswith(".html")):
            assets[self.policy.asset_key(spimes.STYLESHEET)] = self._spime_stylesheet[0]
        script = f'<script defer src="{components.esc(self.policy.asset_path(spimes.SCRIPT))}?v='.encode()
        if any(is_history_payload(key) or (key.endswith(".html") and script in body) for key, body in pages.items()):
            assets[self.policy.asset_key(spimes.SCRIPT)] = self._spime_script[0]
            assets["robots.txt"] = self._robots()
        return assets

    def _robots(self) -> bytes:
        return robots_text(self.standard.sitemap_style, self.environment, self.standard.robots_extra, root=self.policy.root,
                           history_path=self.policy.asset_path(f"{HISTORY_DIRECTORY}/")).encode("utf-8")

    def static_files(self) -> dict[str, bytes]:
        files = {**self._static_files, **public_static_files(self._settings.public_data), **plugin_static_files(self._settings.plugins)}
        files = {self.policy.key(key): body for key, body in files.items()}
        files["robots.txt"] = self._robots()
        return files

    def canonical_path(self, key: str) -> str:
        """The public path of a page key. A Story at its id address is named with its current slug."""
        named = (self._primary_edition or self)._named_addresses.get(key)
        return named if named is not None else self.policy.url_for_key(key)

    def _check_public_ids(self, site: SiteIndex) -> None:
        """On a site whose Stories are addressed by id: refuses two different Stories with one public id, an id that is also the slug of a Story at the
        same base (it would be two pages), and any page that is not a Story but whose key has the shape of an id address (the edge would serve it as one)."""
        if not self.id_addresses:
            return
        if self._checked_ids is not None and self._checked_ids is site.items:
            return
        placed, slugs = [], {}
        for summary in site.items:
            entry = self._entry(summary)
            if entry is None or not entry.key or entry.section is None:
                continue
            slugs.setdefault(entry.section.base, set()).add(summary.slug)
            if is_id_addressed(summary, entry.section, self.standard):
                placed.append((entry.section.base, summary))
        check_unique(placed, slugs)
        self._check_page_keys_are_not_id_addresses(
            entry.key for entry in map(self._entry, site.items) if entry is not None and entry.key and not (entry.section is not None and is_id_addressed(entry.summary, entry.section, self.standard))
        )
        self._checked_ids = site.items

    _checked_ids: tuple | None = None

    def _check_page_keys_are_not_id_addresses(self, plan_keys) -> None:
        """A generated page (a listing, a tag page, an authored page) must not sit where the edge would take it for a Story: ``<anything>/<8 hex>/<one segment>``."""
        if not self.id_addresses:
            return
        found = sorted(key for key in plan_keys if ID_SEGMENT_KEY_SHAPE(key))
        if found:
            raise ValueError(
                "urls.storyAddress is \"id\": these pages are not Stories but their addresses have the shape of one (a segment of 8 lowercase hex characters followed by one more segment), "
                "so the edge would serve a Story there: " + ", ".join(found[:10]) + (f" and {len(found) - 10} more" if len(found) > 10 else "") + "."
            )

    def _check_segments_against_slugs(self, site: SiteIndex) -> None:
        """Refuses a Story whose slug, served at the root of the edition (its section has no base), is also a translated segment: one address, two pages."""
        tops = {now.split("/")[0]: english for english, now in self.standard.moved_paths}
        if not tops:
            return
        for entry in self._entries(site):
            group = entry.section
            if entry.key and (group is None or not group.base) and entry.summary.slug in tops:
                raise ValueError(f"languages.segments: the Story {entry.summary.slug!r} and the translated segment of {tops[entry.summary.slug]} would both be served at /{entry.summary.slug}/.")

    # ------------------------------------------------------------------ rendering

    def _listing_base_of(self, kind: str, extra: dict) -> str | None:
        """The site-relative base of the listing this page is (``""`` is the home): the home, page 1 of a section listing, or an authored page standing at
        a listing's own address. None for every other page."""
        view = self._view
        if view is None or not view.multilingual:
            return None
        if kind == "home":
            return ""
        if kind == "custom":   # an authored page that is a listing's own address: the home (path "") or a section's front page
            custom = next((page for page in self.standard.pages if page.id == extra.get("custom_id")), None)
            base = self._primary_page_path(custom) if custom is not None else None
            return base if base is not None and base in view.listing_bases else None
        listing = extra.get("listing")
        if kind == "listing" and listing is not None and listing.page == 1 and listing.section is not None and not listing.tag and not listing.collection:
            return self._canonical_base(listing.base, listing.section)
        return None

    def _alternates_of(self, kind: str, extra: dict) -> tuple:
        """The page in every public language it exists in (editions.py): a Story page's language group, the home, and page 1 of a section listing."""
        view = self._view
        if view is None or not view.multilingual:
            return ()
        if kind == "item" and extra.get("entry") is not None:
            return view.item_alternates(extra["entry"].summary)
        base = self._listing_base_of(kind, extra)
        return view.listing_alternates(base) if base is not None else ()

    def _language_fields(self, kind: str, head: PageHead, extra: dict) -> tuple[PageHead, dict]:
        """The page's language: ``<html lang>`` comes from the edition's settings; the page also gets its alternates, its interface strings and the
        link map, and the head its ``hreflang`` links, ``x-default``, ``og:locale`` and JSON-LD ``inLanguage`` (on a site that serves several languages)."""
        language = self.standard.identity.language
        fields = {"language": language, "strings": self._interface_strings.get(language, {})}
        view = self._view
        if view is None or not view.multilingual:
            return head, fields
        alternates = self._alternates_of(kind, extra)
        primary_url = next((alternate.url for alternate in alternates if alternate.tag == view.primary), "")
        indexed = [alternate for alternate in alternates if alternate.indexed]   # the head names only pages a search engine may index
        head = dataclasses.replace(
            head, language=language,
            alternates=tuple((alternate.tag, self.head.absolute(alternate.url) or alternate.url) for alternate in indexed) if len(indexed) > 1 else (),
            x_default=(self.head.absolute(primary_url) or primary_url) if primary_url and len(indexed) > 1 else "",
            site_data=head.path == self.policy.path("/"),
        )
        base = self._listing_base_of(kind, extra)
        if base is not None and view.is_empty_listing(base, language):   # a language's listing with no Story yet: kept, says so, and is not indexed
            head = dataclasses.replace(head, noindex=True)
            original = next((alternate for alternate in alternates if alternate.tag == view.primary), None)
            if original is not None:
                fields["untranslated"] = original.as_dict()
        fields.update(primary_language=view.primary, alternates=tuple(alternate.as_dict() for alternate in alternates), link_map=view.links)
        original = view.original_of(extra["entry"].summary) if kind == "item" and extra.get("entry") is not None else None
        if original is not None:   # a translated Story page says so, and where the original is (the label is the page's data, never the Story's text)
            kind = translation_kind(extra["entry"].summary.translation_kind)
            head = dataclasses.replace(head, translation_of=((self.head.absolute(original.url) or original.url, original.tag) if kind != "authored" else None))
            fields["translation"] = {"tag": original.tag, "name": original.name, "url": original.url, "kind": kind}
        return head, fields

    def _page(self, kind: str, head: PageHead, site: SiteIndex, *, entries=(), **extra) -> StandardPage:
        crumbs = extra.pop("crumbs", ())
        head, language_fields = self._language_fields(kind, head, extra)
        page = StandardPage(
            kind=kind,
            path=head.path,
            title=head.title,
            description=head.description,
            settings=self.standard,
            environment=self.environment,
            head=head,
            entries=tuple(entries),
            summaries=site.items,
            breadcrumbs=crumbs,
            site=self._hook_site(site),
            ranker=self._ranked,
            prominencer=self._prominent,
            reference_prominencer=self._prominent_references,
            preview=self._drawing_preview,
            **language_fields,
            **extra,
        )
        if kind not in ("item", "custom") and not (kind in EVERYWHERE_KINDS and self.standard.page_actions.everywhere):
            return page
        page = dataclasses.replace(page, page_actions=self._page_actions(page))
        return dataclasses.replace(page, **self._wiki_parts(page)) if kind == "item" else page

    def _wiki_parts(self, page: StandardPage) -> dict[str, str]:
        """The stamp above and the footer below a wiki page; nothing for any other page."""
        entry = page.entry
        if not wiki.is_wiki_entry(entry, self.standard):
            return {}
        front, date_format = entry.data, self.standard.identity.date_format
        index = self._knowledge.index() or {}
        form = next((spec for spec in self.standard.forms if spec.id == self.standard.wiki.suggest_form), None)
        return {
            "wiki_stamp": wiki.stamp_html(front, date_format, self.policy.path),
            "wiki_footer": wiki.footer_html(entry, front, self.standard, date_format, form, {str(e.get("key")) for e in index.get("entities") or []}, self.policy.path),
        }

    def _notice_label(self, page: StandardPage) -> str:
        return page.strings.get("notice.label") or self.standard.identity.notice_label

    def _notice_text(self, page: StandardPage) -> str:
        return page.strings.get("notice.text") or self.standard.identity.notice_text

    def _notice_markdown(self) -> str:
        identity = self.standard.identity
        return f"> **{identity.notice_label}.** {identity.notice_text}" if identity.notice_label else ""

    def _noticed(self, text: str) -> str:
        """A Markdown twin that carries the publication's notice, as a quote after the first heading (or first, when there is none)."""
        notice = self._notice_markdown()
        return markdown_with_notice(text, notice) if notice else text

    def _markdown_for(self, page: StandardPage) -> str:
        return self._noticed(self._without_notice_markdown_for(page))

    def _item_twin(self, entry: StandardEntry, text: str, canonical: str | None, site: SiteIndex | None = None) -> str:
        return self._noticed(self._without_notice_item_twin(entry, text, canonical, site))

    def _home_markdown(self, title: str, description: str, source_text: str, page: StandardPage, source: str = "") -> str:
        return self._noticed(self._without_notice_home_markdown(title, description, source_text, page, source))

    def _authored_markdown(self, custom: CustomPage, page: StandardPage) -> str:
        return self._noticed(self._without_notice_authored_markdown(custom, page))

    def _chunk_markdown(self, paged: home_page_lists.PagedList, index: int) -> str:
        return self._noticed(self._without_notice_chunk_markdown(paged, index))

    def _hook_byline(self, entry: StandardEntry) -> str | None:
        return self.hooks.byline(entry) if self.hooks.byline is not None else None

    def _without_notice_item_twin(self, entry: StandardEntry, text: str, canonical: str | None, site: SiteIndex | None = None) -> str:
        notes = tuple(wiki.notes(entry.data, self.standard.identity.date_format, self.policy.path)) if wiki.is_wiki_entry(entry, self.standard) else ()
        view = self._view
        original = view.original_of(entry.summary) if view is not None and view.multilingual else None
        translation = ((self.standard.identity.language, self.head.absolute(original.url) or original.url, translation_kind(entry.summary.translation_kind))
                       if original is not None else None)
        concept_index = (lambda attributes: self._concept_index_markdown(site, attributes["key"])) if site is not None and wiki.is_wiki_entry(entry, self.standard) else None
        return item_markdown(entry, self._twin(text, entry.summary.output_path, concept_index), canonical, notes, self.environment.origin, self._hook_byline(entry), translation)

    def _chrome(self, page: StandardPage) -> SiteChrome:
        base = self._settings.chrome
        extra = page.head.extra + (self.hooks.head_extra(page) if self.hooks.head_extra is not None else "")
        twin = None
        if self.standard.agents.markdown and not page.head.noindex:
            key = self.policy.key_for_path(page.path)
            twin = md_path(key) if md_key(key) else None
        described = self._described(page)
        head_html = self.head.build(dataclasses.replace(described, extra=extra, markdown_path=twin))
        if self.standard.single_column:
            base = dataclasses.replace(base, body_class=f"{base.body_class} papyrus-single-column")
        if self.hooks.body_class is not None:
            base = dataclasses.replace(base, body_class=f"{base.body_class} {self.hooks.body_class(page)}".strip())
        sheets = [] if self._brand is not None else list(base.stylesheets)
        if self.standard.components_css and COMPONENTS_CSS_PATH not in sheets:
            sheets.insert(1 if sheets and sheets[0] == "css/markus-vendor.css" else 0, COMPONENTS_CSS_PATH)
        if self.standard.components_css and KNOWLEDGE_CSS_PATH not in sheets and self._knowledge.digest():
            sheets.insert(sheets.index(COMPONENTS_CSS_PATH) + 1, KNOWLEDGE_CSS_PATH)
        first_own = 0
        while first_own < len(sheets) and sheets[first_own] in (VENDOR_CSS_PATH, COMPONENTS_CSS_PATH, KNOWLEDGE_CSS_PATH):
            first_own += 1
        sheets.insert(first_own, LINKS_CSS_PATH)   # after Markus's and the components' stylesheets, before the site's own: a site can restyle it
        if self._brand is not None:
            sheets += [TOKENS_CSS_PATH, PUBLICATION_CSS_PATH, self._brand.stylesheet_path]
        own_versions: tuple[tuple[str, str], ...] = ()
        if self.standard.home_page is not None and (page.ledger.home_page_used or page.kind == "thread") and HOME_PAGE_CSS_PATH not in sheets:
            sheets.append(HOME_PAGE_CSS_PATH)
            own_versions = ((HOME_PAGE_CSS_PATH, self._home_page_stylesheet_token()),)
        if self.standard.section_fronts and SECTION_FRONTS_CSS_PATH not in sheets:
            sheets.append(SECTION_FRONTS_CSS_PATH)
        if page.kind == "notifications_page" and notifications_pages.STYLESHEET_PATH not in sheets:
            sheets.insert(0, notifications_pages.STYLESHEET_PATH)  # first, so the site's own stylesheets can restyle it
        if page.page_actions and own_page_actions_stylesheet(self.standard) and PAGE_ACTIONS_STYLESHEET not in sheets:
            sheets.append(PAGE_ACTIONS_STYLESHEET)  # a page that places the icon actions itself, on a site without the component stylesheet
        if self.standard.islands is not None and self.standard.islands.stylesheet:
            sheets.append(self.standard.islands.stylesheet)
        if self.environment.guarded and (base.ga_measurement_id is not None or base.consent_mode is not None):
            base = dataclasses.replace(base, ga_measurement_id=None, ga_owner_opt_out=False, consent_mode=None)  # a guarded build never counts visits
        scripts = tuple(base.scripts) + ((NAV_SCRIPT_PATH,) if self.standard.nav_disclosure else ())
        if any(form.endpoint for form in self.standard.forms):
            scripts += (FORM_SCRIPT_PATH,)
        if page.kind == "newsletter_page":
            scripts += (newsletter_pages.PAGES_SCRIPT_PATH,)
        if page.kind == "notifications_page":
            # the event script comes first so the pages script finds it, and exists only where a measurement id does (a guarded build has none)
            scripts += ((notifications_pages.ANALYTICS_SCRIPT_PATH,) if base.ga_measurement_id is not None else ()) + (notifications_pages.PAGES_SCRIPT_PATH,) + ((notifications_pages.COMPONENT_SCRIPT_PATH,) if "<papyrus-notifications>" in page.fragment else ())
        if page.ledger.paged_lists_used:   # only a page with a paged Reference list loads the script that loads more
            scripts += (home_page_lists.SCRIPT_PATH,)
        if page.alternates and self.standard.identity.language_switcher_placement != "none":   # only a page that exists in more than one language draws the switcher
            scripts += (LANGUAGE_SWITCHER_SCRIPT_PATH,)
        if page.page_actions:  # only pages that render the actions load their script
            scripts += (PAGE_ACTIONS_SCRIPT,)
        identity = self.standard.identity
        return dataclasses.replace(
            base,
            site_name=identity.name,
            lang=identity.language,
            stylesheets=tuple(sheets),
            stylesheet_versions=own_versions,
            scripts=scripts,
            head_html=base.head_html + head_html,
            asset_root="/" + self.policy.asset_root,
            render_masthead=None,
            render_body=lambda context, parts: self._body(page, parts),
        )

    def _described(self, page: StandardPage) -> PageHead:
        """The page's head description after the site's ``page_head`` hook."""
        return self.hooks.page_head(page.head, page) if self.hooks.page_head is not None else page.head

    def _render(self, page: StandardPage) -> bytes:
        chrome = self._chrome(page)
        html_text = render_page(
            title=self._described(page).title, fragment="", active_href=page.path, nav_items=[], chrome=chrome, css_version=self.version
        )
        if self.standard.mermaid and MERMAID_BLOCK in html_text:  # only a page with a diagram loads the renderer
            suffix = f"?v={components.esc(self.version)}"
            loader = (
                f'<script src="{components.esc(self.policy.asset_path(MERMAID_SCRIPT_PATH))}{suffix}" '
                f'data-library="{components.esc(self.policy.asset_path(MERMAID_LIBRARY_PATH))}"></script>\n'
            )
            html_text = html_text.replace("</body>", loader + "</body>", 1)
        if '<details class="spime"' in html_text or '<span class="spime-updated">' in html_text:
            href = components.esc(self.policy.asset_path(spimes.STYLESHEET))
            html_text = html_text.replace("</head>", f'<link rel="stylesheet" href="{href}?v={self._spime_stylesheet[1]}">\n</head>', 1)
        if '<details class="spime"' in html_text:
            script = components.esc(self.policy.asset_path(spimes.SCRIPT))
            html_text = html_text.replace("</head>", f'<script defer src="{script}?v={self._spime_script[1]}"></script>\n</head>', 1)
        if self.draft_index_on and page.kind in draft_index.INDEX_KINDS:   # ?drafts lists the drafts above the page (draft_index.py); the page is otherwise the same
            html_text = html_text.replace("</body>", draft_index.snippet(components.esc(self.policy.asset_path(draft_index.MANIFEST_KEY))) + "</body>", 1)
        html_text = card_images.use_renditions(html_text, lambda: self._rendition_sources(page), self.policy.asset_root)
        if self.hooks.page_finish is not None:
            html_text = self.hooks.page_finish(html_text, page)
        return html_text.encode("utf-8")

    def _rendition_sources(self, page: StandardPage) -> dict[str, str]:
        """``source -> file`` of the site's stored pictures with renditions, read once per version of the site."""
        pipeline = self._pipeline()
        if pipeline is None:
            return {}
        if page.site is None:
            return card_images.hrefs_by_source(self._rendition_records(), pipeline)
        return page.site.memo("rendition-sources", lambda: card_images.hrefs_by_source(page.site.rendition_records(), pipeline))

    def _body(self, page: StandardPage, parts: BodyParts) -> str:
        body = self._body_html(page, parts)
        islands = self.standard.islands
        if islands is not None and self._prerendered:
            body = blocks.fill_islands(body, self._prerendered)
        if islands is not None and 'data-island="' in body:
            suffix = f"?v={components.esc(self.version)}"
            body += (
                f'\n<script src="{components.esc(self.policy.asset_path(ISLANDS_RUNTIME_PATH))}{suffix}"></script>'
                f'\n<script type="module" src="{components.esc(self.policy.asset_path(islands.script))}{suffix}"></script>'
            )
        return body

    def _body_html(self, page: StandardPage, parts: BodyParts) -> str:
        if self.hooks.page_body is not None:
            custom = self.hooks.page_body(page)
            if custom is not None:
                return custom + parts.scripts
        identity = self.standard.identity
        switcher = page.language_switcher
        masthead = (
            self.hooks.masthead(page)
            if self.hooks.masthead is not None
            else components.masthead(
                identity.name, self.standard.nav, page.path, tagline=identity.tagline,
                disclosure=self.standard.nav_disclosure, brand_html=self.standard.nav_brand_html, home=self.policy.path("/"),
                switcher=switcher if identity.language_switcher_placement == "masthead" else "",
            )
        )
        family = self.standard.footer_family
        footer_inner = (
            self.hooks.footer(page)
            if self.hooks.footer is not None
            else family_footer(family, identity.name, self.standard.footer_text, self.standard.footer_columns)
            if family is not None
            else (components.footer(self.standard.footer_columns, self.standard.footer_text) or self._settings.chrome.footer_html or f"<p>{components.esc(identity.name)}</p>")
        )
        main = "\n".join(part for part in (self._breadcrumbs_html(page), self._main_html(page)) if part)
        fixed = identity.notice_placement == "fixed-footer"
        footer_switcher = f'  <div class="markus-language-footer">{switcher}</div>\n' if switcher and identity.language_switcher_placement == "footer" else ""
        static_footer = footer_switcher + (
            f'  <footer class="markus-site-footer">\n    {footer_inner}\n  </footer>\n'
            if not (fixed and self.standard.single_column and not self._has_footer_content())
            else ""
        )
        quiet = identity.notice_prominence == "quiet"
        label_html = "" if quiet else f'<span class="papyrus-notice-label">{components.esc(self._notice_label(page))}</span>'
        classes = "papyrus-notice" + (" papyrus-notice-fixed" if fixed else "") + (" papyrus-notice-quiet" if quiet else "")
        notice_line = (
            f'  <p class="{classes}" role="note">{label_html}{components.esc(self._notice_text(page))}</p>\n'
            if identity.notice_label else ""
        )
        top_notice = "" if fixed else notice_line
        bottom_notice = notice_line if fixed else ""
        return (
            f"{components.skip_link(strings=page.strings)}\n{masthead}\n{top_notice}"
            f'  <main id="main">\n{main}\n  </main>\n'
            f'{static_footer}{bottom_notice}{parts.scripts}'
        )

    def _has_footer_content(self) -> bool:
        """Whether the site wrote any footer of its own (text, columns, a family or a hook). Without one the footer would only repeat the site's name."""
        return bool(self.standard.footer_text or self.standard.footer_columns or self.standard.footer_family or self.hooks.footer is not None or self._settings.chrome.footer_html)

    def _breadcrumbs_html(self, page: StandardPage) -> str:
        return components.breadcrumbs(page.breadcrumbs) if page.kind == "item" else ""

    #: Set only while a draft preview's article is drawn: the actions (copy, view as Markdown) do nothing outside the page they are drawn for, so the article leaves them out.
    _drawing_preview = False

    def _page_actions(self, page: StandardPage) -> str:
        """Copy / view / open-in actions on an article's page; only where the page has a Markdown twin."""
        if self._drawing_preview:
            return ""
        settings = self.standard.page_actions
        entry = page.entry
        if page.kind == "custom":
            return self._authored_page_actions(page) or (self._generated_page_actions(page) if settings.everywhere and not self._custom_has_source(page) else "")
        if page.kind in EVERYWHERE_KINDS:
            return self._generated_page_actions(page)
        listed_type = entry is not None and (entry.type in self.standard.listings.types or entry.type in (settings.types or ()) or settings.everywhere)
        if not (settings.enabled and self.standard.agents.markdown) or entry is None or entry.noindex or not listed_type:
            return ""
        twin = entry_twin_path(entry)
        if twin is None:
            return ""
        return render_page_actions(settings, markdown_path=twin, title=entry.title, canonical=entry.canonical or self.head.absolute(entry.url))

    def _generated_page_actions(self, page: StandardPage) -> str:
        """The actions of a page core generates (home, listing, section or collection front, tag, archive, paged list page), for a site that
        sets ``pageActions.everywhere``: the page's own title and canonical address, and only where the page has a Markdown twin."""
        settings = self.standard.page_actions
        if not (settings.enabled and settings.everywhere and self.standard.agents.markdown) or page.head.noindex:
            return ""
        twin = md_path(self.policy.key_for_path(page.path))
        if twin is None:
            return ""
        return render_page_actions(settings, markdown_path=twin, title=self._described(page).title, canonical=self.head.absolute(page.path))

    def _custom_has_source(self, page: StandardPage) -> bool:
        custom = next((c for c in self.standard.pages if c.id == page.custom_id), None)
        return custom is not None and bool(custom.source)

    def _authored_page_actions(self, page: StandardPage) -> str:
        """The same actions for an authored page (``pages`` entry with ``source``), under the same eligibility: not ``noindex``."""
        settings = self.standard.page_actions
        custom = next((c for c in self.standard.pages if c.id == page.custom_id), None)
        if not (settings.enabled and self.standard.agents.markdown) or custom is None or not custom.source or custom.noindex:
            return ""
        twin = md_path(self.policy.listing_key(custom.path))
        return render_page_actions(settings, markdown_path=twin, title=custom.title, canonical=self.head.absolute(page.path))

    def _grouped_html(self, page: StandardPage, view: ListingView, heading: str) -> str:
        groups = view.groups or ((view.group or "", heading, view.entries),)
        blocks = "".join(
            f'<section class="markus-group" aria-labelledby="group-{components.esc(key)}"><h2 id="group-{components.esc(key)}">{components.esc(label)}</h2>'
            f'<div class="markus-card-grid">{chr(10).join(self._card(entry, page) for entry in found)}</div></section>'
            for key, label, found in groups
        )
        pager = components.pager(view.page, view.pages, view.url_for_page) if view.pages > 1 else ""
        return f'<div class="markus-document"><h1>{components.esc(heading)}</h1>{blocks}{pager}</div>'

    def _card(self, entry: StandardEntry, page: StandardPage, variant: str | None = None, index: int = 0, count: int | None = None, tier: str | None = None, layout: front_layout.CardLayout | None = None) -> str:
        """The site's ``card`` hook, given ``variant``, ``index`` (the card's place in its list), ``count`` (how many cards the list holds) and ``tier`` (``lead``, ``feature``
        or ``minimum``, only for a card in prominence rows) when it takes them by name. A hook without ``tier`` is called as it always was, and one that returns ``None`` keeps the standard card. ``layout``
        is given for a card in the front layout: its heading level, and whether it carries the kicker."""
        html = self._hook_card(entry, page, variant, index, count, tier) if self.hooks.card is not None else None
        if html is not None:
            return html
        if variant is not None and variant not in components.CARD_VARIANTS:
            raise ValueError(f"::include card={variant!r}: the site has no card hook and the built-in cards are {', '.join(components.CARD_VARIANTS)}")
        drawing = (self.hooks.card_picture(entry, page) or "") if self.hooks.card_picture is not None and not entry.image else ""
        html = components.card(
            entry, date_format=self.standard.identity.date_format, locale=self.standard.identity.date_locale, tier=tier, variant=variant, index=index, count=count,
            drawing=drawing, kicker=self._kicker(entry, page) if layout is not None and layout.kicker else "",
            **({"authors": False, "heading_level": layout.heading_level, "post_shapes": front_layout.POST_TIER_SHAPES} if layout is not None else {}),
        )
        if drawing and page is not None and not page.ledger.front_layout:
            return self._layout_rules(page) + html   # a drawing is framed by the layout's rules wherever a standard card shows it
        if variant is not None and tier is None and page is not None and not page.ledger.prominence_style:
            page.ledger.prominence_style = True   # the card rules ride with the first built-in variant card of a page; a front draws its own (``_rows``)
            html = style_html() + html
        return html

    def _kicker(self, entry: StandardEntry, page: StandardPage) -> str:
        if self.hooks.card_kicker is not None:
            return self.hooks.card_kicker(entry, page) or ""
        return self._group_label(entry.topic)[0] if entry.topic else ""

    def _hook_card(self, entry: StandardEntry, page: StandardPage, variant: str | None, index: int, count: int | None, tier: str | None) -> str | None:
        hook = self.hooks.card
        names = inspect.signature(hook).parameters
        keywords = {}
        if "variant" in names:
            keywords["variant"] = variant
        elif variant is not None:
            raise ValueError(f"::include card={variant!r}: the site's card hook takes no variant")
        if "index" in names:
            keywords["index"] = index
        if "count" in names and count is not None:
            keywords["count"] = count
        if "tier" in names and tier is not None:
            keywords["tier"] = tier
        return hook(entry, page, **keywords)

    # ------------------------------------------------------------------ authored pages and includes

    def _page_text(self, source: str, owner: str) -> str:
        if source not in self._page_text_cache:
            directory = self._static_directory
            path = (directory / source).resolve() if directory is not None else None
            if path is None or directory.resolve() not in path.parents or not path.is_file():
                raise ValueError(f"{owner}.source {source!r} is not a file inside the static directory")
            self._page_text_cache[source] = path.read_text(encoding="utf-8")
        return self._page_text_cache[source]

    def _page_includes(self, source: str, owner: str) -> tuple[str, list[dict]]:
        """The text of an authored page file and its validated ``::include`` attributes (a page's declared dependencies)."""
        text = blocks.substitute(self._page_text(source, owner), dict(self.standard.values), source)
        found = blocks.includes_in(text)
        for attributes in found:
            includes.check(attributes, self.standard, source)
        return text, found

    def _showcase_inputs(self, summaries, found: list[dict]) -> list:
        wall = self.standard.showcase
        if wall is None or not any(attributes.get("kind") == "showcase" for attributes in found):
            return []
        return [site.fingerprint() for site in showcase_sites(summaries, wall)]

    def _authored_fragment(self, source: str, owner: str, key: str, page: StandardPage) -> str:
        return self._fragment(
            self._page_text(source, owner), key.count("/"), source, trusted=True,
            include=lambda attributes: self._include(attributes, page, source),
        )

    def _custom_page(self, custom: CustomPage, head: PageHead, site: SiteIndex, listed) -> StandardPage:
        page = self._page("custom", head, site, entries=tuple(listed), custom_id=custom.id)
        if custom.source is None:
            return page
        return dataclasses.replace(page, fragment=self._authored_fragment(custom.source, f"pages.{custom.id}", self.policy.listing_key(custom.path), page))

    def _not_found_page(self, head: PageHead, site: SiteIndex, listed) -> StandardPage:
        page = self._page("not_found", head, site, entries=tuple(listed))
        source = self.standard.not_found.source
        if source is None:
            return page
        return dataclasses.replace(page, fragment=self._authored_fragment(source, "notFound", NOT_FOUND_KEY, page))

    def _include(self, attributes: dict, page: StandardPage, source: str) -> str:
        kind = includes.check(attributes, self.standard, source)
        if kind == "listing":
            return self._listing_markup(attributes, self._listing_chosen(attributes, list(page.entries), page.ledger), page)
        if kind == "top":
            return self._top(attributes, page, source)
        if kind == "showcase":
            wall = self.standard.showcase
            if wall is None:
                raise ValueError(f"{source}: ::include showcase needs a showcase in projection.json")
            return logo_wall(showcase_sites(page.summaries, wall), wall)
        if kind == "form":
            return render_form(next(spec for spec in self.standard.forms if spec.id == attributes["id"]))
        if kind == "references":
            labels = {section.name: section.label for section in self.standard.sections}
            return home_page_blocks.render(
                attributes, self._home_page.references(), page.ledger, self.standard.home_page, labels, self.policy.path,
                paged_list=self._paged_list_for_include(attributes, page, source), as_of=self._as_of, prominence=self.standard.listings.prominence,
            )
        if kind == "threads":
            return home_page_blocks.render_threads(
                attributes, self._home_page.threads(), page.ledger, self.standard.home_page, self._thread_linker(),
                {section.name: section.label for section in self.standard.sections},
            )
        if attributes.get("name") == knowledge_blocks.CONCEPT_INDEX and knowledge_blocks.is_knowledge_block(attributes):
            raise ValueError(f"{source}: ::include {knowledge_blocks.CONCEPT_INDEX} belongs on a wiki page")
        if knowledge_blocks.is_knowledge_block(attributes):
            return knowledge_blocks.render_block(attributes, self._knowledge, source)
        if self.hooks.block is None:
            raise ValueError(f"{source}: ::include block {attributes['name']!r}: the site has no block hook")
        passed = {key: value for key, value in attributes.items() if key not in ("kind", "name", "depends")}
        return self.hooks.block(attributes["name"], passed, page)

    def _main_html(self, page: StandardPage) -> str:
        if self.hooks.main is not None:
            custom = self.hooks.main(page)
            if custom is not None:
                return custom   # a site that composes its own main places the actions with page.article_actions()
        main = self._core_main_html(page)
        if page.untranslated is not None:
            main = components.untranslated_notice(page.strings, page.untranslated) + main
        if page.page_actions and (page.kind in EVERYWHERE_KINDS or (page.kind == "custom" and not page.fragment)):
            before, after = (page.page_actions, "") if self.standard.page_actions.placement == "header" else ("", page.page_actions)
            return before + main + after
        return main

    def _core_main_html(self, page: StandardPage) -> str:
        identity = self.standard.identity
        if page.kind == "item":
            entry = page.entry
            extras = []
            if entry is not None and self.standard.item_byline:
                extras.append(components.byline(entry, self.standard.identity.date_format, self._hook_byline(entry), self.standard.identity.date_locale))
            if page.translation is not None:
                extras.append(components.translation_notice(page.strings, page.translation))
            if entry is not None and entry.tags and self.standard.listings.tags:
                extras.append(components.tag_list(entry.tags, lambda tag: self.policy.path(f"/{self.policy.tag_base(slugify_tag(tag))}/")))
            actions = self._page_actions(page)
            before, after = (actions, "") if self.standard.page_actions.placement == "header" else ("", actions)
            return before + page.wiki_stamp + page.fragment + page.wiki_footer + after + ("\n" + "\n".join(extras) if extras else "")
        if page.kind == "custom" and page.fragment and page.page_actions:
            actions = page.page_actions
            before, after = (actions, "") if self.standard.page_actions.placement == "header" else ("", actions)
            return before + page.fragment + after
        if page.kind in ("home", "custom", "newsletter_page", "notifications_page", "plugin_page", "thread", "reference_list") and page.fragment:
            return page.fragment
        if page.kind == "listing" and page.section_index is not None:
            if page.section_index.section.index.source:
                return page.fragment
            return components.section_index_html(page.section_index, lambda entry: self._card(entry, page), lambda lead, feature, stream: self._rows(lead, feature, stream, page, None, "sectionFront"))
        if page.kind == "home" and self.standard.sections_home:
            return components.home_sections_html(
                identity.name, identity.description, page.home_sections, lambda entry: self._card(entry, page), lead=self.standard.home_page.home_lead, quiet=self.standard.single_column,
                render_rows=lambda lead, feature, stream: self._rows(lead, feature, stream, page, None, "group"),
            )
        if page.kind == "home":
            view = page.listing
            links = "".join(
                f'<li><a href="{components.esc(self.policy.path(f"/{base}/"))}">{components.esc(label)}</a></li>' for label, base in self._section_links()
            )
            more = (
                f'<ul class="markus-section-links">{links}</ul>'
                if links
                else (f'<p><a href="{components.esc(self.policy.path(f"/{self.standard.listings.flat_path}/"))}">All articles</a></p>' if page.entries and not self.standard.sectioned else "")
            )
            heading_html, intro = components.home_heading(identity.name, identity.description, self.standard.single_column)
            if view and (view.lead or view.feature):
                featured = {id(entry) for entry in (*view.lead, *view.feature)}
                grid = self._rows(view.lead, view.feature, tuple(entry for entry in view.entries if id(entry) not in featured), page, None, "home")
            else:
                cards = "\n".join(self._card(entry, page) for entry in view.entries) if view else ""
                grid = f'<div class="markus-card-grid">{cards}</div>'
            return f'<div class="markus-document">{heading_html}{intro}{grid}{more}</div>'
        if page.kind == "archive":
            view = page.listing
            heading = f"{view.label}: {self._archive_label(view.group, self.standard.section(view.section).archive.by)}"
            return self._grouped_html(page, view, heading)
        if page.kind in ("listing", "tag"):
            view = page.listing
            if view.groups:
                return self._grouped_html(page, view, view.label)
            pager = components.pager(view.page, view.pages, view.url_for_page)
            heading = self.standard.listings.tag_title.format(tag=view.label) if page.kind == "tag" else view.label
            if view.lead or view.feature:
                taken = {id(entry) for entry in (*view.lead, *view.feature)}
                body = self._rows(view.lead, view.feature, tuple(entry for entry in view.entries if id(entry) not in taken), page, None, "listing")
            else:
                featured = "\n".join(self._card(entry, page) for entry in view.featured)
                rest = view.entries[len(view.featured):]
                grid = "\n".join(self._card(entry, page) for entry in rest)
                featured_html = f'<div class="markus-featured">{featured}</div>' if featured else ""
                body = f'{featured_html}<div class="markus-card-grid">{grid}</div>'
            if page.fragment:
                return with_listing(page.fragment, f'{body}{pager}')
            return f'<div class="markus-document"><h1>{components.esc(heading)}</h1>{body}{pager}</div>'
        if page.kind == "tags":
            items = "".join(
                f'<li><a href="{components.esc(self.policy.path(f"/{self.policy.tag_base(slugify_tag(tag))}/"))}">{components.esc(tag)}</a> ({len(found)})</li>'
                for tag, found in page.tags.items()
            )
            return f'<div class="markus-document"><h1>Tags</h1><ul class="markus-tag-cloud">{items}</ul></div>'
        if page.kind == "showcase":
            wall = self.standard.showcase
            intro = f"<p>{components.esc(wall.description)}</p>" if wall.description else ""
            return f'<div class="markus-document"><h1>{components.esc(wall.title)}</h1>{intro}{logo_wall(page.showcase, wall)}</div>'
        if page.kind == "not_found" and page.fragment:
            return page.fragment
        if page.kind == "not_found":
            words = {"notFound.heading": "Page not found", "notFound.text": "That page is not here. It may have moved, or the address may be mistyped.", "notFound.back": "Back to the home page", **(page.strings or {})}
            return (
                f'<div class="markus-document"><h1>{components.esc(words["notFound.heading"])}</h1>'
                f'<p>{components.esc(words["notFound.text"])}</p>'
                '<p><a href="' + components.esc(self.policy.path("/")) + f'">{components.esc(words["notFound.back"])}</a></p></div>'
            )
        form = next((spec for spec in self.standard.forms if page.kind == "custom" and spec.id == self._custom_form(page)), None)
        return (
            f'<div class="markus-document"><h1>{components.esc(page.title)}</h1>'
            + (f"<p>{components.esc(page.description)}</p>" if page.description else "")
            + (render_form(form) if form is not None else "")
            + "</div>"
        )

    def _custom_form(self, page: StandardPage) -> str | None:
        custom = next((c for c in self.standard.pages if c.id == page.custom_id), None)
        return custom.form if custom is not None else None
