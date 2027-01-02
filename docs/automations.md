# Automations

Specifications: [the agents chapter](../features_backend/agents/README.md) lists the features that prove what this page describes, in reading order.

> **Automations** are the records that start procedures. The story-stage kind is called **Stage Bots**: a bot acts when a story enters a stage, and the engine moves the story on. See [feature-names.md](feature-names.md#stage-bots). Distinctive Mark (<https://distinctive-mark.com>) runs the example chain.

An automation is a named record in a site's own backend that says "when this happens, run that procedure with
this input". It is the background-automation epic (PPY-9ff95b). The smallest useful version wraps what already
runs: Distinctive Mark's TTAB monitor starts its ruling-analysis procedure for each new decision. The record
describes that, links to it, controls it, costs it and shows what it did.

## What is live and what is not

| Part | Today |
|---|---|
| `monitor` triggers | Live, because the monitoring router already runs them. The router's `procedureTriggers` entry still says what starts and with what input; the record mirrors it and now governs it (below). |
| `event` trigger "story enters a stage" | **Live from the command line and the runner** (below, "Story-state triggers"). |
| `schedule` trigger | **Live** (below, "The schedule trigger"). The time and zone come from the agent's registered definition; the record names the router publication that gives each tick the site's endpoint, model key and policy location (`config.monitorId` and `config.publicationId`, both or neither, set with `papyrus procedures update-automation`). A site-wide agent such as hygiene needs no monitor: with neither set, its tick takes the site's publication id, endpoint, tenant and bucket (and the model key name, when set) from the deploy that runs `sync-schedules` (`PAPYRUS_GRAPHQL_ENDPOINT`, `PAPYRUS_TENANT_ID`, the storage bucket in `amplify_outputs.json`, `PAPYRUS_OPENAI_KEY_PARAMETER`); a router publication that lacks the tenant or bucket gets them from the deploy too. The console and the command line show the time and zone in words, not "not yet supported". Its input is static. |
| `manual` trigger, other `event` kinds | Stored, and shown as "not yet supported". Nothing in this record starts them; their run history (the runs that name the agent) still shows, below. |
| `enabled` (agents the change feeds wake) | **A disabled agent gets no wake at all.** The Item and other change feeds read the agent's Automation record by id (held 60 seconds) before putting a wake on the queue, so a disabled agent records no run of "nothing to do: disabled" for every change. The runner still refuses a disabled agent, so a stale answer costs one such run record and nothing more. A record that cannot be read is logged (`papyrus_agent_enabled_unreadable`) and the wake is sent, so a failing read never holds up the site's feed; the runner decides. Spec: `features_backend/agents/item-change-feed.feature`. |
| `enabled` | **Real for monitor automations.** The router reads the record before each start. A disabled automation starts nothing, and the trigger row says `skipped` with the reason "automation disabled". |
| `limits.timeoutSeconds` | **Enforced.** It goes to the runner with the request and becomes the procedure's deadline, capped at 840 s (the runner Lambda's 15 minutes less its recording margin). |
| `limits.maxConcurrent` | **Optional; unset means no limit, as before.** When set, a new start at the limit is **deferred**, not dropped: the trigger row says `deferred` with the reason ("deferred: concurrency limit: 1 running, at most 1 at a time") and the router starts it on a later run when there is room. |
| `limits.budgetUsdPerRun` | **Retired** (PPY-eef85d). An agent's budget per run is the owner's, in the agent policy (`agents.<responsibility>.budgetUsdPerRun`, set with `papyrus procedures set-budget --agent R --per-run USD`). A run over it, or far above the agent's own cost history, raises one review flag and is never stopped (`docs/procedure-runner.md`). The record refuses the field and `--budget-usd`; a stored copy is ignored. |
| Cost per run | **Recorded** (below). |
| Run now | **Live** for monitor automations and for schedule automations that name a router publication, from the command line and the console. |

The monitoring router, the procedure runner and the registered procedure still own the starting. The router's
`CONFIG#router` entry stays the source of truth for what starts; the record is read for whether it may and with
what limits.

### When the router cannot find or read the record

A start the router cannot attribute to a record starts nothing, so a missing, unreadable or mismatched record is seen and never silently runs ungoverned:

* There is no record for the trigger (no monitor automation with this monitor, publication and procedure), or the
  record's trigger or fields cannot be read: the item is recorded as deferred ("no automation record governs the trigger"), one flag per
  monitor and publication names it (`papyrus procedures create-automation` adds the record), and the item starts by itself, once, as soon as a record governs.
* The call to read the records fails (the router's role may not read them yet, a timeout, a network error): the
  items wait the same way, with the flag about reading.
* Counting the runs in flight fails: the router starts nothing.

Two records for the same trigger: the one with the lowest id governs.

The router's rule above only decides whether the router *sends* the request. The procedure runner then reads the site's agent policy
before it starts the run ([procedure runner](procedure-runner.md)), and starts nothing for an automation that has not been adopted
or whose responsibility is `off` or paused. See "Adopting an automation" below.

### How a run counts as "running" for `maxConcurrent`

A run counts while its row says `starting`, `started` or `running` and it began less than its timeout plus two
minutes ago. The rows are the `TRIGGER#` rows of the procedure and the `MANUAL#` rows (Run now) of the automation, so
a run started by hand counts against the limit too. The runner moves a row to `running` and writes its `runId` as soon as the run exists, and to
`completed`, `failed` or `notRunnable` when it ends. A run whose outcome was never recorded (a crash)
stops counting after its timeout plus the grace, so it cannot block the automation for ever.
After its timeout, the grace and the wake queue's settling delivery (960 s more: the queue hides a message for the runner's whole length before
it delivers it a second time to settle a run that died) such a run has no wake left, so it is closed, not only uncounted (PPY-c2763e): at the start
of its next live run the router sends the runner one wake of the same key marked `settle: expired`, records `settleRequestedAt` on the row (and asks
again only after another full window), and the runner records the run `failed`, outcome `unknown`, reason `expired`, through the normal record path,
runs nothing, and writes the trigger row. A run that already has an outcome is left as it is and its outcome goes to the row. This holds for every row that
started a run, whoever started it (PPY-e9f21f): a monitor's trigger row, a run started by hand (`MANUAL#`) and a Stage Bot's claim (`STAGE#`); the last two
are closed with the wake key they were started with. Spec: `features_backend/agents/run-expiry.feature`.

**A run with no row in the monitor's partition is closed by the runner (PPY-e9f21f, option A).** A schedule's tick and an agent definition's change wake
leave no row for the router to read. So each wake the runner starts first reads the ProcedureRun status index (`listProcedureRunsByStatusAndRequestedAt`,
status `started`, oldest first) for runs requested before the expiry cutoff, and records each `failed`, outcome `unknown`, reason `expired`
(`run_settle.settle_expired`, `run_sweep.py`). The cutoff is the router's rule with the longest timeout a run can have (840 s, the grace and the
settling delivery), because the run record does not keep its own timeout: a run inside it is never touched, a run with an outcome is left as it is, and a run
waiting for the budget is `waiting`, not `started`. The read is one key-condition query, never a scan, and bounded to 5 runs per wake; a backlog is worked off
on the following wakes. A failure to read or close never fails the wake. The cost: it runs only when some wake starts, so a quiet site shows a dead run as
`started` until its next wake. Exact-time failure on quiet sites would need one scheduled timer per run (option B, a stack change); it is not built. Spec:
`features_backend/agents/run-sweep.feature`.

**The trigger row names its run as soon as the run record exists (PPY-789531).** The record's id comes from the wake key, so the runner writes `runId` on the
trigger row right after the record is made and changes nothing else on the row. The row moves to `running` (with `runStartedAt`) only after the policy gate
lets the run begin. A run that dies in between leaves a row that still names its record, so the Automation page lists the run under the automation and not
under `Started outside this automation`. Spec: `features_backend/agents/trigger-row-names-run.feature`.

How a deferred item is retried:

* **When a slot frees.** When a run that started ends (it loaded its procedure, whatever came of it), or a dead run is closed as `expired`, the runner
  starts the oldest deferred row of the same trigger through the same gate (the automation read by its id, the trigger and Run now rows counted),
  claiming the row with a condition (still `deferred`) so the router's sweep and the runner never start it twice. One row per freed slot. A wake the
  policy skipped or refused frees nothing: the next item would meet the same answer, so it waits for the router's sweep.

* The row keeps the request the item was deferred with (the resolved input). At the start of every live router run,
  before it looks at new items, the router looks for `deferred` rows of each procedure trigger, oldest first. For each it
  asks the same question as a new start (is the automation still enabled, and is there room?). If there is room it starts
  the item and the row moves to `starting`, then `started` (with `retriedAt`), and the runner takes it from there. If the
  automation is full, the rest keep waiting. If the automation was disabled meanwhile the row becomes `skipped`. If the
  record has gone, the item starts as before. A retry that fails to start is recorded `startFailed`.
* **Records that cannot be read start nothing.** The router reads the site's Automation records up to three times, a short while apart. If none of the tries
  reads them (a permission, a timeout, a failure while counting the runs in flight), the item is recorded `deferred` with the reason "the site's automations
  could not be read", keeps its request, and the router raises one flag per site and monitor (`rr-router-automations-unreadable-<monitor>-<publication>-<day>`,
  raised by `router:<monitor>`). The same retry that starts items waiting for room starts these, each once, as soon as the records can be read; the flag is
  withdrawn then. A trigger no record governs waits the same way, with its own flag ("has no automation record for a trigger"). Spec: `features_backend/agents/automation-limits-and-run-now.feature`.
* Every retry builds the item's wake key from the row (the automation, or the procedure when none governed it; the
  Reference id; a new Reference), the form the first start used, and ignores any key stored on the row. A row deferred
  before wake keys existed therefore starts like any other, and a retry is the same wake as the first attempt, so it
  can never start a second run. A row without the data for a key (no Reference id) is recorded `startFailed` with the
  reason and counted in `procedureStartFailed`; it is not guessed at. Before and after a release, read the count of
  `deferred`, `starting` and `startFailed` trigger rows per site.
* Every retry takes where the site is from the router's publication **as it is when the item starts**, never from the row: the site's backend address,
  its model key parameter, its tenant and its bucket (the agent policy's location). A row can wait for days, and the router config can be fixed while it
  waits; the retry then starts under the fixed config, not the one the row was deferred under. The runner reads the router's config row for this when a freed
  slot starts the next item; a publication the router no longer lists starts nothing and the row keeps waiting.
* **Closing a waiting item on purpose.** `papyrus procedures skip-trigger --monitor ID --source SOURCE_ID --reason WHY [--procedure KEY] [--dry-run]` (it writes unless `--dry-run`) closes one trigger row that is `deferred`, `notRunnable` or `startFailed` as `skipped`, with the reason, `skippedBy`, `skippedAt` and the declared provenance, so no sweep or freed slot starts it. A row that is starting, started, running or finished is refused. An editor or an admin runs it on their own sign-in, through the site's staff door, for the site's own publication; the door reads the table's name from the parameter the monitoring stack writes (`/papyrus/monitoring/table-name`), so a site sets nothing, and in an account with no such parameter the command answers that it is not available. The row records the person and the agent acting for them. A row that is not among the newest runs the site shows needs `--procedure`. With `--auth iam` it uses the monitoring table directly. Spec: `features_backend/agents/skip-trigger-row.feature` and `parity-b01-skip-catch-up.feature`.
* Retries happen as often as the router runs (every 15 minutes), one per free slot per run at most.
* Setting the limit: `papyrus procedures update-automation --id distinctive.ttab --max-concurrent 4`. Clear it with
  `--max-concurrent none`. A record created before this change was given `maxConcurrent: 1` by the old default; if you
  did not mean a limit, clear it.
* Run now never writes a row when it is refused at the limit; it tells the person at once.

## Story-state triggers

A bot acts when a story moves between stages (PPY-f0914799). Human input is never a stage: wherever a person is wanted, the
engine raises a [review request](review-requests.md). The code is `src/papyrus_content/story_triggers.py`; the behaviour is
specified in `features_backend/agents/story-state-triggers.feature`.

The example chain is `idea` then `distinctive.ruling.fact-check`, then `reporting`, then `distinctive.ruling.copy-edit`,
then `review`, where no bot waits (a move into `review` is refused while a development step is open: the Story stays and the engine raises a flag review request):

```bash
papyrus procedures create-automation --id distinctive.ruling.fact-check --title "Fact-check a ruling story" \
  --on-stage idea --next-stage reporting --monitor ttab --publication distinctive \
  --procedure distinctive.ruling.fact-check --input '{"tone":"plain"}' --max-hops 5
papyrus procedures create-automation --id distinctive.ruling.copy-edit --title "Copy-edit a ruling story" \
  --on-stage reporting --next-stage review --monitor ttab --publication distinctive \
  --procedure distinctive.ruling.copy-edit
```

A generic editor-review bot (`procedures/newsroom/editor_review.tac`) is meant for the `review` stage, after the development steps: it records a review on the version and holds or advances the story. See
[editor agents](editor-agents.md#editor-review-stage-bot-beta).

The stored record is an `event` automation, `trigger.config` = `{"event": "story.stage_entered", "onStage", "nextStage",
"monitorId", "publicationId"}`; `limits.maxHops` is the hop limit. `monitorId` names the monitoring-table partition that holds
the run rows, and `publicationId` the router publication that supplies the site's endpoint and model key (the same two things a
monitor automation names). No schema change: the three fields are read back as `onStage`, `nextStage` and `maxHops`.

**Contract with the procedure.**

* Input: the record's static `inputTemplate` (no placeholders) merged under `{story, version, versionNumber, stage, runKey,
  automationId, hop}`, which win. `version` is the id of the version that entered the stage; `hop` counts the bot runs on this
  story so far, including this one.
* Output: `{"version": <new version id>}`, optionally `{"hold": true, "reason": "..."}`.
* The engine, not the procedure, moves the stage. After a run that completed with a new version and no hold, the runner moves the
  story to `nextStage` as `automation:<id>` (the trail note and the move), labels the new version `metadata.botAction`, and delivers
  the next stage's triggers, which is how the chain continues. With no `nextStage` the story stays. If the story was moved by
  someone else while the bot ran, it is not moved again.
* The move is recorded twice. The trail gets a note (`Stage: a -> b (moved to b by automation:<id> (no changes))`, or
  `(new version vN)`), and the version keeps `metadata.stageMoves` (time, from, to, by, reason; the last 20), because the
  stage changes in place and would otherwise leave no actor or reason on the version. `papyrus stories show` lists them.
* A bot that finds nothing to change returns the version it received (`{"version": <entering version>, "hold": false}`). That is
  success: the story advances, the trail says "no changes", no version is labelled. Extra output keys (corrections, unverifiable,
  remaining_findings) are not interpreted and are stored with the run record, which keeps the whole output.
* A failed or timed-out run, a hold, or a run that returns no version leaves the story where it is and raises a **flag** review
  request carrying the error or the reason.

**When it fires.** A story enters a stage by `papyrus stories set-stage`, `stories save-revision --stage/--advance`, `stories create`
(the story has entered its stage), or the engine's own move. These deliver the stage's triggers after the change, best effort: a
missing monitoring table or AWS credentials prints `not delivered` and never undoes the change. A move made on the console board
writes the Item directly and fires nothing yet; run `papyrus stories fire-triggers --story <lineage>` (safe to repeat).

A procedure that creates or moves a story through a Tactus tool (`papyrus_create_story`, `papyrus_save_story_version`) fires nothing
at that moment. Instead the procedure runner, when any run completes and its output names a story (`{"story": "<lineage id>"}`),
delivers that story's current-stage triggers after recording the run (`story_triggers.deliver_after_run`). It is the same idempotent
delivery, so a story already delivered starts nothing twice; a stage-entry run's own story is left to the engine's advance; a
failed run or a delivery error is logged and never changes the recorded run.

**One run per story, stage and version.** The claim is a conditional put of `STAGE#<automation>#<story>#<stage>#<version>` in the
monitor's partition (`attribute_not_exists`); a second delivery finds it and starts nothing. The same row is the one the runner
updates with the run id and outcome. `enabled` and `maxConcurrent` apply as for any automation; a start at the limit is
reported `deferred` and starts when the triggers are delivered again.

**Hop limit.** `Item.metadata.botChain.hops` counts the bot runs started on the story; the default limit is 5, overridden by the
record's `maxHops`. At the limit nothing starts, the story stays where it is, and a **hard-gate** review request "bot hop limit
reached" is raised once. Raise `maxHops` on the automation to let the bots continue.

**Deployment needs.** `infra/procedures/papyrus-procedure-runner.yaml` now grants the runner's role what story-state triggers use:
`dynamodb:PutItem`, `GetItem` and `Query` on the monitoring table (leading keys `MONITOR#*`; the conditional put of the `STAGE#` claim,
the `startFailed` rewrite, the router-config read and the `STAGE#` prefix query; `UpdateItem` on the run rows was already there), and
`lambda:InvokeFunction` on `papyrus-procedure-runner` itself, to start the next stage. The existing `appsync:GraphQL` grant on every
Query and Mutation field of the Distinctive API already covers `listAutomations`, `getAutomation`, the Item fields, Messages and
review-request mutations; no other API is needed. What remains is the operator's: rebuild the image (the release (it builds the image from `infra/procedures/build_image.py`))
and update the `papyrus-procedure-runner` stack with the new `ImageUri` (see docs/procedure-runner.md, "Deploying").

**Not built yet:** the per-story budget cap from recorded cost (`botChain.costUsd` is reserved), a group lock, firing from the
console board, and a sweeper that retries `deferred` starts without a new delivery.

## Translating on publish

A site's translation procedure (`procedures/newsroom/story_localize.tac`) is started by an automation in two more ways: `papyrus stories localizations create ... --automation ID`
and, for a site that turned on `languages.auto`, by the site's dispatcher when a Story is published ([translating on publish](story-translation-procedure.md#translating-on-publish)).
Both use the same "Run now" code, so the automation's `enabled`, timeout and `maxConcurrent` apply; an automation at its limit leaves the request `wanted` and
the dispatcher starts it when a run ends. The procedure's inputs are snake_case, as every procedure input name must be (`^[a-z_][a-z0-9_]*$`).

## Cost

`procedure_runner_child` reports the model usage of each call (agent, model, prompt, completion and cached tokens)
with the procedure's result, even when the procedure fails part way. `run_procedure_request` prices those calls from
`src/papyrus_content/data/model_prices.json` and stores on the `ProcedureRun`:

* `usage`: `{calls, promptTokens, completionTokens, models, complete, unpricedModels, perCall}`; and
* `costUsd`: the estimate in dollars.

The price table is data. Add or correct a model by editing the file (input, output, cached input per million
tokens, and an optional above-a-threshold tier that bills the whole request at the higher rate). GPT-6 Luna is in it
($0.10 input, $0.50 output, $0.01 cached per million tokens; above 272,000 input tokens $0.20 and $0.75; source:
the LiteLLM price table, read 2026-10-11). It is an estimate, not a bill. A model missing from the table is named in
`unpricedModels` and left out of the total, so the estimate says it is partial; it is never counted as free. A run
that made no model call stores no usage and no cost. A run killed at its deadline stores no usage (the child could not
report it).

A site backend that predates the two new fields refuses them. The runner then records the run without them
(its outcome is never lost), and the history shows the cost as not recorded. Deploy the site backend before the
runner image to get costs.

`papyrus procedures runs list` prints each run's cost and flags `OVER BUDGET`; the console shows it beside each run. The last line
reads `$X total across N runs with a recorded cost (N of K listed runs; an estimate)`.

### Tools used

The runner also stores which tools the procedure called, by name and count (never arguments or results), as `usage.toolsUsed`
on the run, so an editor can check that a fact-check really read the opinion (`papyrus_fetch_pdf_text x2`). A run with tools
but no model call stores only `toolsUsed` (no cost). `automations runs` prints `tools: name xN, ...` or `tools: none recorded`
(a run from before this was recorded, or one that called no tool); the console shows the same line.

## Run now

Each Run now carries its own wake key, `<automation id>|manual|<request id>` with a fresh request id, so it never collides with a
scheduled or changed-record run of the same automation (`docs/procedure-runner.md`).

* Command line: `papyrus procedures run --id distinctive.ttab --input '{"proceeding":"97752244","opinion_url":"https://..."}'`
  (`--dry-run` checks everything and starts nothing; `--json`). It needs the same things `runs` needs (AWS
  credentials that can read the monitoring table through the SSM parameter) plus `dynamodb:PutItem` on it and
  `sqs:GetQueueUrl` and `sqs:SendMessage` on the site's wake queue, `papyrus-<site>-agent-wakes.fifo`.
* Console: a **Run now** button on the automation, for editors and admins. It does not start on the first click: a
  confirm step says what will run, that it calls a model and counts against the limit, and asks for the input of this
  run. The mutation is `runAutomation(automationId, input)`; it is served by the `papyrus-automation-view` function.

The input is the one you give. If you give none, the record's `inputTemplate` is used only when it names no item
placeholder; the TTAB template does (`{sourceIdPrefix}`, `{documentUrl}`), so for TTAB you give the input.

Run now is refused, with the reason and without a row, when the automation is not a monitor automation, is
disabled, has no router publication for this site, has no `openaiKeyParameter`, `tenantId` or `siteBucket` on that publication (the runner reads the site's agent policy from
the last two and refuses a wake that does not name them), or is at its `maxConcurrent`. Otherwise it:

1. puts one wake on the site's wake queue (the runner consumes it) with the automation's `procedureKey`, the input, the router
   publication's endpoint and key parameter, and `timeoutSeconds`. The wake key is `<automationId>|manual|<request id>` and the wake runs one at a time for the
   automation (`serialBy: agent`); if it cannot be put on the queue the person is told, in words, and nothing started;
2. the runner makes the run record, which names the automation and who asked.

No monitoring row is written. The history reads `TRIGGER#` rows (and any `MANUAL#<automationId>#` rows written before this change) and adds the runs the run
index lists for the automation that no row claims, so a manual run appears with its status, duration, story and cost, marked "Run now by <who>".

## Started outside this automation

The history also lists the procedure's newest 25 `ProcedureRun` records that no row of this automation links to
(for example a run made with `papyrus procedures run`), under "Started outside this automation", with who started
each one. It is a different list from the automation's own runs and is not counted in its limits. If it cannot be
read, the rest of the history still shows.

## The record

`Automation` (a model in every site's data API; editors read, create and update, admins also delete):

| Field | Meaning |
|---|---|
| `id` | Lowercase letters, digits, dots, dashes, underscores. Fixed once created. |
| `title`, `description` | What a person reads. |
| `enabled` | See above. |
| `trigger` | `{kind, config}`. For `monitor`: `{monitorId, publicationId}`, the monitor and the router publication it delivers to. |
| `procedureKey` | The registered procedure to run (`papyrus procedures register`). |
| `inputTemplate` | Procedure input as templates over the delivered item, with the placeholders in `docs/procedure-runner.md`. |
| `limits` | See above. Defaults: 840 s and no limit on how many at a time. |
| `createdBy`, `createdAt`, `updatedBy`, `updatedAt` | Who and when. |

## The router link

`show` and the Automation page compare the record with the router's own entry for the same publication and
procedure, and say one of: linked, differs (the input template is not the same), not linked (no trigger for
this procedure, the router does not deliver to the publication, or the monitor has no router configuration).
It reads and compares only. Fixing a difference means editing whichever side is wrong.

## Where the router config lives

Everything an automation needs from the router (the publication's `appsyncEndpoint`, and the `openaiKeyParameter` that names the
SSM parameter holding the site's model key) comes from the router publication the automation names. Run now, Stage Bots, translate on publish
(`papyrus stories localizations create --automation`) and a monitor's `procedureTriggers` all read it, and all refuse to start with "the router publication has no openaiKeyParameter"
when the entry lacks it. The router config is data in the monitoring table (the `CONFIG#router` item of the monitor; for an automation on
the default monitor, `hn`), changed with `papyrus monitors update` ([router config in the table](monitoring-cloud.md#router-config-in-the-table)).
To let a site's automations start: add `"openaiKeyParameter": "/amplify/shared/<amplifyAppId>/OPENAI_API_KEY"` to its publication entry, open a pull request, and merge; the release writes it.
A site's own checkout never writes it.

## Run history

A schedule, event or manual agent's history is one query of the run index `listProcedureRunsByAutomationAndRequestedAt`:
the `ProcedureRun` records whose `automationId` is the agent, newest first, up to the history's limit. An agent id is a slug each tenant
chooses, so on a shared stack the reader keeps only its tenant's runs. Its "Started outside this automation" list is the procedure's other
recent runs, leaving out every run that names the agent.

A monitor or stage agent's run joins two records:

* a row in the monitoring table (`MONITOR#<monitorId>`): a `TRIGGER#<publication>#<procedureKey>#<sourceId>` row (which
  item, when it started, how the start ended) or a `MANUAL#<automationId>#<timestamp>` row (a Run now: who, when). Their
  statuses are `starting`, `started`, `running`, `completed`, `failed`, `startFailed`, `notRunnable`, and for a start that
  never happened `skipped` (the automation is disabled) and `deferred` (at its limit, waiting for room), each with its `reason`; and
* the `ProcedureRun` in the site backend, linked by the row's `runId`: its status, start and finish (so the
  duration), error, output, usage and cost. The story the procedure created is the output's `story` (a story lineage
  id), with `version_id` and `title`.

Details worth knowing:

* The runner writes `runId` onto the row as soon as the run exists (status `running`) and its outcome when it ends.
  A run that has only just been started shows as "Started" with no run record yet.
* Items that already had a Reference are never started (`notTriggered`). They are counted, not listed. A `skipped` or
  `deferred` start is listed, with its reason.
* A story-stage automation lists the runs its stage entries started, from the `STAGE#<automationId>#...` claim rows (origin
  `stage`, shown as "story entered <stage>"). The row names the story, so a run whose record has not been written yet still
  shows its story.
* A run whose story no longer exists (no version of its lineage remains) shows "(story deleted)" instead of a link
  (`storyExists: false`).
* A row whose run record cannot be found, or read, says so on that row; the rest of the history still reads.
* A site's console reads only its own publication's rows: the router must list the automation's publication
  with this site's endpoint. The runner's stored request (endpoints, key parameter) is never returned.

## Command line

```bash
papyrus procedures list
papyrus procedures show --id distinctive.ttab
papyrus procedures runs list --id distinctive.ttab [--limit 20] [--json]
papyrus procedures run --id distinctive.ttab --input '{"proceeding":"97752244","opinion_url":"https://..."}' [--dry-run] [--json]
papyrus procedures create-automation --id distinctive.ttab --title "Analyze new TTAB rulings" \
  --monitor ttab --publication distinctive --procedure distinctive.ttab.ruling-analysis \
  --input '{"proceeding":"{sourceIdPrefix}","opinion_url":"{documentUrl}"}' [--dry-run]
papyrus procedures adopt --id distinctive.ttab --responsibility KEY [--dry-run]
papyrus procedures update-automation --id distinctive.ttab [--enabled false] [--title T] [--input JSON] \
  [--timeout-seconds N] [--max-concurrent N] [--dry-run]
```

Signed in with `papyrus login` (editor or admin), `list`, `show`, `runs` and `run` need no AWS credentials: they ask the
site's `automationOverview` and `runAutomation`, the same operations the console uses, and the site reads the monitoring
table and starts the run with its own role. `--input` works. Two things the site has no equivalent for are refused in one
line on this lane: `run --dry-run`, and `runs --limit` above the site's default of the most recent runs. Choose the AWS
lane (`PAPYRUS_GRAPHQL_AUTH=iam`, with credentials that can read the monitoring table through the SSM parameter
`/papyrus/monitoring/table-name` and invoke the procedure runner) for those. `create` and `update` use the authoring client
on either lane.

## Adopting an automation

An automation carries an optional `responsibility`: the one standing responsibility of the agent catalog it fills (`rate`, `translate`,
`announce` and so on). It is set only by `papyrus procedures adopt`, by an admin or an agent in an admin's session, on the command line or the hosted tools, and is never inferred from the
procedure or the trigger. Adopting writes nothing else: it never sets a rung and never starts or stops a run.

```bash
papyrus procedures adopt --id distinctive.ttab --responsibility KEY --dry-run
papyrus procedures adopt --id distinctive.ttab --responsibility KEY
```

The runner starts a run only for an adopted automation whose responsibility the site's agent policy raises above `off` and has not
paused. Otherwise the run is recorded as "Nothing to do" with the reason `not_adopted`, `rung_off` or `paused` (shown by
`papyrus procedures runs list`), with the policy version and rung it was decided under. An adopted automation is not changed to another
responsibility by a second `adopt`. The steps for a site are in [releasing](releasing.md#enforcing-the-agent-policy-on-a-site).

## Story operations in the agent gate (PPY-0b0f90)

An adopted automation's rung only means something if the gate sees what its procedure does. Every Tactus tool in `papyrus_newsroom.tactus_tools` that writes a Story asks the one gate before it touches a record, for the operation the table names in `STORY_WRITE_OPERATIONS`: `stories_create`, `stories_save_version`, `stories_set_slug`, `stories_register_source`, `stories_link_reference`, `stories_link_related`, `stories_link_concepts`, `stories_record_review`, `stories_complete_step` (an agent closing a checklist step it did, under the checklist's own rules), `stories_open_assignment` and `stories_record_research` (the Assignment and research packet a run records for a Story it makes from a finding), and `stories_record_citation_check` (a passing citation check, recorded on the version it checked, closing the fact-check step) need the rung `draft`; `stories_set_stage` (a move between the board stages before publication, which never publishes and changes no page) needs `draft` too, and is asked in addition when a save is given a stage; `stories_check_version` is a read from `observe`; the translation tool asks `translations_save`. A tool gets the policy from the run context the runner gave the procedure (`agent_gate/run_context.py`); a person's own run has none and is never limited. A run above its rung is stopped before it writes (`StoryWriteRefused`); every answer the gate gives a tool, allowed or not, is appended to the run's conduct log (`story_write_gate.CONDUCT_LOG_KEY`), and when the run ends the runner settles each refused operation with the gate as it settles an operation the run named: the answers are stored on the run record under `output.gate`, and the run ends `asked` (a rung too low) or `failed` with `gate_blocked` (off or paused). The engine's own move of a Story to the next stage after a stage bot's run asks `stories_set_stage` under the rung the run was decided under (`story_write_gate.ask_for_finished_run`); refused, the Story stays and a flag review request says why. The illustration tools (`papyrus_story_picture_guidance`, `papyrus_find_story_pictures`, `papyrus_generate_story_picture`, `papyrus_choose_story_picture`, PPY-579260) run the image operation handlers (`papyrus_content/images`) as the agent and ask `image_profile_resolve` and `image_search` (observe) and `image_generate`, `image_candidate_add`, `image_select` and `image_apply` (draft); a picture from outside is refused unless it has its credit and its licence, and the cover is saved as an unreviewed draft version; the tools never publish. The site's `imageReview` setting says what unreviewed means: `after_the_fact` (Distinctive, Ryan 2026-12-12) does not hold the Story back from publishing and a person looks later; `before_publish` holds it, and `publish_item` refuses (`picture-unreviewed`) a version carrying a picture an agent applied until a person applies it again with `--reviewed`. No extra per-picture cost ceiling: the site's existing budget applies. Spec: `features_backend/agents/illustration-tools.feature`. `papyrus_curate_reference` asks `references_curate` (rung `propose`: it writes the curation card and a summary beside a Reference for a person's decision and changes nothing a reader sees). A definition may name the existing automation it is registered onto (`automation:`, so its id can follow the id rule while the automation keeps its dotted id) and say truthfully what starts it with `wakes.monitor` (`{id: ttab}`) or `wakes.stage` (`{on, next}`); those are checked against that automation's own trigger when the definitions are applied, a disagreement refuses the apply, and the listener index never reads them, so they start nothing a second time. A test fails for a tool that is in neither the table nor `TOOLS_THAT_DO_NOT_WRITE_STORIES`. Spec: `features_backend/agents/story-operations-gate.feature`.

### Proof of conduct and the dry run (PPY-e0c85a, PPY-33e126)

**Proof of conduct.** A run's record proves what the agent asked for and did, in names and ids and never in text (`agent_run_conduct.py`; `papyrus procedures runs show RUN`, and the MCP tool of the same name, print it as `conduct`). It holds the policy version and the rung the run ran under; each operation the run asked the one gate for, with the gate's answer, why, and how many times (`asked`); the refused ones among them (`refused`: `blocked` or `human_required`), which are on the run whether or not the run went on; the writes it made (`writes`), each naming the record it changed and, when the write made an immutable version, that version (a Story tool's `versionId`, a drafted Delivery's `version`); and what it would have written at `observe` (`wouldDo`). The runner keeps what a procedure's tools asked and wrote in the run's conduct log and puts it on the output under `conduct`, also for a run that failed after it asked; the agents that ask the gate themselves (rating, section, announce) put `gate_answers`, `writes` and `would_do` in their result, and the same read merges them. Spec: `features_backend/agents/proof-of-conduct.feature`.

**Observe is the dry run.** At the rung `observe` an agent runs its real procedure. A read is allowed. The gate answers a write `would_do` (it would be allowed from a higher rung): the call does not happen, no record changes but the run's own, no review request is raised and the run does not end `asked`, and what it would have changed is listed under `would_do` (the operation and the record it names, never the words). A Story tool at `observe` returns `{"wouldDo": true, "written": false}` to the procedure instead of raising, and the procedure goes on with its real steps; a procedure that reads a field of a write's answer checks `wouldDo` first. The engine's own move of a Story to the next stage after a stage bot is recorded the same way. `blocked` stays `blocked` at `observe`, and a pause still stops the run. This is the one dry-run mechanism for agents: no per-feature dry-run flag is added. Raising the rung in the policy document makes the same procedure write, with no change to any code. Spec: `features_backend/agents/observe-rung.feature`.

### Tools for a site's cataloging procedure

A site's own procedure that turns an accepted Reference into a Story of the site's type (Shipped's release catalog, ship-500224) uses these tools from
`papyrus_newsroom.tactus_tools`. Spec: `features_backend/agents/catalog-procedure-tools.feature`.

* `papyrus_create_story(..., story_type)` creates the Story with one of the site's Story types. Types are the site's data (`storyTypes` in its `projection.json`): the
  name is checked against the site's list where the list can be read (`PAPYRUS_SITE_STATIC_DIR`), and otherwise only checked as a type name. An empty type takes the site's default.
* `papyrus_reference(reference_id, max_characters)` reads one Reference: title, address, source, dates, corpus, curation status, stars, the curation summary and the first
  part of its captured text (`textTruncated` says when there is more). It is a read.
* `papyrus_find_story(story)` finds a Story by lineage id or slug, in any stage, through the slug index (no scan), with its type, stage, body and front matter (also as a JSON object, `frontMatterJson`, which a procedure decodes, changes and saves back: JSON is YAML), or `found: false`.
  A procedure that gives each Story a slug made from what identifies it (Shipped: maker, product and version) dedupes with one lookup, drafts included.
* `papyrus_reference_associations(reference_id)` reads the knowledge base: the accepted Concepts a Reference names and the published Stories (every type) and References that share them, best first.
* `papyrus_suggest_story_rating(story, stars, author_label)` suggests three or four stars, or five as a candidate, beside a Story's rating, and asks the gate for `ratings_suggest`
  (rung `propose`). It never writes a rating, and a Story a person rated is refused.

## The registered copy of an agent definition

An agent's definition file lives in Git ([always-on agents](design/always-on-agents-architecture.md#31-what-an-agent-definition-is)). The site's backend holds the
**registered copy** on the agent's Automation record, in four fields: `definitionId`, `definitionVersion`, `definitionDigest` and `definition` (the
definition as registered). The runner and Today read the record, never the file in Git at run time.

* The digest is SHA-256 of the canonical JSON of the effective definition (a core definition with what the site added to it), so the order of fields
  never changes it.
* The first registration is version 1. Registering the same digest again changes nothing and writes nothing. A changed digest writes the next version.
* Registering writes those four fields and nothing else: not `enabled`, the trigger, the adopted `responsibility` or the agent policy document, so it
  never sets a rung, a pause or a budget. It needs an Automation that exists, adopted as the definition's own responsibility or not yet adopted.
* The release calls `agent_definitions.registered.register` for each definition (`papyrus procedures apply-definitions`, below).

### Applying the definitions: the deploy does it

A site's Amplify build runs `papyrus procedures apply-definitions` right after it registers the procedures (`infra/amplify-app-shell/lib/build-specs.ts`), as the build
role on the operator lane, from the site's checkout. The core definitions are the files in the wheel; a site's own, and its additions to a core one, are in
the folder `papyrus-site-agents` at the checkout root (a site without it has the core ones only; `--dir` names another folder). Nothing is done by hand.

* **Reads by index.** It lists the site's automations through the Automation `tenantId` index (one Query, as Today does), to find the ones whose definition left Git; it needs the site's tenant id (`PAPYRUS_TENANT_ID`) and never reads the whole table. The index lists only rows that carry a `tenantId`: every write by a client that has the site's tenant stamps it (`features_backend/tenancy/automation-tenant-id.feature`), and rows written before that are stamped once by `papyrus system content backfill-tenant-id --tenant <id>` (a dry run unless `--apply`; [multi-tenancy](multi-tenancy.md#stamping-tenantid-on-rows-written-without-one)). Until then a definition whose automation exists without a `tenantId` stops the step, naming that command, and nothing is written, because the create it would otherwise try fails on a row that is already there.
* **Checked first.** Every definition is validated exactly as `papyrus procedures validate-definitions` does, each named procedure must be registered (a core kind or one
  in the site's `papyrus-site-procedures.json`), and the automation a definition lands on must be its own. Any failure stops the step with a plain error
  naming each problem **before anything is written**, and fails the build. Nothing falls back.
* **One automation per definition, named for it.** A site with none gets one, created **disabled**, with the definition's procedure and a trigger kind
  (`schedule` or `event`); what wakes the agent is in the registered definition. Then `register` writes the registered copy: the same digest writes
  nothing, a changed digest writes the next version.
* **Retired, not deleted.** A record whose definition is gone from Git is disabled and marked `definitionRetiredAt`. It names no schedule
  (`registered_schedules` lists only live registered definitions, which is what the schedule trigger keeps an entry for), and its registered copy and
  version stay as history. A definition that returns clears the mark and does not switch the record on.
* **Never the policy.** Applying does not touch the agent policy document, so a deploy cannot set a rung, lift a pause or change a budget; a new agent
  arrives at `off`, and the policy says so until an admin sets a rung.
* **Applying and adopting divide the work.** Applying registers the definition and never names the responsibility the record fills: adopting is an
  authorization by the site's admin, or an agent in an admin's session (`papyrus procedures adopt`) and stays so. Until it is done the runner records `not_adopted`; after it, and
  until a rung is set, `rung_off`. Either way nothing starts.
* **Safe to run again.** A part-way failure is healed by the next run. `--dry-run` reads the site and says what would change; `--check` does the same and
  exits 2 on any difference from Git.

The permissions are those of the procedure step: signed GraphQL requests to the site's API (it lists, reads, creates and updates `Automation` records).
No new IAM permission is needed.

## The schedule trigger

An agent runs on a clock that comes from its definition (slice C1, PPY-2a53cd). A definition may name `wakes.schedule`: a cron expression of five fields and a
time zone. `papyrus procedures apply-definitions` registers it on the agent's automation; `papyrus procedures sync-schedules --brand <brand id>` makes the site's EventBridge
Scheduler group agree with the registered definitions. The site's Amplify build runs it right after `agents apply` (`infra/amplify-app-shell/lib/build-specs.ts`),
and a person may run it again at any time. Nothing polls and nothing is made by hand.

* **One entry for each live agent.** Live means: a registered definition with a schedule, not retired, on a record that is switched on. The entry is named
  `agent-<id>` (a long id keeps the start and a digest of the whole), lives in the group `papyrus-<site>-agent-schedules` and has one target, the site's
  wake queue. Its message is a wake whose key is `<agent>|schedule|<scheduled time>`: the scheduler fills in the time the entry was scheduled for, so a tick
  delivered twice is one wake and one run (`wake_keys.py`; the queue drops the repeat inside five minutes, and the run record's own condition after).
* **A timer does nothing else.** The tick only puts a wake on the queue. The runner then reads the site's policy, the pause and the definition again, as for a
  wake raised by a change; a paused agent's tick is consumed and recorded as nothing started, with the reason `paused`.
* **Time zones.** The entry carries the local cron expression and the zone's name, never an offset from UTC, so the scheduler keeps the local time across a clock
  change. The five-field cron is translated to the scheduler's six (`cron.py`): the day of the week is renumbered (Sunday is 1), and a schedule that names
  both a day of the month and a day of the week is refused when the definition is checked, because cron runs on either and the scheduler on both.
* **A new agent has no entry until a person switches it on.** `agents apply` creates the automation disabled. To make it tick, link it to the router publication
  that carries the site's endpoint, model key and policy location (`papyrus procedures update-automation <id> --monitor <monitor> --publication <publication>`; the
  publication must name `tenantId` and `siteBucket`, or the runner would refuse every tick) and enable it (`--enabled true`), then run `papyrus procedures sync-schedules`
  (the next deploy does it too). Switching an agent off, retiring its definition or removing its schedule removes its entry the same way.
* **No schedule that a definition does not name.** An entry whose name starts `agent-` and that no live agent names is deleted. Entries with other names (the
  one-shot follow-up helper's, slice C2) are never touched. Everything is checked before anything is written, one message names every problem, and a second
  run with nothing changed writes nothing. `--dry-run` says what would change; `--check` also exits 2 on any difference.
* **The first deploy.** The group is in the site's `agents` stack, which a new site's first deploy leaves out (`amplify/agents/stack.ts`). Until the second
  deploy the step says there is no schedule group yet and finishes when no agent needs one; with an agent that needs one it stops and says so.

### What the scheduler's role may do, and what the deploy step needs

These are written as templates and code and are not applied until the release that carries them (and, for the build role, until a person grants them).

* **The role the scheduler assumes** (`papyrus-<site>-agent-scheduler`, in the agents stack): it may send a message to this site's wake queue and do nothing else.
  It may not read or delete a message, touch another site's queue or the dead-letter queue, or call any other service. Only EventBridge Scheduler acting for this
  account may assume it.
* **What the deploy step needs** (the Amplify build role; for an app-shell `cms` site that is the app's `AmplifyServiceRole`, which carries `AdministratorAccess`, so nothing is added to it; see [the 5.130 plan](release-5-130-plan.md), 1.4): in this account, look up the wake queue's address (`sqs:GetQueueUrl`) on the
  site's wake queue; `scheduler:ListSchedules` (this action takes no resource restriction); `scheduler:GetSchedule`, `CreateSchedule`, `UpdateSchedule` and
  `DeleteSchedule` on the schedules of the site's group only (`schedule/papyrus-<site>-agent-schedules/*`); `iam:PassRole` on the scheduler role only, and only
  to the scheduler service; and the same read of the monitoring table and its parameter that `papyrus procedures run` uses, to read the router publication.
  It needs nothing on the queue's messages, and it never creates a group or a role.

## The listener index and the Item change feed

An agent that listens for a change to a Story or its checklist (`wakes.changes` with `kind: Item`) is woken by the Item change feed (slice B2, PPY-8a374e), a
stream consumer on the Item table in the site's `agents` stack. It must find the agents that listen without listing the Automation table on every change, so
the deploy writes **the listener index**: `papyrus procedures write-listeners` (the site's build runs it right after `agents schedules`; a person may run it again, with
`--dry-run` or `--check`). The index is one small site document of kind `listeners` (versioned, its body an S3 object at `tenants/<tenant>/site/listeners/<version>.json`,
as the agent policy is), derived from the definitions in Git, keyed by the change (`Item/stage_entered`, `Item/version_created`, `Item/step_changed`, `Item/rated`), each entry naming the
agent, its procedure, whether it is paid, its serial scope and its filter. The same definitions write nothing; a changed set writes the next version; a definition removed
from Git leaves the index at the next deploy. It holds no rung, pause or budget: the runner checks the policy for every wake, so a deploy still cannot change them.

* **What the deploy step needs:** nothing new for an app-shell `cms` site (its build role has the access the schedule step uses). Any other build role needs
  `s3:PutObject` and `s3:GetObject` on `tenants/<tenant>/site/listeners/*` in the site's bucket, and the site API's `getSiteDocument`, `getSiteDocumentVersion`,
  `createSiteDocument`, `createSiteDocumentVersion` and `updateSiteDocument`, as the policy document's writer holds them. The step runs as that role
  (`PAPYRUS_GRAPHQL_AUTH=iam papyrus procedures write-listeners`): the admin group reads the site documents and writes none of them (PPY-1ea28b), so a signed-in
  session that runs it without `--dry-run` or `--check` is refused (`not_authorized`) before anything is read.
* **What the feed may do** (its role, in the agents stack): read the Item stream; call `getSiteDocument` on its own site's API and read the listener index's objects of its
  own tenant; look up and send to its own site's wake queue. It reads no table, receives and deletes no wake, and calls no model.
* **The feed's changes and what a filter may name.** `version_created` (a new version of an Item that is not a checklist step): `type`, `stage`, `section`, `language`,
  `versionNumber`, `actorKind`. `stage_entered` (a first version created at a stage, or the stage field changed in place, as a board move does): `type`, `stage`, `from`,
  `section`, `language`, `actorKind`. `step_changed` (a checklist step got a new state; a note is no change): `step`, `state`, `actorKind`. `rated` (a Story's star rating set,
  changed or cleared in place, PPY-e3bb2b; its key is `rated.<stars or cleared>.<time>`): `type`, `stage`, `section`, `language`, `stars`, `previousStars`, `actorKind`. A filter is a flat set of these
  fields; every one must equal the change's field as text.
* **The wake.** Key `<agent>|<Story lineage>|<version id>|<what>` (`what` is the change; a stage entry names its stage, `stage_entered.<stage>`); the message group is the agent plus
  the Story, or the agent alone when its definition says `serialBy: agent` (as the announce agent does). The request's trigger carries `paid`, `serialBy`, `actorKind`, `actorLabel`, `at` and the change, which is all the wake gate needs (next section). An agent's own change (`automation:<agent>`) never wakes that agent, free or paid.
* **Who is the writer.** A version's `versionCreatedBy` and a step's recorded actor name an agent as `automation:<id>`. An agent's stage move is recorded on the version
  (`move_story_stage`); a change of the stage field with no new record of the move is a person's, made in the console board.
* **Limits of a stream.** A new version created at a different stage from its predecessor is not a stage entry (the stream holds no previous version), and a stage entered
  again at the same version has the same key, so it starts nothing again.

## The wake gate: the quiet window and the loop guard

Between the Item feed and the queue stands `src/papyrus_content/wake_gate.py` (PPY-67e3cd, PPY-4e7e8b). It reads two things the owner holds in the agent policy document.

* **Paid steps wait for quiet.** A free step goes on the queue at once, on every change. A paid step does not: the change sets or replaces one follow-up timer
  (`follow_up_timers`, entry `follow-up-<digest of "quiet:<agent>" and the Story>`), due `site.coalescing.windowSeconds` after an agent's change or
  `site.coalescing.afterPersonSeconds` after a person's. The ruling is 30 minutes to 24 hours and about 5 minutes after a person; a site that has set none starts
  with 30 and 5 minutes, and the policy refuses a window outside 1800 to 86400 seconds (`AgentPolicyStore.set_value` takes the `coalescing` field; no command-line verb sets it yet). The timer's wake key
  is `<agent>|<Story>|<due time>|due` and the request carries no version, so the run takes the version current when it fires. A changed window changes only
  the waits set after it. A paid agent whose run reads everything that changed (the newsletter assembler fills the whole coming issue) says `foldedBy: agent` in its
  definition (`assembler.yaml`): its wakes then wait on ONE timer for the agent (entry named from `quiet:<agent>` and the agent), whichever Story each is about, so ten Stories
  going live in a minute are one wake. The listener index and the wake's trigger carry `foldedBy`; the definition check refuses it on an agent that is not paid.
* **The loop guard.** `Item.metadata.botChain.hops` (the Stage Bots' counter, now general) counts the wakes caused by an agent's change since a person last acted on the Story; a
  person's change clears it and starts the next `round`. At `agents.<responsibility>.loopLimit` (starts at 5) nothing more starts and ONE hard-gate review request, `rr-agent-loop-<story>-<limit>-<round>`, says so.
* **What the feed's role may do for it:** read the policy's objects, set and clear `follow-up-*` entries in the site's schedule group, read a Story's versions, write the count on its
  current version and raise the review request (amplify/agents/item-change-feed.ts). Only the Item feed is gated; the other tables' feeds (`change_feeds.py`) send at once.
* **Limits.** A replaced timer still counts as a wake toward the loop limit, because it is one more agent change on the Story. The count lives on the Story's current version, so a
  person's save that races the current mark clears the version it made as well.

## The change feeds of the other tables

An agent may also listen for a change to a Reference, a review request, a Message, a translation request, a Delivery or an Assignment that asks a responsibility for work (slices B3 and F1, PPY-9b9e64 and PPY-51f96f). One function in the site's
`agents` stack, `papyrus-<site>-change-feed`, does for those tables what the Item feed does for Items, with the same normalized change (`table, kind, id, lineage,
version, change, actorKind, at`), the same listener index, the same wake and the same loop (`src/papyrus_content/change_feeds.py` over `item_change_feed.py`). The
changes an agent definition may name are one list, `src/papyrus_content/change_vocabulary.py`; a definition that names another is refused when it is read.

| Kind | Change | What it is | What a filter may name | Wake key `<agent>\|<lineage>\|<version>\|<what>` |
|---|---|---|---|---|
| `Reference` | `created` | the first version of a Reference was inserted | `corpusId`, `medium`, `section`, `versionNumber`, `actorKind` | `<agent>\|<lineage>\|<row id>\|created` |
| `Reference` | `accepted` | its curation status became `accepted` (it may also arrive accepted) | the same, `curationStatus`, `reason` | `...\|accepted` |
| `Reference` | `rated` | its star rating was set or changed | the same, `stars`, `previousStars` | `...\|rated.<stars>` |
| `Reference` | `recaptured` | its content was captured again: a new retrieval time or content hash on a Reference that had one | the same, `captureState` | `...\|recaptured.<retrieval time or hash>` |
| `ReviewRequest` | `answered` | an open request was answered | `decision`, `mode`, `reason`, `subjectType`, `steer`, `raisedBy`, `actorKind` | `<agent>\|<subject id>\|<request id>\|answered` |
| `Message` | `posted` | a comment was posted | `subjectKind` (`Story`, `Reference`, `Delivery`, or `thread`), `subjectId`, `threadKind`, `actorKind` | `<agent>\|<subject id>\|<message id>\|posted` |
| `LocalizationRequest` | `wanted` | a translation was asked for (a request inserted or put back `wanted`) | `language`, `sourceVersionNumber`, `automationId`, `publish`, `actorKind` | `<agent>\|<Story>\|<source version id>\|wanted.<language>.<asked at>` |
| `Delivery` | `state_changed` | a Delivery was drafted or changed state | `state`, `from`, `channel`, `accountId`, `announcementId`, `mode`, `approval`, `actorKind` | `<agent>\|<Delivery id>\|<revision>\|state_changed.<state>` |
| `Assignment` | `created` | a request for a responsibility's work was filed on a Story (`handoffs request`; type `responsibility.<agent>`) | `responsibility`, `story`, `askedBy`, `why`, `actorKind` | `<agent>\|<Assignment id>\|unversioned\|created` |
| `Assignment` | `reopened` | a closed (completed, canceled or failed) request was put back to `open` | the same | `...\|reopened.<time>` |
| `Assignment` | `completed` | the responsible agent finished the work | the same | `...\|completed.<time>` |

* **A request between agents is an Assignment** (`src/papyrus_content/agent_assignments.py`, `docs/agent-handoffs.md`). The responsible agent's definition listens for `Assignment/created` and
  `Assignment/reopened` with `filter: {responsibility: <its own>}`. The wake key is the claim: the agent runs once for one request. `completed` is addressed to the agent that asked
  (`createdBy`), and to no other; a request a person filed wakes nobody on completion. Other Assignment kinds (research, reindexing) are not changes.
* **An answer wakes the agent that asked, and no other.** The request's `raisedBy` (`agent:<id>`, `automation:<id>` or the bare id) names it; the answer is a wake for that
  agent only if its definition listens for `ReviewRequest/answered`. A request a person raised, or one raised by an agent that does not listen, sends nothing.
* **A Message is placed on its subject.** A comment's thread is anchored on a Story, Reference or Delivery; the feed reads the thread (one point read by id, through
  `getMessageThread`) only when some agent listens for a posted Message, and the wake is for the listeners whose filter matches the subject. The wake carries the Message's
  id, never its text (the agent reads it, as a person's steering). A thread with no anchor is its own subject (`subjectKind` `thread`).
* **What makes a wake new.** `what` carries what made the change different from the last one at that version (the stars, the state a Delivery entered, the time a
  translation was asked for), so asking again is a new wake and a record delivered twice is the same one. An agent's own change (`automation:<agent>` or `agent:<agent>`) never wakes it.
* **Streams and readers.** A DynamoDB stream should have at most two readers, so the feed is not added as a third. `ReviewRequest`, `Delivery` and `Assignment` had no stream: the feed is
  their one reader and switches the stream on, with both images. `Reference` and `LocalizationRequest` have their readers already; with fewer than two the feed reads the
  stream itself, through a mapping with a filter. A table that has two (the Reference stream with the word index and the home page; the Message stream with the console
  responder, Slack delivery and the home page) gets the feed behind a reader that stays on the stream: that reader invokes the feed function with its batch and reports what the
  feed could not finish (`src/papyrus_content/change_feed_relay.py`; the word index, Slack delivery or the home page's thread reader, `amplify/agents/stream-readers.ts`).
  `npm run test:agents-stack` places the feeds for every combination of readers and proves no table is given a third.
* **What the feed may do** (its role): read the streams it owns; call `getSiteDocument` and `getMessageThread` on its own site's API; read the listener index's objects of its own
  tenant; look up and send to its own site's wake queue. It reads no table by scan or list, receives and deletes no wake, and calls no model.

## Overdue: anything due and untouched (PPY-70cd6a)

A lost timer is never silent. Every record that waits keeps a named due time in a sparse due index (a Delivery's `dueKey` + `dueAt`); its timer puts one wake on the queue at that time and the run moves the time on or clears it. A record still in its due index after the queue's own limits are used up has no wake in flight and was not run: it is **Overdue**. "Long enough" is not a number chosen here: the runner's whole possible length (900 s plus the 60 s it keeps for recording) times the two deliveries the queue allows, 1,920 s, read from `amplify/agents/wake-queue.ts` (`src/papyrus_content/overdue.py`; `overdue_test.py` and the feature hold the two sides together).

- **Today** lists each overdue record first, under "Needs attention", as `⏰ Overdue: Delivery ID was due TIME (what it waited for) and nothing ran` (the console draws a Lucide alarm clock beside the word). One index query per kind of waiting record. A Delivery under hard review that reached its lock time with no approved version did run (its wake raised the one flag and left it due), so it is listed as `⏰ Overdue: Delivery ID was due TIME and is waiting for a person's approval (hard review); it ran and is held for a release: papyrus announcements release ID` instead (`overdue.awaits_a_person`), with no Wake now (there is no wake to send again) and no second flag from the hygiene agent.
- **A failing agent is one line, not pages of runs.** Today's `failureGroups` (and the plain text's `FAILING` heading, and the console's Failing section) group every failed run that still needs a person by what failed and why: the responsibility, the outcome reason and the cause the run stated, with the ids that differ from run to run (Delivery ids, long hex ids, run ids) replaced. Each group shows how many runs, the first and last time they failed, and the command that opens the newest. The runs stay listed one by one under Needs attention for acknowledging. It reads the attention index Today already reads (`today_attention.failure_groups`), so it costs no new query.
- **The hygiene agent's daily wake** calls `overdue.recover`: for each overdue record it sends the record's wake again with the key its own timer would have used (`DeliveryTimers.wake_request`, the same function the timer uses), and raises one flag for the record and the due time it missed. A repeat inside the queue's deduplication window is dropped by the queue; a repeat after it is answered `duplicate` by the runner's once-only create, so the work is done once. Recovery does no work itself.
- **The operations hygiene agent (PPY-50445c)** is the core agent `hygiene` (`agent_definitions/core/hygiene.yaml`, procedure `operations_hygiene`, daily at 06:00 in the site's zone, no model call). Its sweep (`operations_hygiene.py`) calls `overdue.recover` (a hard-review Delivery that ran and waits for a person is skipped), reads the number of wakes in the site's wake dead-letter queue (`papyrus-<site>-agent-wakes-dead-letters.fifo`, a read of its attributes: the runner's role holds `sqs:GetQueueUrl` and `sqs:GetQueueAttributes` on those queues and nothing else), reads the newest deploy job of the site's Amplify app and branch (`PAPYRUS_CMS_AMPLIFY_APP_ID`, `PAPYRUS_CMS_BRANCH`: a FAILED one is flagged with the failed step, never retried) and counts the runs whose outcome is unknown. It raises one flag for each overdue record and due time, one for each dead-letter queue each day it holds a wake, and one for each failed deploy job. It also sends again the wake of each announce run that failed within the last 48 hours for a Story that has no Announcement (`announce_recovery.py`: once for each failed run, three Stories a sweep at most, newest first; the run that follows applies every rule and budget as usual), and lists them under `recovered`; an older failed run is left for a person. A link-blocked X post drafted more than 48 hours ago is not checked again by any wake, so a machine never sends a post that old: a person resumes it (`papyrus announcements resume`). The same rule holds for the overdue re-wake (`overdue.left_for_a_person`): a Delivery more than 48 hours old (a post from its draft, an email from the time it was due) that no person approved is flagged and not woken again, so the sweep never sends an old post or issue; a person's own approval or release sends it whatever its age. It ends `nothing` (reason `clean`) or `asked` (`needs_a_person`), and each morning's Today has a hygiene line from it (`today.hygiene_line`; the plain text prints it above WHAT RAN, the console shows it under Due today). A reader the site names nothing for is said ("could not check the newest deploy"), never skipped quietly: the runner's wake does not carry the site's Amplify app yet, so until it does the sweep says it could not check the deploy log. Spend against the budget is the spend stop's own job (`spend_stop.py`) and is not read twice.
- **Wake now on one record** (PPY-97180c): a Delivery and a soft review's deadline are woken by the engine's follow-up timers, not by an adopted agent, so `papyrus procedures wake` cannot reach them. An editor or admin who is a person presses Wake now beside the record on Today, or runs `papyrus procedures overdue wake --record Delivery|ReviewRequest --id ID --reason TEXT` (the operation `agents_wake_overdue`; `overdue.wake_now`). The record is read by its id and must be Overdue, else the request is refused and nothing is sent. Its timer's own request goes on the site's wake queue again **with the same key**, so the queue or the runner's once-only create makes it one run; its trigger names who sent it again and why (`poke`), and the run record's summary says the same. No flag is raised: a person is looking at it. The Automation page function holds the names the timers are built from (`PAPYRUS_AGENT_PUBLICATION_ID`, `PAPYRUS_TENANT_ID`, `PAPYRUS_SITE_BUCKET`, the account) on a dedicated site with a tenant, and reads the one Delivery or review request by id. Spec: `features_backend/agents/overdue-wake-now.feature`.
- **Undo one run** (PPY-e6f31e): `papyrus procedures runs undo --run RUN_ID --reason TEXT` (the operation `agents_undo`; `agent_run_undo.undo`) takes back what a run wrote, from the list of writes its record carries (`output.result.writes`, names and ids, never text; `papyrus procedures runs show --run RUN_ID` shows it, and `agents undo --dry-run` shows the same). Each write is restored when the record still stands as the run left it (a rating suggestion off the Story, a Story out of the day's review, a Delivery that had not gone withdrawn with its Announcement), reported `already_undone` when it does not carry the change now, `changed_since` and left alone when somebody changed it (a person rated the Story, a later run suggested other stars, a review was answered), and `cannot_undo` and not touched when nothing here can take it back (an email that went out, a write the record does not describe). Each reversal is a write conditional on the record's own state, so undo is safe to run again. Who undid the run and why are kept on the run record (`output.undo`). A run that did not complete, or that recorded no list of its writes, is refused and nothing is changed. An editor or admin, a person or an agent in their session: on the signed-in lane it goes through the Automation page function's `agentWake` with `op` `agents_undo`, whose role holds the writes an undo makes and no others (`AUTOMATION_VIEW_FUNCTION_FIELDS`; no create, no delete). Specs: `features_backend/agents/poke-in.feature`.
- **The runbook of one agent** (PPY-7b05f7; `agent_runbook.py`): `papyrus procedures runbook show AGENT` prints, in words and marks, what wakes it, its rung on this site and what that allows (each operation it uses marked `✓ Does it` or `? Asks a person`), what it may write and must never do, how to pause and resume it, how to see and undo a run, what `! Outcome unknown` means for it (it depends on `safeToRepeat`) and how to settle one, who it asks, and what it records, costs and how it fails. With no agent it lists the site's registered agents and their rungs. It is generated from the agent's registered definition, the site's agent policy and the operation table; the commands in it are the table's own, so a renamed command changes the runbook. An admin reads the policy document: the signed-in command line reads it with the person's own credentials, and the hosted MCP tools read it with the tools function's role, which holds `s3:GetObject` on the bodies of the `agents` site document only (`tenants/<tenant>/site/agents/*`, `amplify/mcp-tools/system-read-access.ts`), after the caller's own token has read the catalogue rows (admins only). `procedures pauses list` reads the policy the same way. Showing the runbook on the newsroom's rung board is a follow-up that needs Ryan's local design review. The agents' 11-line inventory is generated into [automated-processes.md](automated-processes.md#agents-generated) by `python3 scripts/generate_agent_inventory.py`, and a test fails when the page is stale. Specs: `features_backend/agents/agent-runbook.feature`.
- **One flag for each overdue record**, not one for each check: the flag is a review request in mode `flag` whose id is made from the record and the due time, and raising an id that exists returns the existing request. A record that misses a later time is a new flag.
- **A record that ran late** has a new due time or none, so it leaves the index and is no longer Overdue.
- Only Deliveries have a due index today. A kind of record that waits adds its source to `overdue.py` when its own due index exists (review request deadlines, PPY-9b8e59). The operations hygiene agent itself is PPY-50445c; until it exists nothing calls `recover` on a schedule.

Specs: `features_backend/agents/overdue.feature`.

## Runs that need a person (PPY-577310)

A finished run needs a person when its outcome is `failed` or `unknown` and nobody has acknowledged it. Such a run carries `attentionKey` (the constant `attention`, `<tenant>#attention` on a shared stack) and `dueAt` (its finish time); every other run carries neither, so the sparse index `listProcedureRunsByAttentionKeyAndDueAt` holds only what needs a person. `update_cloud_procedure_run_record` writes the two fields in the same update that records the outcome, so every runner path (finished, refused, skipped, wake guard check) is covered. `src/papyrus_content/run_attention.py` is the one module that builds the key, lists the index and acknowledges.

- `papyrus procedures list-attention` lists the runs that need a person, oldest first: one indexed read.
- `papyrus procedures acknowledge-run --run RUN_ID` (a dry run unless `--apply`) clears both fields and records `acknowledgedBy` and `acknowledgedAt`; the run stays in the history. Acknowledging a run that needs nobody changes nothing and says why.
- `papyrus procedures list-failed-runs [--day YYYY-MM-DD]` shows what the daily list of failed runs would say for yesterday or a named day of the site. It reads only.
- `papyrus procedures acknowledge-failed-runs --before DATE --reason WHY` takes every failed run that finished before DATE off the attention list in one step. Run it with `--dry-run` first: it names the same runs and groups and writes nothing. It never takes a run whose outcome is unknown. The site keeps a record of each one (who, when, why, the groups by cause and every run id), and `papyrus procedures list-acknowledgements [--id ID]` shows them.
- No code path lists the whole `ProcedureRun` table: the procedure list reads each definition's ten latest runs from the procedure index, and the priming export reads a monitor's runs through the definitions of its procedure key and the procedure index.
- The second index of the design (`automationId` + `requestedAt`, an agent's runs in one query) is added in the release after this one: a deploy adds one index to a table.
- Release order: the site backend (it carries the fields and the index) before the runner image and the CLI, which write and read them. A runner that writes `attentionKey` to a backend that lacks it is refused.

Specs: `features_backend/agents/run-indexes.feature`.

### The daily list of failed runs

A site can send the people it names, once a day, the runs that failed the day before and still need a person. The list groups them by cause with Today's own grouping (`today_attention.failure_groups`), so a broken agent reads as one line with a count, and it says how many older failed runs still wait. A day with no failure says so in the subject.

- The settings are per site (`papyrus procedures set-failed-runs-list [--enabled true|false] [--recipients a@x,b@y] [--hour 0-23]`; with no setting named it shows them): whether the list is sent, who receives it, and the hour of the site's day after which it goes (7 unless set). Nothing stored means switched off.
- Only a person switches it on, because it sends email, and it cannot be on with no recipient. An agent may change the hour or the recipients of a list.
- `failed_runs_list.send_daily_list` is safe to call every hour: it sends at most once for a day and marks the day before it mails, so a crash costs that day's list and never sends one twice.
- The module decides what the list says and whether it goes. It holds no mailer and no schedule: the caller passes the mailer. Until a schedule calls it on a site, switching the list on sends nothing.
- A site with a long tail of old failures clears them with `acknowledge-failed-runs` before its first list.

Specs: `features_backend/agents/failed-runs-list.feature`.

## Console

Administration, Automation, beside Procedures. It lists each automation (title, trigger, procedure, enabled,
last run status). Choosing one shows its settings, the router link, a Run now button, its recent runs (started,
duration, status, error or reason, who or which item, run id, the story with a link, cost, flagged if over the advisory
budget) and the procedure's other runs under "Started outside this automation". Status is always words with a mark,
never colour alone. An operator changes the settings with the command line; editors and admins can run now. The page reads
through `automationOverview` and acts through `runAutomation`, both served by the `papyrus-automation-view` function.

### Who may read and who may write

* **A list** (`papyrus procedures list`, `automationOverview` with `view: "summary"`) is the records and the newest run of each, in one batched read by the run index: no
  history, no stored body and no monitoring table. The last run is the last one that has a run record, so a start the router could not make is on `runs list` and Today, not here.
  A history (`show`, `runs list` and the console's page) reads its runs and their stored bodies side by side (PPY-52a02a).
* **Read** (`automationOverview`): editors and admins in the browser, and an operator's IAM role in the site's own
  account, so an agent can read without a browser sign-in. AppSync lets an IAM caller through only when the caller's
  IAM policy allows `appsync:GraphQL` on `Query/fields/automationOverview` of the site's API; the function then admits it
  only if it is an IAM principal of the function's own account. A Cognito identity-pool user, a role in another
  account and an unauthenticated caller are refused.
* **Write** (`runAutomation`): editors and admins only. An IAM caller is refused, whatever its policy.
* The function's role may read `listAutomations`, `getAutomation`, `getProcedureRun`, `getNewsroomProcedureDefinition` and
  `listProcedureRunsByProcedureAndRequestedAt` of the site's own API, `GetItem` and `Query` on the monitoring table,
  `PutItem` there for the Run now row (partition keys `MONITOR#*` only), and `lambda:InvokeFunction` on
  `papyrus-procedure-runner`. The router's role may read `listAutomations` of Distinctive's API
  (`RouterAutomationReadPolicy`) and needs `dynamodb:UpdateItem` on the table (below).

## Today

Today answers "what did the system do today?" in one place: the **Today** section of the newsroom home (the Notification Center, below the cards) and
`papyrus today`. Both read the site's `todayOverview` query (`src/papyrus_content/today.py`, served by the same function as `automationOverview`), so
they show the same lines. It is read only.

For one day (the site's own day, in its `publication.timeZone`, unless `--time-zone` names another; `--day` on the command; default today; a site that
names no time zone is shown in UTC and Today says so) it shows, first, what only a person can move, each with its one action beside it
(`src/papyrus_content/today_attention.py`):

- **Waiting for you**: every open hard gate (first) and soft review, such as an announcement draft's review or the day's rating review
  (`rr-ratings-<day>`), with a soft review's deadline in local time. The action is **Answer**: on the page it opens the request in the Notification
  Center (`/newsroom/needs-me/<id>`); the command prints `papyrus reviews answer --id ID`.
- **Needs attention**: runs whose outcome is unknown (**Settle**) and failures nobody has acknowledged (**Acknowledge**), from the run attention
  index; the records that are Overdue (see Overdue, above; **Wake now** sends the record's own timer wake again with the same key, with a reason,
  through the `agentWake` mutation with the operation `agents_wake_overdue`, which is `papyrus procedures overdue wake --record KIND --id ID --reason TEXT`;
  the page says what happened in words beside a mark); and open flags (**Open**), less the flag the overdue check raised for a record already
  listed as Overdue. Settle and Acknowledge call the `acknowledgeRun` mutation (editors and admins), which is `papyrus procedures acknowledge-run --run ID`:
  the run leaves the list, records who and when, and keeps its outcome in the history.
- **Due today**: each time in the day something happens unless someone acts, in local time: a Delivery's lock (with whether it is approved), release and
  next attempt (the Delivery due index, read up to the day's end), a Story scheduled to publish (the schedule index), an agent's scheduled wake (the
  schedule of its registered definition) and a soft review's deadline. A time already Overdue is under Needs attention instead.

Then:

- **What ran**, one line per responsibility (a run's `responsibility`; a run without one is counted under its automation, and one with neither under its
  procedure): how many runs ended `✓ Did it`, `– Nothing to do`, `? Asked`, `✗ Failed` and `! Outcome unknown`, each as its mark and its words, with the
  cost. A run that has no outcome is counted in words too: `… Not finished yet` (queued or running) and `Recorded before outcomes`.
- **The reasons.** A line that has nothing-to-do runs lists their reason codes (`2 not_rated, 1 under_channel_bar`); asked, failed and unknown runs list theirs.
  Nothing to do is how an editor sees an agent is alive and why it held back.
- **Did not run.** Each registered automation that started nothing in the day, with why: `Disabled`, `not yet supported` (nothing starts that kind) or
  `Nothing woke it today`.
- **Cost.** The sum of the runs' recorded costs. A run that recorded no cost is counted as `cost unknown for N runs`, never as free.
- **Each line opens the runs.** On the page a line expands to the day's runs (outcome, reason, cost, run id) and links to the Automation page; on the
  command line it prints `papyrus procedures runs list --id ID`, and `--runs` lists every run of the day.

Every read is an index. The day's runs are one key-condition query per run status (`queued`, `started`, `running`, `completed`, `failed`, `notRunnable`; `RUN_STATUSES`
in `today.py`) on the `ProcedureRun` status index (`runStatus` + `requestedAt`), so only the rows requested inside the day are read. The agents are read through
the Automation `tenantId` index. The top reads the open partition of the review request state index, the run attention index, the Delivery due index and
the Story schedule index. Nothing lists a whole table. The page refreshes when the tab is focused and every five minutes; it uses no subscription.

## Setting up the TTAB automation for Distinctive

Distinctive's record (`distinctive.ttab`) exists already. Releasing this change involves, in this order:

1. **Release Papyrus and deploy the site backend** (the pipeline does this on a release to main). The backend gains the
   `usage` and `costUsd` fields on `ProcedureRun`, the `runAutomation` mutation and the wider function role.
2. **Check `distinctive.ttab`'s limits** before the router starts reading the record. The record was created with
   `maxConcurrent: 1` (the slice 1 default). With this change that would run TTAB decisions one at a time, deferring the
   rest to later router runs. If that is not wanted, run `papyrus procedures update-automation --id distinctive.ttab --max-concurrent none`
   (today's behaviour: no limit).
3. **Build and deploy the runner image** (the release (it builds the image from `infra/procedures/build_image.py`), then the `papyrus-procedure-runner`
   stack). It must come after step 1, or runs are recorded without their cost. It needs nothing else changed in the stack.
4. **Deploy the router** (`papyrus-monitoring`): a new router zip, and the changed template with
   `RouterAutomationReadPolicy` (one read field) and `dynamodb:UpdateItem` on the table for the router role. This step waits
   for the Distinctive session's OK. Until the router can read the records (the policy, or step 1), its starts wait and one flag says so.
   Without `UpdateItem` the router could never move a row from `starting` to `started` (a latent gap, harmless: the
   runner moves the row on); with the grant it does, and counts of rows work the same either way.
5. Check with `papyrus procedures show --id distinctive.ttab` and `papyrus procedures runs list --id distinctive.ttab`.

## Converting a Stage Bot to a definition (PPY-4af216)

A Stage Bot is an Automation whose trigger config names `onStage`; the old start path (`deliver_stage_entered`) starts it and `finish_stage_run` finishes it. A definition that registers onto the same
record starts it from the change feed instead, under a different wake key, so the two paths must never both be on. The order that keeps exactly one:

1. Disable the record (`papyrus procedures update-automation --id A --enabled false`).
2. Ship the definition with `wakes.changes` listening for `stage_entered` on the stage, and without `wakes.stage` (a `wakes.stage` is checked against the record's `onStage`); the deploy applies it and rewrites the listener index.
3. Clear the record's stage trigger and switch it on together: `papyrus procedures update-automation --id A --config '{}' --enabled true`. With no `onStage` the old path ignores the record.
4. List what entered the stage while it was disabled with `papyrus procedures catch-up --agent A --subject STORY ...`; it lists the wake for each and sends it only with `--send`.

A bot whose `nextStage` moves the Story on needs the finish step, which only runs for the old path; nothing today converts one. Failed runs of a definition-backed agent already reach Today's attention list, and a run an agent's change wake started that completes with `output.hold` raises the same flag the Stage Bot raised (once for that wake; an agent that returns no version is not flagged, since many correctly return none); the version label
`metadata.botAction` the finish step writes is read only by the editor review card's `botAction` field, and a converted bot no longer writes it.

## Catching an agent up on a Story it missed

The change feed wakes an agent when a change happens, and never sends an earlier change again. When an agent starts listening after a Story already reached what it listens for
(a definition shipped later, or the agent was switched on later), `papyrus procedures catch-up --agent A --subject STORY --monitor M --publication P` builds the wakes the feed would
have made from the Story's records as they stand now (its stage and each checklist step's state) and keeps the ones the agent's filters match. They carry the feed's own keys, so a wake
the agent already ran for is reported as run and not sent. It is a dry run unless `--send` is given, and a switched-off agent is refused. A rating or a new version is not caught up.

An editor or an admin runs the dry run on their own sign-in, through the site's staff door. `--send` needs `--auth iam` for now: the door has no right to use the wake queue, so it says that sending is not available on your sign-in yet, starts nothing and exits with 1. When it is
given that right, it checks the site's budget for every paid wake before it starts any, and the runner checks it again for each run.

A paid agent does not start at once when the feed wakes it: it waits for its quiet window (30 minutes after an agent's change by default) in one timer for the Story. Catch-up reads that timer: where one is
pending it sends nothing, because a second wake with another key would start the agent twice, and the dry run says when the timer fires (`waitingForQuietWindowUntil`). Ten minutes of silence from a paid agent
after a change is the window, not a missed wake.

## The listener index names the registered automation

A wake carries the id of the agent's Automation record, and the runner and the policy gate read that record by it. `papyrus procedures write-listeners` therefore lists each definition under the
id of the automation it is registered onto (the one that carries its `definitionId`), which is the definition's own id unless the definition landed on an automation adopted before the
definitions existed. A definition no automation carries yet is left out with a warning, so one unregistered definition never silences the other agents. `papyrus procedures apply-definitions --dry-run` shows each definition beside its automation id,
so a pair that differs is visible there.
