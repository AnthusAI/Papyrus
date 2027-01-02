# Sources and monitoring

Specifications: [the monitoring chapter](../features_backend/monitoring/README.md) lists the features that prove what this page describes, in reading order.

Sources are where candidate material comes from. Everything that arrives becomes a pending `Reference` in the publication's References queue. A pending Reference is a candidate, not a decision: an editor accepts or rejects it. How relevance is suggested is in [steering-and-relevance.md](steering-and-relevance.md).

Status words used here: Live, Beta, Not built yet.

## Hacker News Monitor (Beta)

A monitor that watches the Hacker News feed and offers items to the publications that want them.

- **Collector.** A Lambda that runs on an EventBridge Scheduler schedule (see [The schedule setting](#the-schedule-setting)). It fetches the feed, dedupes by fingerprint, keeps a checkpoint and records receipts in a DynamoDB table. It holds no provider keys and writes nothing to any publication.
- **Router.** A second Lambda in the same stack, on its own schedule offset from the collector. It asks the shared Cyclotron which collected items each configured publication wants. It delivers only the items the relevance output labels `include`, as `pending` References with a provenance Message. It never creates an accepted Reference, and it never resets a human decision.
- **Modes.** The router config has `mode: dry-run` (no Cyclotron call, nothing written to a publication) and `mode: live`. Editor accepts and rejects can flow back to the Cyclotron as labels always in live mode for Cyclotron-decided monitors; there is no feedback switch.
- **Deployment.** Both Lambdas are in the `papyrus-monitoring` CloudFormation stack, which is applied by hand with a change set. It is not part of any site's backend deploy.

Beta because it is one monitor with one source, configured as data by an operator.

## TTAB decisions monitor (Beta)

A monitor that watches the USPTO TTAB Reading Room for new Board decisions and delivers every final decision to the publications it is configured for. First used by Distinctive Mark's TTAB rulings section.

- **Source.** The Reading Room's decision search (`sourceType: ttab-decisions`), a JSON POST over a rolling `lookbackDays` window (30 by default). Each final decision becomes one item: the opinion PDF is its canonical URL and the TTABVUE proceeding page its item page. A decision redesignated as precedential within the window is collected again as a new revision.
- **Direct routing.** The router config has `decisions: direct`: no relevance call, every collected item goes to every configured publication as a `pending` Reference, and the provenance Message says it came from the monitor's own rule. A rulings tracker wants every decision, so there is nothing to decide; notability comes later, from the publication's own review or Cyclotron. Direct monitors have no feedback.
- **Schedules.** It collects once a day (its `intervalSeconds`; the schedule wakes it every 6 hours) and routes hourly.

Details: [monitoring-cloud.md](monitoring-cloud.md) (stack, table layout, router, operating notes), [monitoring-hn-pilot.md](monitoring-hn-pilot.md) (the earlier local worker, `papyrus monitors run-worker` and `papyrus monitors show-checkpoint`), and the router config example in [monitoring-router-config.example.json](monitoring-router-config.example.json).

## Adding a reference by hand (Live)

- **From the newsroom.** The References tab has an "Add a reference" area with "Paste a URL" and, when the host supplies it, "Import a file". A pasted URL becomes a pending Reference at once (the address is its title until the page is captured) and a prediction is requested for it. The editor can accept it and give it 1 to 5 stars in the same dialog; those are their own decisions and train the site's Cyclotron like any other. "Import a file" primes the relevance Cyclotron, described in [cyclotron-priming.md](cyclotron-priming.md).
- **From the CLI.** `papyrus references create-from-catalog --status pending` creates pending References from a catalog file. With an editor session it goes through the `intakePendingReferences` action; an operator can use IAM credentials. See [reference-intake/user-session-intake.md](reference-intake/user-session-intake.md).

## Inbound email (Live)

An editor or other registered user can email a link to the publication's submission address. The message is stored as a `Message`, and the `submissions.email.process` procedure files the references it cites. The sender address must match a registered user's email. See [inbound-email-submissions.md](inbound-email-submissions.md).

## Slack (Live)

A Slack app is another channel to the same console agent that the web console and email use. Filing a reference happens on the person's intent, not automatically for every URL. See [slack-agent.md](slack-agent.md).

## Research dispatch and web search (Live)

Research assignments find candidate sources.

- `papyrus editions dispatch-research` creates research assignments for an edition.
- `papyrus assignments process-research-now` runs source discovery and proposal intake right away. A worked example with a schedule is [automation-ai-ml-academic-research-dispatch.md](automation-ai-ml-academic-research-dispatch.md).
- `papyrus assignments run-tavily-deep-research` and `papyrus assignments poll-tavily-deep-research` run Tavily Research tasks (`src/papyrus_newsroom/tavily_research.py`).
- `papyrus assignments research-multi <assignment>` runs `research.multi`, an opt-in mode an editor picks per assignment: one planned set of queries on every configured search provider, merged and synthesised into one research packet with per-provider contribution. It is never the default; see [automated-publication-research-workflow.md](automated-publication-research-workflow.md#multi-search-research-researchmulti).
- Web search for references goes through `papyrus_content.web_search` (providers `tavily`, `openai`, `perplexity`, `gemini`, `bedrock`), chosen by `WEB_SEARCH_PROVIDERS`, an ordered fallback chain such as `openai,tavily`; `tavily,perplexity,openai` is the default, cheapest first (Gemini is used where an operator names it). `src/papyrus_newsroom/web_search_providers.py` only shapes the answer for the research tools, and the payload's metadata records the chain, the provider that answered and why others were skipped. Keys: `<PROVIDER>_API_KEY` or the SSM SecureString named by `PAPYRUS_<PROVIDER>_KEY_PARAMETER` (standard names `/papyrus/search/<provider>-api-key`). See `docs/monitoring-cloud.md` for the failure kinds and the stack parameters.

How assignments work: [automated-publication-research-workflow.md](automated-publication-research-workflow.md) and [newsroom-operations.md](newsroom-operations.md).

## Source-site enrichers (Live)

When a reference points at a known kind of site, a plugin resolves its identifiers and finds the best text. The plugins in `src/papyrus_content/source_site_plugins.py` are DOI, ACM, arXiv, YouTube and ACL Anthology. Other URLs use the default path.

## The monitors (Live)

The collector reads the source types in `SOURCE_TYPES` (`src/papyrus_content/monitoring.py`): Hacker News (`hn-rss`), TTAB decisions (`ttab-decisions`), Hugging Face models and Hugging Face Papers, any RSS or Atom feed on an allowed host (`feed`, configured by the monitor's `sourceUrl`; `monitoring_feed.py`), web search (`web-search`, Tavily) the private X likes and bookmarks lists and X news (`x-news`: news by Section, manual searches and personalized trends, each mode on its own frequency and window; [X news monitors](x-news-monitors.md)). The monitors are the roster in the monitoring table (`papyrus monitors list --scope all`: `hn`, `huggingface`, `ttab`, two arXiv paper feeds, `papers-huggingface` and the web-search monitors of the sites); each has its own record and router config, and the HN and TTAB monitors are described above.

### The schedule setting

A monitor can have modes that run less often than the tick: the X news monitor's modes each carry their own interval and are skipped on a tick before it is due ([X news monitors](x-news-monitors.md#how-often-and-how-far-back)).

How often the monitors run is a setting of the stack, not of the code. `ScheduleState` (`ENABLED` or `DISABLED`) switches the monitors' schedules on or off together (routing, feedback, monitor stories and the other timed passes); the decision collector follows its own parameter, `DecisionCollectionState` ([monitoring in the cloud](monitoring-cloud.md)). The schedules were switched off on purpose and are set to run twice a day, at 3 AM and 3 PM Eastern, by the change that re-enables them; until that change is released the rates in the stack template apply (the HN collector's 15 minutes above is the template's original rate).

## Setting up and changing monitors

A monitor is data, changed through the site's own API with the same commands on the command line and over MCP, and on the Monitors page of Administration:

- `papyrus monitors list`, `status ID`: what exists, its settings, routing and when it runs next.
- `papyrus monitors create ID --type TYPE --settings JSON --routing JSON`: the monitor is created disabled. A refusal lists every problem.
- `papyrus monitors update ID --settings JSON --routing JSON`, `enable ID`, `disable ID`, `run ID [--mode MODE]` (starts a run in the background).
- A site changes its own monitors, and its own routing entry on a shared monitor (including its mode, dry-run or live, which a site admin sets). On a shared monitor `disable` and `enable` pause and resume it for your site only (the router leaves a paused site out); the shared source and the monitor's own switch are an admin's with `--scope all`.
- An X monitor's account binding and read allowance are spend settings: only an admin writes them, and every change is audited.
- `papyrus monitors migrate` is the one-time move of the roster and the saved-posts entries into the monitors' own records (dry run first).

The settings of every type are in the reference below, and `papyrus guide monitors` teaches the same for an agent (X news: `papyrus guide x-news-monitors`).

## Monitor types: reference

One entry for every source type in `SOURCE_TYPES`, from `src/papyrus_content/monitor_types.py` (the one place a type's settings are declared; `monitor_types_test.py` fails when a type has no entry or this section is out of date: regenerate it with `python -m papyrus_content.monitor_types docs/sources-and-monitoring.md`). A monitor's settings are its own data, not stack parameters or files in Git (Ryan, 2026-12-14; the plan is PPY-596f35).

<!-- generated:monitor-types -->
### `hn-rss` (Hacker News)

**Collects.** The Hacker News front-page feed, as candidate References.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |

**Cost and limits.** Free. Reads one public feed; it has no token and no budget.

### `ttab-decisions` (TTAB Reading Room)

**Collects.** Final decisions of the USPTO Trademark Trial and Appeal Board, each routed straight to the configured publications.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `lookbackDays` | whole number | no | How many days back to look (1 to 180; 30 by default). |
| `finalDecisionsOnly` | true or false | no | Only final decisions (the default). |
| `precedentialLookbackDays` | whole number | no | Also re-check precedential designations over this many days (0 is off; longer than lookbackDays, up to 365). |
| `pageSize` | whole number | no | The source API's page size, 1 to 1000. |

**Cost and limits.** Free. A public search API; it has no token and no budget.

### `huggingface-models` (Hugging Face Hub)

**Collects.** New models on the Hugging Face Hub that match the monitor's filters.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `search` | text | no | A search term. |
| `sort` | text | no | The Hub's sort order. |
| `lookbackDays` | whole number | no | How many days back to look. |
| `pageSize` | whole number | no | The API's page size. |

**Cost and limits.** Free. The Hub's public API, which rate limits; a pass that is limited stops early and continues next time.

### `x-likes` (X Likes)

**Collects.** The links in the posts the site's X account has liked. Each link is accepted as a Reference, because a person chose it.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `accountId` | text | yes | The numeric X account id. |
| `siteId` | text | yes | The site whose X connection reads the account. |
| `binding` | object | no | Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId. |
| `xRead` | object | no | The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice. |

**Cost and limits.** Paid per post and user read, counted against the site's X read allowance before each page is read; an exhausted allowance stops the run.

### `x-bookmarks` (X Bookmarks)

**Collects.** The links in the posts the site's X account has bookmarked. Each link is accepted as a Reference, because a person chose it.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `accountId` | text | yes | The numeric X account id. |
| `siteId` | text | yes | The site whose X connection reads the account. |
| `binding` | object | no | Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId. |
| `xRead` | object | no | The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice. |

**Cost and limits.** Paid per post and user read, counted against the site's X read allowance before each page is read; an exhausted allowance stops the run.

### `x-news` (X news (Grok summaries))

**Collects.** News stories X summarises, by Section, by searches the site writes, or from the account's personalized trends; each is a candidate Reference labelled as an X summary written by Grok.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `binding` | object | yes | Which site, library and X account: publication, corpusId, endpoint, tenantId, siteId, accountId. |
| `xRead` | object | yes | The read allowance: connectionFunction, cycleCap, cycleDay, postPrice, userPrice, and optionally newsStoryPrice and trendsPrice. |
| `newsModes` | object | no | The modes (sections, searches, trends), each with everyDays, windowHours (1 to 720) and its own settings. |

**Cost and limits.** Paid per story returned and per trends request, reserved against the site's X read allowance before each call; a call that would pass it is not made. X lists no price for news search yet, so the story price is an estimate.

### `web-search` (Web search)

**Collects.** New pages found by web search, one query for each Section and one for the whole site (the queries are records of the monitor, approved before they are searched).

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `topic` | text | no | The search topic kind (news by default). |
| `startDate` | text | no | The first day to search, YYYY-MM-DD. |
| `candidateGroup` | text | no | A name that groups the candidates of several monitors. |
| `searchProviders` | list of text | no | The providers to search, in order. |
| `excludeDomains` | list of text | no | Domains never searched. |

**Cost and limits.** Paid by the search provider for each query. The monitor never pays twice for the same search; its spend is on its run receipts.

### `huggingface-papers` (Hugging Face Papers)

**Collects.** The Hugging Face daily papers list.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `lookbackDays` | whole number | no | How many days back to look. |
| `pageSize` | whole number | no | The API's page size. |

**Cost and limits.** Free. The public daily papers API.

### `feed` (Feed)

**Collects.** Any RSS or Atom feed on an allowed host: a lab's blog, a paper feed, a site's own feed.

| Setting | Kind | Needed | What it does |
| --- | --- | --- | --- |
| `enabled` | true or false | no | Whether the monitor runs. A disabled monitor is skipped, even by a manual run. |
| `intervalSeconds` | whole number | yes | Seconds between runs, at least 60. The shared tick still decides when a run can start. |
| `runAt` | text | no | A wall-clock time of day (HH:MM with a time zone) the monitor runs at instead of every interval. |
| `sourceUrl` | text | yes | The feed's address. |
| `sourceName` | text | no | The name shown for the source. |

**Cost and limits.** Free. One public feed.
<!-- /generated:monitor-types -->

## Not built yet

- **RSS and Atom monitors for a publication's own feeds** (PPY-731c23, open). The `feed` source type exists and an operator configures it in the table; the story stays open.
- **Many monitors per publication, with optional sponsoring sections** (PPY-7d9bbd, open). A monitor is configured by an operator in the table; a publication is not yet configured to own several.
- **A monitor that starts a procedure** (PPY-9a79b5): for example, the TTAB monitor starting a publication's ruling-analysis procedure for each new decision.
- **X search** of posts as a source (PPY-e50a74). X news and trends are built: [X news monitors](x-news-monitors.md).
- **Newsletter intake**, subscribing the publication to newsletters as a source (PPY-68d06c). Forwarding a newsletter by email to the submission address works today; a subscription does not.
