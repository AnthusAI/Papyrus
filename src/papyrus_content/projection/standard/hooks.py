"""Named hooks: the only places site code runs inside the standard front end.

A site's ``projection.json`` names a module (``"hooks": "hooks.py"``, relative to
the static directory). The module may define any of these functions and nothing
else is called; an unknown public function is an error, so a typo cannot silently
do nothing. Anything that needs more than a slot is a signal to add a core option.

``masthead(page) -> str``           the header block
``footer(page) -> str``             the inside of the footer element
``card(entry, page) -> str``        one entry in a listing
``head_extra(page) -> str``         raw markup appended to ``<head>``
``body_class(page) -> str``         classes added to ``<body>`` after the site's ``chrome.body_class``
``item_decorator(html, summary) -> str``   the converted article fragment, before it is placed in the page; it may also take ``site``
                                    (a :class:`HookSite`, by that name), for example to link entities with ``site.knowledge``
``main(page) -> str | None``        the inside of ``<main>`` (after the breadcrumbs), for any page kind; the standard skip link,
                                    masthead and footer stay. ``None`` keeps the default.
``page_body(page) -> str | None``   the whole body of a page (everything between ``<body>`` and the scripts);
                                    ``None`` keeps the default. ``page.kind`` says which page it is; item pages carry
                                    ``page.page_actions``, the page-actions markup (empty when off), for a body that places it itself;
                                    ``page.article_actions()`` returns the same markup and is the call a ``main`` or ``page_body`` hook makes.

``byline(entry) -> str | None``     the complete byline text of an item ("By various bots and Ryan Porter"), plain text that core escapes; core shows it
                                    in place of the linked author names in the item page's byline (when ``components.itemByline`` is on) and in the
                                    Markdown twin's "By ..." line. ``None``, or no hook, keeps the author names (and their links). It reads only
                                    the entry, so it makes no page depend on other entries.

``derive(summary) -> dict``         fields computed from an item's summary (a tier, a week); they appear as ``entry.derived``,
                                    are part of every fingerprint, and are how a site's row or card component is chosen
``page`` is a :class:`papyrus_content.projection.standard.page.StandardPage`.

``card`` may also take ``variant`` (what an ``::include{kind="listing" card="..."}`` asks for) and ``index`` (the card's place in
its list, from 0), by those names; a hook without ``variant`` rejects an include that names one. It may take ``count`` (how many cards the list holds) and
``tier`` (``lead``, ``feature`` or ``minimum``), given only to a card that sits in the prominence rows (an ``::include`` with ``prominence="..."``, a section front, the
home of sections, the first page of a listing, collection or tag; epic PPY-3c4b68): draw a ``lead`` largest and a ``feature`` in the middle. A hook without ``tier`` is
called exactly as before and its cards sit in the rows unchanged. The tier is a layout name: no rating reaches a hook. A site with no ``card`` hook gets the
standard cards for every tier and for the names in ``components.CARD_VARIANTS`` (docs/standard-site.md, Prominence tier cards); a hook replaces them all.

A ``card`` hook that returns ``None`` keeps the standard card for that entry, so a site can draw one kind of entry itself and leave the rest to core.

``card_picture(entry, page) -> str | None``  the site's own drawing (inline SVG or any markup) as the picture of a standard card. It is asked only for a Story with no
stored picture: a Story's cover always wins. The drawing is decoration (hidden from assistive technology, as a card's stored picture has an empty ``alt``) and is
framed by the same rules as a stored one. ``None`` draws no picture.

``card_kicker(entry, page) -> str | None``  the short label over the headline of a page's top lead (``::include{kind="top"}``, ``front_layout.py``), as plain text core escapes.
Without the hook it is the label of the Story's section; an empty string draws none. A card under its own section's heading has none.

A hook that builds a listing itself (``main`` or ``page_body``) asks the page for the plan instead of drawing rows of its own: ``page.prominent(page.ranked(entries),
block="listing")`` returns ``Placement`` records in reading order (``entry``, ``tier``, ``pattern`` of its row, ``row``, ``slot``, ``columns``, ``mirrored``) from the same
rule an include uses (stars set prominence and dwell; ranking only sorts; nothing shown twice; docs/home-page-groups.md). A page that calls it is rendered again
when a rating changes what is featured or a dwell window ends.

The hooks that shape an item page before and after it is converted (a site whose content needs more than Markus):

``item_filter(summary) -> bool``    ``False`` leaves an item out of the site: no page, no listing, no sitemap entry
``source(summary, text, site) -> str``      the Markus source that is converted; the item's own text unless the site stages it
                                    (lifts legacy markup, adds a heading block). ``site`` is a :class:`HookSite`.
``item_transform(summary) -> FragmentTransform | None``    applied to the converted fragment (class vocabulary, block passthrough)
``image_pipeline(pipeline) -> ImagePipeline``   the site's image pipeline from ``projection.json`` ``images``, with the
                                    callbacks that are not data (``wrap``) set; the renditions are unchanged
``page_head(head, page) -> PageHead``   the description of the page's ``<head>`` (title, description, image, dates, JSON-LD) before it is built;
                                    return ``dataclasses.replace(head, ...)``
``page_finish(html, page) -> str``  the finished page, as text, before it is written (canonical links, a head tag); it is the last step
``page_inputs(site) -> object``     JSON-able data that every page also renders from (a table of the site's URLs a page rewrites
                                    its links with); with ``DEPENDS_ON`` declaring ``[]``, saving an article
                                    re-renders the other pages only when this data changes
``block(name, attributes, page) -> str``    the markup of ``::include{kind="block" name="..."}`` in an authored page; the include's
                                    ``depends`` attribute names the sections it reads (see ``includes.py``)

``page_finish`` and ``card`` also draw the pages of a paged Reference list (``::include{kind="references" paged="true"}``, see
``home_page_lists.py``): each chunk's page is rendered with ``page.kind == "reference_list"`` and the data file the browser fetches is cut from
that rendered page, so a site's own card drawing applies to cards loaded later. Those pages read no Story unless ``DEPENDS_ON`` names
``"reference_list"`` (or is a list of sections).

``page.concept_links`` and ``page.related_stories`` (item pages) are the Story's public concept pages and its related published Stories, read from its
relations (see docs/surfable-site.md); a hook that draws them is rendered again when a relation changes.

``page.related_references`` (item pages) is a tuple of the accepted References linked to the Story, in any role: the one link ``papyrus stories references link S --reference R
[--role LABEL]`` writes, from the command line and the connector alike (a current ``uses_evidence`` relation). It leaves out every Reference whose address is already in the Story's
own ``citations:`` list, and is in the shared order of ``quality_ranking`` (stars, then the age of its acceptance, by the site's ``listings.bucket``; the stars never reach the page).
Each is a plain mapping ``{referenceId, lineageId, title, url, host, image, summary, medium, acceptedAt, note, role}``; ``image``, ``summary``, ``medium``, ``note`` and ``role`` are ``None``
when there is none (``summary`` is the generated card summary, ``note`` the note on the link, ``role`` its label), and the captured text is never included. Pending, recommended and
rejected References are left out. It is empty on a wiki page, where the Story has none, and on a build that reads no relations. Linking, unlinking or changing a link's role, or a
Reference changing status or being edited, renders the pages that show it again. For example::

    def page_finish(html, page):
        items = "".join(f'<li><a href="{r["url"]}">{r["title"]}</a> ({r["host"]})</li>' for r in page.related_references)
        return html.replace("</main>", f"<ul class='sources'>{items}</ul></main>") if items else html

Languages (docs/multilingual-serving.md): ``page.language`` is the page's BCP 47 tag and ``page.strings`` the site's interface strings in it
(``strings/<tag>.json``). On a site that serves several languages, ``page.primary_language`` is the primary, ``page.alternates`` is the page in every
public language it is published in, itself included, as ``{tag, name, url}`` (empty when it exists in one language), ``page.link_map`` is
``{page path: {tag: page path}}``, ``page.language_switcher`` is core's language switcher markup (empty on a page that exists in one language; a hook that returns its own ``masthead`` places it) and ``page.link_in_language(path)`` returns ``(path, leaves_the_language)`` for a link on this page. The head's
``hreflang``, ``x-default``, ``og:locale``, JSON-LD ``inLanguage`` and ``<html lang>`` are core's.

``page.ranked(entries, bucket=None)`` returns entries (newest first, as ``page.entries`` is) in the Story ranking the home page and listings use
(the newest rolling bucket first, the editors' stars inside it; ``bucket`` is ``day``, ``week`` or ``none``, default the site's ``listings.bucket``).
A hook that builds its own listing calls it instead of sorting; with nothing rated it returns the list unchanged. A rating or a new day that
moves the order re-renders the pages of a site whose hooks take ``page``.

A hook that takes ``page`` can read any entry, so by default every page depends on all of them. A module may narrow
that with ``DEPENDS_ON = ["essays", "@root"]`` (section names; ``@root`` is the items with no section) or ``[]`` for
"nothing beyond the page's own entry and the listing slice". It may also be a dict keyed by page id (``home``,
``item``, ``listing:<section>``, ``listing:flat``, ``tags``, ``tag``, ``custom:<id>``, ``not_found``; ``"*"`` is the
fallback) for pages that each depend on less. Editing a hooks module always re-renders.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path

from .knowledge_lookup import KnowledgeLookup

HOOK_NAMES = (
    "masthead", "footer", "card", "head_extra", "body_class", "item_decorator", "main", "page_body", "derive",
    "item_filter", "source", "item_transform", "image_pipeline", "page_finish", "block", "page_inputs", "page_head", "byline",
    "card_picture", "card_kicker",
)


@dataclass(frozen=True)
class Hooks:
    masthead: object = None
    footer: object = None
    card: object = None
    head_extra: object = None
    body_class: object = None
    item_decorator: object = None
    main: object = None
    page_body: object = None
    derive: object = None
    item_filter: object = None
    source: object = None
    item_transform: object = None
    image_pipeline: object = None
    page_finish: object = None
    block: object = None
    page_inputs: object = None
    page_head: object = None
    byline: object = None
    card_picture: object = None
    card_kicker: object = None
    fingerprint: str = ""
    depends_on: tuple[str, ...] | dict | None = None

    @property
    def sees_the_site(self) -> bool:
        """True when a hook is handed ``page`` (and so every entry and summary of the site)."""
        return any(hook is not None for hook in (self.masthead, self.footer, self.card, self.head_extra, self.body_class, self.main, self.page_body, self.block, self.page_finish, self.page_head, self.card_picture, self.card_kicker))

    @property
    def renders_listings(self) -> bool:
        """True when a hook may read any entry field, so listings depend on all of them."""
        return any(hook is not None for hook in (self.card, self.main, self.page_body, self.block, self.card_picture, self.card_kicker))


NO_HOOKS = Hooks()


def load_hooks(static_directory: Path | None, relative_path: str | None) -> Hooks:
    if not relative_path:
        return NO_HOOKS
    if static_directory is None:
        raise ValueError(f"hooks {relative_path!r} is configured but the site has no static directory")
    path = (static_directory / relative_path).resolve()
    if static_directory.resolve() not in path.parents or not path.is_file():
        raise ValueError(f"hooks module {relative_path!r} is not a file inside the static directory")
    directory = str(path.parent)
    if directory not in sys.path:
        sys.path.insert(0, directory)  # lets a hooks module import its sibling modules
    spec = importlib.util.spec_from_file_location(f"papyrus_site_hooks_{hashlib.sha1(str(path).encode()).hexdigest()[:8]}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    public = {
        name for name, value in vars(module).items()
        if callable(value) and not name.startswith("_") and getattr(value, "__module__", None) == module.__name__
    }
    unknown = public - set(HOOK_NAMES)
    if unknown:
        raise ValueError(f"{relative_path} defines unknown hooks: {', '.join(sorted(unknown))}. Named hooks are {', '.join(HOOK_NAMES)}.")
    digest = hashlib.sha256()
    for sibling in sorted([*path.parent.glob("*.py"), *path.parent.glob("*.json")]):  # modules and data files the hooks read must re-render too
        digest.update(sibling.name.encode())
        digest.update(sibling.read_bytes())
    fingerprint = digest.hexdigest()[:16]
    declared = getattr(module, "DEPENDS_ON", None)
    return Hooks(
        **{name: getattr(module, name) for name in public},
        fingerprint=fingerprint,
        depends_on=declared if isinstance(declared, dict) or declared is None else tuple(declared),
    )


class HookSite:
    """What the item-level hooks may know about the whole site: the items, the site's image renditions and a memo.

    One instance belongs to one version of the site (the same ``items``); a hook that derives something from the whole
    site (a table of every page, the images the site has) builds it once with :meth:`memo`.

    ``knowledge`` is the :class:`~papyrus_content.projection.standard.knowledge_lookup.KnowledgeLookup` of the site's knowledge
    snapshot: ``knowledge.entity_for(kind, name)`` and ``knowledge.chip_html(entity)``. Every page is rendered again when the
    snapshot changes, so a hook that reads only it needs no ``DEPENDS_ON``.
    """

    def __init__(self, items, *, static_directory: Path | None, records, knowledge: KnowledgeLookup | None = None) -> None:
        self.items = items
        self.knowledge = knowledge or KnowledgeLookup()
        self.static_directory = static_directory
        self._records = records
        self._memo: dict = {}

    def memo(self, name, build):
        if name not in self._memo:
            self._memo[name] = build()
        return self._memo[name]

    def rendition_records(self) -> list[dict]:
        """The ``meta.json`` records of the site store: the images the site has (empty when the site has no ``images`` settings).

        Keys and hrefs in a record are site-relative; under ``urls.basePath`` the files are at ``<base path>/<key>``."""
        if "records" not in self._memo:
            self._memo["records"] = self._records()
        return self._memo["records"]
