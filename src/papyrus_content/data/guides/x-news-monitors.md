# Set up and change monitors, X news first

A monitor is data: its type, settings, routing and whether it runs are changed with commands that go through the site's own API, on the command line and over MCP. Nothing is a file in Git or a stack parameter. `papyrus monitors status ID` shows one; every type's settings are in `docs/sources-and-monitoring.md` (Monitor types: reference).

## Create, change, enable

A new monitor is created disabled. A refusal lists every problem at once.

```
papyrus monitors create news-mom --type x-news --settings '{"binding": {"publication": "mine", "corpusId": "knowledge-corpus-mine", "endpoint": "https://example.appsync-api.us-east-1.amazonaws.com/graphql", "tenantId": "mine", "siteId": "mine", "accountId": "1234567890"}, "xRead": {"connectionFunction": "connection", "cycleCap": "5.00", "cycleDay": 1, "postPrice": "0.005", "userPrice": "0.010"}, "newsModes": {"sections": {}}}' --routing '{"publicationId": "mine", "site": "mine.example", "corpusId": "knowledge-corpus-mine"}'
papyrus monitors update news-mom --settings '{"newsModes": {"sections": {"everyDays": 7, "windowHours": 168}}}'
papyrus monitors enable news-mom
papyrus monitors status news-mom
```

Only an admin writes an X monitor's `binding` and `xRead` (spend settings). On a shared monitor (Hacker News, feeds, papers) a site changes only its routing entry; the source needs an admin with `--scope all`.

## The X news modes

`newsModes` has up to three modes. `sections` searches news for each Section, built from the Section's own curation, asking for more stories for the thinner Sections. `searches` runs queries you write. `trends` reads the connected account's personalized trends (X Premium), optionally searching news for each. Each has `everyDays` (default 7) and `windowHours` (1 to 720; default the same number of days). Weekly over the last seven days, or daily over the last day, or any mix. A tick before a mode is due says "skipped: not due until <date>".

```
papyrus monitors update news-mom --settings '{"newsModes": {"searches": {"queries": ["a search"], "everyDays": 1, "windowHours": 24, "maxResults": 5}}}'
papyrus monitors run news-mom --mode searches
```

`monitors run` starts one run in the background: read the result with `monitors status`. On a shared monitor, `monitors disable` pauses it for your site only; `monitors enable` resumes.

## What it costs

Every call is counted against the site's X read budget before it is made; a call that would pass it is not made and the run says why. X lists no price for news search yet, so the story price is an estimate to check against the invoice. If X refuses personalized trends, the run says X's reason; nothing replaces the call.

## What a story looks like

The Reference is titled with the headline, addressed by the story's oldest post, and carries Grok's summary, X's disclaimer and the post ids. It is an X summary written by Grok, never our reporting: say so when you cite it.
