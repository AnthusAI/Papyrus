# Agents: always-on automation with a person in charge

An always-on agent is one responsibility on one site, defined in a file in Git and run by the procedure runner. A person sets how far each agent may go and how much paid work may spend. Agents are woken by changes, timers and schedules, and every run ends with one recorded outcome and its cost.

Documentation: [Automations](../../docs/automations.md), [Always-on agents architecture](../../docs/design/always-on-agents-architecture.md), [Spend ledger](../../docs/spend-ledger.md)

## An agent is a definition in Git

This group covers what a definition holds, how a deploy registers it and how procedures are found by kind.

- [An agent is one definition file that fills the 11-point template](agent-definition.feature)
- [The Automation record holds the registered copy of the definition](agent-definition-registered-copy.feature)
- [A deploy applies agent definitions and never moves what a person set](agent-definitions-on-release.feature)
- [An untenanted site applies its agent definitions as a tenanted site does](agents-apply-untenanted-site.feature)
- [A definition names a model tier and the site's policy names the model](model-tiers.feature)
- [Every agent's run starts from the standard context pack and the site's added instructions](agent-context-load.feature)
- [Every agent has a generated runbook, and the inventory of agents is generated too](agent-runbook.feature)
- [Every procedure file declares its kind and the registry agrees with the files](procedure-registry.feature)
- [Tactus procedures ship in the wheel and are found by their kind](packaged-procedures.feature)
- [A deploy registers every core and site procedure](procedures-registered-on-deploy.feature)
- [The procedure runner is deployed by the release for every site](procedure-runner-in-the-pipeline.feature)
- [A procedure can sign in to OpenAI with the runner's own identity instead of a stored key](openai-federation.feature)
- [The translation agent is a core definition bound to the translation automation](translation-agent-definition.feature)

## A person sets how far each agent may go

The agent policy holds one rung per responsibility. Only a person changes it, one gate checks every call, and a person can pause or redirect an agent.

- [A site's agent policy says how far each agent may go](agent-policy.feature)
- [Only a person signed in to the console changes the agent policy](agent-policy-change.feature)
- [An admin sets an agent's rung with papyrus procedures set-rung](agent-set-rung.feature)
- [The hard floors hold at every rung, in the gate](hard-floors.feature)
- [A person on the operator lane sets an agent's rung](operator-lane-rung.feature)
- [An admin sets an agent's rung in the newsroom](console-agent-rungs.feature)
- [Resuming an agent the policy does not name is refused](agent-policy-resume.feature)
- [A person sees the evidence before raising an agent's rung](promotion-evidence.feature)
- [One gate answers every call an agent makes](operation-gate.feature)
- [A Story-writing tool asks the gate, so an agent's rung says what its procedures may do to Stories](story-operations-gate.feature)
- [An agent illustrates a ruling Story with the picture toolchain, held to its rung and to the picture licensing rules](illustration-tools.feature)
- [Tactus tools a site's cataloging procedure uses](catalog-procedure-tools.feature)
- [The runner reads the agent policy before it starts a run](runner-reads-policy.feature)
- [Adopting an existing automation onto a standing responsibility](automation-adoption.feature)
- [Kill switches stop work before the next run or send](kill-switches.feature)
- [Poking in: pause, resume, wake now, redirect and undo](poke-in.feature)

## What wakes an agent

Agents start from changes, timers and schedules. Each wake has a key, runs once and is queued so that work on one subject runs in order.

- [Every change to a Story or its checklist wakes the agents that listen](item-change-feed.feature)
- [A change to other records wakes the agents that listen, once](change-feeds.feature)
- [An agent runs on a clock that comes from its definition](schedule-trigger.feature)
- [Every wake carries the site's public address the deploy named](site-public-origin.feature)
- [A due time on a record raises one wake](follow-up-timers.feature)
- [Bots act as a story moves between stages](story-state-triggers.feature)
- [One run per wake, recorded before the work starts](wake-keys.feature)
- [Every site has one wake queue and the runner consumes it](wake-queue.feature)
- [A definition says what runs one at a time and the queue enforces it](one-worker.feature)
- [A paid step waits for quiet before it starts; a free step does not](coalescing-window.feature)
- [Agents that wake each other stop at the owner's limit](agent-loop-guard.feature)
- [A deferred monitor item is retried under its own wake key](deferred-item-wake-key.feature)
- [A deferred monitor item is retried where the site is now, not where it was when it was deferred](deferred-item-site-location.feature)
- [The once-only create is proved on a real site with one command](wake-guard-check.feature)

## Asking a person and waiting for one

An agent that needs a person's leave files one request and goes on when the person answers. A record left past its due time is shown.

- [A person's answer to an agent's question wakes that agent](ask-and-answer.feature)
- [A record that is due and untouched is shown as Overdue and flagged once](overdue.feature)
- [Wake now on an Overdue record sends its timer's wake again, once](overdue-wake-now.feature)

## How a run ends

A run has a status and one of five outcomes. This group covers how an outcome is set, stored and shown, and what happens to interrupted or long runs.

- [Every finished run ends with one of five outcomes](run-outcomes.feature)
- [Nothing to do and asked come only from the real paths that decide them](run-outcome-paths.feature)
- [The console shows a run's outcome as an icon and its words](run-outcome-display.feature)
- [An interrupted run is settled and Outcome unknown is a state](run-settle.feature)
- [A run with no outcome after its time is closed, and a freed slot starts the next deferred item](run-expiry.feature)
- [A held monitor trigger is skipped with a reason, never by hand](skip-trigger-row.feature)
- [A monitor trigger row names its run as soon as the run record exists](trigger-row-names-run.feature)
- [A unit of work longer than one run finishes across several runs](run-continuation.feature)
- [A run's input, output and error are kept in S3](run-bodies-in-s3.feature)
- [The runs that need a person are one sparse index](run-indexes.feature)
- [The runner tells every run when it will be stopped](procedure-run-time-window.feature)
- [A site's wakes can run on AgentCore, and the queue is answered the same way](agentcore-host.feature)
- [The agent runtime is packaged, described in Git and created by the release](agent-runtime-in-the-pipeline.feature)

## Proof of conduct, the dry run and the alarms

A run's record proves what the agent asked for and did. The rung observe is the one dry run. Each way an agent can stall raises one alarm with a runbook line, and a checklist says what must be true before anything is turned on.

- [A run's record proves what the agent asked for, what the gate answered, and what it wrote](proof-of-conduct.feature)
- [Observe is the dry run: the agent runs its real procedure, its writes are answered "would do", and the run lists what it would have written](observe-rung.feature)
- [Each way an agent can stall raises one alarm that names the line of the runbook that says what to do](agent-alarms.feature)
- [Nothing in the Always-on initiative is turned on until each line of the readiness checklist names what proves it](release-readiness.feature)

## Spend and cost

Paid agent work is counted once, held at the site's budget and flagged when a run costs far more than usual.

- [One spend ledger counts every paid run once](spend-ledger.feature)
- [At the budget, paid agent work waits and says so](spend-stop.feature)
- [An admin sets the site's AI budget in the newsroom](console-ai-budget.feature)
- [An unusually costly run is flagged from the agent's own history](unusual-cost.feature)
- [Every process counts its AppSync requests and warns when it overspends](request-meter.feature)

## Automations and Stage Bots

An automation binds a trigger to a procedure. Editors can limit it, run it by hand and read what it did.

- [Automation records describe what starts a procedure by itself](automation-records.feature)
- [An automation's overview reads its runs together and only what it shows](automation-overview-reads.feature)
- [Automations are enforced, costed and can be run by hand](automation-limits-and-run-now.feature)
- [An editor can see everything a story-stage automation did](automation-run-listing.feature)
- [The editor reviews a story version before it moves on](editor-review-stage-bot.feature)
- [A Tactus procedure checks a story version](tactus-check-story-version.feature)

## The rating agent

The rating agent is the first core agent. It starts at observe, suggests stars at propose and is measured against the people who rate.

- [The rating agent is the first core agent definition](rating-agent-definition.feature)
- [The rating agent looks at unrated published Stories each day](rating-agent.feature)
- [At propose the rating agent suggests stars beside a Story's rating](rating-suggestions.feature)
- [The rating agent suggests stars when a Story is published or a Reference is accepted](rating-suggestion-triggers.feature)
- [The rating agent is measured against the people who rate](rating-agreement.feature)
- [The star suggestion is a learned decision for each site and Story type, proven against people's ratings before it suggests](story-quality-cyclotron.feature)

## The console agent in a live newsroom

These scenarios run against a deployed site and a real model, and only when live agent tests are turned on.

- [The console agent answers a person](console-agent-live-core.feature)
- [The console agent finds, discusses and rates References](console-agent-live-references.feature)
- [The console agent carries a Reference through an editor's decision](console-agent-live-reference-curation.feature)
- [The console agent manages Assignments when a person asks](console-agent-live-assignments.feature)

## The runner reaches writes only through the gate

An agent's record write is sent to the site's gated write door, which asks the site's live policy before it writes (PPY-eece43).

- [An agent's record write is checked by the site's own gate before it is made](runner-least-privilege.feature)
- [The procedure runner reads a site's lists document and can never change it](runner-reads-lists.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [One daily hygiene sweep makes a silent failure loud, and Today says in one line whether it found anything](operations-hygiene.feature)
- [The runner closes the runs that passed their time, whoever started them](run-sweep.feature)
- [An admin moves an agent up the automation ladder from the hosted tools](ladder-over-hosted-tools.feature)
- [A Story whose announce run failed is announced again while it is still news, and a machine never sends an old post](announce-recovery.feature)
- [An agent is caught up on a Story it never heard about](catch-up.feature)
- [The listener index names the automation a definition is registered onto](listener-index-names-the-automation.feature)
- [Editors and their agents raise, withdraw and follow review requests on their own sign-in](parity-a01.feature)
- [Assignment verbs a person works run on the caller's own sign-in from the command line and the hosted tools](parity-a02.feature)
- [The assignment reads an agent makes run on the caller's own sign-in from both surfaces](parity-a18.feature)
- [A procedure file is registered from the hosted tools](parity-b02-hosted.feature)
- [Procedures are registered on an admin's own sign-in](parity-b02.feature)
- [A reporting packet is applied on an editor's or an admin's own sign-in](parity-a02-packet.feature)
- [Editors skip a waiting item and catch an agent up on their own sign-in](parity-b01-skip-catch-up.feature)
- [The site's AI budget is set on an admin's own sign-in](parity-b01-set-budget.feature)
- [A person starts a job on their own sign-in and the site's runner does it](parity-jobs.feature)
- [People stop a job from the command line and the hosted tools](parity-j00-job-cancel.feature)
- [The intake agent is a core agent definition that starts nothing until a site turns it on](intake-agent-definition.feature)
- [A site can send a daily list of the runs that failed, and clear its old failures in one step](failed-runs-list.feature)
<!-- /generated:chapter-features -->
