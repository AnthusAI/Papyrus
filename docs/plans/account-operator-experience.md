# Account as code: a customer's whole AWS account setup is one declarative definition, applied by one command

Epic PPY-0758a1. Status: plan, nothing built, no AWS call made while writing it. Facts verified 2026-12-01 against Papyrus `origin/develop` 1552df1c1 and the M1 apply runbook on `plan/dataparade-newsroom-account-move` (57afac716).

## Goal (Ryan's correction, 2026-12-01)

This is infrastructure as code, not a pipeline and not a better runbook. Ryan: "We cannot expect any customer to manually do all this setup. It needs to be encoded and repeatable."

- **One definition.** A customer's entire account setup is one checked-in, declarative definition (`infra/account.yaml`): the execution policies, the permissions boundary, the service roles, the CDK bootstrap with its parameters (for example `FileAssetsBucketKmsKeyId=AWS_MANAGED_KEY`), the budget, CloudTrail, SES, and the ordering and dependencies between them.
- **One command applies it.** `papyrus system account apply`.
- **Inputs are code.** Discovery of run-time inputs (the zone, the product's distributions and pools) is code that runs from the definition, never shell exports.
- **No hand steps.** Nothing a customer copies from a runbook: no hand-built change sets, no hand-deleted failed stacks, no per-stack commands.
- **The customer's part is four things:** sign in, run one command, approve once per stage (a short code, or a passkey tap), and type secrets when prompted.
- **Re-running is a no-op that reports drift.** On an account that is already set up, `up` changes nothing and says what has drifted.

## 1. Why

Ryan, 2026-12-01, after the first real apply of the DataParade account (M1 of PPY-d48881): "this is not a great experience and we need to consider how we could build features into the Papyrus CLI or whatever to make this process smoother and more repeatable and documentable because this is just ad-hoc garbage right now... this is not going to work for a product."

The product claim is that a customer's own AWS account gets a Papyrus newsroom. That claim needs the setup to be a feature: one command, a config in Git, a record, and documentation that cannot drift. What M1 actually looked like:

| # | What happened in M1 | What the product needs | Slice |
| --- | --- | --- | --- |
| 1 | An `export` block read the account id, zone id, product CloudFront ids and Cognito pool ids into one shell, plus two long hand-written comma lists. State lived in one shell. | One checked-in definition. Run-time discovery for ids, as code. Nothing typed but secrets. | S1 |
| 2 | Three mechanisms: raw `aws cloudformation deploy` (twice per stack), `npx aws-cdk bootstrap --show-template` (to get the template), and `stack_deploy.py local-apply`. The `CDKToolkit` stack itself was a hand-made change set. The CDK default `FileAssetsBucketKmsKeyId=AWS_MANAGED_KEY` had to be noticed. | One mechanism for every stack, seeds and bootstrap included, with the bootstrap parameters written in the definition. | S1, S2 |
| 3 | The first apply failed at create time: IAM refused `arn:*:*:*:*:*name`. plan, validate-template, cfn-lint and Access Analyzer all passed. Fixed in #1988. | Pre-flight checks for create-time refusals, growing with every real one. | S6 |
| 4 | The failed stack sat in `ROLLBACK_COMPLETE` and was deleted by hand. | Detect it, offer the cleanup, delete only with approval. | S7 |
| 5 | The SSO session expired mid-run, twice. | Check the session before starting; treat an expiry as a pause; resume. | S8 |
| 6 | The budget alert address went into a silent `read -rs` exported in the same shell as the applies. A command run through the chat box ran in a fresh shell with an empty `$PAPYRUS`, and one nearly answered a confirmation prompt. | The CLI prompts for secrets itself, keeps them with `UsePreviousValue`, and an agent lane that is read-only. | S5, S3 |
| 7 | Typed confirmation: the long change set name (`papyrus-release-local-d6a3e91-20261201T143756Z`), different for every stack. Pasting the previous one cancelled the CloudTrail apply and deleted its change set. | A short confirmation that is easy for a person, and a real guarantee that a person gave it. | S4, S10 |
| 8 | No record of what was applied, when, by whom, from which versions. | A durable apply record and generated documentation. | S9, S11 |

The intent of #7 stays: a person, not an agent, approves each change to the account. The form was wrong. This plan changes the form and, where it can, strengthens the guarantee (section 6).

## 2. What exists and is reused

Nothing below is replaced. The plan adds a front door and fills gaps.

| Piece | Where | What it already does | What this plan adds |
| --- | --- | --- | --- |
| The deployer | `infra/pipeline/stack_deploy.py` (1356 lines) | Stack config, `plan`, `deploy`, `local-apply`, `app-shell-local`, `first-build`; state classification (`classify_stack`); parameters from `fromEnv` (with `keepPrevious`), `fromStackOutput`, `lookups`; the Remove/Replace gate (`review_changes`, `allowed-changes.json`); IMPORT; change set polling with proof that the execution ran; "nothing is retried". | New parameter sources, a failed-create cleanup, stages, a run journal, pre-flight, records. The engine and its safety rules stay. |
| The local operator layer | `infra/pipeline/local_operator.py` | Account check as the first AWS call, fresh and clean checkout, `run_tag`, `render_table`. The terminal requirement and the typed change set name (`Confirmer`) were removed in #2626: a local change set runs without a typed confirmation and the `allowed-changes.json` guard stays. | A short code, `/dev/tty`, re-ask, and a person-proof approval mode. |
| The seeds | `infra/account/execution-policy.yaml`, `baseline-local.yaml`, `baseline.yaml` | Narrowed CDK execution policy (5 policies and a boundary, versioned, sealed by `execution-policy.sha256`), the two service roles, GitHub OIDC roles. | They become stacks of the same plan (today a runbook step with raw `aws cloudformation deploy`). |
| Account stacks | `infra/account/stacks/*.yaml` (`dns`, `budget`, `certificate`, `ses`, `cloudtrail`, `placeholder`) | Applied through `stack_deploy.py`. | Unchanged. |
| Budget address | PPY-f412bb | `NoEcho` parameter, `keepPrevious`, `UsePreviousValue`. | A prompt instead of an exported variable; removal of the value from the process arguments (section 7). |
| Person-only credential | PPY-2345db, `credential_is_person` (console AI budget control) | A token issued to a person-only Cognito client is checked server-side. | One approval option (section 6, option C). |
| `papyrus system site set-google-secrets` | `src/papyrus/operator/site_google_secrets.py` | The CLI's existing no-echo secret prompt (`getpass`, terminal required). | The same pattern for account secrets. |
| Humorus (GitHub mode) | `AnthusAI/Humorus` `infra/stacks.json`, `account-stacks.yml` | Pipeline-managed account: plan on a pull request, apply on merge, Remove/Replace gate, no approval beyond the reviewed merge. | Left as is. It adopts the config for plan, status and docs only. |

Two modes, one engine. In **GitHub mode** the human approval is the reviewed pull request, and the record is the merge commit and the run. In **local mode** (private repository, no Actions minutes) the approval is the person at the terminal, so local mode needs the strong confirmation and the record this plan designs.

### What becomes generated or internal

Ryan's rule: a customer never copies a step. So the following stop being things a person reads or types. They remain as code the command uses.

| Today | Becomes | Consequence |
| --- | --- | --- |
| The M1 apply runbook (13 numbered shell steps) and the hand-written parts of `docs/account-pipeline.md` | **Generated** by `plan --explain` and `account docs` from the definition and the templates | Nobody maintains or follows a runbook. The page describes the account; it does not instruct. |
| `infra/stacks.json` hand edits | **Generated** from `infra/account.yaml` by `account render` (header "generated, do not edit"; CI fails when stale) | The definition is the only file a person edits. GitHub mode (Humorus) reads the generated file; Humorus keeps its hand-written one until it adopts the definition. |
| `aws cloudformation deploy` with `--parameter-overrides`, `--no-execute-changeset`, `describe-change-set` | **Internal** to the engine (`stack_deploy.py`), which makes the change set, shows it, and executes it on approval | No per-stack command exists for a customer. |
| `npx aws-cdk bootstrap` | **Internal**: the pinned CDK's bootstrap template is vendored and applied as the `CDKToolkit` stack with its parameters written in the definition | The CDK CLI is not run by a customer for the account. |
| The `export` block, `dp-env.sh`, `PAPYRUS_AWS_ACCOUNT_ID` typed in a shell | **Replaced** by discovery code and the SSO profile's own configuration | No shell state. |
| `stack_deploy.py local-apply` and `plan --local` called by path | **Internal**: `papyrus system account` wraps them; the script path keeps working for GitHub mode | One entry point. |

## 3. The command surface

```
papyrus system account plan     read-only. Reads the definition and the live account; reports what would change and what has drifted. --explain prints the plain-English account description.
papyrus system account apply       applies the definition. Staged, approved by a person once per stage, resumable. On a set-up account it is a no-op that reports drift.
papyrus system account status   read-only. Live state, drift, last record, person-only steps still waiting. --json for agents.
papyrus system account docs     writes docs/account.md from the definition; --check fails when stale.
papyrus system account write-stacks-file   writes the generated infra/stacks.json for GitHub mode; --check fails when stale.
papyrus system account approver add|list   enrols the person-proof approval key (S10).
```

There is no per-stack command and no way to run a stage by hand. The customer's part is: sign in (`aws sso login`, which the command prints when needed), run `papyrus system account apply`, approve once per stage, type a secret when asked.

Lanes: an agent (no terminal) can run `plan`, `status`, `docs`, `render`; `up` refuses with exit 3 and names the person step. Exit codes: 0 done or no changes, 1 an apply failed, 2 a check refused (nothing executed), 3 waiting for a person (an approval, a secret or a login), 4 `plan --check` found drift or pending changes.

```
infra/account.yaml (the one definition)
   |  load + validate  ->  discovery code (read-only)  ->  pre-flight  ->  plan (diff against the live account)
   |
   +-- no changes: report "no changes", report drift, exit 0
   +-- changes:  stage 1 seeds -> approve -> execute -> verify
                 stage 2 CDK bootstrap -> approve -> execute -> verify
                 stage 3 account stacks -> approve -> execute -> verify
                                  |
                      record on account-records branch  +  generated docs
```

## 4. The definition

`infra/account.yaml` in the site repo is the whole account, declared. Everything the M1 runbook did by hand is a field or an entry here: the execution policies and the boundary, the two service roles, the CDK bootstrap and its parameters, the budget, CloudTrail, SES, and the order between them. It is the only file a person edits. It never holds a secret, an email or an account id.

```yaml
account:
  prefix: dataparade-news              # lower-case parts, 2 to 40 characters
  brandId: data-parade
  region: us-east-1
  aws: { profile: <profile>, ssoSession: <session> }          # names, not ids
versions: { papyrus: 5.159.0, cdk: 2.1146.0 }                 # the definition pins both
inputs:                                                       # discovery: code that runs, never exports
  zoneId:          { discover: route53.hostedZoneByName, name: dataparade.io }
  productDistributions: { discover: cloudfront.distributionsNotOwnedBy, prefix: dataparade-news }
  productUserPools:    { discover: cognito.userPoolsNotOwnedBy, prefix: dataparade-news }
  alertAddress:    { secret: true, prompt: "Budget alert address", validate: email, keep: true }
protect:                                                      # the product the newsroom shares the account with
  namePatterns: [<product>-backend-*, <product>-landing-*, ...]
  newsroomRecords: [news.dataparade.io, "*.news.dataparade.io"]
stacks:                                                       # order and dependencies are declared, not remembered
  - { id: execution-policy, template: papyrus:infra/account/execution-policy.yaml, stage: seed, identity: operator,
      parameters: { Prefix: $prefix, BrandId: $brandId, ZoneId: $zoneId, ProductNamePrefixes: $protect.namePatterns,
                    ProductDistributionIds: $productDistributions, ProductUserPoolIds: $productUserPools, SesIdentityDomain: news.dataparade.io },
      summary: "Four IAM managed policies and a boundary; no role or user." }
  - { id: account-roles, template: papyrus:infra/account/baseline-local.yaml, stage: seed, identity: operator,
      needs: [execution-policy], parameters: { Prefix: $prefix, ZoneId: $zoneId, AllowPlaceholderSite: false, SesIdentityDomains: news.dataparade.io } }
  - { id: cdk-bootstrap, template: papyrus:infra/account/cdk-bootstrap/2.1146.0.yaml, stage: bootstrap, identity: operator,
      stackName: CDKToolkit, needs: [execution-policy],
      parameters: { Qualifier: hnb659fds, CloudFormationExecutionPolicies: $execution-policy.ExecutionPolicyArns,
                    FileAssetsBucketKmsKeyId: AWS_MANAGED_KEY, TrustedAccounts: "" } }       # the choice is written down, not inherited
  - { id: budget,     template: papyrus:infra/account/stacks/budget.yaml,     stage: account, needs: [account-roles], parameters: { AlertEmail: $alertAddress, ... } }
  - { id: cloudtrail, template: papyrus:infra/account/stacks/cloudtrail.yaml, stage: account, needs: [account-roles] }
  - { id: ses,        template: papyrus:infra/account/stacks/ses.yaml,        stage: account, needs: [account-roles] }
approval: { mode: passkey, approvers: [ { handle: ryan, publicKey: "..." } ] }
records: { branch: account-records }
```

The syntax above is illustrative; S1 fixes it. The principles are not: every value is written, derived (`$name`, a stack output) or discovered by named code, and `needs` is the ordering.

| Kind | Examples | Where it lives |
| --- | --- | --- |
| Written | prefix, brand id, region, profile and session names, zone name, record names, product name patterns, SES domain, budget amount, Papyrus and CDK versions, every stack parameter including the CDK bootstrap's, approver handles and public keys | `infra/account.yaml`, in Git, reviewed |
| Discovered | zone id, the product's CloudFront distribution ids and Cognito pool ids, stack outputs a later stack needs, the account id (from the SSO profile's own configuration, compared with the caller identity) | Code in Papyrus that the definition names; read-only calls; shown to the person; recorded as a name, a count and a hash, never as a value |
| Secret | budget alert address, any future key | Prompted by the CLI; the stack keeps it |

Discovery is code, versioned with Papyrus, with tests, and it only reads. It is deliberately not pinned in Git: a distribution id in Git would be a resource id in Git (PPY-52dd36), and the product's list changes. The cost is drift, which `plan` and `status` report: a product distribution created after the execution policy was applied is not in its deny list, so the policy stack shows as changed and a new apply is needed.

Rules the validator enforces: no value shaped like an email, a 12-digit account id, an ARN or a key; an unknown key or a `needs` cycle is an error; a protect-pattern list longer than the execution policy can hold (12 patterns of at most 30 characters) is an error at plan time, not at create time.

## 5. One mechanism

### 5.1 Everything is a stack, in the definition

The account is the `stacks` list with stages. The seeds and the CDK bootstrap are entries like the rest. Stages come from `needs`: a change set for the account stacks cannot exist before the service role of the roles stack does.

| Stage | Stacks | Identity | Why a stage |
| --- | --- | --- | --- |
| 1 Seeds | `execution-policy`, `account-roles` | the operator (no service role exists yet) | The roles need the policies. |
| 2 Bootstrap | `CDKToolkit` | the operator | Needs the execution policy ARNs (the stage 1 output). |
| 3 Account | `budget`, `cloudtrail`, `ses`, then `dns`, `certificate`, app shell as declared | the service role | A change set for these needs the service role from stage 1. |

A stage is the unit of approval (section 6). `plan` shows later stages as "planned after stage N applies" rather than pretending, and `up` creates their change sets when their turn comes. `account render` derives `infra/stacks.json` (the engine's config, and GitHub mode's) from the definition, so there is one source.

### 5.2 The CDK bootstrap, with its parameters

The bootstrap template for the pinned CDK version is vendored (`infra/account/cdk-bootstrap/<cdk version>.yaml`) and applied as the `CDKToolkit` stack by the engine. Every parameter is written in the definition: qualifier, trusted accounts none, `CloudFormationExecutionPolicies` from the execution-policy stack's `ExecutionPolicyArns` output, and `FileAssetsBucketKmsKeyId` (`AWS_MANAGED_KEY` in M1; the value is a written choice and any other is a one-line change, not a flag someone has to know about). A CI check compares the vendored file with `npx aws-cdk@<pinned> bootstrap --show-template`, so `npx` is never run against a customer's account. A `CDKToolkit` that already exists (made outside the engine: in M1 a hand-made change set from the CDK's `--show-template` output, bootstrap version 32; the CDK CLI did not make it) is compared with the definition: equal means "no changes"; different is reported as drift and goes through a change set the person approves. It is never replaced.

### 5.3 Resumable

- **State is the account.** Every step is idempotent. A rerun recomputes desired against actual: finished stacks show "no changes".
- **A run journal** at `~/.papyrus/account/<prefix>/<run id>.json` (outside the repo, no secrets) holds the run id, the stage reached, and each approval with the digest it covers. An approval is valid only for the same change set, template hash and parameter hash; anything else is shown again.
- **Never executed twice.** On resume the command reads the change set's `ExecutionStatus` and the stack status first; an execution already in progress or complete is observed (the existing "proof that this execution ran" logic), not started again. This keeps the deployer's rule that nothing is retried.
- **SSO.** Before starting, the command reads the profile's cached session expiry and compares it with the longest step it is about to run (bootstrap and SES are the long ones). Too little left: it prints `aws sso login --sso-session <name>` and does not start. An expiry during a run (`ExpiredToken`, "SSO session ... has expired") is a pause: exit 3, the login command, and the next run resumes by observing.

### 5.4 A failed first create

Today `classify_stack` stops on `ROLLBACK_COMPLETE` with "a person must repair it". New, narrow rule: a stack of this account (its name starts with the prefix) in `ROLLBACK_COMPLETE` that holds no live or retained resource is offered for deletion. The command shows the first failed event (the cause), the resource list (none), and asks for the same confirmation as a change set. Approved: delete, then plan again as a first create. Declined: leave it and stop. `UPDATE_ROLLBACK_FAILED`, `DELETE_FAILED`, and a `ROLLBACK_COMPLETE` stack with a retained resource are never offered; the command prints the repair steps and stops. The deletion is a recorded step.

### 5.5 Re-running is a no-op that reports drift

`up` on an account that is already set up changes nothing. For each stack it compares the definition with the live account and reports one of: no changes; template drift (the live template is not the pinned version's); parameter drift (written or discovered inputs differ from the stack's); policy version behind (`execution_policy_version.py`); discovery drift (a new product resource the policy does not name); out of band (CloudFormation drift detection, run on request with `status --drift`). The comparison is read-only (template and parameter diff, as `plan` does today), so a no-op run creates no change set and asks nothing. Only a difference leads to a change set and an approval. `plan --check` exits 4 on any drift or pending change, so it can run on a schedule from a person's machine.

## 6. Confirmation that keeps the human-approval guarantee

### 6.1 What the guarantee is, and what the present form does

**Superseded (#2626, Ryan 2026-12-12): the terminal requirement and typed confirmation were removed because nobody read the tables; local change sets run without a prompt and the `allowed-changes.json` check is the guard that stays. The text below records the reasoning at the time.**

The rule was that a person, not an agent, approves each change to the account. The protection was `require_terminal` (standard input must be a terminal) and typing the change set name. That stops an agent that can only run commands through a chat box (no terminal), which is how M1 ran. It does not stop an agent with a shell on the same machine: it can open a pseudo-terminal, read the printed name and type it. Typing a name or a short code is fakeable by anything that holds the terminal. A longer string does not help; the form carries no proof of a person.

A guarantee needs something the agent in the same session does not hold. Options:

| Option | How it works | Stops a pty-capable agent in the same session | Works in a brand-new account | Binds to the exact change sets | Cost |
| --- | --- | --- | --- | --- | --- |
| A. Short typed code | Random code of at most 6 characters per change set, read from `/dev/tty`, re-asked on a miss | No (same as today) | Yes | Yes (code printed with the table) | None; Ryan's complaint fixed |
| B. Passkey tap on a loopback page | CLI serves a one-shot page on 127.0.0.1; the person taps Touch ID or a security key; the browser signs a challenge that is the digest of the stage's change sets; the CLI verifies against approver public keys from the config | Yes: an agent has no way to produce the assertion without the person's authenticator | Yes: no server, no newsroom needed | Yes (challenge = digest) | A WebAuthn verifier; one-time enrolment per approver |
| C. Console approval as a person | CLI posts the stage digest to a console; the person approves signed in through the person-only Cognito client (PPY-2345db, `credential_is_person`); the CLI polls | Yes (token never reaches the terminal) | No: needs a console, and the first account has no newsroom yet; for a customer account it depends on whose console holds the request | Yes | A console screen and an approvals service |
| D. Step-up AWS session | Executing needs a separate Identity Center permission set with a fresh browser MFA and a short session | Partly: the person authenticates, but the token then sits in the shared cache and approves a session, not a change | Yes | No | Identity Center design in each customer account |

### 6.2 Recommendation

Make **B** the target and the default (`approval.mode: passkey`). It is the only option that needs no existing newsroom, works in a customer's own account, and ties the approval to a digest of exactly what was shown. Ship **A** first, in S4 (one code per stage), because it removes Ryan's complaint at once and costs almost nothing; keep it afterwards only as an explicit, recorded, lower-assurance mode (`approval.mode: typed`) for sandbox accounts, never as a silent fallback (standing rule: no fallbacks). Add **C** later for accounts that already run a console, reusing `credential_is_person`. Treat **D** as separate hardening (least privilege for the plan identity versus the apply identity), not an approval.

Trust root, said plainly: the approvers' public keys are in `infra/account.yaml`, so the approval is exactly as trustworthy as the review rule on that file. `up` therefore compares the approver list with the one in the last record; a difference is shown and needs a person's approval before anything else runs. CODEOWNERS on the file is part of the setup docs.

### 6.3 The flow a person sees

```
Stage 3 of 3: account stacks (3 change sets)

budget      Add  Budget      AWS::Budgets::Budget          -
cloudtrail  Add  Trail       AWS::CloudTrail::Trail        -
            Add  LogBucket   AWS::S3::Bucket               -
            ...
ses         Add  Identity    AWS::SES::EmailIdentity       -
            ...
Removes or replaces outside allowed-changes.json: none.
Secrets: budget alert address held by the stack (kept).

Approve this stage?   passkey: tap on the page that just opened     [or, in typed mode: code  7K4Q]
```

- **One approval per stage, not per stack.** All tables of a stage are shown together and one confirmation approves exactly those change sets (their ids and digests). A stage with three stacks is one question, not three.
- A miss is not a cancel: in typed mode a wrong code re-asks up to three times and keeps the change set; only `n`, end of input or an interrupt cancels and deletes it. The M1 mistake (pasting the previous answer) becomes a harmless re-ask.
- The Remove/Replace gate runs before any question and cannot be approved around.
- The record stores the approval mode and, for a passkey, the approver's handle and the assertion's digest.

## 7. Secrets

- Declared in the definition by name, prompt text and validator; never the value.
- Asked by the CLI at the controlling terminal with no echo, twice, mismatch refused. Never from standard input, never from a flag.
- Kept: when the stack already holds the parameter, the change set says `UsePreviousValue` and nothing is asked (PPY-f412bb). A new value is asked only when the stack lacks one or the person passes `--change-secret <name>`.
- Never logged: not in output, the run journal, the record, the job summary or an error message. CloudFormation masks `NoEcho` values as `****`.
- Not in a file. Not on a command line. **Found while writing this plan:** `AwsCli.create_change_set` passes every parameter, including a `NoEcho` value, in the `aws` process arguments (`--parameters <json>`), where any local process can read it. S5 passes parameters through a `--cli-input-json` file with mode 0600 that is removed afterwards (or standard input), and tests the arguments.
- No terminal and no stored value: exit 3, "a person must run this".
- GitHub mode keeps `fromEnv` fed from a secret store, as documented.

## 8. Pre-flight checks

Run first by `plan` and `up`, before any change set. Each prints pass, fail or "cannot check".

1. **Session.** Profile exists, SSO session valid, enough time left (section 5.3); the first AWS call is the existing account check, and the account id comes from the profile's own configuration, never from the repo or a typed variable.
2. **Checkout.** The existing fresh, clean, pushed checks, and the pinned Papyrus version equals the installed one.
3. **Config.** Schema, no secret-shaped value, limits (pattern counts and lengths).
4. **Create-time lint.** The rendered templates (parameters applied) are checked against the rules IAM and the other services enforce only at create: literal partition and service in every `Resource` ARN (the #1988 rule, generalised from its unit test), managed policy size 6144, role inline policy size 10240, role name 64, trust policy size, 10 managed policies per role, the boundary's room. Real failures become new rules (a ratchet); the pre-#1988 template is a fixture that must fail. The output says which classes it cannot know.
5. **Operator permissions.** `iam:SimulatePrincipalPolicy` for the actions the seed stage needs, so a missing right is named before a change set.
6. **Collisions.** Roles, policies, buckets, stacks and SES identities of the planned names that exist outside CloudFormation.
7. **Delegation and identity state** for stacks that wait for them (existing `when.delegated`).

## 9. The record, and generated documentation

### 9.1 Where the record lives

| Option | For | Against |
| --- | --- | --- |
| A file committed to the site repo | History in Git next to the definition it applied; reviewable; readable without AWS; matches "defined in Git" | Needs a commit; a laptop that cannot push loses it; the checkout must stay clean for the next run |
| Stack tags | Lives with the account | Changing tags updates every taggable resource, so each apply would modify everything; only the latest value |
| The newsroom's own data | Product-native | The newsroom does not exist in M1; the thing being changed would hold its own audit |
| An in-account ledger stack (table or bucket) | Close to the account | More IAM and cost; a new thing to bootstrap; unreadable without AWS access |

**Recommendation: a JSON file per run on a dedicated `account-records` branch of the site repo**, written by the CLI through a git worktree so the operator's checkout never goes dirty or ahead (the existing "clean and pushed" check keeps working), and pushed at the end of the run. A separate branch avoids protected-branch friction on `main` and keeps records out of the review path; CloudFormation's own change set and stack events, and CloudTrail (the account has the trail), remain the in-account evidence, correlated by change set name.

A record holds: run id, UTC start and end, Papyrus version, site commit, the definition's hash, per stage the stacks with change set name, approved digest, result and the first failed event if any, the approval mode and approver handle, secrets as "kept" or "set" (never the value), discovered inputs as a name, count and hash, and the deletion of any failed stack. It holds no account id, ARN, email, secret or resource id (PPY-52dd36); the commit's author is the "who" Git already records. A failed or stopped run writes a record too. Records are append-only.

### 9.2 Status

`status` reads live state and the latest record: each stack's state; whether the live template and parameters equal the pinned version's; the execution policy version against what the pinned Papyrus needs (`execution_policy_version.py`); the `CDKToolkit` version; discovery drift; the age of the last record against the site's commit; and the person-only steps still waiting.

### 9.3 Generated documentation

- `plan --explain` prints the account in plain English, in order: each stack carries a `summary` and an `expect` line in the definition ("four IAM managed policies and a boundary, no role", "expect exactly four additions"). That is where the hand-written M1 text came from; it is now data, so nobody follows or maintains a runbook.
- `docs/account.md`, written by `account docs`, is deterministic from the definition and the pinned templates (what each stack makes, what it may not touch, the approval mode, the person-only steps), so CI can `--check` it. Live facts stay in `status`, not in the committed file.
- `infra/stacks.json` is generated by `account render` (section 5.1).
- Person-only steps (registrar name servers, the Google OAuth client, SES production access, DKIM propagation) are data in the definition, with an owner and a state in `status`. They are things only the customer can do outside AWS; the command names them and checks whether they happened. It does not ask the customer to run a command for them.

## 10. Packaging, versions, compatibility

- The deployer, the `infra/account` templates and the vendored CDK bootstrap template ship inside `papyrus-newsroom` (a test keeps the copy equal to `infra/`), so the installed version's templates are what is applied and the definition pins the version. "A clean checkout of the release tag" disappears from the customer's steps.
- `python infra/pipeline/stack_deploy.py ...` keeps working with the same arguments, for GitHub mode and for the engine's own tests; `papyrus system account` wraps it and is the only documented entry.
- M1 is being applied now with the 5.159.0 runbook. Nothing here changes that: every slice is additive. The first slice writes DataParade's definition and checks it against what M1 produced; it runs against the live account only after M1 has finished, with read-only calls.
- Humorus (GitHub mode) keeps its pipeline; it adopts the definition for `plan`, `status` and `docs` (task T2), and its hand-written `stacks.json` is replaced by the generated one when the owner chooses.

## 11. Slices, in delivery order

Each is a Kanbus story under the epic, with Gherkin in `features/account-operator-<slice>.feature` and steps in `procedures/newsroom/tests/`, following `features/account-pipeline-local.feature`. Acceptance below is the short form; the full scenarios are on each story.

| # | Slice | Id | Acceptance (short) | Depends on |
| --- | --- | --- | --- | --- |
| S1 | **DataParade M1 as one definition, and a re-run that reports "no changes"**: `infra/account.yaml` for every M1 stack (execution policy and boundary, roles, CDK bootstrap with its parameters, budget, CloudTrail, SES), discovery code, `plan` and `up` as read-only diff, drift report, `render` | PPY-29a172 | See below | none |
| S2 | A fresh account: `up` creates the seeds and the CDK bootstrap through the same engine | PPY-b9eb86 | Fake-cloud fresh account: every seed and the bootstrap get a shown, approved change set; the bootstrap parameters are the written ones; vendored template equals the CDK's | S1 |
| S3 | `papyrus system account` in the installed package at the pinned version | PPY-48f191 | Wheel carries the templates, deployer and bootstrap template; version pin enforced; agent lane read-only; the script path unchanged | S1 |
| S4 | Approve once per stage with a short code | PPY-276f34 | One question per stage covering every change set in it; the M1 mistake replays as a re-ask; piped input refused before any change set; the Remove/Replace gate still first | none |
| S5 | CLI-prompted secrets, no secrets in process arguments | PPY-c162ad | Sentinel secret absent from argv, output, journal and record; `UsePreviousValue` kept; no terminal gives exit 3 | none |
| S6 | Create-time pre-flight: rendered-template IAM lint, permission and collision checks | PPY-8d643f | The pre-#1988 template fails with the right message; size checks use real values; the report lists what is not checked | none |
| S7 | Failed first create cleanup with approval | PPY-466733 | `ROLLBACK_COMPLETE` with no resources offered and deleted on approval; every other failed state stays a person's repair | none |
| S8 | `papyrus system account apply`: stages, journal, SSO checks, resume | PPY-849f7e | Resume after a stop and after an expiry never executes twice; a changed plan needs a new approval; rehearsal in a throwaway account | S1, S2, S5, S6, S7 |
| S9 | Apply record on `account-records` | PPY-86b39c | Record per run, including no-change and failed runs; no ids, ARNs, emails or secrets; append-only | S8 |
| S10 | Person-proof approval: passkey on a loopback page, approver enrolment | PPY-ff23d5 | Fixture assertions verified (signature, challenge, origin, user verification, counter); replay and made-up posts refused; a changed plan invalidates | S4, S8 |
| S11 | Generated documentation: `plan --explain`, `docs`, `status --json`, person-only checklist | PPY-4a55bf | Golden `docs/account.md` for DataParade; `--check` fails when stale | S1 |
| T1 | p.apyr.us guide and `docs/account-pipeline.md` rewritten around the definition | PPY-f2ad38 | Every command verified against the released CLI; no ids, emails or customer names; no step a customer copies | S9 |
| T2 | Humorus adopts the definition for plan, status and docs; the hand-written M1 runbook is retired for a pointer | PPY-23608b | Humorus `plan` reports no changes against its live account; the M1 runbook text is gone from the plan doc | S9 |

### S1 acceptance: tonight's M1 becomes a definition, and a re-run says "no changes"

This is the acceptance test of the whole epic in miniature, in three steps.

1. **The definition reproduces M1.** DataParade's `infra/account.yaml` renders, for each M1 stack, exactly the template and parameters the M1 runbook applied (steps 1, 4, 8, 11 to 13): same `Prefix`, `BrandId`, record patterns, SES domain, product name patterns, the discovered zone, distribution and pool ids, the bootstrap qualifier, execution policy ARNs and `FileAssetsBucketKmsKeyId=AWS_MANAGED_KEY`. Checked offline against a fake cloud holding the stacks M1 creates (a golden test), so it needs no account.
2. **A re-run on the live account reports no changes.** After the operator has finished M1, `papyrus system account plan` (and `up`) in the DataParade site repo, signed in to the DataParade account, reads the live stacks and reports for every stack "no changes", exits 0, creates no change set and asks nothing. This is the real acceptance check; it uses read-only calls and is run by the operator.
3. **Drift is reported, not hidden.** With one input changed in a copy of the definition (a record pattern, a pinned CDK version, a new product distribution in the fake cloud) the same command names the stack, the field and the kind of drift, and exits 4 under `--check`.

Known risks to settle inside S1: the live `CDKToolkit` was not made by the CDK CLI. In M1 it was created as a CloudFormation change set from `npx aws-cdk@2.1146.0 bootstrap --show-template` output (bootstrap version 32), with `CloudFormationExecutionPolicies` set to the execution-policy stack's five ARNs and `FileAssetsBucketKmsKeyId=AWS_MANAGED_KEY`; every other parameter is the template's own default. Its parameters (and the defaulted ones) must equal what the definition writes, or `plan` reports drift; reading them from the live stack is the oracle, and a difference is a finding, not something to paper over. Result (S1, PPY-29a172): the live stack equals the definition, the defaulted parameters included, and its template is byte-equal to the vendored 2.1146.0 file. The same holds for stacks made by raw `aws cloudformation deploy`: template text and parameters must match what the engine would send.

S4 to S7 are independent and small; they remove the rest of the M1 pain (confirmation, secrets, create-time failures, failed stacks) and can run in parallel with S1 to S3. S10 is the guarantee and the largest single risk, so it can start in parallel once S4 lands.

Each behaviour slice ships its Gherkin with the code (standing rule). Tests use a fake cloud with the same methods as `AwsCli`, as `test_stack_deploy.py` and `test_local_operator.py` do. No slice needs a real account except the S1 live no-change check and the S8 rehearsal.

## 12. Risks and decisions, with defaults

| Question | Default |
| --- | --- |
| Approval default for local mode | Passkey (B), with typed (A) as an explicit recorded mode for sandboxes. |
| Where the record lives | `account-records` branch of the site repo. |
| Does Anthus hold approval requests for customer accounts | No. Option C is only for accounts that run their own console. |
| One approval per stack or per stage | Per stage, bound to the digests of every change set in it. |
| Where do approver keys live | `infra/account.yaml`, reviewed; list changes shown at the next run. |
| Account id | From the SSO profile's own configuration, compared with the caller identity; never in Git. |
| Is `stacks.json` still a file | Yes, generated and checked in for GitHub mode; nobody edits it. |
| WebAuthn on a loopback origin | Chrome and Safari accept `localhost` as a secure origin with a platform authenticator; verify in a spike at the start of S10 before building. If a platform blocks it, option C or a security-key-only flow is the fallback design, to be chosen then, not now. |

Risks: the lint cannot be complete (it says so, and only grows); a vendored bootstrap template drifts from the CDK (CI check); an account bootstrapped outside the engine (by the CDK CLI or a hand-made change set) may differ from the definition in a defaulted parameter (reported as drift); `iam:SimulatePrincipalPolicy` may be denied to some operators (reported as "cannot check", not a pass); a person on a machine with no platform authenticator needs a security key (documented).

## 13. Out of scope

Cross-account organisation seeding with StackSets and the client-owned access stack (PPY-a41df9, PPY-1f6e73); a hosted service that applies accounts for a customer; changing the narrowed execution policy or the baselines; the Amplify first build and app-shell commands beyond joining the stage list; anything run against a real account by this plan.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
