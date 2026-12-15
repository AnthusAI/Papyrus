# X news monitors

Specifications: `features_backend/monitoring/x-news-monitors.feature`. Code: `src/papyrus_content/announcements/x_news*.py`, `src/papyrus_content/monitoring_x_news.py`. Board: PPY-596f35.

An X news monitor asks X's news endpoint what people are saying about a site's subjects, and files each story X summarises as a candidate Reference, through the same monitor, router and Cyclotron path as the Hacker News and web-search monitors. It is one more source type (`x-news`) of the X monitor family that already reads a site's saved posts (`x-bookmarks`, `x-likes`; [saved posts](opportunities-x-saved-monitors.md)). It uses the same X connection (the account the site announces from), the same spend ledger and the same X read budget. There is no second connection and no second budget.

## The three modes

Each mode is on only when the monitor's config names it, and each has its own frequency and its own lookback window.

- **`sections`** (by Section). One news search for each of the site's enabled Sections (or the ones named). The query is built from the Section's own curation: its short title and the names and aliases of its accepted core concepts, joined by OR and held to X's 2048 characters. Nothing about a subject is in code, so the query follows the Section as editors and the automatic curation change it. A Section with fewer References over the last `countDays` days (30 by default) asks X for more stories, in proportion: `baseResults` for the busiest Section, and `baseResults x (busiest count + 1) / (its count + 1)` for a thinner one, up to X's limit of 100. The counts are one index query for each Section, never a scan.
- **`searches`**. The queries the site writes, each with `maxResults`.
- **`trends`**. The connected account's personalized trends (needs X Premium on that account; if X refuses, the run records X's own reason and nothing replaces the call). With `followWithNews` each trend name is also searched for news (`newsResultsPerTrend` stories each).

## How often, and how far back

The monitor still wakes on the stack's shared tick (twice a day). Each mode runs only when its own interval has passed since its last run:

- `everyDays` (default **7**): a daily mode `1`, a weekly one `7`. On a tick that is too early the receipt says `skipped: not due until <date>` and no call is made.
- `windowHours` (X's `max_age_hours`, 1 to 720; default the same as the interval, so weekly looks back 7 days and daily 1 day, held to 720): independent of the interval. Weekly with the last seven days, daily with the last day, or weekly with the last day: any combination. A value outside 1 to 720 is refused in plain words. Overlapping windows are harmless: a story is one Reference, whatever the window.
- A **manual run ignores the interval** (`papyrus monitors run`).
- The last run of each mode is kept in the monitor's state (`modes`). A run that finished or stopped for the budget counts as that mode's run; a run X refused is tried again on the next tick.
- `papyrus monitors status ID` shows each mode's frequency, window, last run and next run.

Schedules are off until Always-on is ready, so an X news monitor runs only when you run it. Only a stack that names the monitor in its X monitor setting reads it on a tick.

## What a story becomes

X gives a news story an id, a headline (`name`), a summary, a hook, a category, contexts, keywords, the ids of the posts it summarises, Grok's disclaimer and an update time, and no address. So:

- the Reference's source id is `x-news-<id>`: the same story is one Reference however often and from whichever mode, Section or window it is found;
- its address is the story's oldest post (`https://x.com/i/status/<post id>`; the oldest id stays the same as the story grows) and the other posts are aliases, so a post already filed as a Reference is the same document;
- the headline is the title; the summary, hook, category, keywords, contexts, post ids, query, mode and Section go in the discovery details under `xNews`, with `summaryBy` ("X news summary (written by Grok from posts on X, not Papyrus reporting)") and X's disclaimer. A Grok summary is never presented as our reporting;
- what kind of source it is (the evidence level and voice) is for the source-kind classifier, as for every Reference; the monitor does not set it.

The router decides relevance with the site's Cyclotron as for any monitor; its config is `infra/monitoring/router-config/x-news-mom.json` (off).

## Cost and the budget

Every call is counted against the site's X read allowance before it is made, atomically (spend purpose `news` beside `bookmarks` and `opportunities`; the cap, billing cycle day and prices are the monitor's own `xRead` settings). A news search reserves its worst case (stories asked for x the price of a story); a trends call reserves the price of one request. A call that would pass the allowance is not made; the run records why (`stage: budget`, the mode and the call) and ends. Reservations are not given back, because X may bill a failed call.

Prices are settings of the monitor (`xRead.newsStoryPrice` and `xRead.trendsPrice`). X's pricing page (docs.x.com, read 2026-12-14) lists no price for news search, so with no `newsStoryPrice` the entry's `postPrice` (a post read, 0.005 per story returned) stands in as an estimate; a Trends request is listed at 0.010 per request. Confirm both against the first invoice. Rate limits (docs.x.com): news search 200 per 15 minutes; personalized trends 10 per 15 minutes and 100 per day for a user.

Not built yet: a budget of its own for each monitor, per run and per cycle, and the spend on Today and the costs page (PPY-68b7d5).

## Commands

An X news monitor is one monitor type among the others: its settings are its record, changed with the monitor commands on the CLI and the MCP ([monitor settings as data](sources-and-monitoring.md#monitor-types-reference)).

```
papyrus monitors create news-mom --type x-news --settings '{"binding": {...}, "xRead": {...}, "newsModes": {"sections": {}}}' --routing '{"publicationId": "mine", "site": "mine.example", "corpusId": "knowledge-corpus-mine"}'
papyrus monitors update news-mom --settings '{"newsModes": {"sections": {"everyDays": 1, "windowHours": 24, "sectionIds": ["a-section-id"]}}}'
papyrus monitors update news-mom --settings '{"newsModes": {"searches": {"queries": ["first search", "second search"], "maxResults": 10}}}'
papyrus monitors update news-mom --settings '{"newsModes": {"trends": {"followWithNews": true}}}'
papyrus monitors enable news-mom
papyrus monitors status news-mom
papyrus monitors run news-mom --mode searches
```

`binding` (publication, corpusId, endpoint, tenantId, siteId, accountId) and `xRead` (connectionFunction, cycleCap, cycleDay, postPrice, userPrice, optionally newsStoryPrice and trendsPrice) are spend settings: only an admin writes them, every change is audited with its before and after, and a problem in any setting is listed in one refusal. `newsModes` replaces the whole object, so send every mode you want to keep. Every command uses your `papyrus login` session and the site's own API, on the command line and over MCP. `monitors run` starts one run in the background (the collector can take longer than the API waits); read its result with `monitors status`.

## Where it runs

The collector Lambda runs the mode logic and meters each call. It asks the site's announcements function (the `x-news-read` task: the token never leaves it) for each X call, and the router function (the `x-news-sections` task: it holds the site's IAM access; it reads the monitor's binding from its record) for each Section's terms and counts. The two tasks refuse any other site or account.
