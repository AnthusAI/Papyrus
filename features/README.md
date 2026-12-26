# The console, reader and infrastructure specifications

These are the cucumber features. They cover what the newsroom console shows an editor, how the reader and the layout solver render a publication, the Alexa skill, MCP authorization, and the account, stack and CI pipelines that deploy a site. The behaviour of the backend itself (stories, references, search, agents, tenancy and the rest) is specified in [../features_backend/README.md](../features_backend/README.md). Run one profile with `npx cucumber-js --profile <name>` (the profiles are in [../cucumber.js](../cucumber.js)) and the whole suite with `npm run test:bdd`.

## The Stories board

The board lists one row per story and refreshes cheaply, and a story opens reading only its own records. Backend chapter: [stories](../features_backend/stories/README.md)

- [The board reads one row per story](newsroom-board-head-index.feature)
- [A Story is one card on the board, with its localizations on the card and in its detail view](newsroom-board-localizations.feature)
- [The Stories board lists stories, not every kind of Item](newsroom-board-story-types.feature)
- [The board and generated ideas read the way an editor expects](newsroom-board-and-ideas.feature)
- [The board refreshes cheaply](newsroom-board-refresh.feature)
- [Opening a story reads only that story's records](story-open-reads.feature)

## Creating, editing and scheduling a Story

An editor creates a Story, sets its type, section and stars, edits drafts and threads, and controls when it goes live. Backend chapter: [stories](../features_backend/stories/README.md)

- [An editor creates a Story from a Reference in one tap](newsroom-create-story.feature)
- [An editor opens a Story by its id, and the link always shows the current version](newsroom-story-address.feature)
- [A Story's type is a field the editor sets](newsroom-story-type-editor.feature)
- [The Section picker lists the site's sections](newsroom-story-section-picker.feature)
- [An editor rates a Story one to five stars](newsroom-story-stars.feature)
- [One Save, and Save and Cancel while changes are unsaved](newsroom-story-unsaved-changes.feature)
- [The Preview pane opens with the headline](story-preview-heading.feature)
- [A reviewer sees a Story's headline image on the detail](story-detail-headline-image.feature)
- [An editor finds a stock cover image, four at a time](cover-image-picker.feature)
- [The draft editor shows a Delivery's draft as its channel will](newsroom-draft-editor.feature)
- [The articles editor](newsroom-articles.feature)
- [Editors see and change when a Story goes live, and see the whole schedule](newsroom-story-schedule.feature)
- [Editorial findings on the article preview](newsroom-editorial-preview.feature)
- [A Story shows the Reference it is based on, and the Reference its stories](newsroom-story-references.feature)
- [A Story's Messages view shows the notes AI agents wrote](newsroom-story-agent-notes.feature)
- [An editor assigns research from the Story page and sees it through to a packet](newsroom-assign-research.feature)

## References

An editor reviews, rates, searches and captures References, and the Cyclotron ranks the feed by what it expects the editor to accept. Backend chapters: [references](../features_backend/references/README.md), [search](../features_backend/search/README.md)

- [The References page is a feed ranked by the Cyclotron's expectation](newsroom-reference-feed.feature)
- [Adding a reference from the Newsroom makes a real Reference](newsroom-add-reference.feature)
- [Review one submitted email without listing other submissions](newsroom-email-receipt.feature)
- [An editor reviews references even when a prediction is unavailable](newsroom-reference-editor-review.feature)
- [Reference review stays reachable on a laptop screen](newsroom-reference-editor-layout.feature)
- [One Accept and Reject control, with an optional reason](newsroom-decision-control.feature)
- [An editor rates a Reference one to five stars](newsroom-reference-stars.feature)
- [Rating a Reference approves it](newsroom-reference-rating-approves.feature)
- [A saved vote is reported as saved](newsroom-reference-vote-saved.feature)
- [Find the highest quality References again by stars](newsroom-reference-quality.feature)
- [One search box finds a Reference whatever its state](newsroom-reference-search.feature)
- [Searching the newsroom goes straight to results](newsroom-search-results.feature)
- [A Reference card says when its address is a video](newsroom-reference-medium.feature)
- [List only the videos among thousands of References](newsroom-reference-medium-filter.feature)
- [Accepted References without content are easy to find and fix](newsroom-reference-capture-needed.feature)
- [Review everything accepted automatically, and reject what you disagree with](newsroom-auto-accepted-list.feature)
- [Editors review the relevance Cyclotron's decisions](newsroom-reference-relevance.feature)

## Related items and suggested links

Editors see what a Reference relates to, review suggested links in bulk and answer "What needs me?". Backend chapters: [ideas](../features_backend/ideas/README.md), [references](../features_backend/references/README.md)

- [Editors see and manage what a Reference is related to](reference-related-ui.feature)
- [Editors link, decide on and ask for suggested links through the backend](reference-link-resolvers.feature)
- [An editor decides the suggested links on the card they are curating](newsroom-card-suggestions.feature)
- [Link suggestions wait in "What needs me", most likely first](needs-me-link-suggestions.feature)
- [The home page answers "What needs me?" with one feed](newsroom-notification-center.feature)
- [On a phone the Needs me detail is its own screen](needs-me-phone-detail.feature)
- [Editors choose the core concepts of a section](section-core-concepts.feature)

## Messages and chat

Editors write messages on References and Stories, reply to each other and use private chat. Backend chapter: [agents](../features_backend/agents/README.md)

- [The Messages page is a forum](newsroom-messages-page.feature)
- [Editors write messages on a Reference and reply to each other](newsroom-conversations.feature)
- [The backend stamps a message's author and moderates deletes](message-author-enforced.feature)
- [Hashtags typed in a Message link it to the concept](message-hashtags.feature)
- [Shared newsroom chat presentation](newsroom-shared-chat.feature)
- [Private chat uses the existing newsroom session](newsroom-chat-identity.feature)
- [Private chat transaction ownership](newsroom-chat-transaction-permissions.feature)
- [Reach private chat from a phone](newsroom-mobile-chat.feature)

## Announcements and email

The site owner connects X, decides what is announced, writes threads and runs the newsletter. Backend chapter: [announcements](../features_backend/announcements/README.md)

- [The Announcements page connects X and decides what is announced](newsroom-announcements.feature)
- [The Announcements page lists every announcement and pauses them](newsroom-announcements-page.feature)
- [A Story shows where it was announced](newsroom-story-announcements.feature)
- [The Story editor has an X announcement step](newsroom-story-x-thread.feature)
- [The draft editor shows an X thread post by post](newsroom-thread-editor.feature)
- [Hand a reply to the editor without using the X API](newsroom-opportunity-reply.feature)
- [The Newsletter page runs the site's email](newsroom-newsletter.feature)

## Monitoring and the Cyclotron

Editors and admins read what the automated pipeline and the Cyclotron classifier did. Backend chapters: [monitoring](../features_backend/monitoring/README.md), [knowledge](../features_backend/knowledge/README.md)

- [The Monitoring page shows the automated research pipeline](newsroom-monitoring.feature)
- [The References tab shows how well suggestions are doing](newsroom-cyclotron-status.feature)
- [The home page shows the Cyclotron classifier behind the predictions](newsroom-home-cyclotron.feature)

## Administration and the console shell

Admins keep guidelines, languages and image style, and the console frames every page and tells an editor how to connect the CLI. Backend chapters: [guidelines](../features_backend/guidelines/README.md), [translation](../features_backend/translation/README.md)

- [Production newsroom organizer shell](newsroom-organizer-shell.feature)
- [Newsroom app chrome](newsroom-app-chrome.feature)
- [An admin has every editor right](newsroom-admin-editor-rights.feature)
- [Admins keep the writing guidelines as guideline files](newsroom-writing-guidelines-admin.feature)
- [Admins choose which languages are public and how each is served](newsroom-editorial-languages-admin.feature)
- [Editors keep the publication's image style in plain words](visual-style-admin.feature)
- [The console shows how to connect the CLI or a reporting agent](newsroom-connect-cli.feature)

## The reader and the public site

The reader renders the published site: its mount path, sign-in, voting, submissions and the machine-readable files it serves. Backend chapters: [readers](../features_backend/readers/README.md), [site](../features_backend/site/README.md)

- [Reader base path](reader-base-path.feature)
- [Mounting the reader under a base path](reader-mount.feature)
- [Reader sign-in failures can be diagnosed](reader-sign-in-failure-diagnosis.feature)
- [Reader sign-in carries the signed challenge](reader-sign-in-signed-challenge.feature)
- [Voting and flagging on any subject type from the page](reader-subject-votes-island.feature)
- [The Submit island tells the page about a new submission](reader-submit-island-event.feature)
- [Reader video loading](reader-video-loading.feature)
- [Editions are an optional publication setting](editions-optional.feature)
- [A Markdown twin is shown in the browser and served as Markdown to a client that asks](markdown-twin-display.feature)
- [Public machine files are readable from any website](public-machine-files-cors.feature)
- [Secret-safe on-demand revalidation](revalidation-secret.feature)
- [Staging deployments are not indexable and show a banner](staging-guards.feature)
- [A site's brand pack can be checked against the reference pack](brand-pack-drift.feature)

## The layout solver

The newspaper and blog presentations place items on a grid. Backend chapter: [site](../features_backend/site/README.md)

- [Newspaper layout scenarios](newspaper-layout.feature)
- [Blog layout engine](blog-layout-engine.feature)
- [Blog vertical rhythm](blog-rhythm.feature)

## Alexa

A site's published stories are read aloud and shown on Echo Show, and an editor can review References by voice. Backend chapter: [readers](../features_backend/readers/README.md)

- [A site puts its published stories on Alexa](alexa-plugin.feature)
- [A listener hears a site's published stories](alexa-intents.feature)
- [The skill shows stories on Echo Show screens](alexa-apl.feature)
- [An Echo Show shows what the skill is reading](alexa-screens.feature)
- [An editor reviews References by voice](alexa-review.feature)
- [Account linking verifies the linked account's access token](alexa-auth.feature)
- [The skill links to a person's Google sign-in on the site's user pool](alexa-cognito-client.feature)
- [A site's deploy keeps its Alexa skill in step with its settings](alexa-skill-sync.feature)
- [The skill sync starts wherever it is run](alexa-sync-entry.feature)

## MCP and CLI connections

An agent or the Papyrus CLI connects to a site by authorizing against it. Backend chapters: [mcp](../features_backend/mcp/README.md), [cli](../features_backend/cli/README.md)

- [Authorize an MCP client](mcp/oauth.feature)
- [Diagnose MCP authorization failures](mcp/oauth-diagnostics.feature)
- [Any standard MCP client connects through a client ID metadata document](mcp/client-metadata.feature)
- [Staff MCP sign-in needs its consent secret, never reader accounts](mcp/consent-secret.feature)
- [Authenticated MCP over Streamable HTTP](mcp/streamable-http.feature)
- [Site MCP integration](mcp/site-integration.feature)
- [Readers connect an agent when the public site and the CMS use different origins](mcp/split-origin-reader.feature)
- [Manage my agent connections](mcp/connections.feature)
- [Optional MCP App cards](mcp/cards.feature)
- [A person adds a picture from the MCP App](mcp/upload-widget.feature)
- [The newsroom queue as a view](mcp-app-queue.feature)
- [A Story draft in the site's layout](mcp-app-preview.feature)
- [Sites publish their public CLI login values](cli-login-discovery.feature)
- [A site switches on remote CLI login](cli-remote-login-site.feature)
- [A site's enroll route makes a remote CLI login a Prospectus Person](cli-enroll-route.feature)

## Accounts and stacks

A deployment's AWS account and shared stacks are defined in Git and applied from there, never by hand. Backend chapters: [tenancy](../features_backend/tenancy/README.md), [platform](../features_backend/platform/README.md)

- [A customer's account is one checked-in definition, and a re-run changes nothing](account-as-code.feature)
- [A deployment's account is seeded once and then changed only from Git](account-pipeline.feature)
- [Apply an account from a local checkout](account-pipeline-local.feature)
- [An account baseline for an account shared with a product](account-baseline-shared-account.feature)
- [The budget alert address is typed at apply time](account-budget-typed-address.feature)
- [A deployment account gets the shared services a Papyrus site's backend needs, from its own pipeline](account-shared-services.feature)
- [Shared stacks deploy from the release, never by hand](stack-pipeline.feature)
- [Deploy the app-shell stack from a local checkout without a typed confirmation](app-shell-local-deploy.feature)
- [A brand-new site can create its backend in two deploys](bootstrap-first-deploy.feature)
- [A site that creates its own distribution points its hosts at it and sends www to the apex](distribution-dns-and-www.feature)
- [A newsroom deploy cannot change what is not Papyrus](execution-policy.feature)

## Backend deploy checks

Small checks on what a site's backend deploys with. Backend chapters: [agents](../features_backend/agents/README.md), [platform](../features_backend/platform/README.md)

- [A site names the parameter that holds its agents' model key](agent-model-key-parameter.feature)
- [A wake that already has its run is answered as a duplicate](wake-key-duplicate.feature)
- [The data API stays inside the CloudFormation stack limit](function-directive-stack.feature)
- [Newsroom data tables can be restored to a past moment](data-table-point-in-time-recovery.feature)
- [One correct path that fails clearly](no-fallbacks.feature)

## Builds and CI

How tests and builds run and are reused. Backend chapter: [platform](../features_backend/platform/README.md)

- [Amplify builds only deploy](with-papyrus-build-checks.feature)
- [Backend features run side by side on every processor](ci-behave-side-by-side.feature)
- [A green tests run is reused when the code is identical](ci-reuse-green-tests.feature)

## Features that no runner executes

These 23 features have no step definitions. Each says in its opening which test checks it. They read as specifications but nothing fails when the text and the test drift apart.

`account-as-code`, `account-baseline-shared-account`, `account-budget-typed-address`, `account-pipeline-local`, `account-pipeline`, `account-shared-services`, `app-shell-local-deploy`, `brand-pack-drift`, `ci-behave-side-by-side`, `ci-reuse-green-tests`, `distribution-dns-and-www`, `execution-policy`, `newsroom-organizer-shell`, `reader-base-path`, `reader-mount`, `reader-sign-in-failure-diagnosis`, `reader-sign-in-signed-challenge`, `reader-subject-votes-island`, `reader-submit-island-event`, `reader-video-loading`, `revalidation-secret`, `stack-pipeline`, `with-papyrus-build-checks`.

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [A local test run only counts when the installed packages match the lock files](ci-lock-check.feature)
- [The Announcements page sets up LinkedIn from any device](newsroom-announcements-linkedin.feature)
- [An admin sees what the announcement drafter learned and switches any rule off](newsroom-learned-rules.feature)
- [Today lists failing agents one line at a time, newest first, with the reason in plain words](today-failure-groups.feature)
<!-- /generated:chapter-features -->
