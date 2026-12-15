# Monitoring: watching sources and routing what each publication receives

Monitors watch feeds, the web and research papers and deliver new items as pending References. A router asks the Cyclotron relevance model about each item, delivers the result to each publication, drafts daily stories and runs research assignments. Editors see the pipeline on the Monitoring page and their decisions teach the model.

Documentation: [Monitoring in the cloud](../../docs/monitoring-cloud.md), [Sources and monitoring](../../docs/sources-and-monitoring.md), [Search monitors](../../docs/search-monitors.md), [Hacker News pilot](../../docs/monitoring-hn-pilot.md), [Cyclotron priming](../../docs/cyclotron-priming.md), [Newsroom curation integration](../../docs/newsroom-curation-integration.md)

## Monitors collect new items

What each kind of monitor reads and how it behaves.

- [A recurring Hacker News monitor registers what it finds](monitoring-hacker-news.feature)
- [A Hugging Face Hub monitor collects new models](monitoring-huggingface.feature)
- [A TTAB decision whose document is not posted yet waits, without failing the check](ttab-decision-without-document.feature)
- [Paper monitors read research feeds and daily papers into one stream](monitoring-paper-feeds.feature)
- [A site adds a news source without an engine release](monitoring-site-feed-hosts.feature)
- [A private review queue is filled from public sources](monitoring-private-queue.feature)
- [Monitors have no arbitrary limits](monitoring-no-caps.feature)
- [A monitor can run at a fixed time of day](monitoring-run-at.feature)
- [The monitors run twice a day](monitoring-twice-daily-windows.feature)
- [An X news monitor files X's news stories on its own schedule and within the site's X budget](x-news-monitors.feature)
- [Monitors are data changed through the site's own API](monitor-settings-data-api.feature)

## Web search monitors

Paid web search per publication, by section, and the providers behind it.

- [Web-search monitors find new References through Tavily](monitoring-web-search.feature)
- [A web monitor searches one query per section and one for the whole site](monitoring-web-section-queries.feature)
- [A web monitor never pays twice for the same search](monitoring-web-search-spend.feature)
- [Web search runs on the configured provider and falls back when one cannot answer](web-search-providers.feature)

## The router asks Cyclotron about each item

How items are enriched, posted to the relevance model and collected again.

- [The router speaks Cyclotron's decision contract](monitoring-decision-contract.feature)
- [A collected item is curated before it is decided](monitoring-enrich-before-decide.feature)
- [The decision request carries the captured text once](monitoring-decision-request-text.feature)
- [The router asks Cyclotron once per story for every publication](monitoring-combined-decisions.feature)
- [The router posts every job first and collects the answers as they finish](monitoring-post-then-collect.feature)
- [A decision-ready event rings the router's doorbell](monitoring-decision-ready.feature)
- [The scheduled collect is a safety net for overdue jobs](monitoring-collector-safety-net.feature)
- [Stories an old age limit made errors are reopened](monitoring-no-pending-timeout.feature)
- [The decision collector waits for the doorbell and gives up on jobs that never finish](monitoring-decision-give-up.feature)
- [A job the lab ended failed is dropped](monitoring-failed-job-receipt.feature)
- [The router backs off from the lab](monitoring-lab-backoff.feature)
- [The router paces its lab calls under the gateway limit](monitoring-lab-pacing.feature)
- [The router posts only recent items when postSinceHours is set](monitoring-router-post-since.feature)
- [A monitor delivery records its monitor on the Reference](monitor-delivery-on-reference.feature)
- [Automatic acceptance runs as its own task](monitoring-auto-accept-task.feature)
- [Each site's automatic acceptance shows its bar, the votes behind it and what would move it](monitoring-auto-accept-status.feature)
- [An operator can send a decision again to one publication under the current run](monitoring-redecide.feature)

## The relevance model learns from editors

Configuration, feedback and the records that hold decisions.

- [A publication configures its relevance cyclotron](cyclotron-relevance-config.feature)
- [The candidate pipeline asks the relevance cyclotron about pending References](cyclotron-relevance-sweep.feature)
- [Relevance decisions and reviews live in the newsroom's own records](cyclotron-relevance-records.feature)
- [The router sends feedback for References curated by people](monitoring-router-feedback-actors.feature)
- [An editor curates References for their account's publication](newsroom-curation.feature)
- [Export a publication's editor labels for Cyclotron priming](cyclotron-priming-export.feature)
- [The site Cyclotron learns which links and packs editors want](learning-classifiers.feature)
- [A relevance run is recorded for the Cyclotron marketing site](cyclotron-relevance-recording.feature)

## Daily stories and research

What the router drafts and researches without anyone at a terminal.

- [Every day the router drafts a story for each accepted item](monitoring-daily-stories.feature)
- [The daily run plans the drafting and a queue does it](monitoring-stories-queue.feature)
- [A plan too long for one invocation is continued by a follow-up](monitoring-stories-continuation.feature)
- [Monitor stories spend the site's money like other agent work](monitor-stories-spend.feature)
- [The router runs the research assignments editors give Stories](monitoring-research-assignments.feature)
- [References filed by a research run have clean titles and honest notes](research-reference-quality.feature)
- [A research run that cannot write to disk can be repaired](research-run-followups.feature)
- [A cloud procedure run leaves a trace of what the model was told](research-reporting-context.feature)
- [The router keeps each site's vector index current](monitoring-vector-pass.feature)

## What editors see

The page that shows the pipeline and the status it reads.

- [The Monitoring page shows the automated research pipeline](monitoring-view.feature)
- [The router keeps each publication's Cyclotron status for the home page](monitoring-cyclotron-status.feature)
- [An alarm says when Cyclotron decisions stop while items are waiting](monitoring-decisions-stopped-alarm.feature)

## Operations and guardrails

Switches, configuration in Git, packaging and access.

- [The router's configuration is files in Git](monitoring-router-config-in-git.feature)
- [The decision collector has its own switch](monitoring-decision-collection-switch.feature)
- [The router can hold lab decisions while still sending feedback](monitoring-router-hold-decisions.feature)
- [A held monitor settles the jobs it already posted](monitoring-held-settles-posted-jobs.feature)
- [The router package carries the editorial gate's dependencies](monitoring-router-package.feature)
- [The router can deliver to every configured publication's API](monitoring-router-publication-grants.feature)
- [Federation review packet per site](federation-packet.feature)
