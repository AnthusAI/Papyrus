# AGENTS.md

Operating manual for any coding agent (Codex, Cursor, Claude Code) or person working in the Papyrus engine repository. For what Papyrus is and how it ships, read [README.md](README.md) first. The map, the git workflow, the hard rules and the current state were last checked against `origin/develop` and the Kanbus board on 2026-12-10 (release v6.1.2); the rules tables and the common tasks were last checked on 2026-10-23, so check a command with its `--help` before you rely on the text here.

## Read this first

- **Using the `papyrus` CLI (agents included):** run `papyrus guide --list`, then `papyrus guide NAME` (`getting-started` has sign-in, the two lanes and which commands write by default; `ratings`, `curate-references`, `check-a-draft`, `check-a-figure` and the rest are task-first workflow guides in [src/papyrus_content/data/guides/](src/papyrus_content/data/guides/), with `find`, `write-story`, `publish`, `checks`, `troubleshooting` and `not-built`; each is served on the command line and over MCP). Every recipe has exact syntax. `papyrus <group> <command> --help` prints a command's real usage. Never guess a flag or invent a relation name.
- This is the **engine**. Site repositories (Shipped-web, Distinctive-web, Pilobol.us, and so on) hold only site settings; fix the engine here, release it, bump the pin there.
- Work in a **git worktree**, branched from `origin/develop`. The shared checkout `~/Projects/Papyrus` is used by several sessions: never switch its branch and **never `git stash`**.
- Every task lives on the **Kanbus board** (project key `PPY`). Create or update the issue before coding.
- Every behaviour change ships with **Gherkin specs** (narrative, complete). Unit tests alone are not enough. Put a backend feature in its product area under `features_backend/` ([reading order](features_backend/README.md)) and list it in that area's chapter page (`features_backend/<area>/README.md`; a console feature in [features/README.md](features/README.md)); every `Then` checks what its sentence says, never only another test's exit code.
- Read `AGENTS.local.md` (gitignored, machine-local) before any AWS command, but treat the repository docs as the reference: that file may name the legacy account `335163751677` as production, and production is `papyrus-production` (`712236451410`).
- Wording: never write "desk" in prose; attribution is just "AI" (for example "Edited by AI on DATE"); the shared directory tenant is an **Account**, never "Organization". Code identifiers that still say desk (`components/news-desk-*.tsx`, `NewsDeskShellState`, `news-desk-*` CSS classes, `deskId`, `desk_category`, `papyrus guidelines show-policy-pack` help text) are kept as they are; do not rename them in a docs change and do not copy the word into new prose.

## Map of the parts

| Part | Where | Docs |
| --- | --- | --- |
| Standard Markus projector and front end | `src/papyrus_content/markus_renderer/`, `src/papyrus_content/project_commands.py`, `web/projection.json` in a site | [building a static site](docs/building-a-papyrus-static-site.md), [standard site](docs/standard-site.md), [markus markup](docs/markus-content-markup.md) |
| CMS backend and console | `amplify/` (data, auth, storage, `functions/`, `publication/`), `app/newsroom`, `components/` | [how Papyrus works](docs/how-papyrus-works.md), [newsroom operations](docs/newsroom-operations.md), [how a publish flows](docs/how-a-publish-flows.md) |
| Plugins | `amplify/plugins/{signup,newsletter,notifications,reader-steering,home-page,alexa}`, registry in `amplify/plugins/registry.ts` | [plugins](docs/plugins.md) |
| Proposals queue (core to every site; for reader-filed, concept, rename and merge proposals, not generated story ideas, which are Items at the `idea` stage): `Proposal` model, `fileProposal`, `transitionProposal`, `editProposal`, `listStoryDrafts`, Administration Proposals panel | `amplify/functions/proposal-actions`, `components/proposals-panel.tsx`, `lib/proposals-admin.ts`, `papyrus readers` | [reader steering](docs/reader-steering.md#proposals) |
| Reader steering: votes on any subject, flags, ratings, comments, votes on and public files for Proposals | `amplify/plugins/reader-steering`, `src/papyrus_content/reader_steering/`, `papyrus readers` | [reader steering](docs/reader-steering.md) |
| Newsletter: double opt-in, clean `/newsletter/*` pages, branded email theme, roundups, alerts | `amplify/plugins/newsletter`, `app/api/newsletter/*`, `infra/newsletter/` | [newsletter](docs/newsletter.md) |
| Notifications (Caducus in the site's stack): readers subscribe on the site's pages and each published story is mailed to them; the preferences page offers every list as its own On or Off button (a reader may hold the weekly and the daily together) and a list the reader does not hold needs a confirmation, `notifications/preferences.py` | `amplify/plugins/notifications`, `src/papyrus_content/notifications/`, `app/api/notifications/*`, `src/papyrus_content/projection/standard/notifications_pages.py` (reader pages), newsletter-to-notifications subscriber move `src/papyrus_content/notifications/migration*.py` | [notifications](docs/notifications.md#moving-a-sites-newsletter-subscribers-here-ppy-6b2d35) |
| Announcements (a qualifying Story posted once on the publication's X account, through Caducus; dry run, budget, pause, audit) | `src/papyrus_content/announcements/`, `papyrus announcements`, models `AnnouncementSettings`, `AnnouncementSpend`, `XConnection` (X is one channel of an Announcement: `x_announce`, `x_channel`, `x_runner`, `withdrawals`) | [announcements](docs/announcements.md) |
| Announcement and Delivery records (one decision, one Delivery for each channel; indexes, `announces` and `supersedes` relations; the Story drawer's lines and the Announcements list, `papyrus announcements stories list|history|explain`; per-account post spacing in the announcement settings; the announce agent woken durably by the Item change feed when a page goes live or a rating changes, a publish tells no function; invariant checks on every wake that finish a half-done correction and flag the rest on Today (`announcements/invariants.py`), the edit window, text versions, pinned blocks, candidates, lock and unlock, `papyrus announcements save-revision|versions|candidate choose|pinned|unlock|withdraw|start-thread|show-thread|save-thread|schedule` (an X thread is a list of structured posts, PPY-6e1170, and **a person's work**: written with the article before it publishes, it is the Story's one X announcement and the machine never drafts one, PPY-0459bb; one Announcement and one live X Delivery for each Story, never two); X on these records, off everywhere; cloud only, nothing sends yet) | `src/papyrus_content/announcements/{records,decisions,deliveries,links,link_reads,attempts,lines,explain,blocked_drafts,delivery_text,delivery_versions,delivery_lock,delivery_timers,edit_windows,edit_handlers,x_announce,x_channel,x_runner,withdrawals}.py`, `src/papyrus_content/list_cadence/story_wake.py`, `src/papyrus_content/agent_definitions/core/announce.yaml`, `components/announcement-lines.tsx`, `components/delivery-draft-editor.tsx`, `components/delivery-thread-editor.tsx`, models `AnnouncementDecision`, `Delivery` | [announcement records](docs/announcement-records.md) |
| List cadence (a list's cadence, time, zone and rule as data; schedule entries from the list settings; the same Announcement and email Delivery for every cadence; cloud only, nothing sends) | `src/papyrus_content/list_cadence/`, `src/papyrus_content/agent_definitions/schedules.py`, site document kind `lists` | [notifications](docs/notifications.md#list-cadence-time-and-rule-as-data-ppy-4d74d9-slice-n1) |
| Edge | `infra/edge/` (`s3-projection-cms.yaml`: NotFoundPage Lambda@Edge, `/api/*` pass-through, #560) | [edge README](infra/edge/README.md), [site hosting](docs/site-hosting.md) |
| App shell (Amplify apps, roles, domains per site) | `infra/amplify-app-shell/` | [app-shell README](infra/amplify-app-shell/README.md), [site hosting](docs/site-hosting.md) |
| Monitoring and the router | `src/papyrus_content/monitoring*.py`, `infra/monitoring/` | [monitoring in the cloud](docs/monitoring-cloud.md), [local HN worker](docs/monitoring-hn-pilot.md) |
| Shared relevance Cyclotron | `src/papyrus_content/relevance_cyclotron.py`, `pyproject.toml` group `cyclotron` | [Cyclotron](docs/cyclotron-priming.md), [steering and relevance](docs/steering-and-relevance.md) |
| Story quality suggestions (the rating agent's star suggestion as a learned Cyclotron decision for each site and Story type, behind the site's own quality rubric; store and proof in the site's bucket; its agreement with held-out person ratings shown beside every suggestion as a track record) | `src/papyrus_content/story_quality_*.py`, `src/papyrus_content/guidelines/quality_rubric.py`, `src/papyrus_content/rating_agent.py`, `papyrus stories quality show\|set-rubric\|teach\|prove` | [story quality suggestions](docs/story-quality-suggestions.md), [Cyclotron](docs/cyclotron-priming.md#site-cyclotron-a-classifier-per-section) |
| Procedure runner and Tactus procedures | `infra/procedures/`, `procedures/newsroom/`, `papyrus procedures` | [procedure runner](docs/procedure-runner.md), [newsroom procedures runbook](docs/newsroom-procedures-runbook.md) |
| Knowledge run (local and cloud), weekly archive, projection lease | `infra/scheduled-jobs/`, `infra/knowledge-run/`, `amplify/publication/projection-lease.ts`, `papyrus knowledge` | [workstation run](docs/knowledge-workstation-run.md), [cloud run](docs/knowledge-cloud-run.md), [knowledge snapshot](docs/knowledge-snapshot.md), [lease](docs/site-hosting.md#projection-lease-one-projection-at-a-time) |
| Lifecycles of the record types (Reference, Idea, Translation, Illustration) as data agents load: stages, mover, where a person is wanted, what happens when nobody acts; refused with every problem when a rule is broken | `src/papyrus_content/lifecycles/` (`__init__.py` loader, one `<record>.yaml` each) | [lifecycles](docs/lifecycles.md) |
| Automations (including story-state triggers) | `src/papyrus_content/automations.py`, `src/papyrus_content/story_triggers.py`, `amplify/functions/automation-view`, `papyrus procedures` (`list`, `show`, `list-runs`, `run`, `create-automation`, `update-automation`, `adopt`), `papyrus stories fire-triggers` | [automations](docs/automations.md) |
| Idea pipeline v0, trend stories, monitor stories (ideas filed as Items in the Idea column) | `src/papyrus_content/ideas/` (`trends.py`, `monitor_stories.py`), `papyrus ideas write-digest\|generate-from-digest\|generate-from-trends\|generate-from-monitors` | [idea pipeline](docs/idea-pipeline.md), [idea context packs](docs/idea-context-packs.md) |
| Story procedure (the one ordered list of steps for a Story, `papyrus stories procedure show`, reminders after writes) and each Story's editorial checklist (sub-task Items, `papyrus stories steps complete`, the publish rule, the board's progress and sub-tasks) | `src/papyrus_content/newsroom_process.py`, `src/papyrus_content/story_checklist.py`, `src/papyrus_content/story_commands.py`, `components/story-checklist-*.tsx` | [story procedure](docs/story-procedure.md) |
| Review requests and the Notification Center (console home) | `src/papyrus_content/review_requests.py`, `components/notification-center.tsx`, `lib/review-requests.ts`, `papyrus reviews`. Merged to `develop` (#642); live on a site after its data API deploys | [notification center](docs/notification-center.md), [review requests](docs/review-requests.md) |
| GA4 and consent (the notifications pages send their own events from `projection/plugin_assets/papyrus-notifications-analytics.js`) | `src/papyrus_content/markus_renderer/consent.py`, `analytics_events.py` | [site hosting: Analytics](docs/site-hosting.md#analytics-google-analytics-4), [subscription events](docs/site-hosting.md#subscription-and-notification-events) |
| Pretext layout solver and reader | `lib/`, `renderers/`, `features/` | [layout system](docs/layout-system.md), [solver and data contracts](docs/solver-and-data-contracts.md) |
| Prominence on index pages (newspaper fronts: a Story's stars set whether it is drawn as a lead, a feature or a minimum card, and for how many days; rows replace the plain grid on a rated site) | `src/papyrus_content/projection/standard/prominence*.py`, the `prominence` option of a listing include, `listings.prominence` in `projection.json` | [standard site: prominence](docs/standard-site.md), [home page groups](docs/home-page-groups.md), [quality floor](docs/quality-floor.md) |
| Story addresses (`urls.storyAddress: "id"`: `/<type>/<id>/<slug>/`, the id selects the Story, the slug is decoration and always editable; one claim per public id; no redirects ever; the id route is in the viewer function, `amplify/publication/redirect-and-index.js`) | `src/papyrus_content/story_public_id.py`, `public_id_claims.py`, `story_public_path.py`, `edge_routes.py`, `projection/standard/urls.py`, `papyrus system content backfill-public-id-claims`, `papyrus system pages verify-addresses` | [story addresses](docs/story-public-ids.md), [site hosting](docs/site-hosting.md) |
| Story spimes (a Story's public version history, corrections and Updated date) | `src/papyrus_content/spime_*.py`, `papyrus system config start-spime-history`, `set-spime-mode` | [story spimes](docs/story-spimes.md) |
| Write hold (a newsroom put on hold for a move: every write is refused with one plain message, reads and public pages work) | `src/papyrus_content/newsroom_hold*.py`, `papyrus system newsroom hold on|off|status`, `newsroomHold` query | [holding a newsroom for a move](docs/site-hosting.md#holding-a-newsroom-for-a-move) |
| Operator CLI | `src/papyrus/`, `src/papyrus_content/cli.py` | [operator CLI](docs/operator-cli.md), [CLI login](docs/cli-login.md) |
| Packaging | `packages/`, `release.config.cjs` | [releasing](docs/releasing.md) |

Other code: `corpora/` (one-time doctrine and steering imports), `features_backend/` (behave specs, one directory per product area; [features_backend/README.md](features_backend/README.md) is the reading order and says where a new feature goes), `features/` (cucumber layout specs), `src/papyrus_content/data/skills/` (the packaged skills) and `.agents/skills/` (the repository's own skills and links to the editors' skills), `scripts/` (TypeScript tests), `src/papyrus_newsroom` and `src/papyrus_knowledge_query` (Python newsroom libraries).

## Git workflow

Git Flow. Agents commit, push and open pull requests as normal delivery.

**Development policy (Ryan, 2026-11-04).** Develop and verify on a local dev server (`npm run dev:preview`, seeded, no AWS; `npm run dev:127` for the real backend). Do not deploy to see whether something works.

- **Merge** means merging a pull request into `develop`; that is where things are reviewed. `develop` builds nothing in Amplify.
- **Release** means merging `develop` into `main`, which deploys. At most one release a day goes out under the standing release rule (Git workflow, below), batching what is ready. A further release on the same day needs Ryan's say-so.
- A Papyrus version bump in a site goes to that site's `develop` and ships in that site's release. A Papyrus release can add a GSI and a deploy can add only one per table, so a site cannot skip a release that adds one.
- Say "merged to develop" or "released" precisely; never plain "deployed" for a merge.

- Branch from `origin/develop`, named after the Kanbus issue: `feature/PPY-xxxxxx-slug`, `fix/...`, `chore/...`, `docs/...` (a `cursor/` prefix when host tooling requires it; board-only changes need no branch).
- Never commit to `develop` or `main` directly. Work lands on `develop` by pull request, merged with a **merge commit** once CI is green (this is a merge; see the policy above).
- Board-only changes (the `project/` directory) are commits straight to `develop` by a repository admin, with no pull request and no CI wait (#2337: the `develop-needs-green-tests` ruleset lets the admin role bypass; repository admins may also bypass `main`, only for a release PR and only after a local full-suite pass of `scripts/ci-local` on the release commit: #2629, Ryan 2026-12-12). A board change that belongs to an implementation goes in that implementation's PR. Code never goes straight to `develop`: that is a rule, not an enforced one.
- Conventional commits: `feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`, `ci:`. Only `feat:`, `fix:` and breaking changes release; `chore:` and `docs:` do not. Never amend or force-push a commit that may have reached `develop` or `main`.
- A new `.feature` must be listed in its chapter (`features_backend/<area>/README.md`, `features/README.md`): run `python scripts/generate_feature_chapters.py` to append it from its `Feature:` title (`--check` is what the test runs), then move the entry into the right group. The Tactus tool lists in `procedures/newsroom/tests` are derived from `papyrus_newsroom/tactus_tools.py`; a new tool only needs an entry in `STORY_WRITE_OPERATIONS` or `TOOLS_THAT_DO_NOT_WRITE_STORIES`.
- Commits end with the attribution line your tool is configured to add; pull request bodies end with the tool's generated-with line.
- **Release (promotion to `main`)** is a pull request `develop` to `main` with a merge commit, once CI is green. For the engine a release publishes the packages and deploys nothing to a site. **Standing release rule (Ryan, 2026-12-31):** a release that passes its tests goes out to all five sites (Machines on Machines, Shipped, Threat Intelligence, Distinctive Mark and Anth.us) with no further instruction, at most one a day. That covers merging the green release pull request to `main`, publishing the packages, and each site's version update and its release. "Passes its tests" means the required `ts` and `python` statuses from the local gate and the `smoke` check are green on the release commit. A second release on the same day needs Ryan's say-so. The rule covers nothing else. These still need Ryan's own yes each time, also when they ride along with a release: changes to rights, deletions, migrations with no way back, social posts, emails to subscribers, and budgets. Apart from its version update, never touch Anth.us. (This replaces the policy of 2026-11-04, under which every release needed an instruction.)
- Stage deliberately; trees are often dirty. Never `git add -A` while someone else's work is in flight.
- Done means pushed, with the branch, PR link and verification recorded on the Kanbus issue. Report whether the change is merged to `develop` and whether it has been released.
- When finished, remove your worktree: `git worktree remove <path>` from the shared checkout.
- Briefing an agent: put the brief and the definition of done in [docs/agent-briefs.md](docs/agent-briefs.md) into every brief.

```bash
cd ~/Projects/Papyrus && git fetch origin
git worktree add -b docs/my-change ~/Projects/Papyrus-worktrees/my-change origin/develop
```

## Hard rules

- **Never run a reconcile without the deployed plugin list, and never use `--allow-deletions`** unless a refusal was reviewed and the deletions are intended. `papyrus system pages project --reconcile` (not a dry run) refuses when the plugin list it would use is unknown or differs from the deployed one (`PAPYRUS_PLUGINS`, or `custom.papyrusPlugins` in `amplify_outputs.json`), and never deletes pages under a known plugin's prefix (#594; spec `features_backend/site/projection-reconcile-plugin-pages.feature`). Always run `--reconcile --dry-run` first.
- **Projections take the projection lease** (`papyrus-projection-locks`, one projection per site bucket at a time). Never bypass it, and clear a stuck lease only after confirming the holder is gone ([lease](docs/site-hosting.md#projection-lease-one-projection-at-a-time)). Snapshots and projections run only from a checkout whose `origin/main` is current: a stale checkout once deleted 282 wiki pages.
- **A failed Amplify deploy is read before anything is retried** (Ryan, 2026-10-31; builds cost $0.01 a minute and 74 of 542 builds in 30 days failed). Run `papyrus-infra amplify job-log --app-id <id> --latest-failed` (read-only; `AWS_PROFILE=papyrus-production`) and quote the cause before doing anything else. `redeploy-this-version` is only for an environment failure (throttle, out of memory, network) and only once; a code failure is fixed with a new commit through CI, and that push is the retry. Amplify builds only deploy: no lint, type-check or tests run inside them.
- **Secrets go in SSM SecureString** (generated by infrastructure code, or `papyrus system site set-google-secrets`), never in the repository, `site.json`, branch variables or chat. **No real email addresses in the repository**: use placeholders (`newsletter@<sendingDomain>`); allowlists live in AWS configuration.
- **Never run `aws cloudfront create-invalidation` (or any raw CloudFront invalidation).** It bypasses the 25-path cap and the dry-run rule and bills 0.005 USD a path after the first 1,000 a month; one agent purged 625 paths for one stale article (Ryan, 2026-11-08). To make an edit visible now use `papyrus stories page refresh` over MCP or the command line, `papyrus system pages update-live --story LINEAGE` on the command line, or `refresh`/`rerender` ([site hosting](docs/site-hosting.md#refreshing-pages-on-demand), `papyrus skills show page-refresh`). A refusal naming `--force-paths N` is for a person to decide, not for an agent to add. Enforced by the content-actions function, which holds the CloudFront rights; the rule against the raw command is unenforced.
- **A newsroom on write hold refuses every write.** While `papyrus system newsroom hold on` is in force for a move, every write to the backend's tables and buckets is refused with "This newsroom is on hold for a move. Reading works; saving is refused until the hold is lifted." Do not retry it, route around it or lift a hold you did not put on; read `papyrus system newsroom hold status ...` and tell the person moving the site ([holding a newsroom](docs/site-hosting.md#holding-a-newsroom-for-a-move)). `on` refuses while a scheduled publish exists.
- **Shared checkouts: never switch branches, never `git stash`.** Use worktrees. Remove them when done.
- **Production AWS**: use `AWS_PROFILE=papyrus-production` and assert the account (`aws sts get-caller-identity --query Account --output text` prints `712236451410`) before any write. Never run `ampx pipeline-deploy` locally. Stack changes go through a CloudFormation change set that a human reads; for `papyrus-monitoring` and the operator sending stack the release makes it (see Deploy). `aws sso login` is interactive; only the user can run it.
- **GA4 consent is the Anth.us standard**: Consent Mode v2 with the first-party banner. `analytics_only` exists but stays **off** on every site.
- **Agent permissions come later (Dogwood):** until that design lands, an agent's change to a live Story follows the site's own publish-approval setting, exactly like a person's.
- **A person's review is never a story state; `review` is a board stage that the checklist gates (amended 2026-12-14).** Ryan, 2026-12-13: "We do need a review state on our board." Ryan, 2026-12-14: "illustration and typesetting are both story development tasks that need to happen before a story is ready for review", and, of the plan to add the stage: "The way you are planning it is correct." The board is idea, reporting, review, published, held and spiked. A Story enters `review` only once every development step (research, outline, draft, copy edit, illustration, typesetting) is closed, and the checklist says what is left there. A person's review is still a review request ([review requests](docs/review-requests.md)): never record a person's decision, or "waiting for a person", as a stage or status value, and never add a stage for it. Assignment, copywriting, illustration and typesetting are removed stages, a hard break with no alias.
- **Cyclotron classifies; Papyrus is one caller.** (Ryan, 2026-10-29, accepted in Cyclotron's `docs/general-decision-engine.md`; restated 2026-12-25: "Cyclotron is about classification, and Papyrus is a semi-automated newsroom that is merely one example of how to use Cyclotron.") Papyrus translates its own ideas (mission, policy, Story, Section, editor) into items, labels, rubrics and reviews before anything reaches Cyclotron, and uses Cyclotron's words: binding, caller, reviewer, output, rubric. Never send Cyclotron a newsroom word, a policy text or a Papyrus-only field, and never ask it to learn a newsroom idea; if a feature needs that, the translation belongs in Papyrus (an adapter in `src/papyrus_content`). [The boundary](docs/cyclotron-priming.md#the-boundary-cyclotron-classifies-papyrus-is-a-caller).
- **Never create Cognito password users**; sign-in is Google only.
- **Story links come from the id, never the slug.** On a site with `urls.storyAddress: "id"` a Story is `/<type>/<id>/<slug>/`: the id selects it and the slug is decoration that can change at any time. Build every Story link with `story_public_path` (the projector's answer, current slug included), read an address by its id (`id_of_path`), and never parse, match or store a slug as an identity; feed guids are the id URL. Never add a redirect for a changed slug. [How it works and why](docs/story-public-ids.md#how-it-works-and-why).
- **Reader steering stays closed in production** until Prospectus returns a site subject; do not add a flag to open it.
- Subject areas, corpus names and categories never go into application logic; the pilot-identifier guard (`procedures/guards/check_pilot_identifiers.py`) fails CI on new ones.
- Ask before changing shared infrastructure (see Ownership).

## Common tasks

Run from a worktree. Python commands use `poetry run` (or the Poetry virtualenv's Python with `PYTHONPATH=src`).

### Install and run the tests

```bash
npm ci
poetry install --extras "newsroom markus priming" --with cyclotron
echo '{}' > amplify_outputs.json                 # git-ignored stub for the type check
npm run typecheck && npm run lint
npm run test:bdd:backend                          # behave over features_backend/
poetry run behave features_backend/site/projection-reconcile-plugin-pages.feature
poetry run pytest -q procedures/newsroom/tests/test_ideas.py
npm run test:schema-parity
npm test                                          # all TypeScript and Lambda tests
python procedures/guards/check_pilot_identifiers.py
```

Cucumber layout specs need Playwright (`npx playwright install --with-deps chromium`, then `npm run test:bdd`). Live-agent specs (`test:bdd:agent-live`) call real models; do not run them without being asked. Full list: [verification](docs/verification.md), [Python CLI and testing](docs/python-cli-and-testing.md).

### Preview the console locally

```bash
npm run dev:preview        # seeded, no AWS: http://127.0.0.1:3002/newsroom/work
npm run dev:127            # real backend via amplify_outputs.json: http://127.0.0.1:3001
```

If the user is already running the dev server on 3001, use it and do not restart it.

**Review over the network.** The dev server runs on the M1 Mac, and Ryan usually reviews from an iPad or another computer, so it must be reachable from the local network. Bind all interfaces and give the Mac's LAN address, never `localhost`:

```bash
PAPYRUS_PREVIEW_HOSTNAME=0.0.0.0 npm run dev:preview   # then http://<LAN address>:3002/newsroom/work
ipconfig getifaddr en0                                  # the LAN address
```

Do not write the actual address in the repository. Next 15.5 only warns about `allowedDevOrigins` for such requests; a future major version will require it, so add it then (no config change today).

### Bump the Papyrus pin in a site

After a release is published (`npm view @anthusai/papyrus dist-tags`), edit the same exact version in four files of the site repository, in one pull request to the site's `develop`:

- `package.json` (`@anthusai/papyrus`)
- `infra/package.json` (`@anthusai/papyrus`)
- `infra/site.json` (`papyrusVersion`)
- `requirements-publication.txt` (`papyrus-newsroom[markus]==X.Y.Z`)

Run `npm install` in both places to refresh the lockfiles. A release that changes the schema or functions deploys the backend with the site, so read the release notes. Merging the bump to the site's `develop` deploys nothing; it ships in the site's next release (`develop` into `main`, see README, "How a change reaches production"), and a site cannot skip a release that adds a GSI. Verify on the site's local dev server first. Pin stable versions; the `next` tag is for trying a prerelease.

### Deploy

- **A site**: the deploy is the release. Merge pull requests into the site's `develop` (no Amplify build), then release by merging `develop` into `main`; at most once a day under the standing release rule (Git workflow). Public repositories deploy through Actions OIDC, private ones in AWS. The deploy re-renders the site.
- **App-shell stack**: `cd infra/amplify-app-shell && npm ci`, then `SITE=/abs/path/infra/site.json AWS_PROFILE=papyrus-production npm run diff`, then the local deploy `python infra/pipeline/stack_deploy.py app-shell-local --site /abs/path/infra/site.json --stack-name <stack>`, which prints the change set, refuses a Remove or Replace not on `allowed-changes.json`, then executes with no prompt (`npm run deploy` refuses).
- **Shared stacks `papyrus-monitoring` and `papyrus-newsletter-sending-operators`**: deployed by the release, not by hand (PPY-b8cc79). A push to `main` runs `.github/workflows/stack-deploy.yml`: tests pass, then each stack whose inputs changed is built, change-set, checked and executed through GitHub OIDC. A pull request touching their paths prints a read-only dry run as a job summary; a human reads it before merging. The run stops, executing nothing, on a Remove or Replace not listed in `infra/pipeline/allowed-changes.json` and on a stack in a failed state, and a failed update fails the run. Never create or execute a change set for these stacks yourself. [infra/pipeline/README.md](infra/pipeline/README.md) has the details.
- **Pipeline roles: merge, and an automatic check applies them (never run by hand)**: the release deploys through IAM roles defined in `infra/pipeline/papyrus-stack-pipeline.yaml`. A pull request that edits that file must also list each changed IAM statement by fingerprint in `infra/pipeline/allowed-role-changes.json` (`role-change-check.yml` prints the fingerprints it wants). After any change to that file is merged to `develop` or `main`, the `role-stack-deploy` workflow plans it, runs the same check against the live stack and applies it with no click; a refusal stops it with nothing applied. Your job: read that run (`gh run list --workflow role-stack-deploy.yml`) and confirm the roles applied. **Never apply that template or call CloudFormation on the pipeline stacks yourself, never run `infra/pipeline/bootstrap.sh` or `create-environment.sh` unless the user tells you to, and never work around a refusal or add a hard-rule exception.** You recognise the need when: you edit that template; the stack-deploy summary says "The pipeline roles are out of date"; a deploy fails "not authorized" on a role; or you are setting up a new AWS account. A new account has one person's setup step, once (`infra/pipeline/bootstrap.sh --account <12-digit account id> --approver-only`, then `infra/pipeline/create-environment.sh`); ask for it with exactly those commands. Facts live in [infra/pipeline/README.md](infra/pipeline/README.md#changing-the-pipeline-roles-merge-and-the-automatic-check-applies).
- **The shared-tier stacks** (`papyrus-shared-staging-foundation`, `papyrus-shared-prod-foundation`; PPY-daf673): deployed by the same release with roles of their own, and held in `infra/pipeline/stacks.json` until Ryan says go. Never remove a `hold` yourself. [docs/shared-stack.md](docs/shared-stack.md) lists what to say go to and in what order.
- **Interim safety layer while human gates are relaxed (PPY-964ed6, Ryan 2026-12-12)**: three things stand in for the removed confirmation. (1) The deployer never Removes or Replaces a DynamoDB table, S3 bucket, Cognito user pool, Route 53 hosted zone, KMS key or AppSync API, even when `infra/pipeline/allowed-changes.json` lists it (`stack_deploy.py` review, `local_operator.py` before execution); a person does that by hand. (2) Every entry added to `allowed-changes.json` needs a matching entry in `infra/pipeline/allowed-changes-approvals.json` (the change, the person who approved it, the date and their quote); `procedures/newsroom/tests/test_allowed_changes_approvals.py` fails otherwise, in CI and in `scripts/ci-local`. **Edit the approvals file only on a person's word, and copy the words they said: never write an approval, a name or a quote yourself.** (3) The daily record: `papyrus system authority digest --since 24h` lists merges whose required checks were not green, local change sets executed (`~/.papyrus/local-operator-runs.jsonl`), edits to `allowed-changes.json` and agent-policy changes; the `authority-digest` workflow writes its GitHub part to the Actions summary each day.
- **The procedure runner** (`papyrus-procedure-runner` and its repository stack; PPY-624dab): deployed by the same release, which builds the image, makes the change set, checks it against `infra/pipeline/allowed-changes.json` and executes it. Nothing is built, pushed or applied by hand ([docs/procedure-runner.md](docs/procedure-runner.md#deploying)).
- **Other shared stacks** (edge, per-site newsletter sending): still hand-run with a change set (`aws cloudformation create-change-set`, then `describe-change-set`, then execute). Each README says which parameters to pass.
- **Engine**: release `develop` to `main` (see Git workflow); the release publishes the packages. The engine itself deploys nothing to a site.

### Re-project safely

```bash
papyrus system pages project --reconcile --dry-run     # what is behind; deletes nothing
papyrus system pages project --reconcile               # repair; needs the deployed plugin list
papyrus system pages project --all                     # full re-render; never deletes
```

Export the AWS credentials first if the CLI cannot refresh SSO (`eval "$(aws configure export-credentials --profile papyrus-production --format env)"`). A failed projection never fails a save: look at the dead-letter queue and run the dry run ([runbook](docs/site-hosting.md#operations-runbook)).

### Register a site procedure

From the site repository root:

```bash
papyrus procedures register --file procedures/<name>.tac --key <site>.<monitor>.<name> --dry-run --json
papyrus procedures register --file procedures/<name>.tac --key <site>.<monitor>.<name>
```

It validates the procedure with Tactus, derives the parameter schema from its `input` block, bundles the skills its agents name, and stores a new published version (an unchanged digest changes nothing). To start it from a monitor, add `procedureTriggers` and `openaiKeyParameter` to the site's router publication ([procedure runner](docs/procedure-runner.md)).

### Accept, reject and rate References as the signed-in person

Ryan, 2026-11-05: agents act directly on his behalf. In a signed-in `papyrus login` session (editor or admin) run `papyrus references approve|reject <lineage id> --version-id V --revision R [--note ...]`, `papyrus references set-rating <lineage id> --version-id V --revision R --stars 1-5` (or `clear-rating`), and `papyrus references set-section <lineage id> --version-id V --revision R --section <name|slug|publication#slug> | --clear` (only an accepted Reference's section; no new vote); `V` and `R` are what `papyrus references show <lineage id>` prints, and a stale pair is refused. Add a source with `papyrus references create <url> --title T --rationale W` (approved at once). The decision is recorded as the person's own, with a plain `via cli` note. No delegation or approval is needed; delegations are optional and not the normal path ([story reporting](docs/story-reporting.md#acting-as-the-signed-in-person-the-normal-path)).

### An agent does anything the signed-in person can do

Ryan, 2026-12-14: "The whole point of this whole thing is for agents to be able to do this for me." And: "We plan to build a system of delegated accountability, but that's out of scope right now." An agent in a signed-in session (editor or admin, on the command line or the MCP) may do everything that person may do: wake, redirect, undo, pause and resume, set budgets and rungs, announcement settings and withdrawals, lists, reviews, ratings, picture review and binding constraints, closing and reopening checklist steps. Role checks stay (editor versus admin). Who acted, and "via agent X", is recorded on every write and gates nothing. Do not add an agent-versus-person refusal, a `person only` hint, or a demand that the agent quote the person. Only an unattended run under the site's agent policy (a run with a gate) is limited by its rung; that ladder says what the system does with nobody asking.

### Create or change an automation

```bash
papyrus procedures list
papyrus procedures create-automation --id <site>.<name> --title "..." --monitor <monitor> --publication <site> \
  --procedure <procedure key> --input '{"field":"{placeholder}"}' --dry-run
papyrus procedures update-automation --id <site>.<name> --enabled false --max-concurrent 4 --budget-usd 5
papyrus procedures run --id <site>.<name> --input '{...}' --dry-run
papyrus procedures runs list --id <site>.<name> --limit 20
```

`create`, `update` and `run` need `papyrus login` (editor or admin) or `papyrus --auth iam`. Monitor triggers and "story enters a stage" event triggers (`--on-stage S --next-stage T`) start anything today ([automations](docs/automations.md)).

### Add a site to the Hacker News routing

1. Add the site's AppSync API id as a parameter and its Reference intake and `relevance_decision_is` grants to `infra/monitoring/papyrus-monitoring.yaml` (follow `RouterDataParadeIntakePolicy` and `RouterDecisionRelationPolicy`; the role's inline policy is size-limited, so use managed policies).
2. Open the pull request; its dry run lists the resources the release would add or modify. The release deploys it.
3. Add the publication to the `hn` monitor's router config in the table: `papyrus monitors update hn --scope all --routing '{...}'` as an admin (the router's own validator checks it and lists every problem; see [router config in the table](docs/monitoring-cloud.md#router-config-in-the-table)). The publication entry needs `publicationId`, `site` and `appsyncEndpoint`; the site's backend must have exactly one canonical `KnowledgeCorpus`. Keep `mode: dry-run` until the Cyclotron has an output `<publicationId>-relevance` with labels `include` and `exclude`, then set `mode` to `live` in the entry.
4. Tell the owner of the shared Cyclotron and of monitoring (see Ownership). Details: [monitoring in the cloud](docs/monitoring-cloud.md#the-router-step-4).

### Start a new Papyrus site

The twelve steps are in [README.md](README.md#start-a-new-papyrus-site). The traps: `infra/site.json` must have an `aws` block; the app shell is deployed from this repository's `infra/amplify-app-shell`, not from the site; the four pins must match; Google secrets are set with `papyrus system site set-google-secrets`; a site with CMS routes behind its own CloudFront needs the Lambda@Edge 404 handler, not `CustomErrorResponses`; and the mission doctrine is data in the backend (`papyrus knowledge doctrine update`), never a file in the repository. To seed the new site from an existing one, `papyrus system site copy` ([docs](docs/site-copy.md)) copies the backend data and media; it is a dry run unless you pass `--apply`.

### Run the weekly knowledge run

Local: [workstation runbook](docs/knowledge-workstation-run.md). Cloud: `aws stepfunctions start-execution --state-machine-arn <arn> --name manual-$(date -u +%Y%m%dT%H%M%S) --input '{"publication":"shipped"}'` ([cloud run](docs/knowledge-cloud-run.md#operating-it)). Both write through the projection lease.

## Board conventions (Kanbus)

`kbs` (Rust) is the board CLI; `kanbus` (Python) is equivalent but slower. Never read or edit `project/` directly, and never `cat` or `jq` issue JSON ([CONTRIBUTING_AGENT.md](CONTRIBUTING_AGENT.md) has the full workflow).

- Run every board command as `KANBUS_REALTIME_BROKER=off kbs ...`. It turns the realtime broker off, which agent sessions do not need.
- Statuses: `open` to `in_progress` to `closed`. A move from `open` to `blocked` is not allowed: go through `in_progress` first, then block.
- `kbs update` does not take `--agent-*` provenance flags on every installed version; if it rejects them, drop them. On `kbs create`, pass `--no-agent-provenance` to silence the provenance warning.
- Hierarchy: initiative, epic, task, sub-task; bug, story and chore hang under any of them. Read ids from the `kbs` output (a create prints the new id; `kbs show <id>` prints the parent).
- A board-only change is a commit straight to `develop` (see Git workflow); a change that also touches code goes in its PR. Record the branch, PR link and verification on the issue before closing it.
- A person's review is never a Kanbus status: use review requests ([docs](docs/review-requests.md)). (The Story board's `review` stage is a different thing: a stage the Story checklist gates, [AGENTS.md hard rules](#hard-rules).)
- Ryan's board names: the **newsroom board** or **Papyrus board** means the Anth.us publication board (Kanbus key `ANTH`, repository `AnthusAI/anthus-semantic-knowledge-base`, checked out at `~/Projects/anthus-semantic-knowledge-base`); the **product board** or **PPY board** is this repository's. `pods/anthus-blog` is a submodule of that repository, live only after `git submodule update --init`; if `kbs list` there shows no stories you are in the stale empty template.

## Rules, each with its enforcement (layout, content, newsroom, CLI)

"Unenforced" means no test, lint or CI check fails when the rule is broken; review is the only guard. Full text: [docs/agent-rules-detail.md](docs/agent-rules-detail.md).

### Layout

| Rule | Enforced by |
| --- | --- |
| The solver decides geometry before render; React never measures the DOM to decide layout, and text lines come from Pretext, not CSS line clamps. | `features/newspaper-layout.feature` (geometry via `window.__PAPYRUS_LAYOUT__`); no-clamp is unenforced. |
| Every measured line is all-or-nothing vertically (`paintHeight`, not just `lineHeight`). | `features/newspaper-layout.feature` and `features/blog-rhythm.feature` (cropped-line steps in `features/step_definitions/layout.steps.js`). |
| Continuations are planned in `Edition.layoutPlan`; labels read `SEE READING ON A3` / `READING FROM A1` (`MORE` / bare `FROM A1` without a `shortSlug`). | `npm run test:newspaper-layout-cursor-continuity`, `features/newspaper-layout.feature`. |
| Exact cursor handoff: never duplicate or skip article text between blocks or pages. | `scripts/test-newspaper-layout-cursor-continuity.ts` (`npm run test:newspaper-layout-cursor-continuity`). |
| The layout plan is validated with Zod at the content boundary; no solved geometry or cursors are stored in it; no compatibility layer for old plan shapes. | `lib/layout-plan.ts` validation at load; "no stored geometry" and "no old shapes" unenforced. |
| `headlineScale` is one of `banner`, `feature`, `standard`, `rail`, `brief`, set in the plan, never patched in CSS. | Zod schema in `lib/layout-plan.ts`; CSS patching unenforced. |
| Keep the one-page React flipper: no Turn.js, jQuery or DOM-mutating layout loops. | Unenforced. |
| Use newspaper vocabulary with users and agents (`feature headline`, `rail headline`, `articleFrame composition`, `local grid`, `media inset`, `planned continuation`, `solver-owned furniture`). | Unenforced. |
| Furniture (images, pull quotes) is solver geometry before text is measured, never invented by CSS. | `features/newspaper-layout.feature` (furniture and blank-column scenarios). |

Module boundaries and solver flow: [docs/solver-and-data-contracts.md](docs/solver-and-data-contracts.md). Layout design rules: [docs/layout-system.md](docs/layout-system.md).

### Content and cloud

| Rule | Enforced by |
| --- | --- |
| Cloud content stays behind `ContentRepository`; Amplify, GraphQL and Storage types never reach `lib/newspaper-layout.ts`. | `npm run check:reader-route-content-source` (routes only); the solver import boundary is unenforced. |
| No local Markdown content store (`content/articles/`). Edition content comes from GraphQL; `?scenario=<id>` fixtures are for tests only. | `npm run test:content-source` (reader reads published models only), `npm run check:reader-route-content-source`. The `content/articles/` ban itself is unenforced. |
| Keep the S3 bucket private. Reader media uses Storage access rules and signed URLs. | `npm run test:guest-read-auth`, `npm run test:identity-pool-model-access`. |
| GraphQL auth: configured editorial CLI sessions use normal Google/Cognito user-pool auth via `papyrus login`, with renewable secrets in the platform secure store (macOS Keychain, Linux Secret Service/kernel keyring/memory agent, Windows Credential Manager) through the shared `cli-login` library. The signed-in lane is the default. Every feature works from both the CLI and the hosted MCP server, and none needs an AWS login (Ryan's rule): a new command is declared once, in one file in `src/papyrus_content/parity/`, and is on both surfaces; `local`, `machine` and `break-glass` are the only lasting exceptions, and each needs a ledger entry (a category, a written reason and a board item) in that work item's file in `src/papyrus_content/data/cli_only/`, which `cli_only_commands_test.py` checks. A command that exists only on the command line, or needs AWS credentials (`papyrus --auth iam` or `PAPYRUS_GRAPHQL_AUTH=iam`), without such an entry fails that test. Moving a verb is adding one file in `src/papyrus_content/parity/` plus removing its ledger entry; group branches never touch `command_registry.py`, `registry_automation.py`, `command_runner.py`, `hosted_commands.py`, `grammar/*.py`, the generated command docs or the chapter pages, and `scripts/parity_integrate.py` does the shared bookkeeping when branches are integrated ([the parity brief](docs/agent-briefs.md#parity-brief-moving-a-verb)). Workers and CI steps name the IAM lane in their own definitions; Lambdas keep their managed IAM roles. With no session and no lane named a command refuses (PPY-5f119a). Never fall back from a missing or failed user session to IAM or use guest/API-key authoring. | `features_backend/cli/cli-user-auth.feature`, `features_backend/cli/cli-signed-in-default.feature`, `test_cli_user_auth.py`, and `refuse_guest_auth`; provider/client setup and live permission parity require review. See `docs/cli-login.md`. |
| Schema drift is fixed by deploying, never by shims: no runtime introspection, reduced-field fallbacks or dual-shape normalizers. A new data or schema field reaches every site one release before any code reads or writes it, and a client pointed at an older site refuses in plain words (Ryan, 2026-12-26). | `npm run test:schema-parity` covers `schema.ts` vs `resource.ts`; `features_backend/platform/no-fallbacks-older-site.feature` covers the Python client; other shims are unenforced. See [docs/schema-and-api-alignment.md](docs/schema-and-api-alignment.md). |
| No backward-compatibility fallbacks for old schema, GraphQL, content, plan or CLI shapes unless the user asks. Clean breaks. | Partly enforced for CLI command names: `test_the_grammar_keeps_no_table_of_removed_names` in `src/papyrus_content/command_registry_test.py` fails when the grammar keeps a table of removed names. Other shapes are unenforced. |
| Published editions set `status`, `editionDate` and `publishedAt`; archive listing depends on `publishedAt`. | Unenforced. Check `curl "$PAPYRUS_BASE_URL/api/archive/editions?limit=1"`; see [docs/production-content-operations.md](docs/production-content-operations.md). |
| BDD fixtures never go in production content records. | Unenforced. |
| `.env*` stays ignored; `.env.example` is the committed template. New required settings go in `.env.example`. | `.gitignore` (`.env*`); `.env.example` completeness is unenforced. |
| Python-first backend: new utilities, CLIs, automation and backend tests are Python. JS/TS is for the frontend and its harnesses. | `npm run check:backend-node-policy`. |

### URLs people see

| Rule | Enforced by |
| --- | --- |
| People never land on, and are never sent to, an `/api/...` URL (Ryan). `/api/*` is only for machine endpoints: form POST targets, RFC 8058 List-Unsubscribe-Post, and JSON. Every page a person opens is a clean page of the site; a route a browser can reach answers with a redirect to one, and email links are clean URLs. | `scripts/test-newsletter-api.ts` and `scripts/test-newsletter-pages-browser.ts` (every redirect and every final URL), `scripts/test-prospectus-sign-in-routes.ts`; other routes unenforced. See [docs/newsletter.md](docs/newsletter.md). |

### Deploys and AWS

- Read `AGENTS.local.md` before any AWS, Amplify, sandbox or deploy command. Unenforced.
- Production deploys go through the DevOps pipeline from `main` (a release); `develop` builds nothing in Amplify. Never run `ampx pipeline-deploy` or other production `ampx` deploys from a local agent unless the user names that exact override. Use `ampx` locally for sandbox only. Unenforced.
- Root `amplify.yml` is SSR (`WEB_COMPUTE`) for p.apyr.us only; Markus sites follow [docs/site-hosting.md](docs/site-hosting.md). Unenforced.
- Production content refreshes are targeted GraphQL upserts after a reviewed diff. No sandbox seed or bulk reset against production (no command deletes all CMS records). Unenforced. See [docs/production-content-operations.md](docs/production-content-operations.md).

### Newsroom

| Rule | Enforced by |
| --- | --- |
| One content item, one lifecycle: `Item.stage` carries `idea`, `reporting`, `review`, `published`, `held`, `spiked` (reporting is story development, and review is gated by the checklist: every development step closed; the retired `research`, `report` and `editor_select` are read as `reporting`; `assignment`, `copywriting`, `illustration` and `typesetting` are removed, no aliases, and `papyrus system content migrate-board-stages` moves the Stories still on them; source of truth `CONTENT_ITEM_STAGES` in `src/papyrus_content/content_item_lifecycle.py`). Steps per stage: [story procedure](docs/story-procedure.md); illustration and typesetting (development steps): [docs/story-illustration-typesetting.md](docs/story-illustration-typesetting.md). No Story-to-Article hierarchy. Research, reporting and copywriting Assignments carry the item's `itemLineageId`. | `procedures/newsroom/tests/test_content_item_lifecycle.py`; [docs/content-item-lifecycle.md](docs/content-item-lifecycle.md). |
| Assignments are private `Assignment` records, never `Item` rows. Lifecycle changes append `AssignmentEvent` rows. | `npm run test:identity-pool-model-access` keeps `Assignment` and `MessageThread` off the identity pool; `features_backend/stories/assignment-management.feature` covers create, list and update. `AssignmentEvent` audit rows are unenforced. |
| **Messages come only from people** (Ryan, 2026-10-29; epic PPY-781d26). Nothing creates a `Message` automatically: not votes, monitor deliveries, reports, ontology runs, story-stage moves, form triage or agent Reference notes. A machine result lives on the record it is about (a `Reference` field, a `ModelAttachment`, `Item.metadata.stageMoves`) or is printed, and never gets a replacement log model. Stage 1 (PPY-cd2940) stopped those writers and moved their readers (votes are `curation*` fields on the `Reference`; see [reference curation pipeline](docs/reference-curation-pipeline.md#a-vote-is-recorded-on-the-reference)); the remaining machine Messages are the packets below, the console chat, the forum posts and the console web-context turns (stage 2, PPY-59edce), and the existing machine Messages are deleted in stage 3 (PPY-30eb69). | `features_backend/stories/messages-only-from-people-writers.feature`. Stage-2 writers are unenforced. |
| Research and reporting produce private `Message` packets with `ModelAttachment` payloads, linked `Assignment --produces--> Message`. Only copywriting creates reader-facing draft copy. (Stays until stage 2 of the rule above.) | Unenforced. `features_backend/monitoring/research-reporting-context.feature` covers orientation traces only. |
| Reporting review (`select`, `merge`, `brief`, `hold`, `kill`) never creates `EditionItem`; edition placement is a later layout step. | `features/newspaper-layout.feature` ("reviews reporting packets without publishing placement"). |
| A story based on a Reference is linked to it (`uses_evidence`, role `based_on`, by lineage ids) and has its own text: never seeded from the Reference's captured text (the copy guard refuses 12+ shared words); only a post's image may be seeded from the preview, except that the editor's one-tap Create Story (PPY-3c11bd) starts the body from the Reference's generated summary plus the source link and seeds the preview image for any story type, remote and credited, with a rights note in the editor. Every creation path goes through `create_story_from_references`. | `features_backend/stories/story-from-reference.feature`, `features_backend/references/create-story-from-reference.feature`, `features/newsroom-create-story.feature`, `features/newsroom-story-references.feature`, `procedures/newsroom/tests/test_story_from_reference.py`. See [Stories based on a Reference](docs/reference-curation-pipeline.md#6a-stories-based-on-a-reference-core-rules). |
| Only current accepted `Reference` rows feed evidence sets, analysis, publication memory, context packs and edition planning. Packet `proposedReferences` are prospects until intake registers them. | `is_evidence_eligible_reference` in `src/papyrus_newsroom/reference_policy.py` is the single gate where callers use it; coverage of every consumer is unenforced. See `src/papyrus_content/data/skills/reference-intake/SKILL.md`. |
| Corpus contents stay in Biblicus and S3. GraphQL holds steering state, strict `Reference` metadata and `item_id` references only. | Unenforced. |
| Doctrine, not code, carries subject assumptions. No corpus name, classifier id or category in `/newsroom`, the content CLI, GraphQL models or layout code. | Unenforced. Known violations are tracked under epic PPY-36270a. |
| Rejected steering proposals are exported (`export-steering-feedback`) before each new proposal cycle. | Unenforced. See [docs/category-steering-runbook.md](docs/category-steering-runbook.md). |
| New `SemanticRelation` writes set `relationTypeId`, `relationTypeKey` and `relationDomain`. | Unenforced. |
| Cyclotron config refuses invalid blocks and never takes provider keys from config. | `features_backend/monitoring/cyclotron-relevance-config.feature`. |

Workflows for agents live in the packaged skills (`src/papyrus_content/data/skills/`): `edition-planning`, `newsroom-story-cycle`, `newsroom-research-workflow`, `researcher-doctrine`, `reference-intake`, `category-steering`, `knowledge-query`, and the others in the Skills section below; `publication-bootstrap` is the repository's own skill in `.agents/skills/`. Newsroom work is styled as a newspaper section, not an app dashboard; steering is passive and optional.

### Operator CLI

| Rule | Enforced by |
| --- | --- |
| One `papyrus` command; local pod and cloud accept the same argv and return the same output shape. Backend is config or `--backend`, not a second command tree. | `features_backend/cli/operator-cli.feature` (`npm run test:bdd:operator-cli`). |
| No traceback on expected failures; operator errors exit 2; the shell environment wins over `.env`. | `features_backend/cli/operator-cli.feature`, `procedures/newsroom/tests/test_operator_errors.py`. |
| `kbs` owns the board; `papyrus` owns newsroom objects. Do not merge them. | `features_backend/cli/operator-cli.feature` (help text). |
| A pod (a folder of Markdown notes, `papyrus pods create\|generate-ids\|check\|build\|load`) takes its identity from the note's explicit `id`, never from a file name or path; `pods check` only reads, needs no sign-in and no site, and nothing in a pod publishes (a pod with no site, no `web/projection.json`, is private: `pods build` refuses it). `pods load` (`src/papyrus/pod/load.py`) loads Article, Post and Page notes as private Stories at their stage, never publishes, writes one version per changed note with the commit recorded (`metadata.pod`), leaves a Story a person changed in the newsroom alone, refuses a rating of 5 and lists the note as a five-star candidate; review stamps and ratings load as claims (`papyrus_content/pod_claims.py`) that no gate, step, `publishRequiresRating` or five-star rule reads. `src/papyrus/pod/` is not `operator/pod_references.py`, the Kanbus-based register behind `--backend local`. | `features_backend/pods/pod-check.feature`, `pod-context.feature`, `pod-init-and-id.feature`, `pod-load-lossless.feature`, `pod-load-claims.feature`, `pod-load-five-star.feature`, `pod-load-private.feature` (fixture `features_backend/fixtures/pod`). |

Details: [docs/operator-cli.md](docs/operator-cli.md).

## Ownership and coordination

Roles as of 2026-10-23. Ryan decides priorities; when unsure who owns a thing, ask in the session that started it rather than guessing.

- **Engine (this repository)**: the Papyrus implementation sessions. Releases are cut here; site sessions consume them by pin.
- **Site repositories**: each site has its own implementation session (for example the Shipped session owns shipped.anth.us and `AnthusAI/Shipped-web`). Do not change a site repository from an engine task except for an agreed pin bump.
- **Shared infrastructure**: `papyrus-monitoring` (collectors, router, its AppSync grants), `papyrus-procedure-runner`, the knowledge run and projection lease table, the edge stacks and the newsletter sending stacks serve several sites. Tell Ryan and the session that last changed the stack before the release that carries a change to it (`papyrus-monitoring` and the operator sending stack deploy from that release; the others before a change set is executed), and never run two deploys of one stack at once.
- **Prospectus**: tell the Prospectus session before merging to Prospectus `main`; deploys must not overlap. Anth.us is never touched without explicit instruction.
- **Cyclotron**: the shared relevance Cyclotron belongs to the Cyclotron sessions. Adding a publication output or binding is a request to them.
- **Spend**: use the models a task names; do not start paid or model-calling runs that were not requested.

## Current state (2026-12-10)

Read from the git tags and the Kanbus board (`KANBUS_REALTIME_BROKER=off kbs list --status in_progress`); the board is the source of truth.

- **Latest release**: v6.1.2. Everything merged to `develop` before it ships in it.
- **In progress on the board**: the unified CLI and MCP grammar (PPY-6326a5; PPY-94766f closes the registry-as-single-source audit gaps), stable Story addresses by id (PPY-8b3eb5, PPY-461dbb; the id route is in the viewer function, PPY-65889a), prominence on index pages (PPY-3c4b68), scheduled publishing and X announcements and threads (PPY-09ee86), the newsroom write hold (PPY-5dc555), story spimes (PPY-da2ad8), the multi-tenant Papyrus service (PPY-25ffa3), always-on agents (PPY-a3fceb) and the time from a merged fix to live on Machines on Machines (PPY-ca5d85).
- **Closed since 2026-10-23**: the idea pipeline beyond v0 (PPY-8ffc18), outbound newsletters (PPY-31455f), publication-agnostic monitoring (PPY-2d77c8), review of automation outputs by default (PPY-2b4bda), review requests and the Notification Center (PPY-ab6a50, PPY-1cd261), the standard front end initiative (PPY-bcfd2d) and one content item, one lifecycle (PPY-ad3da5).
- **Still open**: votes and flags checking that their subject exists (PPY-d9e384); Data Parade binding into the shared Cyclotron (PPY-cad5f6, blocked).
- **Monitors**: their schedules are the stack's `ScheduleState` setting; the set rate is twice a day, at 3 AM and 3 PM Eastern ([sources and monitoring](docs/sources-and-monitoring.md#the-schedule-setting)).
- **Old words**: a removed command word still answers with a one-line hint to its new words (the `Former` table in `command_registry.py`); Ryan's rule of 2026-12-09 is a hard break with no hints, tracked as PPY-8e3e05, so do not rely on the hints and do not add any.

Epics and ids: PPY-9ff95b (automation), PPY-991a32 (Shipped engine support), PPY-bcfd2d (standard front end), PPY-1f1489 (four-site alignment), PPY-ad3da5 (one content item, one lifecycle).

## Where things live

- Documentation: [docs/README.md](docs/README.md), grouped by task.
- The board: Kanbus project `PPY` (`KANBUS_REALTIME_BROKER=off kbs list`); the wiki under `project/wiki/` is the only part of `project/` you may edit directly.
- Skills: each skill exists once, in the package at `src/papyrus_content/data/skills/<name>/SKILL.md`, and `papyrus skills list` and `papyrus skills show NAME` print them. Its front matter says who it is for in `metadata.audience` and, optionally, when an answer should name it in `metadata.summary` and `metadata.when` (skill hints, [agent guidance](docs/agent-guidance.md#skill-hints)): `editor` (an editor's agent loads it over the `papyrus` tool or the command line; the tool lists only these, and they teach only editorial-lane commands), or `agent` (a procedure agent loads it; never served to a connector). `.agents/skills/<name>` is a link into the package folder for each editor skill, and the repository's own skills (`layouts`, `vertical-rhythm`, `publication-bootstrap`) are real folders there. There is no top-level `skills/` folder, and no skill exists twice (`features_backend/mcp/skills-one-source.feature`). An editor skill or a guide that names a command the hosted tools do not run says so with the words "(command line only)"; `src/papyrus_content/guidance_checks.py` fails the build otherwise ([agent guidance](docs/agent-guidance.md)). `skill_directory(name)` in `src/papyrus_content/skills.py` is the folder of one skill, for the code that loads skills for procedure agents.

## Verification

Before opening a PR run what the change touches: `npm run lint`, `npm run typecheck`, `npm run build`, `npm run test:bdd`, `npm run test:bdd:backend`, `npm run test:bdd:operator-cli`, and the relevant `npm run test:*` scripts. Amplify, archive and browser smoke checks: [docs/verification.md](docs/verification.md). CI runs `.github/workflows/tests.yml` (not every local script is wired in). Use the dev server on port 3001 if the user is running it, and do not restart it.

### Run the whole CI suite locally before pushing (`scripts/ci-local`, PPY-a429d2)

`scripts/ci-local` runs the groups of `.github/workflows/tests.yml` on this Mac, all at once, with CI's commands, ignores and test files: `python-unit` (pytest `-n`, CI's ignores, the MCP step), `python-behave` (`infra/pipeline/behave_side_by_side.py`, one process per worker), `python-checks`, `ts-check` (typecheck, lint, tenant key inventory, app-shell build, cfn-lint; its two long CDK synths run as `ts-policy` and `ts-boundary`), `ts-build`, `ts-misc` and `ts-test` (`node --test`, all three shards' files). Before any group runs it compares the shared virtualenv with `poetry.lock` (every locked package in the groups and extras CI installs) and `node_modules` with `package-lock.json` (top-level packages, root and `infra/amplify-app-shell`); on any mismatch it prints each package with its installed and locked version plus the sync command and exits non-zero without running a group (`--doctor` makes the same check). It also stops when Node is older than 22.24.0 or a console script of the virtualenv has no interpreter. `scripts/ci-local --sync` runs the sync first: `poetry install --sync --no-root` with CI's extras (`newsroom markus priming`, `--with cyclotron`), the package itself from the main checkout (`poetry install --only-root`), then `npm ci` where node is out of step, and repairs console scripts whose interpreter is gone; it changes the shared virtualenv, so use it when no other agent is mid-run (`infra/pipeline/ci_lock_check.py`, `features/ci-lock-check.feature`). It uses the shared Poetry virtualenv, clones `node_modules` (APFS copy-on-write, no extra disk) from the main checkout when the worktree has none, and installs nothing unless `--sync` is given. It prints one summary (each group's result and time, total wall clock, peak load), keeps one log per group in a temp directory it names, and exits non-zero if any group failed. Run it before every push; `--only python-unit,ts-test` runs some groups, `--workers python-unit=4` and `--list` tune and show worker counts.

Timing (2026-12-11, 10 cores, with other sessions already loading the Mac to 16-42): 1250-2050 s wall clock for the full run, against 8 min idle and 18 min median on hosted CI. The long poles are `ts-policy` (the execution policy inventory, sixteen sequential CDK synths: 700 s alone, 1000-1300 s in a full run) and `ts-test` (1250 s at 3 workers); everything else finishes inside 8 min. Other sessions' work counts against the same cores, so the numbers move with them. Not covered: the `reuse` job (it only skips work on GitHub) and Playwright's browser download (run `npx playwright install chromium` once). A `node_modules` symlink (`CI_LOCAL_NODE_MODULES=link`) makes seven CDK synth tests fail with `PathNotUnderRoot`, which is why the default is a clone.

`scripts/ci-local --report FILE` also writes the run as JSON and refuses a worktree with uncommitted changes, so a result describes exactly the committed tree. Merges are gated by the commit statuses `ts` and `python`, computed on our own hardware by `scripts/ci-worker` on the machines in use for coding (PPY-ee027b), one pull request at a time on each machine and never the same one on two (a lease for each pull request, PPY-75386a); a run that stalls or passes 90 minutes is ended and posted as failure with the reason (PPY-d7531a); the hosted `tests.yml` is `workflow_dispatch` only, must not be re-enabled, and reports `ts (hosted)` and `python (hosted)`. Agents push or run `scripts/ci-queue enqueue <pr>` and never run the full suite themselves (parallel runs caused the 99-minute timeouts; a cheap subset such as `scripts/ci-local --only python-checks` is fine), and never post `ts` or `python` by hand. `scripts/ci-queue status` shows what is running and the queue. When a status is missing or the machine is down, follow [docs/ci-local-gate.md](docs/ci-local-gate.md), which also covers dedicated mode for the M1 when it is reserved for CI, worker startup, sleep behaviour, break-glass and fork rules.

Everything else is in [docs/README.md](docs/README.md). Kanbus mechanics are in [CONTRIBUTING_AGENT.md](CONTRIBUTING_AGENT.md).
