"""What each kind of monitor is: its settings, said once (PPY-596f35, Ryan 2026-12-14).

Every source type in ``monitoring.SOURCE_TYPES`` has one entry here: what it collects, the settings its config takes (name, kind, whether it is needed, a plain sentence) and what it costs
and is limited by. The console form, the command validation and the per-type reference in ``docs/sources-and-monitoring.md`` are all to be made from this table, so a new source type is
added once and appears everywhere. Today the table drives the reference and the completeness test (``monitor_types_test.py``); the validators in ``monitoring_cloud._validate_config``
still check the values. A setting kind is ``text``, ``whole number``, ``true or false``, ``list of text`` or ``object``.
"""
from __future__ import annotations

from typing import Any

COMMON = (
    ("enabled", "true or false", False, "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."),
    ("intervalSeconds", "whole number", True, "Seconds between runs, at least 60. The shared tick still decides when a run can start."),
    ("runAt", "text", False, "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."),
)

DEFAULT_TYPE = "hn-rss"   # the type of a record that names none: the Hacker News monitor's record was written before records had a type


def type_of(config) -> str:
    """The source type a monitor's record means: its ``sourceType``, or the Hacker News feed's for a record that has none (the collector reads it the same way)."""
    return str((config or {}).get("sourceType") or DEFAULT_TYPE)


TYPES: dict[str, dict[str, Any]] = {
    "hn-rss": {
        "collects": "The Hacker News front-page feed, as candidate References.",
        "settings": (),
        "cost": "Free. Reads one public feed; it has no token and no budget.",
    },
    "ttab-decisions": {
        "collects": "Final decisions of the USPTO Trademark Trial and Appeal Board, each routed straight to the configured publications.",
        "settings": (("lookbackDays", "whole number", False, "How many days back to look (1 to 180; 30 by default)."),
                     ("finalDecisionsOnly", "true or false", False, "Only final decisions (the default)."),
                     ("precedentialLookbackDays", "whole number", False, "Also re-check precedential designations over this many days (0 is off; longer than lookbackDays, up to 365)."),
                     ("pageSize", "whole number", False, "The source API's page size, 1 to 1000.")),
        "cost": "Free. A public search API; it has no token and no budget.",
    },
    "huggingface-models": {
        "collects": "New models on the Hugging Face Hub that match the monitor's filters.",
        "settings": (("search", "text", False, "A search term."), ("sort", "text", False, "The Hub's sort order."), ("lookbackDays", "whole number", False, "How many days back to look."),
                     ("pageSize", "whole number", False, "The API's page size.")),
        "cost": "Free. The Hub's public API, which rate limits; a pass that is limited stops early and continues next time.",
    },
    "huggingface-papers": {
        "collects": "The Hugging Face daily papers list.",
        "settings": (("lookbackDays", "whole number", False, "How many days back to look."), ("pageSize", "whole number", False, "The API's page size.")),
        "cost": "Free. The public daily papers API.",
    },
    "feed": {
        "collects": "Any RSS or Atom feed on an allowed host: a lab's blog, a paper feed, a site's own feed.",
        "settings": (("sourceUrl", "text", True, "The feed's address."), ("sourceName", "text", False, "The name shown for the source.")),
        "cost": "Free. One public feed.",
    },
    "web-search": {
        "collects": "New pages found by web search, one query for each Section and one for the whole site (the queries are records of the monitor, approved before they are searched).",
        "settings": (("topic", "text", False, "The search topic kind (news by default)."), ("startDate", "text", False, "The first day to search, YYYY-MM-DD."),
                     ("candidateGroup", "text", False, "A name that groups the candidates of several monitors."), ("searchProviders", "list of text", False, "The providers to search, in order."),
                     ("excludeDomains", "list of text", False, "Domains never searched.")),
        "cost": "Paid by the search provider for each query. The monitor never pays twice for the same search; its spend is on its run receipts.",
    },
    "x-bookmarks": {
        "collects": "The links in the posts the site's X account has bookmarked. Each link is accepted as a Reference, because a person chose it.",
        "settings": (("accountId", "text", True, "The numeric X account id."), ("siteId", "text", True, "The site whose X connection reads the account."),
                     ("binding", "object", False, "Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId."),
                     ("xRead", "object", False, "The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice.")),
        "cost": "Paid per post and user read, counted against the site's X read allowance before each page is read; an exhausted allowance stops the run.",
    },
    "x-likes": {
        "collects": "The links in the posts the site's X account has liked. Each link is accepted as a Reference, because a person chose it.",
        "settings": (("accountId", "text", True, "The numeric X account id."), ("siteId", "text", True, "The site whose X connection reads the account."),
                     ("binding", "object", False, "Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId."),
                     ("xRead", "object", False, "The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice.")),
        "cost": "Paid per post and user read, counted against the site's X read allowance before each page is read; an exhausted allowance stops the run.",
    },
    "x-news": {
        "collects": "News stories X summarises, by Section, by searches the site writes, or from the account's personalized trends; each is a candidate Reference labelled as an X summary written by Grok.",
        "settings": (("binding", "object", True, "Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId."),
                     ("xRead", "object", True, "The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice, and optionally newsStoryPrice and trendsPrice."),
                     ("newsModes", "object", False, "The modes (sections, searches, trends), each with everyDays, windowHours (1 to 720) and its own settings.")),
        "cost": "Paid per story returned and per trends request, reserved against the site's X read allowance before each call; a call that would pass it is not made. X lists no price for news search yet, so the story price is an estimate.",
    },
}


def settings_of(source_type: str) -> tuple[tuple[str, str, bool, str], ...]:
    """Every setting a monitor of this type takes: the common ones, then its own."""
    return (*COMMON, *TYPES[source_type]["settings"])


def reference_markdown(source_type: str) -> str:
    """The reference entry of one type, as the docs show it."""
    from .monitoring import SOURCE_TYPES

    entry = TYPES[source_type]
    rows = "\n".join(f"| `{name}` | {kind} | {'yes' if needed else 'no'} | {text} |" for name, kind, needed, text in settings_of(source_type))
    return (f"### `{source_type}` ({SOURCE_TYPES[source_type]['name']})\n\n**Collects.** {entry['collects']}\n\n| Setting | Kind | Needed | What it does |\n| --- | --- | --- | --- |\n{rows}\n\n"
            f"**Cost and limits.** {entry['cost']}\n")


START, END = "<!-- generated:monitor-types -->", "<!-- /generated:monitor-types -->"


def reference_region() -> str:
    from .monitoring import SOURCE_TYPES

    return START + "\n" + "\n".join(reference_markdown(name) for name in SOURCE_TYPES) + END


def regenerate(path) -> bool:
    """Rewrite the generated region of the docs page from the table; True when it changed. ``python -m papyrus_content.monitor_types docs/sources-and-monitoring.md``."""
    text = path.read_text()
    start, end = text.index(START), text.index(END) + len(END)
    new = text[:start] + reference_region() + text[end:]
    if new != text:
        path.write_text(new)
    return new != text


if __name__ == "__main__":
    import sys
    from pathlib import Path

    print("rewritten" if regenerate(Path(sys.argv[1])) else "up to date")
