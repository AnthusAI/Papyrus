# Procedure runner

The procedure runner executes a newsroom's published Tactus procedure in the cloud. It is one container
Lambda (`papyrus-procedure-runner`, arm64, 15 minutes, 1 GB) with Tactus and the Papyrus procedure tools
installed. It runs any procedure a newsroom has published, not only the seeded kinds that the newsroom's
own Lambdas handle (PPY-a2b94e). It is the consumer of each site's wake queue (below): the monitoring router
(when a monitor delivers a new Reference, PPY-9a79b5), Run now, the story-stage triggers and translate-on-publish
start it by putting a wake on the site's queue, and nothing invokes it directly.

## What a run does

The runner receives one queue message (below), whose request is:

```json
{
  "publicationId": "distinctive",
  "procedureKey": "distinctive.ttab.ruling-analysis",
  "input": {"proceeding": "97752244", "opinion_url": "https://.../EXA_26.pdf"},
  "actorLabel": "Papyrus monitor ttab",
  "timeoutSeconds": 840,
  "trigger": {"kind": "monitor", "monitorId": "ttab", "sourceId": "97752244-EXA_26", "pk": "MONITOR#ttab", "sk": "TRIGGER#...",
              "automationId": "distinctive.ttab"}
}
```

The site's endpoint, tenant, bucket and key parameter come from [the site's own record](#the-sites-own-record). A message may still carry them, and must
then agree with the record. Until [release 2](#the-two-releases), a site that has no record yet runs on what its message carries.

`timeoutSeconds` and `trigger.automationId` are present only when an Automation record governs the start
(`docs/automations.md`); a run started by hand has `trigger.kind` `manual` and a `MANUAL#...` sort key.

Every request carries a **`wakeKey`**, and a request without a well-formed one is refused before anything is recorded.
The key says what the wake is about: `<owner>|<subject id>|<subject version>|<what>` for a change (a Story at a version
entering a stage; a Reference has no versions and says `unversioned`), `<owner>|schedule|<scheduled time>` for a timer,
`<owner>|manual|<request id>` for a person's request (Run now, or a command-line run). The owner is the automation's id, or
`procedure:<procedure key>` when no automation governs the start. The builders are in `src/papyrus_content/wake_keys.py`.

For each request, the runner does these steps:

1. It records a ProcedureRun in the newsroom through the external-execution path of
   `startNewsroomProcedureRun`, **before anything is loaded**. The record's id is derived from the wake key and it is
   created with a condition, with the status `started` and the key in `wakeKey`; the newsroom's parameter schema checks
   the input. A wake whose key already has a record comes back as a duplicate: the runner returns
   `runStatus: "duplicate"` with the first run's id, runs nothing, and touches neither the trigger row nor the story
   triggers (the first delivery did). A run that dies after this step leaves a `started` record with no outcome.
2. It loads the procedure's current version from the newsroom (`getNewsroomProcedureDefinition`). The
   version must be published and must be the version the record names. A procedure that cannot be loaded marks the
   record `failed` with the reason `not_runnable`, so it never stays `started` for a run that never began.
3. It downloads the version's `code` attachment (sort key `code`) and its skill files (further `code`
   attachments with sort key `skill:<path>`).
4. It writes the skills at their registered paths in a fresh working directory, so a procedure's
   `skills = {".claude/skills/..."}` resolves exactly as it does in the site repository.
5. It runs the procedure in a child process (`python -m papyrus_content.procedure_runner_child`) with
   every tool real. The child process has a deadline 60 seconds inside the Lambda's own, or the request's
   `timeoutSeconds` if that is shorter. The child reports the model usage of each call.
6. It updates the ProcedureRun to `completed` with the procedure's output, or to `failed` with the error,
   and stores the usage and an estimated cost (`docs/automations.md`). A run that overruns the deadline is recorded
   as `failed` ("timed out"), never left `running`.
   Every finished run also records its **outcome**, one of `acted`, `nothing`, `asked`, `failed`, `unknown`, with a short
   reason code (`outcomeReason`), plus the automation and the subject (story and version, or Reference) it was started for.
   `runStatus` is the mechanics; the outcome is what came of it. A procedure that looked and found nothing returns
   `run_outcome: "nothing"` with a `run_outcome_reason` code such as `no_new_filing` (a procedure must declare both fields in its
   `output`, because Tactus drops undeclared output keys; `procedures/newsroom/reference_curation.tac` does, and ends `nothing` with
   `already_curated` or `in_progress`); a procedure that returns neither did its work (`acted`). **`asked` is never a procedure's own
   word.** A procedure that needs a person's leave names the operations it wants in `gate_operations` and does none of them; the runner
   asks the one gate about each (`agent_gate/run_end.py`, on the policy it read for the run). If a person must do or approve one, the
   review-request code files one hard-gate review request on the run (`gate-<run id>`) and the run ends `asked` with the reason
   `human_required`, whatever word the procedure declared. If the operation is one no agent may do, the run ends `failed` with
   `gate_blocked`. Every answer, in order, with the policy version and the id of the request filed, is stored under `gate` in the
   run's `output` (kept on a run the gate stopped). A person's own run has no policy, so no gate is asked. A person's answer to that
   request is a change that wakes the agent that asked (`change_feeds.py`), and the runner reads the answer again from the records
   (`agent_gate/review_answers.py`, PPY-ecf852): an approval runs the procedure again with the answer under `review` in its input, and the
   operations the asking run's gate said a person must approve are allowed for that run only (each gate answer records `approvedIn`, the request);
   a rejection runs nothing and ends `nothing` with `review_rejected` and the person's words as the summary; feedback runs the procedure with the
   answer in its input and approves nothing. The request's `appliedIn` names the run that used the answer, and an answer already used runs nothing
   (`answer_already_applied`). A wake for a request or asking run that cannot be read is `failed` with `answer_unreadable`. A `nothing` or `asked`
   without a reason, or any other value, is recorded as `failed` with the reason `invalid_outcome`. A procedure error is
   `failed` with `procedure_error` (`timed_out` for a deadline). `unknown` is never set here: only settling an interrupted
   run sets it. Runs recorded before outcomes have none and are shown as "Recorded before outcomes"; they are not rewritten.
   `papyrus procedures runs list` and the console show each outcome as a word with a mark (✓ Did it, – Nothing to do, ? Asked,
   ✗ Failed, ! Outcome unknown). **Release order:** the site backend (which carries the new `ProcedureRun` fields,
   including `wakeKey`) goes out before the runner image and the CLI that write them.
7. **Before anything is loaded, the runner reads the site's agent policy** (PPY-c8175e; `agent_policy/run_gate.py`). It reads the
   automation named by the request's trigger and its `responsibility`, then the site's policy document (the live version only: the
   `SiteDocument` row, the live `SiteDocumentVersion` row, and the version's body from S3, all by key), and asks `decide_start`.
   The site's own record says where the policy is (`tenantId`, `siteBucket`), or the message while the site has no record; a request with no tenant is refused and starts nothing. The router's validator refuses a publication that has procedure triggers without them, so a router config file that names a trigger and no policy location fails its tests and its deploy. Run now refuses a publication without them up front, and a wake without them that reaches the runner anyway has its run record made, failed with the reason `no_site_policy` and the automation's id, so the automation's run list shows it (not only the monitoring row).
   * No automation named, or an automation with no `responsibility` (not yet adopted with `papyrus procedures adopt`): the run
     record is finished as `nothing` with the reason `not_adopted`.
   * The responsibility is `off` (including a responsibility the policy does not name, and a site with no policy document) or
     paused (the site or the agent): `nothing` with the reason `rung_off` or `paused`, and the words in `resultSummary`.
   * Either way nothing is loaded or run, no story is advanced, and the record names the `responsibility`, `policyVersion` and
     `rung` it was decided under. A run that starts records the same three fields on its finished record.
   * A policy that cannot be read (S3 or the API fails, or the body does not match its hash) fails the run with the reason
     `policy_unreadable`. There is no fallback that starts a run anyway.
   * A run a person starts in their own session (`papyrus stories localizations create`) uses `PersonStart`: a person's action is never limited by
     an agent's rung, and its record carries no responsibility or rung.
   * **An agent's run knows its own policy.** When the decision starts a run, the runner puts one entry in the child's environment, `PAPYRUS_AGENT_RUN`
     (`agent_gate/run_context.py`): the run id, the responsibility, the policy as read for this run and the moment the child is stopped. A procedure that must
     write through the gate while it works (the rating agent writes a rating only at a rung that allows it) builds its `GateRun` from that, so the gate it asks
     is the one gate over the one policy the run was decided under, and no rung is written into a procedure. A person's own run has no such entry, and a
     procedure that needs one refuses to run without it.
   * **An agent's run starts from the standard context** (PPY-dd0653; `agent_context.py`). After the policy and the spend checks and before anything is run, one loader
     builds the pack of the `agent` profile (see [context packs](newsroom-context-packs.md#the-standard-pack-every-agent-starts-from)) for the section of the Story the wake names
     (the publication, when the work sits in no section), lays the agent's rules (the registered definition's must-never lines, then its instructions) and then the site's
     added instructions (the `agent-additions` document) after them, and writes the result to `agent-context.json` in the run's working directory; the child's environment
     names it in `PAPYRUS_AGENT_CONTEXT`. The run's record keeps, under `context` in the output, the hash of what was given and the name, version and content hash of every
     guideline and instruction document it read (no text). A definition that is not registered on the automation, or a context that cannot be read, fails the run with the
     reason `context_unreadable` and runs nothing; a site's `agent-additions` that names a base rule fails it with `base_rule_removed`. Spec:
     `features_backend/agents/agent-context-load.feature`.
   The runner's role gains `s3:GetObject` on `tenants/*/site/agents/*` (the policy bodies). It also reads `tenants/*/site/lists/*` (the site's lists document, which the announce agent and the roundup assembler read; read only, PPY-0bb72a; spec `features_backend/agents/runner-reads-lists.feature`). **Before enforcement reaches a site**, adopt
   its automations and write their policy lines: see [releasing](releasing.md#enforcing-the-agent-policy-on-a-site).
8. When the request came from a trigger, it writes the run's id (`runId`) on the trigger's row in the monitoring table as soon as the run record exists, so a run
   that dies before the policy gate still leaves a row that names it (PPY-789531). The row moves to `running` once the policy gate lets the run begin, and the
   outcome (status, outcome, reason, error) is recorded there when it ends.

The runner signs its AppSync calls with its own role. The procedure tools in the child process do the
same (`PAPYRUS_GRAPHQL_AUTH=iam`). The OpenAI key comes from the publication's Amplify secret in SSM. The site's record names the parameter: the site's `agents.openAiKeyParameter` ([releasing](releasing.md#the-agents-model-key-the-parameter-a-site-names-ppy-8a374e-ppy-6af46b)). The runner's role may read only the parameters its template names (`AgentModelKeyParameters`); with none named the run has no key and fails closed.

**Signing in to OpenAI without a stored key** (PPY-c62354; `src/papyrus_content/openai_sign_in.py`, spec `features_backend/agents/openai-federation.feature`). A procedure named in the SSM parameter
`/papyrus/openai/federation` signs in with the runner's own role: AWS STS issues a five-minute token for the role (`sts:GetWebIdentityToken`, audience `https://api.openai.com/v1`), and OpenAI exchanges it for an
access token that lives at most an hour. The parameter holds identifiers, never a secret:

```json
{"identityProviderId": "idp_...", "serviceAccountId": "...", "procedureKeys": ["<site>.story-localize"]}
```

Every other procedure, and every procedure when the parameter does not exist, uses its site's stored key. A federated sign-in that fails stops the run; the stored key is never tried instead. Each run logs
`openaiSignIn` (`federation` or `stored_key`), and a federated one logs the token's lifetime and how long the sign-in took. Jobs started through the staff door, and workloads outside the runner, still use stored keys.

It needs two things once per AWS account: outbound identity federation switched on (`aws iam enable-outbound-web-identity-federation`, which returns the issuer URL), and, in OpenAI's dashboard (Organization settings,
Security, Workload Identity Provider), a provider with that issuer and the audience above, with a service account mapping whose `sub` is the runner's role ARN (the stack output `RunnerRoleArn`). To move a procedure, add its key
to the parameter; to move it back, remove the key. The runner reads the parameter at most once a minute, so neither needs a release.

The runner keeps no state of its own. A failure never starts a second run: the wake key's run record is created once,
and a second delivery of the same wake only finds it (`duplicate`).

## An agent's record writes go through the site's gated write door (PPY-eece43, slice E3)

The runner's role may call every field of a site's API, so the gate that runs in the tool's own process could be written around. Each record write an agent's run makes is therefore one
`agentGatedWrite` request (`agent_gate/door_client.py`, installed by `create_authoring_client` in any process that has a run context). The tool, or the handler of a table operation, says which
operations of the operation table the write is made under (`writing_for`), and the site's `content-actions` function (`agent_gate/door.py`):

1. reads the run's own `ProcedureRun` record: the responsibility is the one the runner recorded, and a request that names another, or another policy version, is refused;
2. reads the site's agent policy live and asks the one `GateRun` for every named operation, so a demotion applies at once. The answer records the version the run was decided under (`runPolicyVersion`)
   and the live one the gate used (`policyVersion`);
3. makes the write with its own rights only when every operation is `allowed`; otherwise it writes nothing and returns the gate's answer, which the client raises as `StoryWriteWouldDo` (the rung
   observe) or `StoryWriteRefused`.

The door writes one record at a time (AppSync stops a resolver after 30 seconds, and a tool may wait on a model) and never writes `SiteDocument` or `SiteDocumentVersion`, which hold the agent policy.
Each answer goes in the run's conduct log and on the run record under `output.conduct.door`: model, id, operations, whether it was made and both policy versions, never the words. Only an IAM
principal of the site's account may call the field. Spec: `features_backend/agents/runner-least-privilege.feature`.

A write made outside any `writing_for` block is refused (`UngatedWrite`): nothing says which operation the gate should be asked about. The one exception is the run's own bookkeeping, `ProcedureRun` and
`ReviewRequest` (`BOOKKEEPING_MODELS`), which is not an agent's work. The operations the writes are made under:

| Writer | Operations |
| --- | --- |
| The Story tools of `tactus_tools` | the tool's own (`STORY_WRITE_OPERATIONS`), and `stories_set_stage` when it is given a stage |
| Table operations run with a gate run (rating, handoffs, pictures) | the operation itself |
| The announce agent | `announcements_compose`, `announcements_deliver` (from the rung `prepare`) |
| The newsletter assembler | `announcements_assemble_issue` (from the rung `draft`) |
| The section agent | `references_section_assign` |
| The engine's move of a Story after a stage run (`finish_story_stage_run`) | `stories_save_version` for the bot's label, `stories_set_stage` for the move and its hop; the answers are printed as `doorWrites` and the run's own `gate` answer stays on the result |

**Release order:** the site backend (which carries the field) goes out before the runner image. A runner that sends a write to a backend without the field fails that write. The role is not narrowed
by this change: the runner can still reach every field, so the door is enforced by the client, not yet by IAM. What narrowing would break is written on the pull request that holds it back
(the engine's own follow-up runs, `deliver_due` and `review_deadline`, have no responsibility and write Deliveries and review requests with the runner's role).

## The wake queue

Every site has one FIFO queue, `papyrus-<site>-agent-wakes.fifo`, with a dead-letter queue, `papyrus-<site>-agent-wakes-dead-letters.fifo`, and an
alarm on it (PPY-567bf9; slice B1 of [the always-on agents design](design/always-on-agents-architecture.md)). The `<site>` is the site's brand
id, which is also its router publication id. They are in the site's `agents` stack (`amplify/agents/wake-queue.ts`), which a new site's first deploy
leaves out and its second deploy adds. The procedure runner is the queue's consumer: one message at a time (batch size 1), held for the whole run.

**A wake is one message**, `{"wake": {"key", "agent", "subject", "why"}, "request": {...}}` (`src/papyrus_content/agent_wakes.py`):

* `key` is the wake key. `agent` is its owner (the automation, or `procedure:<procedure key>`). `subject` is what it is about: the record, `schedule`, or the
  request id of a person's request. `why` is the trigger's own one-line summary.
* The **message group** is the agent plus its serial scope, which the wake's trigger carries from the agent definition's `serialBy`: `subject` (also the scope of a
  wake no definition governs) makes the subject the scope; `agent` makes one scope for the whole agent; `key:<name>` makes the scope the value in the trigger's
  `serialKey` (a channel account). Wakes of one group run one after the other, in order; wakes of different groups run at the same time. A `key:` wake with no
  `serialKey`, or a `serialBy` that is none of the three, is not a wake and is not sent. The wake records its `scope`. (The total concurrency from the model
  provider's limit, and the removal of `maxConcurrent` and the deferred sweep, are the rest of slice B4, PPY-a200ec; nothing is capped here.)
* The **deduplication id** is the wake key. SQS limits an id to 128 characters from a fixed set and a key may be 1000, so both ids are the SHA-256 of their text.
  SQS drops a repeat of the same id for five minutes. After that the run record's own condition drops it: the runner answers `duplicate` and runs nothing.

**What the runner does with a message.** It returns (the queue then deletes the message) only when the wake's run record exists: finished, refused
(`not_runnable`, `policy_unreadable`, `no_site_policy`), skipped by the policy, or the record of an earlier delivery of the same wake. If the message is not a well-formed wake, or no
record could be made (the site refused the start, or the runner died first), it raises, so the message stays and the queue delivers it again.

**The queue says which site a wake is for.** The runner serves every site in the account, so it does not take the site from the message alone. It reads the
queue's ARN from the record (`eventSourceARN`, set by SQS), takes `<site>` from the queue name `papyrus-<site>-agent-wakes.fifo`, and compares it with the
request's `publicationId` in the form queue names use. If they differ, or the record names no wake queue, the runner logs a failed outcome with the reason
`wake_site_rejected`, makes no run record, runs nothing and raises, so the message goes to the dead-letter queue and its alarm. The trigger row is marked failed
only when it belongs to the queue's own site. The endpoint, tenant, bucket and key parameter are checked against the site's own record (next section).

## The site's own record

Each site has one SSM parameter, `/papyrus/sites/<site>/runtime` (type `String`; `<site>` as in the queue's name), that says where the site is
(`src/papyrus_content/site_runtime_record.py`). It holds names and addresses, never a key:

```json
{"version": 1, "site": "distinctive", "appsyncEndpoint": "https://<api>.appsync-api.us-east-1.amazonaws.com/graphql", "tenantId": "distinctive",
 "siteBucket": "<media bucket>", "openaiKeyParameter": "/amplify/shared/<appId>/OPENAI_API_KEY", "providerKeyParameters": {"openai": "/amplify/shared/<appId>/OPENAI_API_KEY"}}
```

* **The deploy writes it.** `papyrus procedures sync-schedules`, which every site's production build runs, writes the record before it reconciles the schedules, and
  writes nothing when it is unchanged. The endpoint and bucket are the build's own. The key parameters are `agents.openAiKeyParameter` and the image provider's key, which
  the backend puts in `amplify_outputs.json` (`custom.agentRuntime`). A tenant or model key the build does not name is taken from the site's router publication. The step stops when
  the backend or the router publication is another site's, and refuses to take a tenant or key out of the record where the backend's output is missing. `--dry-run` and `--check` report a difference.
* **The runner reads it** for the site the queue's ARN names, and keeps it for a minute in the container. When the record is malformed or cannot be read, the
  wake is refused with `wake_site_rejected`, as above: nothing runs and the message goes to the dead-letter queue after its second delivery. A site with no record is the subject of
  [the two releases](#the-two-releases).
* **A message that still carries** `appsyncEndpoint`, `tenantId`, `siteBucket`, `openaiKeyParameter` or `providerKeyParameter` runs only if each equals the record
  (compared again with a fresh read first); otherwise it is refused in the same way. So a router publication must name the same key parameter as the record; the deploy step warns when one does not.
* `siteOrigin`, `siteUrls`, `deployApp` and `deployBranch` still come from the message.

**The two grants (IAM).** Neither has a condition; the resource is the limit.

| Who | Where | Action | Resource |
| --- | --- | --- | --- |
| The site's build role (`cms.buildRole: "scoped"`) | `WriteThisSitesRuntimeRecord`, `infra/amplify-app-shell/lib/build-role.ts` | `ssm:PutParameter`, and `ssm:GetParameter` to compare first | `arn:<partition>:ssm:<region>:<account>:parameter/papyrus/sites/<brand>/runtime` |
| The runner's role (the Lambda and the AgentCore runtime) | `SiteRuntimeRecords`, `infra/procedures/papyrus-procedure-runner.yaml` | `ssm:GetParameter` | `arn:<partition>:ssm:<region>:<account>:parameter/papyrus/sites/*/runtime` |

A build role that is still `administrator` already holds both actions on every parameter, so there the record is only as separate as that role is.

### The two releases

One constant, `SITE_RECORD_REQUIRED` in `src/papyrus_content/site_runtime_record.py`, says what the runner does with a wake of a site that has no record.

| Release | `SITE_RECORD_REQUIRED` | A site with a record | A site with no record |
| --- | --- | --- | --- |
| 1 | `False` | The record is used; a message that disagrees is refused | Runs as before, on the endpoint, tenant, bucket and key parameter of its message, and the runner logs a warning |
| 2 (now) | `True` | The same | Refused with `wake_site_rejected`; nothing runs |

In both, the queue must be the declared site's own, and a record that is malformed or cannot be read refuses the wake. Until a site has its record, its endpoint, tenant, bucket and key
parameter are as trustworthy as whoever may put a message on its queue, so release 2 is what closes that gap for every site.

The warning is one JSON line in the runner's log (`/aws/lambda/papyrus-procedure-runner`, and the AgentCore runtime's own log for a switched site) with `"level": "WARNING"`,
`"warning": "site_record_missing"`, the `site` and the missing `parameter`.

**Seeding the records (between the two releases).**

1. Release 1 updates the runner stack, which gives the runner's role its read grant with the code that uses it.
2. For each site whose build role is `scoped`, update its app-shell stack before the first build on release 1, so the build may write the record. Without the grant the build's
   `sync-schedules` step fails.
3. Bump each site to release 1. Its production build writes the record. For a site that is not bumped yet, an operator runs release 1's
   `papyrus procedures sync-schedules --brand <brand>` as the site's operator from the site's checkout, first with `--dry-run`. This also reconciles the site's schedules, as its build does.
4. A router publication that names another key parameter, endpoint, tenant or bucket than the site's record stops the step with the field and the `papyrus monitors update <monitor> --routing` fix, because the runner refuses its wakes. A refused wake writes its reason on the Run-now or trigger row.
5. Check that each site has its record: `aws ssm get-parameter --name /papyrus/sites/<site>/runtime`. Then watch the runner's log until no `site_record_missing` line has appeared
   for as long as the least frequent agent takes to run. A quiet site logs nothing, so the log alone does not prove that every site is seeded.

**Release 2 (now).** `SITE_RECORD_REQUIRED` is `True`. Every sender leaves `openaiKeyParameter` out of the wake: the run-now of an automation and of a site-wide agent, the stage-entered
starts, a router publication's procedure triggers, the schedules, the retry of a deferred start and the item change feed. The runner takes the key parameter from the site's record. A router publication
may still name one; the site's deploy fails when it differs from the record. To go back, set the constant to `False` and send the key parameter again.

**Settling an interrupted run (slice A3, `run_settle.py`).** On the message's second delivery (`ApproximateReceiveCount` 2) the runner finds its wake's run record already there. A
record still `started` with no outcome is a run whose first attempt died. If the wake's trigger carries `safeToRepeat: true` (copied from the agent definition by the change feed), the runner runs it once more under the same key,
on attempt 2, and the run ends with its own outcome. If the trigger says `false` or says nothing, the runner records `failed` with the outcome `unknown` and the reason `interrupted`, which puts the run on the attention list that
Today reads, runs nothing, and returns so the queue deletes the message. A record that already has an outcome, or a first delivery, is the `duplicate` answer as before. If settling itself raises, the message stays and its
third receive goes to the dead-letter queue. A wake that does not come from the change feed (a timer) does not carry `safeToRepeat` yet, so an interrupted timer run is settled `unknown`, never repeated. When settling itself dies on both deliveries (the message is dead-lettered), the monitor trigger row stays in flight; after its timeout, the grace and the settling delivery the router sends one wake of the same key with `settle: expired`, and the runner closes the record `failed`, outcome `unknown`, reason `expired`, running nothing ([automations](automations.md#how-a-run-counts-as-running-for-maxconcurrent), PPY-c2763e).

**Continuation (slice A6, `run_continuation.py`).** A unit of work that cannot finish in one run saves its progress on the records it changes and ends `acted` with
`run_next_wake_at` (a UTC instant) in its output. Before the run's record is written, the runner sets one follow-up timer for that time (`FollowUpTimers.schedule_continuation`; the runner role may create or move
`follow-up-*` entries in a site's `agent-schedules` group and pass that site's scheduler role, and nothing else of the scheduler). The next run is a wake of its own: key `<owner>|<subject>|<chain's first run id>|c<n>`, the same
trigger (so the same gate decides it, including the budget), its own run record and cost. A chain may continue `MAXIMUM_CONTINUATIONS` (8) times; the run that asks for a ninth ends `failed` with `continuation_limit_reached`. A
run whose timer cannot be set ends `failed` with `continuation_not_scheduled`, and a time that is not a UTC instant ends `failed` with `invalid_continuation`.

**Times that come from the runner, not from a guess.** The queue hides a received message for 960 seconds: the Lambda's 900 seconds (which hold the 60
seconds the runner keeps at the end to record the outcome) plus that margin once more, so a live run is never delivered to a second runner. A wake is
delivered at most twice (once to run, once to settle a run that died, slice A3); the third receive moves it to the dead-letter queue. Messages are kept 14 days.
`scripts/test-agents-stack.ts` fails if the queue's numbers differ from the runner template's `Timeout` and `SECONDS_KEPT_FOR_RECORDING`.

**The dead-letter queue is empty in normal operation.** Its alarm (`ApproximateNumberOfMessagesVisible` of 1 or more) reaches the operator through the account's alarm
listener. A message there is a wake nothing could run; the run record, if any, says why.

**Callers.** `agent_wakes.wake_sender()` is the one way to start a procedure. It finds the queue by the request's `publicationId`, and puts the wake on it. It
raises when the queue does not exist, and the caller records the start as failed (`startFailed`); nothing invokes the runner another way. The callers are the
monitoring router, `papyrus procedures run` and the console's Run now, the story-stage triggers (in the console function, the CLI and the runner after a
stage run) and translate-on-publish.

**Who may do what (IAM).** A site's functions (Run now, translate-on-publish) may look up and send to their own site's queue only. The monitoring router and the
runner may look up and send to every site's wake queue by the name pattern `papyrus-*-agent-wakes.fifo`; the runner may also receive, delete and read the
attributes of those queues (never the dead-letter queues, whose names do not match). No one but the runner may receive or delete a wake, and nothing
holds `lambda:InvokeFunction` on the runner any more.

**Enabling it on a site.** A site has a queue once it is on a release that carries this and has had its second deploy. Wakes for a site without a queue fail to start
(`startFailed`, with the queue's name). Release order: the runner and monitoring stacks (role statements, consumer, router) go in one quiet window with the sites'
bumps, as in [releasing](releasing.md); the queue's duplicate drop is shown once on a real site before the queue is used there (PPY-817340 proves the run record's once-only create).

## Running on AgentCore

A site's wakes can run in an Amazon Bedrock AgentCore runtime instead of inside the runner Lambda (`src/papyrus_content/agentcore_host.py`,
`agentcore_runtime.py`; spec `features_backend/agents/agentcore-host.feature`). This is the first step of moving agent runs to AgentCore; nothing
about a wake, its key, its run record, the policy, the spend brake or settling changes.

* **The switch** is one SSM parameter, `/papyrus/agent-runtime/switch`, holding the runtime's ARN and a comma-separated list of publication ids. Only
  the runtime's stack writes it (`infra/agent-runtime/papyrus-agent-runtime.yaml`, from its `Sites` parameter in `infra/pipeline/stacks.json`), so a
  site moves by a pull request and a release, never by hand. The runner Lambda reads it at most once a minute. A site that is not named, and every
  site while the parameter does not exist or cannot be read, runs in the Lambda exactly as before. Taking a site out of the list moves it back.
  `PAPYRUS_AGENTCORE_RUNTIME_ARN` and `PAPYRUS_AGENTCORE_SITES` in the environment override the parameter, for tests.
* **The Lambda still consumes the queue and holds the message.** For a switched site it does no work: it sends the queue's event to the runtime in
  one synchronous `InvokeAgentRuntime` request and answers the queue with the runtime's answer. It makes one attempt, because a second would run the
  procedure's actions again.
* **The runtime runs the same code.** Its application (`papyrus_content.agentcore_runtime:app`) calls `procedure_runner.run_wake`, the function the
  Lambda runs, in a worker thread. A run that raises there raises in the Lambda, and a runtime that does not answer raises too, so the message stays on
  the queue and its second delivery settles the wake as it does today.
* **One wake is one session.** The session id is the SHA-256 of the wake key, so the delivery that settles a wake reaches the session that ran it.
* **Time.** The Lambda tells the runtime the moment it must be done, 20 seconds before the Lambda's own end, so the answer always arrives and no run
  outlives its message. The limit of about 14 minutes still holds in this step, because the request is synchronous.

* **The runtime is the runner under another roof.** It runs as the runner's role (the runner stack's `RunnerRoleArn` output; the role trusts AgentCore
  for the one runtime named `papyrus_agent_runtime`), on arm64 and Python 3.13, from a zip the release builds with `infra/agent-runtime/build_package.py`:
  the runner image's requirements read from `infra/procedures/Dockerfile`, Tactus with its AgentCore adapter, the corpora, and a `main.py` that starts
  the application. The zip is named by a hash of its inputs, is uploaded once beside the monitoring zips, and is refused over the service's limits
  (250 MB zipped, 750 MB unpacked; it is about 125 and 383 MB). `python infra/agent-runtime/build_package.py --build OUT.zip` builds it locally.
* **The pipeline** may create a runtime only with the `anthus:app=papyrus` tag and may change only the one named `papyrus_agent_runtime`
  (`AgentRuntimePolicy` in `infra/pipeline/papyrus-stack-pipeline.yaml`). Spec: `features_backend/agents/agent-runtime-in-the-pipeline.feature`.

* **The stack** is `papyrus-agent-runtime` in `infra/pipeline/stacks.json`, after the runner stack it reads the role from. A release creates it
  and updates it like the other shared stacks. Its `Sites` parameter names the publication ids that run there: `machines-on-machines` alone, the
  first site (PPY-df594e). Another site moves when a pull request adds its id, and moves back when its id is taken out.

Not yet: runs longer than 15 minutes.

## The Item change feed

A DynamoDB stream on the Item table (switched on with the `agents` stack that reads it, never in a new site's first deploy) invokes the feed function
(`amplify/agents/item-change-feed.ts`, `amplify/functions/item-change-feed/handler.py`, `src/papyrus_content/item_change_feed.py`; slice B2, PPY-8a374e). For each
record it normalizes the change (a version created, a stage entered, a checklist step's new state), finds the agents that listen in the site's listener index
(one document, read by its live version; see [automations](automations.md#the-listener-index-and-the-item-change-feed)), and puts one wake on the site's queue for
each through `agent_wakes.send_wake`. The key is `<agent>|<lineage>|<version>|<what>`, so a stream record delivered twice makes the same keys and starts nothing
twice (the queue drops the repeat for five minutes, the run record's condition after that). Whoever wrote the change (the console board, the command line, an agent,
a person) the record is the same. An agent's own change never wakes that agent, a change nobody listens for sends nothing, and nothing lists a table. A record whose
wakes cannot all be sent is reported failed and Lambda retries from it. The Item table had no stream and no reader before; it holds one reader now, the feed.

## Proving the once-only create on a real site

The newsroom function (`amplify/functions/procedure-action/handler.ts`) answers a wake key that already has its run as
`duplicate: true`. It recognises the data API's refusal of the second create by its error type, the conditional-check failure
(`DynamoDB:ConditionalCheckFailedException`), or by its text, also when either is nested inside another error. Any other error is thrown, so
an answer it does not recognise is a failed start and never a second run. The scenarios in `features/wake-key-duplicate.feature` call the
handler with each shape of that error. They use an in-memory data client, so they cannot show what the real data API sends. A site that
runs the wake queue must have the real answer shown once: `papyrus procedures check-wake-guard`.

The check asks the site to start one wake key twice as the signed-in person. The wake key is `procedure:<procedure key>|manual|wake-guard-check-<time>`:
no automation, router or schedule ever builds a key like it. The start is the external-execution path, so **no procedure is loaded or run**.
The first start makes one `ProcedureRun` record; the second must answer `duplicate: true` with the same run id. The command then
finishes the record as `completed`, outcome `nothing`, reason `wake_guard_check`, so it does not sit `started`. It stays on the site as the
evidence: nothing deletes it, and it holds no text beyond the one-line summary.

Run it on one site that is on a release with wake keys (5.130 or later), as a signed-in admin, in this order. `<procedure key>` is any
published procedure with no required parameter; a procedure with one is refused at the parameter check and nothing is written.

```
papyrus --site <site> procedures check-wake-guard --procedure-key <procedure key> --dry-run
papyrus --site <site> procedures check-wake-guard --procedure-key <procedure key> --json
```

The first line writes nothing and prints the wake key it would use:

```
procedures	check-wake-guard	dry-run	procedure:<procedure key>|manual|wake-guard-check-<time>
```

The second prints, and exits 0 only when the second answer was a duplicate of the first run:

```
{"ok": true, "command": "procedures check-wake-guard", "status": "proved", "wakeKey": "procedure:<procedure key>|manual|wake-guard-check-<time>",
 "runId": "procedure-run-wake-<32 hex digits>",
 "answers": {"first": {"duplicate": false, "runId": "procedure-run-wake-<32 hex>", ...}, "second": {"duplicate": true, "runId": "procedure-run-wake-<32 hex>", "runStatus": "started", ...}}}
```

If the site answers anything else, the command exits non-zero with `Expected created, then duplicate of <run id>; got ...` and still finishes the first
record. Record the JSON on PPY-a5513c and PPY-567bf9. A second look at the site (`papyrus procedures runs list`, or the console's recent runs
for the procedure) shows exactly one record for that wake key, with the outcome `nothing` and the reason `wake_guard_check`. Run it again with a
new time in the key for another proof; never reuse a request id.

## Registering procedures: the deploy does it

Procedures live in Git, and a site's deploy registers them. The Amplify build of a site runs `papyrus procedures seed-required` right
after `papyrus-infra backend-deploy` (the generated production build spec, `infra/amplify-app-shell/lib/build-specs.ts`), as the build role on
the operator lane (`PAPYRUS_GRAPHQL_AUTH=iam`) with `PAPYRUS_ROOT` at the site's checkout. Nothing is seeded by hand and there is no
`npm run seed:amplify` step for a deployed site (that script still seeds a personal sandbox). The console only views and runs them.

What it registers:

- **Every core procedure**: all 15 kinds in `papyrus-required-procedures.json` (the registry; `procedures` maps each kind to its file in the
  wheel, `procedureMetadata` holds each kind's title, category, description, parameter schema and defaults, so there is one source). The CLI
  aliases in `requiredCliProcedures` are only a subset of the kinds.
- **The site's own procedures**, listed in `papyrus-site-procedures.json` at the site's root (a site without the file has none):

```json
{
  "version": 1,
  "procedures": {"distinctive.ttab.ruling-analysis": "procedures/ttab_ruling_analysis.tac"}
}
```

Each site file declares its kind on its first line (`-- papyrus-procedure-kind: distinctive.ttab.ruling-analysis`), as the core files do.
A site procedure is registered the way `papyrus procedures register` always did it: Tactus validates it, its `input` block becomes the
parameter schema and defaults, every skill directory its agents name (each with a `SKILL.md`) is stored beside it, and the version is
published. The definition's category is `site`.

The rules, each of which stops the deploy step with a plain error and writes nothing:

- A site kind cannot take a core kind's name. To replace a core procedure on purpose, the site lists the kind under `"overrides"`; its
  version then goes on the core definition and the core source is not written for that site.
- A kind with no file, a file that declares another kind or none, a core kind with no metadata, or an unknown default token is refused.
- A registry that is not valid JSON or is not `"version": 1` is refused.

Unchanged procedures write nothing. A version's id carries a digest of the source, the skill files and (for a core procedure) its metadata,
so the same Git state is never written twice; a change publishes a new version (version numbers count up) and archives the previous one.

The first deploy that carries this registers the 15 core procedures on every site, and it is not quiet: each procedure registered earlier by
the old seed (`procedure-version-<kind>-1`) gets a new digest version, because the kind header was added to ten of the files, and the kinds
that were never seeded (`story.localize`, `references.curate`, `story.editor-review`, `newsroom.copywriter`, `newsroom.editor`,
`newsroom.researcher`, `ingestion.reference.register`) are created. After that a deploy reports every kind unchanged until a file or its metadata
changes.

Before a deploy, and in CI, read-only checks:

```bash
papyrus procedures seed-required --dry-run --json   # reads the backend; says new, changed or unchanged for each procedure; writes nothing
papyrus procedures seed-required --check            # the same read, and exits non-zero naming every procedure that differs from Git
```

`--check` is the drift check: a published version that differs from the file in Git, or a procedure that was never registered, fails it.
`--root DIR` names the site's checkout (default: the current folder) and `--site-registry FILE` names another registry file.

The worked example is Distinctive Mark's TTAB ruling analysis (`distinctive.ttab.ruling-analysis`, the procedure
`distinctive.ttab` starts): `procedures/ttab_ruling_analysis.tac` and `.claude/skills/ttab-ruling-analysis/` in its repository, listed in its
`papyrus-site-procedures.json` as above. Moving Distinctive onto this contract (the file, the kind line, the next deploy) is that site's own
story. Until then, registering one procedure by hand is still possible and uses the same code:

```bash
papyrus procedures register --file procedures/ttab_ruling_analysis.tac --key distinctive.ttab.ruling-analysis
```

Use `--dry-run --json` there to see the schema and skill files without writing anything.

The hosted tools run the same command for the site's admin, with the file sent as `fileText`. They carry no Tactus, so they send the source to
this Lambda under its `check` alias, where it checks a procedure's source in a separate process, with no credentials and no network, never runs
the procedure, and answers no wake. The runner decides this from the ARN it was invoked by, never from the message. The tools function's role may
invoke that alias and nothing else of the runner. Where the alias does not exist yet, the command says the check could not be made and registers
nothing. A procedure whose agents name skill folders is registered from the
command line, in the checkout that holds them.

## Starting a procedure from a monitor

A router publication may list `procedureTriggers` (`CONFIG#router`; see `docs/monitoring-cloud.md`):

```json
{
  "publicationId": "distinctive",
  "appsyncEndpoint": "https://<api>.appsync-api.us-east-1.amazonaws.com/graphql",
  "openaiKeyParameter": "/amplify/shared/<appId>/OPENAI_API_KEY",
  "procedureTriggers": [
    {"procedureKey": "distinctive.ttab.ruling-analysis",
     "input": {"proceeding": "{sourceIdPrefix}", "opinion_url": "{documentUrl}"}}
  ]
}
```

Input values are templates over the delivered item. These placeholders are available:

| Placeholder | Value |
|---|---|
| `sourceId` | The item's source id |
| `sourceIdPrefix` | The part of the source id before the first `-`. For a TTAB decision, this is the proceeding number. |
| `canonicalUrl` | The item's canonical URL (the identity used for matching, which may not download) |
| `documentUrl` | The address that downloads the document: the item's first alias, or its canonical URL when it has none. For a TTAB decision, this is the Reading Room PDF address in the form the site itself links. |
| `sourceItemUrl` | The item's source page URL |
| `title` | The item's title |
| `publishedAt` | When the source published the item |
| `referenceId` | The id of the delivered Reference |
| `publicationId` | The publication's id |
| `corpusId` | The publication's corpus id |

After a delivery succeeds, the router handles each trigger like this:

- **The Reference already existed** (it matched an earlier Reference by URL or alias): nothing starts,
  because the decision may already have coverage. The router writes a `TRIGGER#<publication>#<procedureKey>#<sourceId>`
  row with status `notTriggered`.
- **Otherwise**: the router writes that row with status `starting`, only if no row exists, and invokes the
  runner asynchronously. The row then moves to `started`, or to `startFailed` with the error. The runner
  later sets it to `completed`, `failed` or `notRunnable`.

The router never waits for a run, and a failed start never fails the delivery. Because the row is written
only once, a source item starts each procedure at most once, even when it is redelivered or redesignated.
The run receipt counts `proceduresStarted`, `procedureStartFailed` and `procedureNotTriggered`.

An automation record (`docs/automations.md`) mirrors a trigger like this one, shows its run history and governs it:
the router reads the record before each start (a disabled automation starts nothing, one at its limit refuses, its
timeout goes with the request), and falls back to starting as described here when there is no record or it cannot be read.

To run a procedure again for an item, delete its `TRIGGER#` row and invoke the runner with the request
stored on that row.

## The spend brake and the halt switch

Spend is checked before a run, not only counted after it (`src/papyrus_content/spend_brake.py`). After the site's policy says a run may start and before anything is loaded, the runner asks the spend ledger. A run is refused, recorded as `nothing` with a reason code, and never executed when:

* `halted`: a halt row is set for every site or for this site. This is the kill switch. Set it with `spend_ledger.set_halt(table, tenant_id=None | "<site>", reason=..., by=...)` or by putting an item with `pk = SPEND#HALT#ALL` (or `SPEND#HALT#<site>`), `sk = HALT` and a `reason` into the monitoring table; delete the item (`spend_ledger.clear_halt`) to start runs again.
* `budget_reached`: the ledger's `ai` total for the site's current cycle and what is set aside for work under way are at `site.budget.amountUsd` in the agent policy, or would go over it with this job's estimate ([the spend ledger](spend-ledger.md)). A site with no budget gets $10 a month (owner decision 2026-11-22) (`PROCEDURE_RUNNER_DEFAULT_BUDGET_USD` changes the default), so no site is unlimited. Only paid work reads the budget: a run whose registered definition says `paid: false`, confirmed as below, starts at the budget (any other run counts as paid). `papyrus images generate` queues a round that comes under the same budget: a round with no room is not made, and each of its pictures says why. A paid wake at the budget is not recorded as `nothing`: it waits (below).
* `spend_unreadable`: the ledger cannot be read or the runner has no table. The brake fails closed.

### Free work is confirmed

`paid: false` counts when the engine ships the definition that way (`hygiene`, `announce`) or when `Automation.freeWorkApproval` matches the row's procedure and definition. Admins and the deploy write that field: `apply-definitions` approves the free definitions a site keeps in Git, and an admin approves another with the command below. A changed procedure or definition needs a new approval. Without one the agent's runs count as paid.

```
python -m papyrus_content.agent_policy.free_work list                  # agents that say paid: false and count as paid
python -m papyrus_content.agent_policy.free_work approve <id> [--apply]
python -m papyrus_content.agent_policy.free_work --site <site> report [--json]
```

`report` only reads. It names each automation that would change from free to paid and why, its runs in the last 14 days, a normal week at the estimate and as recorded, and whether that week fits in the site's budget. It prints to the terminal.

**Release order:** the site backend (which carries the field) goes out before `apply-definitions` writes approvals. Until both are done a site's own free agents count as paid, and `list` names them.

### At the budget, paid work waits (PPY-9376f8, slice G2)

`src/papyrus_content/spend_stop.py`. A paid wake at the budget is held, not lost:

* Its run record becomes `runStatus: waiting` with `waitingFor: budget cycle`, `dueAt` at the next cycle start (the next day, the next Monday or the first of the next month, UTC) and `wake`, the runner's request, so it can run again. The run list shows `‖ Waiting (budget cycle) until <dueAt>`.
* One follow-up timer per site and cycle (`follow-up-<digest of budget-cycle:<tenant>|<dueAt>>` in the site's schedule group) is due at that start; its message is the latest wake that waited.
* One flag per cycle tells the admins: the ReviewRequest `rr-budget-<period>-<cycle start>` (mode `flag`). Every later wake in the cycle finds it and raises no other.
* **Release.** When the timer's wake arrives and the budget allows paid work, it runs nothing itself: it reads the site's waiting runs from the run status index (`runStatus = waiting`, oldest request first) and puts each wake back on the queue, marked `trigger.releasedFrom: budget cycle`, in that order, each with its own deduplication id. A released wake finds its record waiting, sets it back to `started` and runs under its own key; a copy delivered again finds the record no longer waiting and is a duplicate. A released wake re-checks the budget, so one that is still reached waits again for the next cycle.
* **Raising the budget** is an admin's decision, made by a person in the newsroom console or by an agent in an admin's session with `papyrus procedures set-budget --apply`: Administration, Automation (`/newsroom/administration/automations`), the AI budget card. It shows the budget now (or the $10 a month every site without one gets) and the wakes waiting for it, and has a form for the amount, the period and a required reason. **Preview the change** names the budget before and after, the policy version it would be and the waiting wakes, and writes nothing; **Save the budget** keeps it as a new policy version with who, when and why and puts every waiting wake back on the site's queue, oldest first. The console sends `agents_budget` and `agents_set_budget` (`apply` false for the preview) to the site's `agent-policy` function (`agent_policy/console_budget.py`), admins only and only through the console's own app client, and the function releases the wakes with its own role (it reads the run status index and sends to the site's own wake queue, as a resume does); a release that fails after the save says so and the budget stays saved. The command `papyrus --site SITE procedures set-budget --amount USD --period day|week|month --reason TEXT [--apply]` runs the same change, and an admin's CLI or MCP session, a person's or an agent's, applies it the same as the console does (Ryan, 2026-12-14). The per-agent figure (`--agent R --per-run USD`) is not in the console. The console does not show the spend so far this cycle: the ledger is not readable by the function.

A run is not stopped part way, so one that costs more than its estimate can end over the budget by the difference. A site's own pause (`site.paused` in the agent policy) remains the per-site stop that needs no table access.

### Unusual cost is flagged, never stopped (PPY-eef85d, slice G3)

`src/papyrus_content/unusual_cost.py`. After a run, and before its cost is added to the ledger, the runner judges the cost against the agent's own history:

* **The history** is three running sums in the spend ledger (`pk = SPEND#<tenant>#ai:<responsibility>#history`, `sk = RUNS`): how many fully priced runs, and the sum and the sum of squares of the natural logarithm of each run's cost in millionths of a dollar. They are added in the same transaction as the run's ledger markers, so a redelivered wake adds once. A run with an unpriced call or no cost stays out of it. No run record is read.
* **The statistic.** A run is unusual when its log cost is above the one-sided upper prediction bound for one more run from that history at a tail probability of one in a thousand: `mean + t(0.999, n-1) * sd * sqrt(1 + 1/n)` over the log costs. Costs multiply, so their logarithm is close to normal; Student's t makes the bound wider when the history is short. With fewer than two earlier priced runs, or no spread among them, the run is not judged and the log line says why.
* **The owner's per-run budget** is `agents.<responsibility>.budgetUsdPerRun` in the agent policy (`papyrus procedures set-budget --agent R --per-run USD --reason TEXT [--apply]`, an admin who is a person). A run over it is flagged the same way.
* **One flag a run**: the ReviewRequest `rr-run-cost-<digest of the run id>` (mode `flag`, subject `automation_run`), with the cost, the earlier runs, the typical (geometric mean) cost and the bound, and the words "The run was not stopped." Nothing waits on it. The runner prints `{"unusualCost": "flagged" | "judged" | "not judged", ...}` for every run that spent anything.

The monitoring router's monitor-stories job does not run through the procedure runner, but its paid work goes through the same brake, ledger and flag (`monitor_stories_spend.py`, PPY-45c2ef; spec `features_backend/monitoring/monitor-stories-spend.feature`). Its fixed 0.50 dollar backstops are gone.

* **Two agents.** `monitor_stories` is the drafting: one queued step (one pack or one single item) is one run, or the whole in-process drafting of a publication for a router with no story queue. `monitor_stories_index` is one daily plan's vector pass (its embedding requests). Their costs differ by orders of magnitude, so each has its own history; `papyrus procedures set-budget --agent monitor_stories --per-run USD` sets an owner's per-run figure as for any agent.
* **The brake.** The plan of a publication asks `SpendBrake` before its vector pass, and each step asks again before it drafts. Halted, nothing starts (`not_started`, `halted`). At the site's budget nothing paid starts (`waiting`, `budget_reached`, with `dueAt` the next cycle start) and the cycle's one flag `rr-budget-<period>-<start>` is raised, the same flag the runner's waiting wakes raise. A step that waits records a DONE row saying so, the plan finishes (`heldBackSteps`, `heldBackBy`, and no curation flag), and the candidate, neither drafted nor rejected, is planned again by the first daily plan under the budget: the next cycle, or the next morning after a person raises the budget. A ledger or a policy that cannot be read starts nothing (`spend_unreadable`, `policy_unreadable`); a step then goes back to the queue.
* **The ledger and the flag.** Each run's calls and cost are added to the site's `ai` scope and the agent's scope with `unusual_cost.watch_run`, once by the run id (a step's id names its plan, its number and its try, and is kept on the step's DONE row so a redelivered message counts it again as a no-op). A model with no price makes every call unpriced, never free.
* **Where the site is.** The ledger's site is the router publication's `tenantId`; the policy is read from its `siteBucket` through the site's API (`getSiteDocument`, `getSiteDocumentVersion` and the body under `tenants/*/site/agents/`, granted to the router and story worker roles). A publication on a site with no tenant names neither: it has no agent policy, so it is counted as its own site, `publication:<publicationId>`, under the default monthly budget (`spend_brake.DEFAULT_BUDGET_USD`), with the halt switch and the flags. A router entry that names one and not the other does not start its monitor stories (`not_located`) and says which is missing.

## Who changes the agent policy

A signed-in admin changes the agent policy (the console's rung board, pause and resume, announcement review and AI budget controls; `papyrus procedures set-rung --apply`, pause, resume, loop limit, overrides) only through the site's `agent-policy` function (`agentPolicyChange`). The function checks that the caller is an admin, whoever holds the token (a person on the console, or an agent in an admin's CLI or MCP session; Ryan, 2026-12-14). No client id or person declaration is read. Operators with AWS credentials write directly, as the deploy does, on the operator lane (`--auth iam`). Note `set-rung --id` names an agent definition the command can load, so a site's own agent (`papyrus-site-agents/`) is found by running it from the site's checkout or with `--dir`.

## Jobs: work a person starts through the staff door

A job is work an editor or an admin starts on their own sign-in and the runner does. It needs no AWS login. `procedures catch-up --send` is the first one.

**The registry.** Each kind of job is declared once in `src/papyrus_content/job_kinds/`: its command, its input fields with the pattern each must match, the least role that may
start it, whether it is paid, what is set aside for it, its cost limit and its time limit. The staff door and the runner read the same registry. A caller never gives any of these.

**The door** (`src/papyrus_content/door_ops/jobs.py`) has four operations: `job.start`, `job.get`, `job.list` and `job.cancel`. They read and change only `job:` runs of the site.
A start checks the role and the input, creates the run record, and puts one wake on the site's own queue. It builds every field of the wake itself. A kind has one active run at a
time, so a second start is refused and names the first.

**The run record** is a `ProcedureRun` like any other. Its `procedureKey` is `job:<kind>` and its id is `job-<kind>-<number>`. `requestedBy` names the person, and the agent when one
acted for them. The run's stored body and the door's audit record name them too. Read it with `papyrus procedures runs show <run id>`, or list a kind with
`papyrus procedures runs list job:<kind>`.

| Status | Meaning |
|---|---|
| `queued` | The door recorded it and no runner has taken it. After 30 minutes the next start closes it as `never_started` |
| `started` | A runner took it |
| `running` | Its work was handed to the knowledge pipeline. The sweep of expired runs does not close it, and its money stays set aside until the kind's own time limit |
| `completed`, `failed` | It ended. `outcomeReason` says why when it did nothing: `canceled`, `budget_reached`, `newsroom_on_hold`, `paused`. A knowledge run can also end as `not_available`, `cost_cap`, `pipeline_failed` or `expired` |

**The runner** (`job_kinds/runner.py`) takes the site from the queue and needs the site's own record, even while other wakes may still run without one. It compares the wake with the
run record and refuses a difference. It then checks the kind, the role, the input, the hold, the site's pause and the budget again before the command runs. A job never waits for the
next budget cycle: at the budget it ends as `budget_reached` and does not start by itself later. The command runs in a child process and checks between units of work whether a cancel
was asked for and whether its cost limit is reached.

**The knowledge run** (`knowledge runs start`, kind `knowledge-run`) is an admin's and is done by the site's knowledge pipeline, not in the runner. The runner takes the pipeline's
name from the ARN of the queue that delivered the wake (`papyrus-<site>-knowledge-run`), and sends it no input, so the machine runs for its own publication (the one its weekly run uses), under the run's id as the execution's name. So a
caller cannot name another pipeline or a stage, and one run is started once. The runner then sets a follow-up timer and looks every half hour whether the pipeline has ended. When it
has, the runner closes the run and replaces the money set aside with the cost the pipeline recorded, or charges what was set aside when it recorded none. A run that has not ended
after 61 hours is closed as `unknown` with the reason `expired`, and charged. A site with no pipeline of that name gets `not_available` and pays nothing.

The runner also stops the pipeline's execution, so that it cannot go on spending, in two cases:

- **The run expired.** The runner stops the execution with the cause `job expired`. If the stop fails, the run is still closed and charged, and the stop is tried every half hour for a day.
- **The run was canceled after it started.** At its next look, at most half an hour after the cancel, the runner stops the execution with the cause `job cancelled` and closes the run as
  `canceled`. The recorded cost replaces the money set aside. When no model call is recorded yet, all of it is charged, because the stage that was cut off may have made some. After a
  recorded call, the calls of the stage that was cut off are not counted. If the stop fails, the run stays open and the next look tries again.

A newsroom hold does not delay a stop. Only the run record waits for the end of the hold. A stopped execution counts as aborted, so it sets off the knowledge run's failure alarm.

The runner's role has three rights for this, `StartKnowledgeRuns`, `ReadKnowledgeRunsOfJobs` and `StopKnowledgeRunsOfJobs`; no door has any of them. The last allows only
`states:StopExecution`, on `execution:papyrus-*-knowledge-run:job-*`. The most it can do if misused is abort knowledge runs that jobs started, at any site with a pipeline in the runner's
account. It cannot stop a scheduled run, because no scheduled execution has a name that starts with `job-`, and it cannot touch another state machine. An execution that an operator names
`job-...` by hand could be stopped too, so do not use that prefix. IAM does not limit the right to one site: the code does, by taking the site from the queue and the name from the run record.

**The prefix `job:` is reserved.** A procedure cannot be registered or started under it, and the runner refuses a wake that uses it without the job's own block.

**Order of release.** Release the runner first, then each site's backend, then the CLI. A runner that does not know a kind or its version closes the run as `unknown_kind`.

## Deploying

The release deploys the runner, like every shared stack: a merge to `main` builds the image and updates the stack (`.github/workflows/stack-deploy.yml`, `infra/pipeline/stacks.json`). Nothing is built, pushed or applied by hand.

- **The image.** `infra/procedures/build_image.py` builds the arm64 image from `infra/procedures/Dockerfile` and pushes it to the `papyrus-procedure-runner` repository. Its tag is `src-` plus a hash of
  everything the Dockerfile copies (`pyproject.toml`, `README.md`, `LICENSE`, `src/`, `corpora/`) and the Dockerfile, so a change to the code is a new image and an unchanged tree reuses the old one: the image cannot go stale. The stack receives the image by digest as `ImageUri`.
- **The repository** is the stack `papyrus-procedure-runner-repository`. The repository existed before the pipeline; the first release imports it, and the stack retains it.
- **The role.** Besides the grants below, the runner's role receives from, deletes from and sends to the site wake queues by the name pattern, and it holds no `lambda:InvokeFunction`.
- **The grants.** The runner's role may call each site's API: the stack takes one list, `NewsroomApiIds`. Papyrus's release joins the `ApiId...` outputs of the `papyrus-monitoring` stack into it (the `join` parameter form of `stack_deploy.py`), so no API id is written in Git.
- **Another account.** A site in an account other than papyrus-production gets its runner from its own account pipeline, not from this release: the same template, built from the deployment's pinned Papyrus, with the account's monitoring table and its sites' API ids discovered at deploy time ([account pipeline](account-pipeline.md#shared-services-in-a-deployment-account), PPY-31e4dd).
- **The router.** The router role may put wakes on the site queues (`RouterWakeQueuePolicy`). Register the site's procedure (above), and add `openaiKeyParameter` and `procedureTriggers` to its
  router publication of `hn`'s router config in the table (`papyrus monitors update hn --scope all --routing`: [router config in the table](monitoring-cloud.md#router-config-in-the-table)).

To run a procedure by hand, use `papyrus procedures run` (or Run now in the console), which puts the wake on the site's queue. Nothing invokes the runner directly.

## Granting a newsroom to the runner

The runner may call a newsroom's API only if the role's `PublicationNewsrooms` statement names it, which it does for each id in `NewsroomApiIds`. To grant a new site in papyrus-production: add its API id parameter and its `ApiId<Site>` output to `infra/monitoring/papyrus-monitoring.yaml`, and that output to the runner's `NewsroomApiIds` `join` in `infra/pipeline/stacks.json`. Merge; the release's change set modifies only the runner role. In a deployment account the discovery finds each site's API from its app shell stack, so a new site there is one more name in `appShellStacks`.
No image rebuild is needed for a grant. The first run of a procedure on a newly granted newsroom shows in `papyrus procedures runs list`; an AppSync "not authorized" error on a run means the grant is not live.

## Limits

- **Time.** A run gets about 14 minutes. A procedure that needs longer needs a different runtime (ECS),
  which is not built.
- **Access.** The runner's role may call every Query and Mutation of the newsroom APIs it is granted, because a
  procedure's tools may call any of them. The stack grants every API in `NewsroomApiIds` (see Deploying), and no other.
- **Records.** Logs go to CloudWatch (`/aws/lambda/papyrus-procedure-runner`). The ProcedureRun row keeps keys, short summaries
  (`resultSummary`, `errorSummary`), and the run's model usage and estimated cost (`usage`, `costUsd`). What the run was given
  and what it made (its input, normalized input, output and error with its log tail) are the run's stored body: one JSON file in
  S3, the run's `ModelAttachment` of owner kind `procedureRun` and role `run_body` (`src/papyrus_content/run_bodies.py`; the
  newsroom functions use `amplify/functions/shared/run-bodies.ts`). The runner writes it through the same attachment mutations a
  person's session uses, so it needs no S3 grant of its own. A run whose stored body is missing is said so, naming the run; it is
  never shown as an empty body.
- **Interactive runs.** A procedure that waits for a human is not supported. It fails.

### Moving the bodies of runs recorded before the stored body

Done, on every site (PPY-8b131e): each run's input, output and error were moved into its stored body, and the four fields (`input`,
`normalizedInput`, `output`, `error`) were then dropped from the `ProcedureRun` data schema. No run row can hold a body now, and no
reader looks at the row for one. `papyrus procedures convert-run-bodies [--json]` remains only so that an old script or runbook gets a
plain answer: it reports `nothing-to-convert` by design, reads nothing and writes nothing.

### Publication tenant context

Run now and the automatic localization dispatcher take `tenantId` from the configured router publication, never from procedure input. The runner validates this optional request field and applies it to both its own GraphQL client and the child process. A dedicated-site request without a tenant clears any previous worker tenant. Localization still rejects a tenant-prefixed source when the matching tenant context is absent, as well as actual translations and another tenant's group; it does not strip arbitrary prefixes.

## The site's public address in a run

A procedure that links to a Story (the announce agent, the newsletter assembler) reads `SITE_ORIGIN`. The runner sets it from the wake's `siteOrigin`, and only a plain https origin is passed on. The deploy names the address once, as `PAPYRUS_SITE_ORIGIN`, which the app-shell template sets on the site's CMS branch from `cms.siteOrigin` or `cms.domainName`. Every function and build step that makes a wake passes it on: the Item change feed and the change feed (`amplify/agents/site-origin.ts`), Run now (`automation-view`), and the build's `sync-schedules` for each scheduled tick (`papyrus_content/site_origin.py`). A follow-up timer carries the address of the run that set it. Nothing sets it by hand, and a tick of a list is refused at deploy when the step has no address. Spec: `features_backend/agents/site-public-origin.feature`.
