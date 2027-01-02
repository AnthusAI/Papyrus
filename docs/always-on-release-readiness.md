# Always-on agents: release readiness and the order to turn things on

PPY-21a2e6 (slice J5 of [the architecture](design/always-on-agents-architecture.md#18-release-readiness-and-the-order-to-turn-things-on), section 18). Nothing in the Always-on initiative is turned on in production until every line below that applies to it is recorded as passed, and each is turned on in the order at the end of this page. The design's checklist is the fifteen lines of section 18.1; this page gives each one a number, the specs or checks that prove it, and how the pass is recorded. [features_backend/agents/release-readiness.feature](../features_backend/agents/release-readiness.feature) fails when a line here names a file that does not exist, a design line has no row, or the order loses a step.

## How a line is recorded

A line is proved by the files in its row. Before turning something on, run each of them (a feature with `poetry run behave features_backend/<path>`, a script with `npx tsx scripts/<name>.ts`, or the whole suite with `scripts/ci-local` on the release commit) and add one comment to PPY-21a2e6 for each line that applies:

```
kbs comment PPY-21a2e6 "R5 PASS kill-switches.feature at <release commit>, site <site>, rung <rung>, <date, Eastern time>"
```

A line that does not apply to what is being turned on (the email lines for the rating agent, the correction line for a site with no X account) is recorded as `R<n> N/A <reason>`. A line that fails, or that depends on work still open (the last column), stops the turn-on: it is never recorded as passed to get past it. The record is the board; this page holds only what proves each line.

## The lines

| Line | The design's line (section 18.1) | Proved by | Open work it waits on |
| --- | --- | --- | --- |
| R1 | Every run has a wake key and an outcome (A1, A2). | `features_backend/agents/wake-keys.feature`, `features_backend/agents/run-outcomes.feature`, `features_backend/agents/run-outcome-paths.feature` | none |
| R2 | A duplicate wake runs once, proven by a spec against the real queue (B1). | `features_backend/agents/wake-queue.feature`, `features_backend/agents/wake-keys.feature`, `scripts/test-agents-stack.ts` (the queue's real shape: FIFO, deduplication, redrive) | none |
| R3 | An interrupted run settles as designed (A3). | `features_backend/agents/run-settle.feature`, `features_backend/agents/run-expiry.feature` | none |
| R4 | Every hard floor passes at the top rung (E4). | `features_backend/agents/agent-set-rung.feature` (the top rung is refused until the floors exist), `features_backend/announcements/announcement-review-floors.feature`, `features_backend/references/three-star-floor.feature` | PPY-36e7c9 (hard floors hold at every rung): until it closes, `publish_auto` stays refused and no site is turned on above `prepare` |
| R5 | Each kill switch is tested (J2). | `features_backend/agents/kill-switches.feature` | none |
| R6 | The dead-letter, unknown, feed-lag and budget alarms fire in a test (J1). | `features_backend/agents/agent-alarms.feature`, `features_backend/agents/spend-stop.feature`, `scripts/test-agent-alarms.ts` | none |
| R7 | The site has a budget set, or runs no paid agent above `observe` (G2). | `features_backend/agents/spend-stop.feature`, `features_backend/agents/console-ai-budget.feature`, `features_backend/agents/observe-rung.feature` (at `observe` a write is only what the run would do) | none |
| R8 | The agent's runbook is generated and read by a person (D3). | `src/papyrus_content/agent_alarms.py` (the alarms' runbook lines), `features_backend/agents/agent-alarms.feature` | PPY-7b05f7 (the generated runbook for each agent): the alarm lines exist, the whole generated runbook does not yet, so a person reads the definition and `papyrus procedures show` instead and records that |
| R9 | For email: a dry-run Delivery is built and a test send reaches the operator allow-list; counts match the transport (N8). | `features_backend/announcements/email-alerts-on-the-new-records.feature`, `features_backend/announcements/delivery-counts.feature`, `features_backend/announcements/list-switch-check.feature` | none; the test send itself is a person's act, recorded as a comment naming the Delivery id |
| R10 | For email: a new list starts empty; nobody is enrolled by a migration (N7). | `features_backend/announcements/list-settings-commands.feature`, `features_backend/readers/subscription-preferences.feature` | none |
| R11 | For a conversion: counts before and after match, and running it twice changes nothing. | `features_backend/announcements/roundup-issue-conversion.feature` | none |
| R12 | For corrections: the guards in section 17.2 pass, including a crash between writes (J6). | `features_backend/announcements/delivery-invariants.feature`, `features_backend/announcements/delivery-corrections-hardening.feature`, `features_backend/announcements/delivery-attempt-opening-guard.feature` | none |
| R13 | For the shared tier: the isolation suite and the security review pass (I2). | `features_backend/tenancy/tenant-isolation-adversarial.feature`, `features_backend/platform/shared-stack-bootstrap.feature` | PPY-8cf5e2 (the shared tier runs the same design): the shared tier is not turned on until it closes |
| R14 | The first-deploy resource count and the function stack count are under their limits with the change (I4). | `scripts/test-agents-stack.ts` (the agent resources are in the second deploy, not the first), `scripts/test-bootstrap-stage.ts` | PPY-04c0d1 (cost model and tags for agent resources) for the cost side |
| R15 | Nothing was created by hand. | `features_backend/agents/agent-alarms.feature` (the alarms are in the stack's code), `scripts/test-agents-stack.ts` (every agent resource is a piece of the `agents` stack) | none; the change set a person read is the evidence for each deploy |

Two lines hold more than the files say. R7's "no paid agent above `observe`" is the rung itself: `observe` is the one dry run, so an unbudgeted site is safe there. R15 is a promise about how the site was built, so its record names the change set that was read and the commit it came from.

## The order

Each step is one site first, lowest rung first, then wider. A step starts only when the lines it needs are recorded as passed.

| Step | What is turned on | Lines it needs |
| --- | --- | --- |
| 1 | Records and outcomes (A1, A2, I1, I4). No behaviour changes. | R1, R3, R14, R15 |
| 2 | The queue and the schedule trigger (B1, C1). Run now goes through the queue. Still no new agent. | R2, R5, R6 |
| 3 | The first agent at `observe`, on one site: rating on Machines on Machines (L1). Today v1 (H1). | R1 to R3, R5 to R7 |
| 4 | `propose`, same agent, same site (L2). Then `draft` (L3), on evidence. | R1 to R3 and R5 to R7 again for the new rung, and the promotion evidence the Agents page shows |
| 5 | The Item change feed (PPY-8a374e) and the migration of the three old start paths, one per release, with Distinctive's TTAB analysis as the test (B6). | R2, R3, R6 |
| 6 | The gate and the ladder (E2, E3), then the switches folded in (E5). | R4, R5 |
| 7 | Announcements, records only: PPY-3792dd, PPY-a570e8, PPY-e3bb2b. X off. | R11, R12 |
| 8 | The Machines on Machines weekly newsletter in dry run for two periods, with test sends. Then live at `prepare`. | R9, R10, R12 |
| 9 | The Machines on Machines daily summary in dry run, then `publish_soft`. | R9, R10 |
| 10 | The every-item email on Machines on Machines in dry run, then `publish_auto`. | R4, R9, R10 |
| 11 | The Distinctive conversion in a frozen window; then its weekly at `prepare`, as today. Then Shipped. | R11 |
| 12 | The learner at `propose` only: it never has a higher rung, because an admin accepts. | R4 |
| 13 | Other agents, one at a time, each from `observe`. | R1 to R8 |
| 14 | X, last: a dry-run build of the exact post, then one watched live post with the pause ready. | R5, R9, R12 |
| 15 | The shared tier, after its suite and review. | R13 |

Raising a rung, or any later step, is a new turn-on: it needs its lines recorded again for that site and rung. Lowering a rung needs nothing and takes effect at the next wake.
