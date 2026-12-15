# Set up and change monitors, every type but X news

A monitor is data: its type, settings, routing and whether it runs are changed with commands that go through the site's own API, on the command line and over MCP. Nothing is a file in Git or a stack parameter. Everything a monitor collects arrives as a pending Reference for an editor to accept or reject. X news has its own guide: `papyrus guide x-news-monitors`.

## Look first

```
papyrus monitors list
papyrus monitors status hn
```

`status` shows the monitor's type, settings, routing, whether it is enabled and when it runs next.

## Create, change, enable

A new monitor is created disabled. A refusal lists every problem at once, so fix them together.

```
papyrus monitors create labs-feed --type feed --settings '{"intervalSeconds": 21600, "sourceUrl": "https://example.org/feed.xml", "sourceName": "Example labs"}' --routing '{"publicationId": "mine", "site": "mine.example", "corpusId": "knowledge-corpus-mine"}'
papyrus monitors update labs-feed --settings '{"intervalSeconds": 43200}'
papyrus monitors enable labs-feed
papyrus monitors run labs-feed
papyrus monitors status labs-feed
```

`run` starts one run in the background; read the result with `status`. `disable` stops the monitor. On a shared monitor (Hacker News, papers, TTAB) a site changes only its own routing entry, and `disable` and `enable` pause and resume it for your site only; the shared source needs an admin with `--scope all`.

## The types

Every type takes `enabled`, `intervalSeconds` (at least 60) and an optional `runAt` (a time of day with a time zone, in place of every interval). The rest, and what each costs:

| Type | Collects | Settings it adds | Cost |
| --- | --- | --- | --- |
| `hn-rss` | The Hacker News front page | none | Free |
| `ttab-decisions` | Final USPTO TTAB decisions, routed straight to the configured publications | `lookbackDays`, `finalDecisionsOnly`, `precedentialLookbackDays`, `pageSize` | Free |
| `huggingface-models` | New models on the Hugging Face Hub | `search`, `sort`, `lookbackDays`, `pageSize` | Free (the Hub rate limits; a limited pass stops early) |
| `huggingface-papers` | The Hugging Face daily papers list | none | Free |
| `feed` | Any RSS or Atom feed on an allowed host | `sourceUrl` (required), `sourceName` | Free |
| `web-search` | New pages found by web search, one query for each Section and one for the whole site | `topic`, `startDate`, `candidateGroup`, `searchProviders`, `excludeDomains` | Paid by the search provider for each query |
| `x-likes` and `x-bookmarks` | The links in posts the site's X account liked or bookmarked, accepted as References | `accountId` and `siteId` (required), `binding`, `xRead` | Paid per post and user read against the site's X read allowance |

Only an admin writes an X monitor's `binding` and `xRead` (spend settings); every change is audited. The full list of settings of every type, with what each does, is in `docs/sources-and-monitoring.md` (Monitor types: reference).

## Routing and relevance

Routing says which publication receives what a monitor collects, and whether a person's judgment is needed. Most monitors ask the site's Cyclotron which items the site wants and deliver only those, as pending References. A direct monitor (TTAB) delivers every item. A site's routing mode, dry run or live, is its own to set: a dry run writes nothing to the site.
