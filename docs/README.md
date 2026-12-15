# Documentation index

One line per page. Read [../README.md](../README.md) for what the repository is and how a change ships, then [../AGENTS.md](../AGENTS.md) for the rules and the common commands. Pages marked (archive) are historical logs and are not maintained. Status words: Live, Beta, In progress, Planned. Pages with a design status in their first lines (for example the standard site design) can lag the code; the README wins when they disagree.

## By task

- **Feature names**: [feature-names.md](feature-names.md), the names we use for Cited Trends, the Knowledge Map, Stage Bots, Review Requests and the rest, with where each lives in code and which demonstration site shows it.
- **Orient**: [../README.md](../README.md), [../AGENTS.md](../AGENTS.md), [code-map.md](code-map.md), [how-papyrus-works.md](how-papyrus-works.md).
- **Operate without an AWS login**: [operating-without-aws.md](operating-without-aws.md), where each operation belongs: signed-in CLI, pipeline or break-glass.
- **Ship a change**: [releasing.md](releasing.md), [site-hosting.md](site-hosting.md#deploy-on-merge-to-main), [verification.md](verification.md).
- **Start a new site**: [../README.md#start-a-new-papyrus-site](../README.md#start-a-new-papyrus-site), [building-a-papyrus-static-site.md](building-a-papyrus-static-site.md), [../infra/amplify-app-shell/README.md](../infra/amplify-app-shell/README.md), [google-oauth-setup.md](google-oauth-setup.md).
- **Copy a site's data into a new site**: [site-copy.md](site-copy.md), `papyrus system site copy` (dry run by default; rewrite rules, owners, media, verify).
- **Re-project or repair a site**: [site-hosting.md](site-hosting.md#operations-runbook), [site-hosting.md](site-hosting.md#projection-lease-one-projection-at-a-time).
- **Add a site to Hacker News routing**: [monitoring-cloud.md](monitoring-cloud.md), [../AGENTS.md](../AGENTS.md#add-a-site-to-the-hacker-news-routing).
- **Count, budget and batch AppSync requests**: [request-meter.md](request-meter.md), the per-caller request summary, the budget warning, `--budget`, the whole-table-read ratchet and the 25-to-a-request batched reads.
- **Register a procedure or an automation**: [procedure-runner.md](procedure-runner.md), [automations.md](automations.md).
- **Run the weekly knowledge run**: [knowledge-workstation-run.md](knowledge-workstation-run.md), [knowledge-cloud-run.md](knowledge-cloud-run.md).
- **Review requests and the Notification Center**: [notification-center.md](notification-center.md), [review-requests.md](review-requests.md). The console home is ignore-safe (only a hard gate waits for a person), steering is fed back to the step that raised the request, and marks accompany every colour.
- **Implement shared newsroom chat**: [chatticus-chat-integration-plan.md](chatticus-chat-integration-plan.md), [Mac handoff](architecture/chatticus-chat/handoff.md). Planning only; includes five checked Archify illustrations, package boundaries and phased acceptance gates.

- **Private newsroom chat on a site** (per-site `chat` config, data stack, enablement order): [private-newsroom-chat-per-site.md](private-newsroom-chat-per-site.md).
- **Shared chat UI implementation**: [shared-chat-ui.md](shared-chat-ui.md), the first Chatticus presentation dependency increment; backend migration remains planned.

## By product area

The specifications are grouped into 18 product areas, and each area has a chapter that lists its features in reading order ([the reading guide](../features_backend/README.md)). This table is the same 18 areas from the documentation's side: the pages that explain an area, the `papyrus guide` topic that walks through it, the public page on p.apyr.us, and the chapter of features that prove it. A page here says why and how; a feature is an example that runs. The console's screens for each area are in [the console chapter](../features/README.md).

| Area | What it covers | Documentation | Guide | Public page | Specifications |
| --- | --- | --- | --- | --- | --- |
| stories | A Story's path from idea to published page: the procedure, the checklist, Assignments, review requests, pictures, scheduling, publishing and taking a Story down. | [Story procedure](story-procedure.md), [Story quality suggestions](story-quality-suggestions.md), [Coverage lookup](story-coverage.md), [Content item lifecycle](content-item-lifecycle.md), [Story reporting](story-reporting.md), [Fact-checking](fact-checking.md), [Editorial checks](editorial-checks.md), [Images](images.md), [Review requests](review-requests.md), [Story spimes](story-spimes.md), [Embedded X posts](embedded-posts.md) | `papyrus guide revise-story` | [editorial-checks](https://p.apyr.us/editorial-checks.html), [review-requests](https://p.apyr.us/review-requests.html), [story-spimes](https://p.apyr.us/story-spimes.html) | [74 features](../features_backend/stories/README.md) |
| references | How a source enters the newsroom, by monitor, email or a reader, and how editors rate, search and cite it. | [Reference curation pipeline](reference-curation-pipeline.md), [Reference search](reference-search.md), [Reference feed indexes](reference-feed-indexes.md), [Inbound email submissions](inbound-email-submissions.md), [Email reference intake](email-reference-intake.md), [Quality ranking](quality-ranking.md), [Reference auto section](reference-auto-section.md) | `papyrus guide curate-references` | [automatic-acceptance](https://p.apyr.us/automatic-acceptance.html), [reader-submissions-and-moderation](https://p.apyr.us/reader-submissions-and-moderation.html) | [59 features](../features_backend/references/README.md) |
| search | Listing and searching Stories and References best first from a per-site search document, never by scanning a table. | [Search document](search-document.md), [Reference search](reference-search.md) | none | none | [1 features](../features_backend/search/README.md) |
| ideas | How References become story ideas: the daily pipeline, trends, duplicates and what an editor selects. | [Idea pipeline](idea-pipeline.md), [Choosing which ideas become Stories](idea-selection.md), [Idea context packs](idea-context-packs.md), [Sources and monitoring](sources-and-monitoring.md), [Knowledge snapshot](knowledge-snapshot.md) | none | [daily-story-drafts](https://p.apyr.us/daily-story-drafts.html), [cited-trends](https://p.apyr.us/cited-trends.html), [links-suggestions-and-context-packs](https://p.apyr.us/links-suggestions-and-context-packs.html) | [18 features](../features_backend/ideas/README.md) |
| monitoring | The monitors that watch feeds and the web, the router that decides what each publication receives, and the relevance model that learns from editors. | [Monitoring in the cloud](monitoring-cloud.md), [Sources and monitoring](sources-and-monitoring.md), [Search monitors](search-monitors.md), [Hacker News pilot](monitoring-hn-pilot.md), [Cyclotron priming](cyclotron-priming.md), [Newsroom curation integration](newsroom-curation-integration.md) | none | none | [53 features](../features_backend/monitoring/README.md) |
| knowledge | The publication's wiki: concepts, entities, tags and the links suggested between them. | [Knowledge base](knowledge-base.md), [Knowledge components](knowledge-components.md), [Knowledge snapshot](knowledge-snapshot.md), [Knowledge cloud run](knowledge-cloud-run.md), [Public wiki](public-wiki.md), [Link exploration](link-exploration.md), [Names in several languages](multilingual-labels.md) | `papyrus guide curate-knowledge` | [public-knowledge-base](https://p.apyr.us/public-knowledge-base.html) | [44 features](../features_backend/knowledge/README.md) |
| agents | The always-on agents: what a definition is, the policy and rungs a person sets, what wakes an agent, the one gate every call passes, and how a run ends and is paid for. | [Automations](automations.md), [Always-on agents architecture](design/always-on-agents-architecture.md), [Spend ledger](spend-ledger.md) | none | [stage-bots](https://p.apyr.us/stage-bots.html), [automations](https://p.apyr.us/automations.html) | [63 features](../features_backend/agents/README.md) |
| pods | A pod is a folder of Markdown notes that can be checked offline and loaded into a publication. | [Operator CLI](operator-cli.md), [Announcement records](announcement-records.md) | none | none | [10 features](../features_backend/pods/README.md) |
| announcements | Announcing a published Story once on each channel: the decision, the Delivery, the edit window, budgets, dry runs, corrections and withdrawals. | [Announcement and Delivery records](announcement-records.md), [Announcements (X)](announcements.md), [Setting up X announcements for your publication](x-announcements-setup.md), [Announcements learn from a person's edits](announcement-learning.md), [Scheduled publishing](scheduled-publishing.md) | `papyrus guide announcements` | [announcements](https://p.apyr.us/announcements.html), [announcement-rules](https://p.apyr.us/announcement-rules.html), [announcements-and-deliveries](https://p.apyr.us/announcements-and-deliveries.html), [x-threads](https://p.apyr.us/x-threads.html) | [83 features](../features_backend/announcements/README.md) |
| readers | What a reader can do: subscribe, choose what they receive, vote, comment, submit and file proposals. | [Reader steering](reader-steering.md), [Notifications](notifications.md), [Newsletter](newsletter.md), [Region-aware consent](region-aware-consent.md), [Steering and relevance](steering-and-relevance.md) | none | [reader-votes-and-ratings](https://p.apyr.us/reader-votes-and-ratings.html), [comments-as-steering](https://p.apyr.us/comments-as-steering.html), [proposals-and-editor-override](https://p.apyr.us/proposals-and-editor-override.html), [newsletters](https://p.apyr.us/newsletters.html) | [30 features](../features_backend/readers/README.md) |
| site | The published site: projection, the standard front end, the home page, Markdown twins, addresses and refreshing a page. | [Site hosting](site-hosting.md), [Building a Papyrus static site](building-a-papyrus-static-site.md), [Agent-readable sites](agent-readable-sites.md), [Story public ids](story-public-ids.md), [Draft previews](draft-previews.md), [Markus content markup](markus-content-markup.md), [Site copy](site-copy.md) | none | [standard-front-end](https://p.apyr.us/standard-front-end.html), [agent-accessible](https://p.apyr.us/agent-accessible.html), [star-sized-index-pages](https://p.apyr.us/star-sized-index-pages.html), [story-addresses](https://p.apyr.us/story-addresses.html), [video-embeds](https://p.apyr.us/video-embeds.html) | [83 features](../features_backend/site/README.md) |
| translation | Publishing in more than one language: which languages a site serves, translating a Story, and copy written separately for a language. | [Serving a site in several languages](multilingual-serving.md), [The Story translation procedure](story-translation-procedure.md), [Names in several languages](multilingual-labels.md) | none | [language-editions](https://p.apyr.us/language-editions.html) | [32 features](../features_backend/translation/README.md) |
| guidelines | A publication's own rules: writing and image guidelines, the brand pack and the design system. | [Brand pack](brand-pack.md), [Image style profiles](image-style-profiles.md), [Writing guidelines as files](guidelines-files-cutover.md) | none | [figures-and-design-systems](https://p.apyr.us/figures-and-design-systems.html) | [26 features](../features_backend/guidelines/README.md) |
| cli | The `papyrus` command: signing in, choosing a site, and what every command promises. | [Operator CLI](operator-cli.md), [CLI login](cli-login.md), [Operating without an AWS login](operating-without-aws.md), [Console links](console-links.md) | `papyrus guide getting-started` | [one-cli-and-mcp](https://p.apyr.us/one-cli-and-mcp.html) | [31 features](../features_backend/cli/README.md) |
| mcp | The hosted MCP server, through which an AI client works on a site: signing in with OAuth, the tools it is given, and the safety rules for writes. | [Site MCP service](mcp.md), [Connect an AI tool](mcp-connect.md), [MCP OAuth](mcp-oauth.md), [MCP publish requests](mcp-publish-requests.md), [MCP host trial](mcp-host-trial.md) | `papyrus guide getting-started` | [one-cli-and-mcp](https://p.apyr.us/one-cli-and-mcp.html), [agent-accessible](https://p.apyr.us/agent-accessible.html) | [17 features](../features_backend/mcp/README.md) |
| guidance | What Papyrus tells an agent beyond the help: the hints an answer carries about what to do next. | [Agent guidance](agent-guidance.md), [Site MCP service](mcp.md) | `papyrus guide getting-started` | none | [1 features](../features_backend/guidance/README.md) |
| tenancy | Many publications on one stack: the tenant on every record, the claims in a session and the isolation between tenants. | [Multi-tenancy](multi-tenancy.md), [Tenant key inventory](tenant-key-inventory.md) | none | none | [21 features](../features_backend/tenancy/README.md) |
| platform | What keeps the engine safe to release and cheap to run: index limits, optional features, cost reports and the rule that one correct path fails clearly. | [Releasing](releasing.md), [Amplify cost check](amplify-cost-check.md), [Cost accounting](cost-accounting.md), [Remove fallbacks audit](plans/remove-fallbacks-audit.md) | none | none | [39 features](../features_backend/platform/README.md) |

## Features at a glance

- [agent-readable-sites.md](agent-readable-sites.md): Markdown twins, llms.txt, Accept negotiation, page actions, feeds, sitemap and robots on Markus sites.
- [steering-and-relevance.md](steering-and-relevance.md): doctrine, include and exclude decisions, the relevance Cyclotron (Beta), category steering, and collaborative steering and reader accounts (built; closed in production).
- [sources-and-monitoring.md](sources-and-monitoring.md): the Hacker News Monitor (Beta), email, Slack, research dispatch, source-site enrichers.
- [editor-agents.md](editor-agents.md): editor, reporter, copywriter and researcher procedures, editorial checks, story versions.
- [knowledge-base.md](knowledge-base.md): concepts wiki, taxonomy, graph, context packs, the trending report (Beta), Biblicus.
- [public-wiki.md](public-wiki.md): the public wiki: draft pages from accepted entities and beats, review stamps, suggest an edit.
- [knowledge-components.md](knowledge-components.md): the components that render knowledge data on static pages.
- [knowledge-snapshot.md](knowledge-snapshot.md): the public knowledge JSON of a site (`papyrus knowledge snapshot write`, `publish-run`, entity review).
- [knowledge-workstation-run.md](knowledge-workstation-run.md): the weekly workstation run, end to end: corpus export, Biblicus topics, trends, identity, typed entities, import, review, snapshot, wiki.
- [knowledge-cloud-run.md](knowledge-cloud-run.md): the same run as an unattended weekly job in AWS (EventBridge, Step Functions, Fargate), its AI review, state, alarms and cost.
- [newsletter.md](newsletter.md): signup capture, the double opt-in `newsletter` plugin with clean `/newsletter/*` pages, branded email theme, roundups, alerts and SES sending (Live on Shipped).
- [reader-steering.md](reader-steering.md): the `reader-steering` plugin: votes on any subject, ratings, flags, comments, submissions, moderation, snapshots and Proposals (built; reader writes closed in production until Prospectus returns a site subject).
- [story-procedure.md](story-procedure.md): the one ordered list of steps a Story moves through, who does each, `papyrus stories procedure show`, the reminders printed after writes, and the per-Story checklist that records what was done, who did it and why a step was skipped (publishing waits for it).
- [story-coverage.md](story-coverage.md): `papyrus stories coverage`, the lookup that checks a lead against the published Stories and active drafts before it is pitched: its three sources (keywords, shared References, topic clusters), the evidence for each hit, and why a broken search fails the command with its error instead of reading as no prior coverage.
- [figures.md](figures.md): figures (diagrams, charts, illustrations): the general rules, the design-system seam and the site's design system stored as backend data (`papyrus figures design show|download-design-system|publish-design-system`), `papyrus figures render`, light and dark, and the dark-picture warning or refusal on `stories save-revision`.
- [story-illustration-typesetting.md](story-illustration-typesetting.md): the illustration and typesetting stages: what each should produce, who does it, what the CLI does today, and what is not built.
- [automations.md](automations.md): automation records binding a monitor to a procedure, with `enabled`, limits, cost, history and Run now (PPY-9ff95b slices 1 and 2).
- [feature-names.md](feature-names.md): the recommended names for the showcase features, what each is and is not, where it lives, and the alternatives considered.
- [idea-pipeline.md](idea-pipeline.md): `papyrus ideas write-digest` and `generate-from-digest`, v0 (PPY-8ffc18; scheduling in progress).

## Start here

- [how-papyrus-works.md](how-papyrus-works.md): taxonomy and ontology model, solver vs renderer, content boundary, cloud credentials.
- [code-map.md](code-map.md): where the main files live.
- [how-a-publish-flows.md](how-a-publish-flows.md): what happens when an editor saves or publishes, and what to do when it looks wrong.
- [multi-tenancy.md](multi-tenancy.md): several publications on one backend, with `--tenant`.
- [story-public-ids.md](story-public-ids.md): Story addresses: `urls.storyAddress: "id"`, the `/<type>/<id>/<slug>/` shape, the slug rules, no redirects, and the claim of each public id with its release order and backfill.
- [draft-previews.md](draft-previews.md): showing a Story on the live site before it is published (the DRAFT preview at its id address, `stories preview link`) and the `?drafts` option on index pages; the one setting `urls.draftIndex` (the `?drafts` list, on by default, can be turned off), privacy.
- [plans/multi-tenant-architecture.md](plans/multi-tenant-architecture.md): design for many sites on one shared Papyrus (additive groundwork merged, isolation not built yet), with real tenant isolation (PPY-25ffa3).
- [shared-stack.md](shared-stack.md): the shared production and staging stacks inside the Papyrus production account (key, boundary, deny, concurrency, alarms, budget), what the pipeline creates and what to say go to first (PPY-daf673).
- [content-item-lifecycle.md](content-item-lifecycle.md): one content item and one lifecycle, with a configurable name (default Story).
- [verification.md](verification.md): what to run before calling a change done, plus the reader browser smoke test.
- [local-preview.md](local-preview.md): `npm run dev:preview` seeded newsroom Board with no AWS, plus headless screenshots for reviews.
- [agent-rules-detail.md](agent-rules-detail.md): the full text behind each rule summarized in AGENTS.md.
- [agent-briefs.md](agent-briefs.md): the wording to put in every agent brief, and the definition of done for an agent pull request.
- [releasing.md](releasing.md): lockstep npm and PyPI releases with Semantic Release.
- [ci-local-gate.md](ci-local-gate.md): the `ts` and `python` statuses computed on our own hardware: who posts them, the queue, starting the worker, sleep, break-glass and fork rules.
- [distinctive-bump-plan.md](distinctive-bump-plan.md): staged bump of Distinctive Mark from Papyrus 5.73.0 to 5.130.2 (one index per table per stage, the 5.130 contract, post-bump steps).

## Layout and reader

- [layout-system.md](layout-system.md): newspaper layout rules enforced by the solver and BDD scenarios.
- [solver-and-data-contracts.md](solver-and-data-contracts.md): solver and renderer boundary, data contracts, solver flow, how to extend an edition.
- [layout-scenario-tests.md](layout-scenario-tests.md): how the Gherkin layout scenarios work.
- [blog-layout-brand-slots.md](blog-layout-brand-slots.md): the rhythm blog layout and brand slots a publication supplies.
- [markus-content-markup.md](markus-content-markup.md): Markus responsive images and inline citations.
- [embedded-posts.md](embedded-posts.md): `::tweet`, an X post shown as a static card in a Story: the snapshot taken at save, the privacy rule, the fallback, language, the fact check, refresh and the Reference link.
- [video-loading.md](video-loading.md): why reader videos were fetched repeatedly and the component fix.
- [video-pipeline.md](video-pipeline.md): `papyrus videos` with VideoML, plus the agent rules for video work.
- [favicon-pipeline.md](favicon-pipeline.md): generating favicon assets from the theme.
- [public-surface.md](public-surface.md): what an anonymous visitor to a static Markus site can reach.
- [public-forms.md](public-forms.md): the public form endpoint for contact forms and newsletter signups.

## Sites, hosting and deploys

- [building-a-papyrus-static-site.md](building-a-papyrus-static-site.md): the one standard front end for Markus sites: `projection.json`, theme, hooks, migration checklist.
- [site-hosting.md](site-hosting.md): hosting runbook for Markus (S3 and CloudFront) and Pretext (Amplify) sites.
- [site-stacks.md](site-stacks.md): ops UI and reader output as independent plugins.
- [site-theme-packs.md](site-theme-packs.md): theme packs and ops chrome on `SiteBrand`.
- [brand-pack.md](brand-pack.md): the shared-tier brand pack: roles, fonts from an allow-list, contrast and colour-safe checks, shared vectors.
- [site-workspace.md](site-workspace.md): the local folder convention for a split reader and CMS.
- [multilingual-serving.md](multilingual-serving.md): each published language of a Story at its own address (prefixes, public languages, slug policies), language editions with their own listings, feeds and sitemaps, `hreflang`, interface strings and Unicode addresses.
- [standard-site.md](standard-site.md): the approved design for the standard Papyrus site (design record, 2026-10-05; the packages it calls a spike are now published).
- [pluggable-publishers.md](pluggable-publishers.md): Pretext and Markus publication front ends.
- [hosting/edge-under-the-cms-backend.md](hosting/edge-under-the-cms-backend.md): design notes (status: design only) for putting each site edge under its CMS backend.
- [plugins.md](plugins.md): deploy-time site plugins.
- [score-combination.md](score-combination.md): exploration of how editor and reader scores combine (PPY-0b2cbb), with the simulation.
- [google-oauth-setup.md](google-oauth-setup.md): Google sign-in for a publication.
- [aws-sandbox-personal.md](aws-sandbox-personal.md): standing up a personal Amplify sandbox.
- [hosting/](hosting/): Amplify build spec examples, edge notes and Pilobolus DNS and front door files.
- [migrations/](migrations/): per-site migration notes (copy backend, p.apyr.us, pilobol.us).
- [migrations/app-shell-repository.md](migrations/app-shell-repository.md): connecting the Amplify apps to the site repository from `infra/site.json`.
- [migrations/tenant-scoped-ids.md](migrations/tenant-scoped-ids.md): rollout order for tenant-scoped ids and adopting older records.
- [production-content-operations.md](production-content-operations.md): targeted production content refreshes through the IAM authoring CLI.

## Newsroom

- [newsroom-operations.md](newsroom-operations.md): the `/newsroom` workspace, assignments, Coverage Themes, packets and steering.
- [automated-publication-research-workflow.md](automated-publication-research-workflow.md): assignment work products and the slot decision matrix.
- [newsroom-procedures-runbook.md](newsroom-procedures-runbook.md): how seeded Tactus procedures reach the cloud and how to verify a run.
- [newsroom-worker-bootstrap.md](newsroom-worker-bootstrap.md): making a Mac or EC2 worker ready for analysis assignments.
- [new-publication-from-corpus.md](new-publication-from-corpus.md): starting a publication from a pile of files.
- [category-steering-runbook.md](category-steering-runbook.md): pointer to the category-steering skill.
- [reference-processing-terminology.md](reference-processing-terminology.md): vocabulary for reference workflows.
- [inbound-email-submissions.md](inbound-email-submissions.md): suggesting references by email.
- [email-reference-intake.md](email-reference-intake.md): strict newsletter-link intake, explicit publication/shared routing, and cloud email independent of newsletters.
- [reference-intake/user-session-intake.md](reference-intake/user-session-intake.md): pending Reference intake with an editor session.
- [automated-processes.md](automated-processes.md): the template every automated process states, an inventory of the real ones with their gaps, and the Reference identity gate.
- [monitoring-cloud.md](monitoring-cloud.md): the Hacker News and TTAB collectors, the router, the shared Cyclotron routing to several sites, and the Monitoring page.
- [procedure-runner.md](procedure-runner.md): the cloud Lambda that runs a site's registered Tactus procedure; `papyrus procedures register`.
- [story-translation-procedure.md](story-translation-procedure.md): `papyrus.story.localize`, one published Story into one language per run; `papyrus stories localizations create`.
- [monitoring-hn-pilot.md](monitoring-hn-pilot.md): the local Hacker News monitor worker.
- [console-chat-runbook.md](console-chat-runbook.md): the editor-only console chat on `/newsroom`.
- [slack-agent.md](slack-agent.md): the Slack channel for the console agent.
- [newsroom-organizer-release.md](newsroom-organizer-release.md): the organizer layout and read-only Board release.
- [notification-center.md](notification-center.md): the CMS console home: review requests, Cyclotron items and the auto-decided stream; the ignore-safe principle.
- [review-requests.md](review-requests.md): flags, timed soft reviews and hard gates; the model, the deadline, the CLI, the steering read-back and the idea-pipeline hook.
- [automation-ai-ml-academic-research-dispatch.md](automation-ai-ml-academic-research-dispatch.md): the cron that dispatches AI/ML paper discovery.
- [automation-chorus-code-review-research.md](automation-chorus-code-review-research.md): registering Chorus and starting two research assignments.

## Knowledge and agents

- [internal-knowledge-research.md](internal-knowledge-research.md): `knowledgeQuery` context packs for accepted references and the graph.
- [agent-loop-patterns.md](agent-loop-patterns.md): bounded explorer loops vs one-shot researchers.
- [cyclotron-priming.md](cyclotron-priming.md): relevance cyclotron, priming examples, the proof number and the publication panel.
- [story-quality-suggestions.md](story-quality-suggestions.md): the star suggestion is a learned Cyclotron decision for each site and Story type; the quality rubric a person writes goes in front of what it learns.
- [reference-auto-section.md](reference-auto-section.md): an accepted Reference gets its Section from the site cyclotron when it is sure enough (a threshold learned from held-out editor choices), never against a person.
- [cyclotron-ti-end-to-end-check.md](cyclotron-ti-end-to-end-check.md): the runbook that checks delegated Reference approval and Cyclotron training on a deployed site.
- [cyclotron-chatgpt-test-prompt.md](cyclotron-chatgpt-test-prompt.md): the prompt for a ChatGPT research session that tests the deployed flow.
- [newsroom-curation-integration.md](newsroom-curation-integration.md): the opt-in References curation seam.
- [editorial-checks.md](editorial-checks.md): Humanus editorial checks, policies and editor feedback.
- [editorial-context.md](editorial-context.md): the mission, policy and section guidance that agents and checks read.
- [image-style-profiles.md](image-style-profiles.md): a publication's visual style profile and image types, how they resolve for a Story, and what agents read.
- [images.md](images.md): the image operations (profile, search, generate, review, apply, undo) as commands and MCP tools, generated from one table.
- [Context packs for newsroom agents](newsroom-context-packs.md): the one pack every agent in a section works from, and how to change it.
- [Choosing which ideas become Stories](idea-selection.md): the editor agent's picky selection, what recent means and the rate limit.
- [story-reporting.md](story-reporting.md): story versions, reference links and the reporting trail.
- [fact-checking.md](fact-checking.md): the shared fact check (literal check, independent judge, source strength), what is built and what is not.
- [biblicus-1-14-upgrade.md](biblicus-1-14-upgrade.md): Biblicus catalog changes and upgrade steps.

## CLI and API

- [operator-cli.md](operator-cli.md): one `papyrus` command over local pod and cloud backends.
- [agent-guidance.md](agent-guidance.md): what Papyrus tells an agent: help, guides, skills and the hints an answer carries.
- [console-links.md](console-links.md): console addresses of a Story, Reference, Concept, Assignment and review item, and `papyrus links`.
- [cli-login.md](cli-login.md): native Google CLI session, secure storage, renewal and required provider configuration.
- [idea-pipeline.md](idea-pipeline.md): `papyrus ideas write-digest|generate-from-digest`, private story ideas from a site's recent references (v0).
- [python-cli-and-testing.md](python-cli-and-testing.md): Poetry setup, CLI recipes, sandbox seeding and BDD suites.
- [schema-and-api-alignment.md](schema-and-api-alignment.md): fix schema drift by deploying, never by shims.
- [reference-feed-indexes.md](reference-feed-indexes.md): the two indexes the newsroom References page pages through, the keys every writer keeps, and the backfill.
- [reference-search.md](reference-search.md): the References page search box: `searchReferences`, the in-memory word index, the meaning search, the merge, and `papyrus references search`.
- [local-dev-431-troubleshooting.md](local-dev-431-troubleshooting.md): `HTTP 431` from oversized localhost cookies.

## Announcements, notifications and scheduling

- [announcements.md](announcements.md): announcing Stories on the publication's X account: the rules, the review, the budget and the pause; `papyrus guide announcements` is the whole picture.
- [announcement-records.md](announcement-records.md): the Announcement and Delivery records, their indexes and relations, the edit window, text versions, pinned blocks, candidates and threads.
- [announcement-learning.md](announcement-learning.md): how a person's edit to an announcement teaches later ones, and never silently.
- [x-announcements-setup.md](x-announcements-setup.md): connecting the X account and setting the rules, for the publication's owner.
- [scheduled-publishing.md](scheduled-publishing.md): scheduling a Story for a time, published as its newest saved version then; the states, the time zone rules and the commands.
- [follow-up-timers.md](follow-up-timers.md): a record that waits names the time it waits for, and a timer puts one wake on the site's queue.
- [notifications.md](notifications.md): the `notifications` plugin: subscriptions, cadence, preferences and the mail of each published story.
- [operator-alerts.md](operator-alerts.md): CloudWatch alarms as triage-ready email, including the agents' alarms.
- [always-on-release-readiness.md](always-on-release-readiness.md): what must be true, and the order, before each Always-on agent or channel is turned on (PPY-21a2e6).
- [region-aware-consent.md](region-aware-consent.md): showing the cookie notice only to visitors who need it.

## Ratings, ranking and the home page

- [quality-floor.md](quality-floor.md): three stars is the minimum for anything on a public page or in a notification, and the `quality.floorStars` setting.
- [quality-ranking.md](quality-ranking.md): the time-bucketed quality ranking every list of Stories and References uses.
- [search-document.md](search-document.md): the search document behind `stories list|search` and `references list|search`.
- [home-page.md](home-page.md): the public data files of the home page.
- [home-page-groups.md](home-page-groups.md): the include options for grouped home pages and prominence rows.
- [surfable-site.md](surfable-site.md): the relations a Story page is built from, to keep readers on the site.
- [story-variations.md](story-variations.md): the ways a new item can connect to what the newsroom knows.
- [story-spimes.md](story-spimes.md): a Story's public version history, corrections and Updated date.
- [authored-editions.md](authored-editions.md): independently authored Story editions (`stories import-edition`), apart from faithful translation.
- [multilingual-labels.md](multilingual-labels.md): names in several languages for Concepts and sections.
- [link-exploration.md](link-exploration.md): turning any address into its canonical destination.
- [four-lens-review.md](four-lens-review.md): the four lenses a Story is read through before it publishes.

## Reference curation and knowledge, more

- [reference-curation-pipeline.md](reference-curation-pipeline.md): what happens to a Reference between its arrival and an editor's decision, and the rules for ratings and votes.
- [concept-tag-migration-runbook.md](concept-tag-migration-runbook.md): moving concept tags from `related_to` to `tagged_with`.
- [idea-context-packs.md](idea-context-packs.md): the context-pack idea pipeline: themes, links, concepts and two dates.
- [knowledge-runs-rollout.md](knowledge-runs-rollout.md): a daily knowledge run on every site, by configuration.
- [lifecycles.md](lifecycles.md): the lifecycle of each record type as a file agents load.
- [agent-handoffs.md](agent-handoffs.md): an Assignment is the request between agents.
- [opportunities-pilot.md](opportunities-pilot.md): the on-demand Opportunities pilot: public X conversations an editor could add a sourced point to.
- [opportunities-x-saved-monitors.md](opportunities-x-saved-monitors.md): the X Bookmarks and X Likes monitors.
- [x-news-monitors.md](x-news-monitors.md): the X news monitor: news by Section, manual searches and personalized trends, each mode with its own frequency, window and the site's X budget.
- [search-monitors.md](search-monitors.md): design of the web search monitors.
- [guidelines-files-cutover.md](guidelines-files-cutover.md): cutting a site over to writing guidelines stored as files.

## Hosting, accounts and operations, more

- [account-pipeline.md](account-pipeline.md): a deployment's AWS account defined in Git and applied by a pipeline.
- [amplify-cost-check.md](amplify-cost-check.md): what Amplify cost and which apps built, in one read-only command.
- [spend-ledger.md](spend-ledger.md): the one spend counter for every scope and budget cycle.
- [cost-accounting.md](cost-accounting.md): how Papyrus takes part in Prospectus's cost accounting.
- [tenant-key-inventory.md](tenant-key-inventory.md): every model's tenant key, generated from the deployed schema.
- [release-5-130-plan.md](release-5-130-plan.md): the review plan for the 5.130.0 engine release (a dated record).
- [alexa.md](alexa.md): the `alexa` plugin and its custom skill.

## MCP and chat, more

- [mcp-connect.md](mcp-connect.md): editors connecting a site's MCP server from Claude and other AI tools.
- [mcp-oauth.md](mcp-oauth.md): hosting MCP authorization.
- [mcp-host-trial.md](mcp-host-trial.md): the plan for trying a ChatGPT MCP host.
- [mcp-publish-requests.md](mcp-publish-requests.md): `stories request-publish` and the publish gate.
- [newsroom-private-chat-authorization.md](newsroom-private-chat-authorization.md): who may use a publication's private chat.
- [shared-chat-trust-contract.md](shared-chat-trust-contract.md): the trust contract of a future site-hosted shared chat API.
- [chatticus-chat-implementation-status.md](chatticus-chat-implementation-status.md): where the shared chat implementation stands.

## Plans, designs and records

Dated design notes, plans and run records. They say what was proposed or done at the time and are not read as the current rules; the topic pages above are. The command test skips them.

- Designs: [design/always-on-agents-architecture.md](design/always-on-agents-architecture.md), [design/announcement-delivery-design.md](design/announcement-delivery-design.md).
- Plans: [plans/account-operator-experience.md](plans/account-operator-experience.md), [plans/console-loading-audit.md](plans/console-loading-audit.md), [plans/dataparade-newsroom-account-move.md](plans/dataparade-newsroom-account-move.md), [plans/edition-authored-pages.md](plans/edition-authored-pages.md), [plans/guidelines-as-data.md](plans/guidelines-as-data.md), [plans/multilingual-publishing.md](plans/multilingual-publishing.md), [plans/opportunities-inbox.md](plans/opportunities-inbox.md), [plans/public-audiences.md](plans/public-audiences.md), [plans/public-blocks-from-indexes.md](plans/public-blocks-from-indexes.md), [plans/remove-fallbacks-audit.md](plans/remove-fallbacks-audit.md), [plans/remove-fallbacks-migrations.md](plans/remove-fallbacks-migrations.md), [plans/revision-history-and-published-dates.md](plans/revision-history-and-published-dates.md), [plans/scheduled-publishing-and-announcements.md](plans/scheduled-publishing-and-announcements.md), [plans/shared-publication-front-end.md](plans/shared-publication-front-end.md), [plans/story-spimes.md](plans/story-spimes.md), [plans/tenant-claims-spike-1.md](plans/tenant-claims-spike-1.md), [plans/tenant-claims-spike-2-findings.md](plans/tenant-claims-spike-2-findings.md).
- Migrations and repairs: [migrations/copy-backend.md](migrations/copy-backend.md), [migrations/p-apyr-us.md](migrations/p-apyr-us.md), [migrations/pilobol-us.md](migrations/pilobol-us.md), [hosting/pilobolus-newsroom-repair.md](hosting/pilobolus-newsroom-repair.md).
- Hand-off and results: [handoffs/2026-10-27-private-newsroom-chat.md](handoffs/2026-10-27-private-newsroom-chat.md), [score-combination/results.md](score-combination/results.md), [examples/image-profiles/README.md](examples/image-profiles/README.md).

## Archive

- [archive/priming-acceptance-evidence-2026-10.md](archive/priming-acceptance-evidence-2026-10.md): priming acceptance verification log (archive).
- [archive/curation-integration-verification.md](archive/curation-integration-verification.md): References integration verification log (archive).
- [archive/web-console-chat-fix/](archive/web-console-chat-fix/): the web console chat IAM fix notes and verification (archive).

- [Site MCP service](mcp.md): configuration, discovery, verification and limits.
