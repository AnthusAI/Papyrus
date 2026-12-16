"""X news monitors: what a site asks X's news and trends endpoints, how often, how far back and at what cost (PPY-596f35).

One more source type of the existing X monitor family (``x-news``, beside ``x-bookmarks`` and ``x-likes``), read through the site's existing X connection and spent
against the site's existing X read allowance. Three modes, each with its own frequency and its own lookback window:

* ``sections``: one news search for each of the site's Sections, the query built from that Section's own curation (its title and core concepts), so it follows the
  Section as editors curate it. A Section with fewer recent References asks for more results, in proportion, so the thin ones are filled in.
* ``searches``: the queries the site writes.
* ``trends``: the connected account's personalized trends, optionally each handed to a news search.

This module holds the rules and no I/O: the configuration, when a mode is due, the query and result count for each Section, the metering of a call before it is made and
the Reference candidate a news story becomes. ``x_news_read.py`` makes the calls; ``x_news_runtime.py`` binds them to the stack.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Mapping

from ..monitoring import SourceItem
from .x_account import AnnouncementError

X_NEWS = "x-news"
MODES = ("sections", "searches", "trends")
DAY_SECONDS = 86_400
DUE_SLACK_SECONDS = 60
MIN_WINDOW_HOURS, MAX_WINDOW_HOURS = 1, 720          # X's max_age_hours
MIN_RESULTS, MAX_RESULTS = 1, 100                    # X's max_results
MAX_QUERY_CHARS = 2048                               # X's query length
DEFAULT_EVERY_DAYS = 7                               # Ryan, 2026-12-14: these run weekly unless the site says otherwise
DEFAULT_BASE_RESULTS = 10                            # X's own default for max_results
DEFAULT_NEWS_RESULTS_PER_TREND = 5
SUMMARY_LABEL = "X news summary (written by Grok from posts on X, not Papyrus reporting)"
DEFAULT_TRENDS_PRICE = Decimal("0.010")              # the published price of one Trends request (docs.x.com pricing, 2026-12-14)
MODE_KEYS = {
    "sections": {"enabled", "everyDays", "windowHours", "sectionIds", "baseResults", "countDays"},
    "searches": {"enabled", "everyDays", "windowHours", "queries", "maxResults"},
    "trends": {"enabled", "everyDays", "windowHours", "followWithNews", "newsResultsPerTrend"},
}
FOOTER = "No call was made over budget."


def _whole(value: Any, label: str, low: int, high: int | None = None, *, unit: str = "") -> int:
    if type(value) is not int or value < low or (high is not None and value > high):
        span = f"between {low} and {high}" if high is not None else f"at least {low}"
        raise ValueError(f"{label} must be a whole number {span}{unit}.")
    return value


def window_default(every_days: int) -> int:
    """The lookback that matches the frequency (weekly looks back seven days, daily one day), held to X's limit of 720 hours."""
    return min(MAX_WINDOW_HOURS, every_days * 24)


def validate_modes(raw: Any) -> dict[str, dict]:
    """The ``newsModes`` of a monitor's config, checked and filled in. A mode that is absent is off. Each mode holds its own ``everyDays`` and ``windowHours``."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("newsModes must be an object naming the modes: " + ", ".join(MODES) + ".")
    unknown = sorted(set(raw) - set(MODES))
    if unknown:
        raise ValueError(f"Unknown X news mode {unknown[0]!r}; the modes are {', '.join(MODES)}.")
    modes = {}
    for name, body in raw.items():
        if not isinstance(body, dict):
            raise ValueError(f"The {name} mode must be an object.")
        extra = sorted(set(body) - MODE_KEYS[name])
        if extra:
            raise ValueError(f"The {name} mode has no setting {extra[0]!r}.")
        every = _whole(body.get("everyDays", DEFAULT_EVERY_DAYS), f"The {name} mode's everyDays", 1, unit=" of days")
        window = _whole(body.get("windowHours", window_default(every)), f"The {name} mode's windowHours", MIN_WINDOW_HOURS, MAX_WINDOW_HOURS,
                        unit=" of hours (X looks back from 1 hour to 720 hours, 30 days)")
        mode = {"enabled": body.get("enabled", True) is not False, "everyDays": every, "windowHours": window}
        if name == "sections":
            ids = body.get("sectionIds")
            if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, str) and i.strip() for i in ids)):
                raise ValueError("sectionIds must be a list of Section ids, or left out for every enabled Section.")
            mode.update(sectionIds=list(dict.fromkeys(i.strip() for i in ids)) if ids is not None else None,
                        baseResults=_whole(body.get("baseResults", DEFAULT_BASE_RESULTS), "baseResults", MIN_RESULTS, MAX_RESULTS),
                        countDays=_whole(body.get("countDays", 30), "countDays", 1, 3650, unit=" of days"))
        elif name == "searches":
            queries = body.get("queries", [])
            if not isinstance(queries, list) or not all(isinstance(q, str) and 1 <= len(q.strip()) <= MAX_QUERY_CHARS for q in queries):
                raise ValueError(f"queries must be a list of searches of 1 to {MAX_QUERY_CHARS} characters each.")
            mode.update(queries=list(dict.fromkeys(q.strip() for q in queries)),
                        maxResults=_whole(body.get("maxResults", DEFAULT_BASE_RESULTS), "maxResults", MIN_RESULTS, MAX_RESULTS))
        else:
            mode.update(followWithNews=body.get("followWithNews", False) is True,
                        newsResultsPerTrend=_whole(body.get("newsResultsPerTrend", DEFAULT_NEWS_RESULTS_PER_TREND), "newsResultsPerTrend", MIN_RESULTS, MAX_RESULTS))
        modes[name] = mode
    return modes


# --- the monitor's own settings: binding and read allowance, as data ---------------------------------------------------------------

BINDING_KEYS = ("publication", "corpusId", "endpoint", "tenantId", "siteId", "accountId")
READ_KEYS = ("connectionFunction", "cycleCap", "cycleDay", "postPrice", "userPrice", "newsStoryPrice", "trendsPrice")


def validate_settings(binding: Any, x_read: Any) -> tuple[dict, dict]:
    """The monitor's binding (which site, library and X account) and the read allowance it spends from (the cap, the billing cycle day and the prices), checked together:
    every problem is listed in one refusal. These are the monitor's own data, changed only through the command that validates them (Ryan, 2026-12-14: monitor settings are
    data behind the normal API, not stack parameters or files in Git)."""
    from .opportunity_search import amount

    problems = []
    binding = binding if isinstance(binding, dict) else {}
    x_read = x_read if isinstance(x_read, dict) else {}
    for key in BINDING_KEYS:
        if not isinstance(binding.get(key), str) or not binding[key].strip():
            problems.append(f"binding.{key} is needed")
    if isinstance(binding.get("accountId"), str) and binding["accountId"] and not re.fullmatch(r"[0-9]{1,19}", binding["accountId"]):
        problems.append("binding.accountId is the numeric X account id")
    if isinstance(x_read.get("connectionFunction"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,140}", x_read["connectionFunction"]):
        pass
    else:
        problems.append("xRead.connectionFunction is the name of the site's X connection function")
    day = x_read.get("cycleDay")
    if type(day) is not int or not 1 <= day <= 31:
        problems.append("xRead.cycleDay is the day of the month (1 to 31) the X billing cycle starts")
    for key, needed in (("cycleCap", True), ("postPrice", True), ("userPrice", True), ("newsStoryPrice", False), ("trendsPrice", False)):
        if x_read.get(key) is None and not needed:
            continue
        try:
            amount(x_read.get(key), f"xRead.{key}")
        except AnnouncementError as error:
            problems.append(error.message.rstrip("."))
    extra = sorted((set(binding) - set(BINDING_KEYS)) | {f"xRead.{k}" for k in set(x_read) - set(READ_KEYS)})
    problems += [f"{key} is not a setting" for key in extra]
    if problems:
        raise ValueError("Refused: " + "; ".join(problems) + ".")
    return ({k: binding[k].strip() for k in BINDING_KEYS},
            {k: (x_read[k] if k in ("connectionFunction", "cycleDay") else str(x_read[k])) for k in READ_KEYS if x_read.get(k) is not None})


# --- when a mode runs ----------------------------------------------------------------------------------------------------------

def _date(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()


def next_run_at(mode: Mapping, last_run: float | None) -> float | None:
    """When a mode is next due (seconds), None when it has never run (it is due now)."""
    return None if last_run is None else float(last_run) + mode["everyDays"] * DAY_SECONDS


def is_due(mode: Mapping, state: Mapping | None, now: float, manual: bool) -> tuple[bool, str | None]:
    """Whether a mode runs on this tick, and the plain reason when it does not. A manual run ignores the interval. The last run is the last one that finished its
    searches or stopped for the budget; a run that failed is tried again on the next tick."""
    if manual:
        return True, None
    last = (state or {}).get("lastRunAt")
    due = next_run_at(mode, last)
    if due is None or due - DUE_SLACK_SECONDS <= now:
        return True, None
    return False, f"skipped: not due until {_date(due)}"


def status_of(modes: Mapping[str, dict], state: Mapping | None) -> dict[str, dict]:
    """Each mode's frequency, window, last run and next run, for the monitor's status."""
    out = {}
    for name, mode in modes.items():
        last = ((state or {}).get(name) or {}).get("lastRunAt")
        due = next_run_at(mode, last)
        out[name] = {"enabled": mode["enabled"], "everyDays": mode["everyDays"], "windowHours": mode["windowHours"],
                     "lastRunAt": datetime.fromtimestamp(float(last), timezone.utc).isoformat() if last else None,
                     "nextRun": "when the next tick runs" if due is None else _date(due)}
    return out


# --- queries, one for each Section -----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class SectionProfile:
    """What the Section's own curation says about it: its names and core concepts, and how many References it took in lately."""
    section_id: str
    title: str
    terms: tuple[str, ...]
    recent_references: int


def _term(text: str) -> str:
    clean = " ".join(re.sub(r'["\\]', " ", str(text)).split())
    return f'"{clean}"' if re.search(r"[^A-Za-z0-9_]", clean) else clean


def section_query(profile: SectionProfile) -> str | None:
    """One X news query: the Section's terms joined by OR, held to X's 2048 characters by leaving off the last terms. None when the Section names nothing."""
    seen, terms = set(), []
    for text in (profile.title, *profile.terms):
        shown = _term(text)
        if shown and shown.lower() not in seen:
            seen.add(shown.lower())
            terms.append(shown)
    query = ""
    for shown in terms:
        grown = f"{query} OR {shown}" if query else shown
        if len(grown) > MAX_QUERY_CHARS:
            break
        query = grown
    return query or None


def allocate_results(profiles: list[SectionProfile], base: int) -> dict[str, int]:
    """How many news stories to ask for, for each Section: ``base`` for the busiest, and ``base`` times (busiest count + 1) / (its count + 1) for a thinner one, so a Section with
    half the recent References asks for twice as many, up to X's limit of 100. Only the Sections' own counts decide it."""
    busiest = max((p.recent_references for p in profiles), default=0)
    return {p.section_id: min(MAX_RESULTS, max(base, math.ceil(base * (busiest + 1) / (p.recent_references + 1)))) for p in profiles}


# --- a call, metered before it is made --------------------------------------------------------------------------------------------

class BudgetStop(Exception):
    """The next call would pass the site's X read allowance; nothing was asked of X."""


@dataclass
class Meter:
    """Counts every call into the site's allowance before it is made. ``reserve(amount)`` is the ledger's atomic reservation (False when the call would pass the cap);
    nothing is released, because a failed call may still have been billed."""
    reserve: Callable[[Decimal], bool]
    story_price: Decimal
    trends_price: Decimal
    calls: list[dict] = field(default_factory=list)
    reserved: Decimal = Decimal(0)

    def news(self, label: str, count: int) -> None:
        self._take("news", label, self.story_price * count)

    def trends(self) -> None:
        self._take("trends", "personalized trends", self.trends_price)

    def _take(self, kind: str, label: str, amount: Decimal) -> None:
        if not self.reserve(amount):
            raise BudgetStop(f"The next call ({kind}: {label}) would pass the site's X read budget, so it was not made. {FOOTER}")
        self.reserved += amount
        self.calls.append({"kind": kind, "label": label, "reservedUsd": str(amount)})


# --- a story becomes a candidate -------------------------------------------------------------------------------------------------

def post_url(post_id: str) -> str:
    return f"https://x.com/i/status/{post_id}"


def story_item(story: Mapping, *, mode: str, query: str, section_id: str | None = None) -> SourceItem | None:
    """The candidate Reference for one X news story, or None when X sent too little to file it. X gives a news story no address, so the Reference's address is its oldest related
    post (the lowest post id, which stays the same as the story grows) and the other posts are aliases, so a post already filed is the same document. The summary is Grok's:
    the label and X's disclaimer travel with it and the classifier, not this module, decides what kind of source it is."""
    news_id = str(story.get("id") or "")
    headline = " ".join(str(story.get("name") or "").split())
    posts = sorted({str(p.get("post_id")) for p in story.get("cluster_posts_results") or [] if isinstance(p, dict) and re.fullmatch(r"[0-9]{1,20}", str(p.get("post_id") or ""))},
                   key=int)
    if not re.fullmatch(r"[0-9]{1,30}", news_id) or not headline or not posts:
        return None
    lead = post_url(posts[0])
    details = {"xNews": {"id": news_id, "mode": mode, "query": query, "sectionId": section_id, "summary": story.get("summary"), "hook": story.get("hook"),
                         "category": story.get("category"), "keywords": story.get("keywords"), "contexts": story.get("contexts"),
                         "updatedAt": story.get("updated_at") or story.get("last_updated_at_ms"), "postIds": posts,
                         "summaryBy": SUMMARY_LABEL, "disclaimer": story.get("disclaimer")}}
    return SourceItem(f"x-news-{news_id}", headline, lead, lead, None, aliases=tuple(post_url(p) for p in posts[1:]), details=_without_none(details))


def _without_none(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_none(v) for k, v in value.items() if v is not None}
    return value


# --- one run ---------------------------------------------------------------------------------------------------------------------

@dataclass
class Outcome:
    items: list[SourceItem] = field(default_factory=list)
    modes: dict[str, dict] = field(default_factory=dict)     # the state to keep for each mode
    report: dict = field(default_factory=dict)               # what the receipt shows
    errors: list[dict] = field(default_factory=list)


def run(config: Mapping, state: Mapping | None, *, now: float, manual: bool, only: list[str] | None, meter: Meter, profiles: Callable[[dict], list[SectionProfile]],
        news: Callable[[str, int, int], list[dict]], trends: Callable[[], list[dict]]) -> Outcome:
    """Run every due mode once. ``news(query, max_results, window_hours)`` and ``trends()`` make the calls (after the meter has taken the amount); a refusal from X is raised as
    ``AnnouncementError`` and ends that mode with X's reason. A budget stop ends the run: the allowance is the site's, shared by every mode."""
    modes = validate_modes(config.get("newsModes"))
    outcome = Outcome(modes={k: dict(v) for k, v in (state or {}).items() if k in MODES})
    report: dict[str, dict] = {}
    seen: set[str] = set()
    halted = False

    def take(stories: list[dict], mode: str, query: str, section_id: str | None = None) -> int:
        added = 0
        for story in stories:
            item = story_item(story, mode=mode, query=query, section_id=section_id)
            if item is not None and item.source_id not in seen:
                seen.add(item.source_id)
                outcome.items.append(item)
                added += 1
        return added

    for name in (m for m in MODES if m in modes):
        mode = modes[name]
        if only and name not in only:
            continue
        if not mode["enabled"]:
            report[name] = {"status": "off"}
            continue
        due, why = is_due(mode, (state or {}).get(name), now, manual)
        if not due:
            report[name] = {"status": "skipped", "message": why, **status_of({name: mode}, state)[name]}
            continue
        if halted:
            report[name] = {"status": "stopped", "message": "An earlier call stopped for the budget."}
            continue
        entry = report[name] = {"status": "complete", "calls": 0, "stories": 0, "windowHours": mode["windowHours"]}
        try:
            if name == "sections":
                found = profiles(mode)
                sizes = allocate_results(found, mode["baseResults"])
                entry["sections"] = []
                for profile in found:
                    query = section_query(profile)
                    if query is None:
                        entry["sections"].append({"sectionId": profile.section_id, "skipped": "the Section names nothing to search for"})
                        continue
                    meter.news(profile.section_id, sizes[profile.section_id])
                    stories = news(query, sizes[profile.section_id], mode["windowHours"])
                    entry["calls"] += 1
                    entry["stories"] += len(stories)
                    entry["sections"].append({"sectionId": profile.section_id, "asked": sizes[profile.section_id], "recentReferences": profile.recent_references, "returned": len(stories),
                                              "new": take(stories, name, query, profile.section_id)})
            elif name == "searches":
                for query in mode["queries"]:
                    meter.news(query[:60], mode["maxResults"])
                    stories = news(query, mode["maxResults"], mode["windowHours"])
                    entry["calls"] += 1
                    entry["stories"] += len(stories)
                    take(stories, name, query)
            else:
                meter.trends()
                names = [str(t.get("trend_name")) for t in trends() if isinstance(t, dict) and t.get("trend_name")]
                entry["calls"] += 1
                entry["trends"] = names
                if mode["followWithNews"]:
                    for trend in names:
                        meter.news(trend[:60], mode["newsResultsPerTrend"])
                        stories = news(_term(trend), mode["newsResultsPerTrend"], mode["windowHours"])
                        entry["calls"] += 1
                        entry["stories"] += len(stories)
                        take(stories, name, trend)
            outcome.modes[name] = {"lastRunAt": int(now), "lastStatus": "complete"}
        except BudgetStop as stop:
            halted = True
            entry.update(status="budget", message=str(stop))
            outcome.modes[name] = {"lastRunAt": int(now), "lastStatus": "budget"}
            outcome.errors.append({"stage": "budget", "mode": name, "message": str(stop)[:300]})
        except AnnouncementError as error:
            entry.update(status="failed", message=error.message)
            outcome.errors.append({"stage": "fetch", "mode": name, "message": error.message[:300]})
    outcome.report = {"modes": report, "calls": meter.calls, "reservedUsd": str(meter.reserved), "storiesFiled": len(outcome.items)}
    return outcome
