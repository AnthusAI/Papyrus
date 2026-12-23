"""The ``homePage`` setting of a site's ``projection.json``, parsed once and validated.

A site without the key has no home-page behaviour at all: the standard settings hold ``None`` for it. An unknown key anywhere in the
block is a build error that names the key, so a misspelt setting never silently does nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .export import ALWAYS_PUBLISHED_FIELDS, PUBLIC_REFERENCE_FIELDS, RATING_FIELD, REQUIRED_PUBLISHED_FIELDS

LAYOUTS = ("latest", "sections")
THREAD_AUTHOR_POLICIES = ("handle", "none", "anonymous")
DEFAULT_SUMMARY_CHARACTERS = 240
DEFAULT_THREAD_BASE = "conversations"
DEFAULT_INDEX_PAGE_SIZE = 50


DEFAULT_PAGE_SIZE = 48


@dataclass(frozen=True)
class PagingSettings:
    """``homePage.references.paging``: a site opts in to Reference lists that load more as the reader scrolls (``::include{kind="references" paged="true"}``).

    ``page_size`` is the typical number of Reference cards in one data file after the first page, which is the include's own ``count``."""

    page_size: int = DEFAULT_PAGE_SIZE


@dataclass(frozen=True)
class ReferencesSettings:
    corpus: str | None = None
    fields: tuple[str, ...] = PUBLIC_REFERENCE_FIELDS
    #: The pages size and order the References by an editor's stars (``"all"`` and a list that names ``stars`` both ask for it). The stars are not a public field:
    #: they are read from the private state when the pages are built (``ratings.py``), never from ``references.json``.
    rated: bool = True
    default_count: int = 6
    recommended_threshold: float = 0.5
    summary_characters: int = DEFAULT_SUMMARY_CHARACTERS
    paging: PagingSettings | None = None


@dataclass(frozen=True)
class ThreadsSettings:
    enabled: bool = False
    authors: str = "handle"
    anonymous_label: str = "Editor"


@dataclass(frozen=True)
class ForumSettings:
    """``homePage.forum``: public thread pages at ``<thread_base>/<key>/``. ``posting`` is kept as written for the posting task."""

    thread_base: str = DEFAULT_THREAD_BASE
    index_page_size: int = DEFAULT_INDEX_PAGE_SIZE
    posting: Mapping | None = None


@dataclass(frozen=True)
class FreshnessSettings:
    debounce_seconds: int = 300
    thread_debounce_seconds: int = 3   # the quiet time before the run that follows a changed Message (the home-page plugin's trigger)
    interval_hours: float | None = None
    purge: bool = False


@dataclass(frozen=True)
class HomePageSettings:
    layout: str = "latest"
    per_section: int = 4
    home_lead: bool = True
    home_sections: tuple[str, ...] | None = None
    references: ReferencesSettings = field(default_factory=ReferencesSettings)
    threads: ThreadsSettings = field(default_factory=ThreadsSettings)
    freshness: FreshnessSettings = field(default_factory=FreshnessSettings)
    forum: ForumSettings | None = None
    floor_stars: int | None = None   # the site's ``quality.floorStars`` (quality_floor.py), set when the standard settings are read; None: no floor, the snapshot is what it was


def _only(mapping: Mapping, allowed: tuple[str, ...], where: str) -> None:
    unknown = sorted(set(mapping) - set(allowed))
    if unknown:
        raise ValueError(f"Unknown {where} settings: {', '.join(unknown)}")


def _section(raw: Mapping, name: str, where: str) -> Mapping:
    value = raw.get(name)
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{where}.{name} must be an object")
    return value


def _whole_number(value: Any, where: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{where} must be a whole number of at least {minimum}")
    return value


def _flag(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{where} must be true or false")
    return value


def _fields(value: Any) -> tuple[tuple[str, ...], bool]:
    """``(the public fields to write, whether the pages size and order by stars)``; ``stars`` is a valid name that asks for the second and publishes nothing."""
    if value == "all":
        return PUBLIC_REFERENCE_FIELDS, True
    if not isinstance(value, list) or not all(isinstance(name, str) for name in value):
        raise ValueError('homePage.references.fields must be "all" or a list of field names')
    rated = RATING_FIELD in value
    value = [name for name in value if name != RATING_FIELD]
    unknown = sorted(set(value) - set(PUBLIC_REFERENCE_FIELDS))
    if unknown:
        raise ValueError(f"homePage.references.fields names fields that are not public: {', '.join(unknown)}")
    missing = [name for name in REQUIRED_PUBLISHED_FIELDS if name not in value]
    if missing:
        raise ValueError(f"homePage.references.fields must include {', '.join(missing)}")
    return tuple(name for name in PUBLIC_REFERENCE_FIELDS if name in value or name in ALWAYS_PUBLISHED_FIELDS), rated


def _paging(value: Any) -> PagingSettings | None:
    if value is None or value is False:
        return None
    if value is True:
        return PagingSettings()
    if not isinstance(value, Mapping):
        raise ValueError("homePage.references.paging must be true, false or an object")
    _only(value, ("pageSize",), "homePage.references.paging")
    return PagingSettings(page_size=_whole_number(value.get("pageSize", DEFAULT_PAGE_SIZE), "homePage.references.paging.pageSize", 4))


def _section_names(value: Any) -> tuple[str, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list) or not value or not all(isinstance(name, str) and name for name in value):
        raise ValueError("homePage.homeSections must be a list of section names or null")
    if len(set(value)) != len(value):
        raise ValueError("homePage.homeSections names a section twice")
    return tuple(value)


def _forum_settings(raw: Any) -> ForumSettings:
    if not isinstance(raw, Mapping):
        raise ValueError("homePage.forum must be an object")
    _only(raw, ("threadBase", "index", "posting"), "homePage.forum")
    index_raw = _section(raw, "index", "homePage.forum")
    _only(index_raw, ("pageSize",), "homePage.forum.index")
    base = raw.get("threadBase", DEFAULT_THREAD_BASE)
    if not isinstance(base, str) or not base.strip("/"):
        raise ValueError("homePage.forum.threadBase must be a path segment such as conversations")
    posting = raw.get("posting")
    if posting is not None and not isinstance(posting, Mapping):
        raise ValueError("homePage.forum.posting must be an object or null")
    return ForumSettings(
        thread_base=base.strip("/"),
        index_page_size=_whole_number(index_raw.get("pageSize", DEFAULT_INDEX_PAGE_SIZE), "homePage.forum.index.pageSize", 1),
        posting=posting,
    )


def home_page_settings_from_mapping(raw: Any) -> HomePageSettings:
    if not isinstance(raw, Mapping):
        raise ValueError("homePage must be an object")
    _only(raw, ("layout", "perSection", "homeLead", "homeSections", "references", "threads", "freshness", "forum"), "homePage")
    defaults = HomePageSettings()
    layout = raw.get("layout", defaults.layout)
    if layout not in LAYOUTS:
        raise ValueError(f"homePage.layout must be one of {', '.join(LAYOUTS)}")
    references_raw = _section(raw, "references", "homePage")
    _only(references_raw, ("corpus", "fields", "defaultCount", "recommendedThreshold", "paging"), "homePage.references")
    threads_raw = _section(raw, "threads", "homePage")
    _only(threads_raw, ("enabled", "authors", "anonymousLabel"), "homePage.threads")
    freshness_raw = _section(raw, "freshness", "homePage")
    _only(freshness_raw, ("debounceSeconds", "threadDebounceSeconds", "intervalHours", "purge"), "homePage.freshness")
    corpus = references_raw.get("corpus")
    if corpus is not None and (not isinstance(corpus, str) or not corpus.strip()):
        raise ValueError("homePage.references.corpus must be a corpus id")
    threshold = references_raw.get("recommendedThreshold", defaults.references.recommended_threshold)
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
        raise ValueError("homePage.references.recommendedThreshold must be a number from 0 to 1")
    authors = threads_raw.get("authors", defaults.threads.authors)
    if authors not in THREAD_AUTHOR_POLICIES:
        raise ValueError(f"homePage.threads.authors must be one of {', '.join(THREAD_AUTHOR_POLICIES)}")
    label = threads_raw.get("anonymousLabel", defaults.threads.anonymous_label)
    if not isinstance(label, str) or not label.strip() or "@" in label:
        raise ValueError("homePage.threads.anonymousLabel must be a short label without an @")
    interval = freshness_raw.get("intervalHours", defaults.freshness.interval_hours)
    if interval is not None and (isinstance(interval, bool) or not isinstance(interval, (int, float)) or interval <= 0):
        raise ValueError("homePage.freshness.intervalHours must be a positive number or null")
    fields, rated = _fields(references_raw.get("fields", "all"))
    return HomePageSettings(
        layout=layout,
        per_section=_whole_number(raw.get("perSection", defaults.per_section), "homePage.perSection", 1),
        home_lead=_flag(raw.get("homeLead", defaults.home_lead), "homePage.homeLead"),
        home_sections=_section_names(raw.get("homeSections")),
        references=ReferencesSettings(
            corpus=corpus.strip() if corpus else None,
            fields=fields,
            rated=rated,
            default_count=_whole_number(references_raw.get("defaultCount", defaults.references.default_count), "homePage.references.defaultCount", 1),
            recommended_threshold=float(threshold),
            paging=_paging(references_raw.get("paging")),
        ),
        threads=ThreadsSettings(
            enabled=_flag(threads_raw.get("enabled", defaults.threads.enabled), "homePage.threads.enabled"),
            authors=authors,
            anonymous_label=label.strip(),
        ),
        forum=_forum_settings(raw["forum"]) if raw.get("forum") is not None else None,
        freshness=FreshnessSettings(
            debounce_seconds=_whole_number(freshness_raw.get("debounceSeconds", defaults.freshness.debounce_seconds), "homePage.freshness.debounceSeconds", 0),
            thread_debounce_seconds=_whole_number(
                freshness_raw.get("threadDebounceSeconds", defaults.freshness.thread_debounce_seconds), "homePage.freshness.threadDebounceSeconds", 1
            ),
            interval_hours=float(interval) if interval is not None else None,
            purge=_flag(freshness_raw.get("purge", defaults.freshness.purge), "homePage.freshness.purge"),
        ),
    )
