# Account operator experience: standing up a newsroom in a customer's AWS account as one repeatable command

Epic PPY-0758a1. Status: plan, nothing built, no AWS call made while writing it. Facts verified 2026-12-01 against Papyrus `origin/develop` 1552df1c1 and the M1 apply runbook on `plan/dataparade-newsroom-account-move` (57afac716).

## 1. Why

Ryan, 2026-12-01, after the first real apply of the DataParade account (M1 of PPY-d48881): "this is not a great experience and we need to consider how we could build features into the Papyrus CLI or whatever to make this process smoother and more repeatable and documentable because this is just ad-hoc garbage right now... this is not going to work for a product."

The product claim is that a customer's own AWS account gets a Papyrus newsroom. That claim needs the setup to be a feature: one command, a config in Git, a record, and documentation that cannot drift. What M1 actually looked like:

| # | What happened in M1 | What the product needs | Slice |
| --- | --- | --- | --- |
| 1 | An `export` block read the account id, zone id, product CloudFront ids and Cognito pool ids into one shell, plus two long hand-written comma lists. State lived in one shell. | A checked-in account config. Run-time discovery for ids. Nothing typed but secrets. | S6 |
| 2 | Three mechanisms: raw `aws cloudformation deploy` (twice per stack), raw `npx aws-cdk bootstrap`, and `stack_deploy.py local-apply`. A hand-made change set. The CDK default `FileAssetsBucketKmsKeyId=AWS_MANAGED_KEY` had to be noticed. | One mechanism for every stack, seeds and bootstrap included. Bootstrap parameters explicit. | S5, S7 |
| 3 | The first apply failed at create time: IAM refused `arn:*:*:*:*:*name`. plan, validate-template, cfn-lint and Access Analyzer all passed. Fixed in #1988. | Pre-flight checks for create-time refusals, growing with every real one. | S3 |
| 4 | The failed stack sat in `ROLLBACK_COMPLETE` and was deleted by hand. | Detect it, offer the cleanup, delete only with approval. | S4 |
| 5 | The SSO session expired mid-run, twice. | Check the session before starting; treat an expiry as a pause; resume. | S8 |
| 6 | The budget alert address went into a silent `read -rs` exported in the same shell as the applies. A command run through the chat box ran in a fresh shell with an empty `$PAPYRUS`, and one nearly answered a confirmation prompt. | The CLI prompts for secrets itself, keeps them with `UsePreviousValue`, and an agent lane that is read-only. | S2, S5 |
| 7 | Typed confirmation: the long change set name (`papyrus-release-local-d6a3e91-20261201T143756Z`), different for every stack. Pasting the previous one cancelled the CloudTrail apply and deleted its change set. | A short confirmation that is easy for a person, and a real guarantee that a person gave it. | S1, S10 |
| 8 | No record of what was applied, when, by whom, from which versions. | A durable apply record and generated documentation. | S9, S11 |

The intent of #7 stays: a person, not an agent, approves each change to the account. The form was wrong. This plan changes the form and, where it can, strengthens the guarantee (section 6).

## 2. What exists and is reused

Nothing below is replaced. The plan adds a front door and fills gaps.

| Piece | Where | What it already does | What this plan adds |
| --- | --- | --- | --- |
| The deployer | `infra/pipeline/stack_deploy.py` (1356 lines) | Stack config, `plan`, `deploy`, `local-apply`, `app-shell-local`, `first-build`; state classification (`classify_stack`); parameters from `fromEnv` (with `keepPrevious`), `fromStackOutput`, `lookups`; the Remove/Replace gate (`review_changes`, `allowed-changes.json`); IMPORT; change set polling with proof that the execution ran; "nothing is retried". | New parameter sources, a failed-create cleanup, stages, a run journal, pre-flight, records. The engine and its safety rules stay. |
| The local operator layer | `infra/pipeline/local_operator.py` | Terminal required, account check as the first AWS call, fresh and clean checkout, `Confirmer` (typed change set name), `run_tag`, `render_table`. | A short code, `/dev/tty`, re-ask, and a person-proof approval mode. |
| The seeds | `infra/account/execution-policy.yaml`, `baseline-local.yaml`, `baseline.yaml` | Narrowed CDK execution policy (5 policies and a boundary, versioned, sealed by `execution-policy.sha256`), the two service roles, GitHub OIDC roles. | They become stacks of the same plan (today a runbook step with raw `aws cloudformation deploy`). |
| Account stacks | `infra/account/stacks/*.yaml` (`dns`, `budget`, `certificate`, `ses`, `cloudtrail`, `placeholder`) | Applied through `stack_deploy.py`. | Unchanged. |
| Budget address | PPY-f412bb | `NoEcho` parameter, `keepPrevious`, `UsePreviousValue`. | A prompt instead of an exported variable; removal of the value from the process arguments (section 7). |
| Person-only credential | PPY-2345db, `credential_is_person` (console AI budget control) | A token issued to a person-only Cognito client is checked server-side. | One approval option (section 6, option C). |
| `papyrus site google-secrets set` | `src/papyrus/operator/site_google_secrets.py` | The CLI's existing no-echo secret prompt (`getpass`, terminal required). | The same pattern for account secrets. |
| Humorus (GitHub mode) | `AnthusAI/Humorus` `infra/stacks.json`, `account-stacks.yml` | Pipeline-managed account: plan on a pull request, apply on merge, Remove/Replace gate, no approval beyond the reviewed merge. | Left as is. It adopts the config for plan, status and docs only. |

Two modes, one engine. In **GitHub mode** the human approval is the reviewed pull request, and the record is the merge commit and the run. In **local mode** (private repository, no Actions minutes) the approval is the person at the terminal, so local mode needs the strong confirmation and the record this plan designs.

## 3. The command surface

```
papyrus account plan     read-only. What would change, with pre-flight. --explain prints the runbook in plain English.
papyrus account status   read-only. Live state, drift, last record, person-only steps still waiting. --json for agents.
papyrus account up       the apply. Staged, approved by a person, resumable. Needs a person at a terminal.
papyrus account docs     writes docs/account.md from the config and the templates; --check fails when stale.
papyrus account approver add|list   enrol the person-proof approval key (slice 10).
```

Lanes: an agent (no terminal) can run `plan`, `status`, `docs`; `up` refuses with exit 3 and says which person step is next. This keeps the standing rule that agents read and never change the account. Exit codes: 0 done, 1 an apply failed, 2 a check refused (nothing executed), 3 waiting for a person (an approval, a secret or a login).

```
site repo                 papyrus account (installed package, pinned version)              the account
infra/account.yaml  ->  load + validate  ->  discover (read-only)  ->  pre-flight  ->  plan
infra/stacks.json   ->                                                                    |
                                                  stage 1: seeds -> approve -> execute -> verify
                                                  stage 2: CDK bootstrap -> approve -> execute -> verify
                                                  stage 3: account stacks -> approve -> execute -> verify
                                                                    |
                                          record on the account-records branch   +   docs/account.md
```

## 4. The account config

`infra/account.yaml` in the site repo. It is the one input. The existing `infra/stacks.json` stays (it is what GitHub mode reads) and may reference the config with three new parameter sources:

- `{"fromAccount": "zone.name"}` a pinned fact in `account.yaml`.
- `{"fromDiscovery": "productDistributionIds"}` read from the account at run time (read-only calls).
- `{"fromSecret": "budgetAlertAddress"}` prompted, never stored (section 7).

Shape (illustrative; the names are final in slice 6):

```yaml
account:
  prefix: dataparade-news              # lower-case parts, 2 to 40 characters
  brandId: data-parade
  region: us-east-1
  aws: { profile: dataparade-prod, ssoSession: dataparade }   # names, not ids
versions: { papyrus: 5.159.0, cdk: 2.1146.0 }                 # the site repo pins both
dns:
  zone: dataparade.io                                         # zone id is discovered
  newsroomRecords: [news.dataparade.io, "*.news.dataparade.io"]
mail: { sesDomain: news.dataparade.io }
budget: { name: dataparade-news-monthly, monthlyUsd: 200 }
productProtection:                                            # the product the newsroom shares an account with
  namePatterns: [<product>-backend-*, <product>-landing-*, ...]
  discover: [cloudfront.distributions, cognito.userPools]     # ids read at run time
secrets:
  - { name: budgetAlertAddress, parameter: AlertEmail, stack: budget, prompt: "Budget alert address", validate: email, keep: true }
approval: { mode: passkey, approvers: [ { handle: ryan, publicKey: "..." } ] }
records: { branch: account-records }
```

| Kind | Examples | Where it lives |
| --- | --- | --- |
| Pinned | prefix, brand id, region, profile and session names, zone name, record names, product name patterns, SES domain, budget amount, Papyrus and CDK versions, approver handles and public keys | `infra/account.yaml`, in Git, reviewed |
| Discovered | zone id, the product's CloudFront distribution ids and Cognito pool ids, the stack outputs a later stack needs, the account id (from the SSO profile's own configuration, compared with `sts get-caller-identity`) | Read at run time, shown to the person, recorded as a name, a count and a hash, never as a value |
| Secret | budget alert address, any future key | Prompted by the CLI; the stack keeps it |

Rules the validator enforces: no value shaped like an email, a 12-digit account id, an ARN or a key; an unknown key is an error; a pattern list longer than the execution policy can hold (12 patterns of at most 30 characters) is an error at plan time, not at create time. Discovery is deliberately not pinned: a distribution id in Git would be a resource id in Git (PPY-52dd36), and the product's list changes. The cost is drift, which `status` reports: a product distribution created after the execution policy was applied is not in its deny list, so `status` says a new apply is needed.

## 5. One mechanism

### 5.1 Everything is a stack

The account is an ordered list of stacks in stages. The seeds become ordinary entries (a `seed` group applied with the operator's own identity, because no service role exists yet) and the CDK bootstrap becomes a stack too.

| Stage | Stacks | Identity | Why a stage |
| --- | --- | --- | --- |
| 1 Seeds | `<prefix>-execution-policy`, `<prefix>-account-roles` | the operator | The roles do not exist before this; the roles stack needs the policies. |
| 2 Bootstrap | `CDKToolkit` | the operator | Needs the execution policy ARNs (the stage 1 output). |
| 3 Account | `budget`, `cloudtrail`, `ses`, then `dns`, `certificate`, app shell as configured | the service role | A change set for these needs the service role from stage 1. |

A stage is the unit of approval (section 6). Change sets of stage 3 cannot exist before stage 1 is applied, so `plan` shows them as "planned after stage 1 applies" rather than pretending, and `up` creates them when their turn comes. The plan is therefore reviewed in the order it runs.

### 5.2 The CDK bootstrap

The bootstrap template is vendored per pinned CDK version (`infra/account/cdk-bootstrap/<cdk version>.yaml`), and its parameters are explicit config: qualifier, trusted accounts none, `CloudFormationExecutionPolicies` from the execution-policy stack's `ExecutionPolicyArns` output, and `FileAssetsBucketKmsKeyId` as a stated choice (so the CLI default `AWS_MANAGED_KEY` is never inherited by accident). A CI check compares the vendored file with `npx aws-cdk@<pinned> bootstrap --show-template`, so `npx` is not needed at apply time and the template is the reviewed one. A `CDKToolkit` that already exists is compared (version, qualifier, execution policies) and the run stops on a difference; it is never replaced.

### 5.3 Resumable

- **State is the account.** Every step is idempotent. A rerun recomputes desired against actual: finished stacks show "no changes".
- **A run journal** at `~/.papyrus/account/<prefix>/<run id>.json` (outside the repo, no secrets) holds the run id, the stage reached, and each approval with the digest it covers. An approval is valid only for the same change set, template hash and parameter hash; anything else is shown again.
- **Never executed twice.** On resume the command reads the change set's `ExecutionStatus` and the stack status first; an execution already in progress or complete is observed (the existing "proof that this execution ran" logic), not started again. This keeps the deployer's rule that nothing is retried.
- **SSO.** Before starting, the command reads the profile's cached session expiry and compares it with the longest step it is about to run (bootstrap and SES are the long ones). Too little left: it prints `aws sso login --sso-session <name>` and does not start. An expiry during a run (`ExpiredToken`, "SSO session ... has expired") is a pause: exit 3, the login command, and the next run resumes by observing.

### 5.4 A failed first create

Today `classify_stack` stops on `ROLLBACK_COMPLETE` with "a person must repair it". New, narrow rule: a stack of this account (its name starts with the prefix) in `ROLLBACK_COMPLETE` that holds no live or retained resource is offered for deletion. The command shows the first failed event (the cause), the resource list (none), and asks for the same confirmation as a change set. Approved: delete, then plan again as a first create. Declined: leave it and stop. `UPDATE_ROLLBACK_FAILED`, `DELETE_FAILED`, and a `ROLLBACK_COMPLETE` stack with a retained resource are never offered; the command prints the repair steps and stops. The deletion is a recorded step.

## 6. Confirmation that keeps the human-approval guarantee

### 6.1 What the guarantee is, and what the present form does

The rule is that a person, not an agent, approves each change to the account. Today the protection is `require_terminal` (standard input must be a terminal) and typing the change set name. That stops an agent that can only run commands through a chat box (no terminal), which is how M1 ran. It does not stop an agent with a shell on the same machine: it can open a pseudo-terminal, read the printed name and type it. Typing a name or a short code is fakeable by anything that holds the terminal. A longer string does not help; the form carries no proof of a person.

A guarantee needs something the agent in the same session does not hold. Options:

| Option | How it works | Stops a pty-capable agent in the same session | Works in a brand-new account | Binds to the exact change sets | Cost |
| --- | --- | --- | --- | --- | --- |
| A. Short typed code | Random code of at most 6 characters per change set, read from `/dev/tty`, re-asked on a miss | No (same as today) | Yes | Yes (code printed with the table) | None; Ryan's complaint fixed |
| B. Passkey tap on a loopback page | CLI serves a one-shot page on 127.0.0.1; the person taps Touch ID or a security key; the browser signs a challenge that is the digest of the stage's change sets; the CLI verifies against approver public keys from the config | Yes: an agent has no way to produce the assertion without the person's authenticator | Yes: no server, no newsroom needed | Yes (challenge = digest) | A WebAuthn verifier; one-time enrolment per approver |
| C. Console approval as a person | CLI posts the stage digest to a console; the person approves signed in through the person-only Cognito client (PPY-2345db, `credential_is_person`); the CLI polls | Yes (token never reaches the terminal) | No: needs a console, and the first account has no newsroom yet; for a customer account it depends on whose console holds the request | Yes | A console screen and an approvals service |
| D. Step-up AWS session | Executing needs a separate Identity Center permission set with a fresh browser MFA and a short session | Partly: the person authenticates, but the token then sits in the shared cache and approves a session, not a change | Yes | No | Identity Center design in each customer account |

### 6.2 Recommendation

Make **B** the target and the default (`approval.mode: passkey`). It is the only option that needs no existing newsroom, works in a customer's own account, and ties the approval to a digest of exactly what was shown. Ship **A** first, in slice 1, because it removes Ryan's complaint at once and costs almost nothing; keep it afterwards only as an explicit, recorded, lower-assurance mode (`approval.mode: typed`) for sandbox accounts, never as a silent fallback (standing rule: no fallbacks). Add **C** later for accounts that already run a console, reusing `credential_is_person`. Treat **D** as separate hardening (least privilege for the plan identity versus the apply identity), not an approval.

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

- Declared in the config by name, prompt text and validator; never the value.
- Asked by the CLI at the controlling terminal with no echo, twice, mismatch refused. Never from standard input, never from a flag.
- Kept: when the stack already holds the parameter, the change set says `UsePreviousValue` and nothing is asked (PPY-f412bb). A new value is asked only when the stack lacks one or the person passes `--change-secret <name>`.
- Never logged: not in output, the run journal, the record, the job summary or an error message. CloudFormation masks `NoEcho` values as `****`.
- Not in a file. Not on a command line. **Found while writing this plan:** `AwsCli.create_change_set` passes every parameter, including a `NoEcho` value, in the `aws` process arguments (`--parameters <json>`), where any local process can read it. Slice 2 passes parameters through a `--cli-input-json` file with mode 0600 that is removed afterwards (or standard input), and tests the arguments.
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
| A file committed to the site repo | History in Git next to the config it applied; reviewable; readable without AWS; matches "defined in Git" | Needs a commit; a laptop that cannot push loses it; the checkout must stay clean for the next run |
| Stack tags | Lives with the account | Changing tags updates every taggable resource, so each apply would modify everything; only the latest value |
| The newsroom's own data | Product-native | The newsroom does not exist in M1; the thing being changed would hold its own audit |
| An in-account ledger stack (table or bucket) | Close to the account | More IAM and cost; a new thing to bootstrap; unreadable without AWS access |

**Recommendation: a JSON file per run on a dedicated `account-records` branch of the site repo**, written by the CLI through a git worktree so the operator's checkout never goes dirty or ahead (the existing "clean and pushed" check keeps working), and pushed at the end of the run. A separate branch avoids protected-branch friction on `main` and keeps records out of the review path; CloudFormation's own change set and stack events, and CloudTrail (the account has the trail), remain the in-account evidence, correlated by change set name.

A record holds: run id, UTC start and end, Papyrus version, site commit, the config's hash, per stage the stacks with change set name, approved digest, result and the first failed event if any, the approval mode and approver handle, secrets as "kept" or "set" (never the value), discovered inputs as a name, count and hash, and the deletion of any failed stack. It holds no account id, ARN, email, secret or resource id (PPY-52dd36); the commit's author is the "who" Git already records. A failed or stopped run writes a record too. Records are append-only.

### 9.2 Status

`status` reads live state and the latest record: each stack's state; whether the live template and parameters equal the pinned version's; the execution policy version against what the pinned Papyrus needs (`execution_policy_version.py`); the `CDKToolkit` version; discovery drift; the age of the last record against the site's commit; and the person-only steps still waiting.

### 9.3 Generated documentation

- `plan --explain` prints the runbook: each stack carries a `summary` and an `expect` line in its config ("makes four IAM managed policies and no role", "expect exactly four additions"), which is where today's hand-written M1 text came from.
- `docs/account.md`, written by `account docs`, is deterministic from the config and the pinned templates (what each stack makes, what it may not touch, the approval mode, the person-only steps), so CI can `--check` it. Live facts stay in `status`, not in the committed file.
- Person-only steps (registrar name servers, the Google OAuth client, SES production access, DKIM propagation) are data, with an owner and a state in `status`.

## 10. Packaging, versions, compatibility

- The deployer and the `infra/account` templates ship inside `papyrus-newsroom` (a test keeps the copy equal to `infra/`), so the installed version's templates are what is applied and the site repo pins the version. "A clean checkout of the release tag" disappears from the operator's steps.
- `python infra/pipeline/stack_deploy.py ...` keeps working with the same arguments; `papyrus account` wraps it.
- M1 is being applied now with the 5.159.0 runbook. Nothing here changes that: every slice is additive, and DataParade moves onto the command after M1 (task T2), not during it.
- Humorus (GitHub mode) keeps its pipeline; it adopts the config for `plan`, `status` and `docs` only.

## 11. Slices, in delivery order

Each is a Kanbus story under the epic, with Gherkin in `features/account-operator-<slice>.feature` and steps in `procedures/newsroom/tests/`, following `features/account-pipeline-local.feature`. Acceptance below is the short form; the full scenarios are on each story.

| # | Slice | Id | Acceptance (short) | Depends on |
| --- | --- | --- | --- | --- |
| S1 | Short per-change-set approval code, re-ask on a miss, read from `/dev/tty` | PPY-276f34 | The M1 CloudTrail mistake replays as a re-ask; piped input refused before any change set; Remove/Replace gate still first | none |
| S2 | CLI-prompted secrets, no secrets in process arguments | PPY-c162ad | Sentinel secret absent from argv, output, journal and record; `UsePreviousValue` kept; no terminal gives exit 3 | none |
| S3 | Create-time pre-flight: rendered-template IAM lint, permission and collision checks | PPY-8d643f | The pre-#1988 template fails with the right message; size checks use real values; report lists what is not checked | none |
| S4 | Failed first create cleanup with approval | PPY-466733 | `ROLLBACK_COMPLETE` with no resources offered and deleted on approval; every other failed state stays a person's repair | none |
| S5 | `papyrus account` in the installed package at the pinned version | PPY-48f191 | Wheel carries the templates and deployer; version pin enforced; agent lane read-only; old script path unchanged | none |
| S6 | `infra/account.yaml`, discovery, `plan` and `status` | PPY-29a172 | The DataParade config reproduces the M1 runbook's parameters; secret-shaped values refused; drift reported | S5 |
| S7 | Seeds and CDK bootstrap as stacks of the same engine | PPY-b9eb86 | Fresh account: every seed has a change set shown and approved; bootstrap parameters explicit; vendored template equals the CDK's | S6 |
| S8 | `papyrus account up`: stages, journal, SSO checks, resume | PPY-849f7e | Resume after a stop and after an expiry never executes twice; a changed plan needs a new approval; rehearsal in a throwaway account | S2, S4, S6, S7, S3 |
| S9 | Apply record on `account-records` | PPY-86b39c | Record per run, including failed runs; no ids, ARNs, emails or secrets; append-only | S8 |
| S10 | Person-proof approval: passkey on a loopback page, approver enrolment | PPY-ff23d5 | Fixture assertions verified (signature, challenge, origin, user verification, counter); replay and made-up posts refused; changed plan invalidates | S1, S8 |
| S11 | `plan --explain`, `docs`, `status --json`, person-only checklist | PPY-4a55bf | Golden `docs/account.md` for DataParade; `--check` fails when stale | S6 |
| T1 | p.apyr.us guide and a rewrite of `docs/account-pipeline.md` around the commands | PPY-f2ad38 | Every command verified against the released CLI; no ids, emails or customer names | S9 |
| T2 | Adopt in DataParade-newsroom; retire the hand-written M1 runbook | PPY-23608b | Generated plan equals what M1 applied; first record from a real no-change run | S9 |

S1 to S5 are independent and small; they remove the worst of the M1 pain (confirmation, secrets, create-time failures, failed stacks) before the larger config work. S10 is the guarantee and is the largest single risk, so it can start in parallel once S1 lands.

Each behaviour slice ships its Gherkin with the code (standing rule). Tests use a fake cloud with the same methods as `AwsCli`, as `test_stack_deploy.py` and `test_local_operator.py` do. No slice needs a real account except the S8 rehearsal.

## 12. Risks and decisions, with defaults

| Question | Default |
| --- | --- |
| Approval default for local mode | Passkey (B), with typed (A) as an explicit recorded mode for sandboxes. |
| Where the record lives | `account-records` branch of the site repo. |
| Does Anthus hold approval requests for customer accounts | No. Option C is only for accounts that run their own console. |
| One approval per stack or per stage | Per stage, bound to the digests of every change set in it. |
| Where do approver keys live | `infra/account.yaml`, reviewed; list changes shown at the next run. |
| Account id | From the SSO profile's own configuration, compared with the caller identity; never in Git. |
| WebAuthn on a loopback origin | Chrome and Safari accept `localhost` as a secure origin with a platform authenticator; verify in a spike at the start of S10 before building. If a platform blocks it, option C or a security-key-only flow is the fallback design, to be chosen then, not now. |

Risks: the lint cannot be complete (it says so, and only grows); a vendored bootstrap template drifts from the CDK (CI check); `iam:SimulatePrincipalPolicy` may be denied to some operators (reported as "cannot check", not a pass); a person on a machine with no platform authenticator needs a security key (documented).

## 13. Out of scope

Cross-account organisation seeding with StackSets and the client-owned access stack (PPY-a41df9, PPY-1f6e73); changing the narrowed execution policy or the baselines; the Amplify first build and app-shell commands beyond joining the stage list; anything run against a real account by this plan.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
