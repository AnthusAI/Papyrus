import type { MonitorTypeSpec } from "./monitors-client";

/** The declared table of monitor types (`monitor_types.py`, answered by `monitorsRead types`), copied for the demo workspace and the local preview. */
export const DEMO_MONITOR_TYPES: Record<string, MonitorTypeSpec> = {
  "feed": {
    "label": "Feed",
    "collects": "Any RSS or Atom feed on an allowed host: a lab's blog, a paper feed, a site's own feed.",
    "cost": "Free. One public feed.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "sourceUrl",
        "kind": "text",
        "needed": true,
        "help": "The feed's address."
      },
      {
        "name": "sourceName",
        "kind": "text",
        "needed": false,
        "help": "The name shown for the source."
      }
    ]
  },
  "hn-rss": {
    "label": "Hacker News",
    "collects": "The Hacker News front-page feed, as candidate References.",
    "cost": "Free. Reads one public feed; it has no token and no budget.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      }
    ]
  },
  "huggingface-models": {
    "label": "Hugging Face Hub",
    "collects": "New models on the Hugging Face Hub that match the monitor's filters.",
    "cost": "Free. The Hub's public API, which rate limits; a pass that is limited stops early and continues next time.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "search",
        "kind": "text",
        "needed": false,
        "help": "A search term."
      },
      {
        "name": "sort",
        "kind": "text",
        "needed": false,
        "help": "The Hub's sort order."
      },
      {
        "name": "lookbackDays",
        "kind": "whole number",
        "needed": false,
        "help": "How many days back to look."
      },
      {
        "name": "pageSize",
        "kind": "whole number",
        "needed": false,
        "help": "The API's page size."
      }
    ]
  },
  "huggingface-papers": {
    "label": "Hugging Face Papers",
    "collects": "The Hugging Face daily papers list.",
    "cost": "Free. The public daily papers API.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "lookbackDays",
        "kind": "whole number",
        "needed": false,
        "help": "How many days back to look."
      },
      {
        "name": "pageSize",
        "kind": "whole number",
        "needed": false,
        "help": "The API's page size."
      }
    ]
  },
  "ttab-decisions": {
    "label": "TTAB Reading Room",
    "collects": "Final decisions of the USPTO Trademark Trial and Appeal Board, each routed straight to the configured publications.",
    "cost": "Free. A public search API; it has no token and no budget.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "lookbackDays",
        "kind": "whole number",
        "needed": false,
        "help": "How many days back to look (1 to 180; 30 by default)."
      },
      {
        "name": "finalDecisionsOnly",
        "kind": "true or false",
        "needed": false,
        "help": "Only final decisions (the default)."
      },
      {
        "name": "precedentialLookbackDays",
        "kind": "whole number",
        "needed": false,
        "help": "Also re-check precedential designations over this many days (0 is off; longer than lookbackDays, up to 365)."
      },
      {
        "name": "pageSize",
        "kind": "whole number",
        "needed": false,
        "help": "The source API's page size, 1 to 1000."
      }
    ]
  },
  "web-search": {
    "label": "Web search",
    "collects": "New pages found by web search, one query for each Section and one for the whole site (the queries are records of the monitor, approved before they are searched).",
    "cost": "Paid by the search provider for each query. The monitor never pays twice for the same search; its spend is on its run receipts.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "topic",
        "kind": "text",
        "needed": false,
        "help": "The search topic kind (news by default)."
      },
      {
        "name": "startDate",
        "kind": "text",
        "needed": false,
        "help": "The first day to search, YYYY-MM-DD."
      },
      {
        "name": "candidateGroup",
        "kind": "text",
        "needed": false,
        "help": "A name that groups the candidates of several monitors."
      },
      {
        "name": "searchProviders",
        "kind": "list of text",
        "needed": false,
        "help": "The providers to search, in order."
      },
      {
        "name": "excludeDomains",
        "kind": "list of text",
        "needed": false,
        "help": "Domains never searched."
      }
    ]
  },
  "x-bookmarks": {
    "label": "X Bookmarks",
    "collects": "The links in the posts the site's X account has bookmarked. Each link is accepted as a Reference, because a person chose it.",
    "cost": "Paid per post and user read, counted against the site's X read allowance before each page is read; an exhausted allowance stops the run.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "accountId",
        "kind": "text",
        "needed": true,
        "help": "The numeric X account id."
      },
      {
        "name": "siteId",
        "kind": "text",
        "needed": true,
        "help": "The site whose X connection reads the account."
      },
      {
        "name": "binding",
        "kind": "object",
        "needed": false,
        "help": "Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId."
      },
      {
        "name": "xRead",
        "kind": "object",
        "needed": false,
        "help": "The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice."
      }
    ]
  },
  "x-likes": {
    "label": "X Likes",
    "collects": "The links in the posts the site's X account has liked. Each link is accepted as a Reference, because a person chose it.",
    "cost": "Paid per post and user read, counted against the site's X read allowance before each page is read; an exhausted allowance stops the run.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "accountId",
        "kind": "text",
        "needed": true,
        "help": "The numeric X account id."
      },
      {
        "name": "siteId",
        "kind": "text",
        "needed": true,
        "help": "The site whose X connection reads the account."
      },
      {
        "name": "binding",
        "kind": "object",
        "needed": false,
        "help": "Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId."
      },
      {
        "name": "xRead",
        "kind": "object",
        "needed": false,
        "help": "The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice."
      }
    ]
  },
  "x-news": {
    "label": "X news (Grok summaries)",
    "collects": "News stories X summarises, by Section, by searches the site writes, or from the account's personalized trends; each is a candidate Reference labelled as an X summary written by Grok.",
    "cost": "Paid per story returned and per trends request, reserved against the site's X read allowance before each call; a call that would pass it is not made. X lists no price for news search yet, so the story price is an estimate.",
    "settings": [
      {
        "name": "enabled",
        "kind": "true or false",
        "needed": false,
        "help": "Whether the monitor runs. A disabled monitor is skipped, even by a manual run."
      },
      {
        "name": "intervalSeconds",
        "kind": "whole number",
        "needed": true,
        "help": "Seconds between runs, at least 60. The shared tick still decides when a run can start."
      },
      {
        "name": "runAt",
        "kind": "text",
        "needed": false,
        "help": "A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval."
      },
      {
        "name": "binding",
        "kind": "object",
        "needed": true,
        "help": "Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId."
      },
      {
        "name": "xRead",
        "kind": "object",
        "needed": true,
        "help": "The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice, and optionally newsStoryPrice and trendsPrice."
      },
      {
        "name": "newsModes",
        "kind": "object",
        "needed": false,
        "help": "The modes (sections, searches, trends), each with everyDays, windowHours (1 to 720) and its own settings."
      }
    ]
  }
};
