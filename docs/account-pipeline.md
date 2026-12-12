# The account pipeline: a deployment's AWS account is defined in Git

Epic PPY-9bd776. Rule (Ryan, 2026-11-11): nobody creates a cloud resource by hand. Every resource is defined in Git and applied by a pipeline on merge. Agents read with the AWS CLI and never create or change.

This page is for a **deployment repository** (a publication group's own repo and AWS account, in our organisation, another organisation, or a client's account). Papyrus's own release pipeline for the Anthus accounts is [infra/pipeline/README.md](../infra/pipeline/README.md); it is unchanged and keeps working. Nothing here edits the `papyrus-pipeline-approver` or `papyrus-stack-pipeline` stacks.

## The pieces

| Piece | Where | What it is |
| --- | --- | --- |
| Account baseline | `infra/account/baseline.yaml` | One CloudFormation stack, `<prefix>-github-deploy`: the GitHub OIDC provider and five roles. Seeded once by a person, afterwards changed only by the pipeline, with no person's approval. |
| Account stacks | `infra/account/stacks/` (`dns`, `budget`, `certificate`, `ses`, `cloudtrail`, `placeholder`, `monitoring-table`) | Templates a deployment repo references as `papyrus:infra/account/stacks/dns.yaml`. |
| Shared services | `monitoring-table` plus `infra/procedures/` (the procedure runner and its repository) | What a site's backend needs in its account; see [Shared services in a deployment account](#shared-services-in-a-deployment-account). |
| Deployer | `infra/pipeline/stack_deploy.py --config <path>` | The same deployer Papyrus releases use, with optional config for deployment repos: `root`, `papyrus:` templates, inline templates, `enabled`, `fromEnv` / `fromStackOutput` parameters, CloudFormation **import**, a name-server check, `group`, and a `changed` check. |
| Local baseline | `infra/account/baseline-local.yaml` | The baseline for [local operator mode](#local-operator-mode-no-github-actions): the two CloudFormation service roles and nothing else (no GitHub OIDC provider, no role trusted to a repository). |
| Local operator layer | `infra/pipeline/local_operator.py`, `stack_deploy.py local-apply`, `stack_deploy.py app-shell-local`, `stack_deploy.py first-build` | The same deployer run by a person at a terminal: checks the account and the checkout, prints every change set and executes only after the operator types its name back. |
| Workflow | `.github/workflows/account-stacks.yml` | Reusable (`workflow_call`): lint, read-only plan on pull requests, deploy on merge to `main`, apply of the baseline when it differs. |

## What a deployment repo contains

`infra/stacks.json` (stack settings only, no account ids), optional `infra/stacks/*.yaml` of its own, `infra/expected-nameservers.json`, `infra/allowed-changes.json`, and a workflow that calls `account-stacks.yml`:

```yaml
name: Infrastructure
on:
  pull_request: {branches: [develop, main]}
  push: {branches: [main], paths-ignore: ["project/**"]}
jobs:
  account:
    permissions: {contents: read, id-token: write}
    uses: AnthusAI/Papyrus/.github/workflows/account-stacks.yml@<papyrus tag>
    with:
      prefix: <prefix>
      papyrus-ref: <the same tag>
      aws-account-id: ${{ vars.AWS_ACCOUNT_ID }}
```

The repository variable is `AWS_ACCOUNT_ID` (a variable, not Git). The budget alert address is never in Git, on the board or in a GitHub variable. The budget stack takes it as a `NoEcho` parameter that the deployer reads from an environment variable named in the config and then keeps; see [The budget alert address](#the-budget-alert-address).

A stack that must wait is `"enabled": false` with a `reason`. A stack that can only succeed after the registrar delegates the domain (a DNS-validated certificate, and the placeholder site that needs it) is enabled with `"when": {"delegated": {"zone": "<domain>", "expectedFile": "expected-nameservers.json"}}`: until the public name-server answers for the domain equal the expected set, the deployer skips it with a notice (not an error), and the next run after delegation creates it. This avoids a CloudFormation stack that sits in progress for hours waiting for ACM validation and may roll back. `stack_deploy.py delegation --config <path>` reports the state with no AWS credentials and writes `delegated=true|false` to `$GITHUB_OUTPUT`, which a scheduled watcher can use.

Mail: the `ses` stack creates the identity with Easy DKIM, a custom MAIL FROM domain (MX and SPF records) and a DMARC record in the zone. SES verifies by itself once the domain is delegated. It sets no DMARC report address (an address does not go in Git; the report address of Papyrus's own sending domains is an SSM parameter read by `infra/email/papyrus-dmarc.yaml`, see `infra/email/README.md`). SES production access is a request to AWS that a person makes.

Mail events: the `ses` stack also creates, before any mail is sent, a configuration set (reputation metrics on, sending on, the suppression list for bounces and complaints), an SNS topic, and an event destination that publishes only BOUNCE, COMPLAINT, DELIVERY_DELAY and REJECT to the topic. SEND, OPEN and CLICK are not recorded: no tracking pixels. The topic policy lets only SES, from this account and this configuration set, publish. `ConfigurationSetName` and `EventTopicName` are required parameters with no default, so a config cannot forget them; start both with the deployment prefix (the service role is scoped to `<prefix>-*`).

Audit trail: the `cloudtrail` stack creates one multi-region trail (management events only: no data events, no Insights; global service events included; log file validation on) and a private S3 bucket for its logs: all public access blocked, owner-enforced ownership, SSE-S3 encryption, TLS required, retained if the stack is deleted, no versioning (CloudTrail never overwrites a log object and validation proves integrity). Logs expire after `RetentionDays` (default 400, minimum 30) and incomplete multipart uploads after 7 days. Cost: the first copy of management events in an account is free; only the S3 storage of the logs is billed. Name the trail and stack with the prefix (`<prefix>-trail` in a stack named `<prefix>-cloudtrail`): the bucket gets a generated name that starts with the stack name.

Placeholder: the `placeholder` stack serves one labelled HTML page on the apex and www from a CloudFront Function (no bucket, no upload), until the real site takes the domain over.

## Check the repository's OIDC subject before the apply

The roles trust the repository's OIDC subject. Newer GitHub repositories can use **immutable subject claims**, where the subject is `repo:<owner>@<owner id>/<repo>@<repo id>:...` instead of `repo:<owner>/<repo>:...`; a role that trusts the classic form refuses every run (found on Humorus, 2026-11-11). Read the repository's prefix and pass it as `GithubSubjectPrefix` (leave it empty for the classic form):

```bash
gh api repos/<owner>/<repo>/actions/oidc/customization/sub    # sub_claim_prefix
```

## The one apply by a person

The first apply of the baseline cannot come from a pipeline that does not exist yet. It is a single documented command (replacing `bootstrap.sh` for a deployment account). It writes no repository variable of any repository.

```bash
aws cloudformation deploy --stack-name <prefix>-github-deploy \
  --template-file infra/account/baseline.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides Prefix=<prefix> GithubRepository=<owner>/<repo> BudgetName=<budget name>
```

Review first with `--no-execute-changeset`. Add `CreateOidcProvider=false` if `aws iam list-open-id-connect-providers` already lists `token.actions.githubusercontent.com`. Then set the `AWS_ACCOUNT_ID` variable on the deployment repo and create the GitHub environment `pipeline-roles` **before** merging any change to the baseline, with its deployment branch policy set to the release branch only and **no required reviewers** (nobody has to click anything; add reviewers there only if a deployment wants a human gate, in which case the roles job waits for it). Without the branch policy a job on any branch could name the environment and assume the roles-apply role. After this, every change goes through the pipeline.

## What the roles can do, in plain English

- **`<prefix>-github-deploy`**: only a run of the repository started by a push to `main`. Starts and reads Amplify jobs on the production branch, and for the first build reads the app, reads and updates that one branch's variables, and lists SSM parameter names. Creates, reads and executes CloudFormation change sets on stacks named `<prefix>-*`, always through the service role (a change set made any other way is refused). Looks up a hosted zone and one budget by name, read-only. It is explicitly denied every write to the baseline stack. Cannot create or change IAM.
- **`<prefix>-github-plan`**: any pull request in the repository (not forks). Read-only: describes `<prefix>-*` stacks, reads their templates, looks up the zone and budget. Creates nothing.
- **`<prefix>-github-watch`**: only a run of the repository on its default branch (parameter `DefaultBranch`, default `develop`; GitHub runs scheduled workflows only from there). Read-only: describes `<prefix>-*` stacks, reads the Amplify app, and lists SSM parameter **names** (`ssm:DescribeParameters`). It cannot read a parameter value.
- **`<prefix>-github-roles-apply`**: only a job in the GitHub environment `pipeline-roles`, whose deployment branch policy allows `main` only. It needs no person's approval. Can run a change set on the baseline stack only, through the roles service role.
- **`<prefix>-cloudformation`**: what CloudFormation itself uses for the account stacks. Route 53 zones and records, one budget, ACM certificates, SES identities, configuration sets and event destinations (named `<prefix>-*`), SNS topics named `<prefix>-*`, one CloudTrail trail named `<prefix>-*` and S3 buckets named `<prefix>-*` (create, policy, encryption, lifecycle; for the trail logs), CloudFront distributions and functions for the placeholder site. No IAM.
- **`<prefix>-cloudformation-roles`**: what CloudFormation uses for the baseline stack. IAM on the six pipeline roles and the GitHub provider, and nothing else.

Residual risk: whoever can merge to `main` can change, through the roles job, what the pipeline may do. The safety is the main-only trust on every role, branch protection on `main` (a pull request and the `ci` check), the roles service role's narrow IAM rights, and the deployer refusing any Replace or Remove that `allowed-changes.json` does not list. The change set is in the job summary after the fact.

## The app shell

A site's Amplify app, Cognito pool and the rest live in one per-site CDK stack, defined in `infra/amplify-app-shell` and synthesized by the published command `papyrus-infra synth --site infra/site.json --out cdk.out`. The reusable workflow `.github/workflows/app-shell-deploy.yml` deploys it on merge to `main`, with GitHub OIDC and no person involved:

```yaml
jobs:
  app-shell:
    permissions: { contents: read, id-token: write }
    uses: AnthusAI/Papyrus/.github/workflows/app-shell-deploy.yml@<papyrus tag>
    with:
      prefix: myco
      papyrus-ref: <the same tag>
      aws-account-id: ${{ vars.AWS_ACCOUNT_ID }}
      stack-name: <the stack name infra/site.json produces>
      site-id: <siteId>
```

- **`synth`** runs on pull requests, pushes and manual runs, with no AWS credentials. It installs the repository's dependencies, synthesizes, and runs `infra/pipeline/check_cdk_manifest.py`, which fails unless the cloud assembly holds exactly one CloudFormation stack and its name is `stack-name`.
- **`deploy`** runs only for a push or manual run on `main`. It assumes `<prefix>-github-deploy`, runs `aws-cdk deploy` on the already synthesized assembly. It reads the stack output `CmsAppId` and passes it on as the job output `app-id`.
- **`build`** (only when `start-amplify-build` is true; the default is false) starts the Amplify release job through `amplify-deploy.yml`, as `<site-id>-github-deploy`. Leave it off until the app has a build source (below). It calls the `main` copy of `amplify-deploy.yml`, because `./` in a reusable workflow resolves in the caller's repository.

### The roles, and the power, in plain English

The baseline's `<prefix>-github-deploy` role gains permission to assume exactly the CDK bootstrap deploy role and file-publishing role (`cdk-<CdkQualifier>-deploy-role-...` and `cdk-<CdkQualifier>-file-publishing-role-...`, never the image-publishing or lookup roles; the qualifier parameter defaults to `hnb659fds`).

What that means: **a push to `main` can run any CloudFormation change as the CDK CloudFormation execution role.** Read-only checks of the Humorus account on 2026-11-11 found the `CDKToolkit` bootstrap at version 33 with qualifier `hnb659fds`, the `CloudFormationExecutionPolicies` parameter empty, and so the AWS-managed `AdministratorAccess` policy attached to `cdk-hnb659fds-cfn-exec-role`; the roles `cdk-hnb659fds-{cfn-exec,deploy,file-publishing,image-publishing,lookup}-role` exist. For that account the execution role **is** `AdministratorAccess`. The baseline's explicit deny on the baseline stack does not bind the CDK path, because the change set is made by the CDK deploy role, not by the pipeline role. Three things hold it in check: main-only trust on the role, branch protection on `main`, and the manifest check, which is what stops a synth from naming another stack (the baseline, say). The Replace/Remove refusal of `stack_deploy.py` does not apply to CDK deploys. A tighter bootstrap (`CloudFormationExecutionPolicies` set to a narrow policy) is a follow-up.

### How the Amplify app gets its code (the Machines on Machines mechanism)

This is how every Papyrus Amplify site works today, checked read-only on the Machines on Machines app:

- The app-shell stack creates the Amplify app with **no repository**. Amplify's own auto-build is off (`enableBranchAutoBuild: false`), there are no webhooks, and the production branch builds only when told to.
- The app is then **connected to its GitHub repository once**, in the Amplify console, by an organisation administrator authorizing the Amplify GitHub App for that repository ("Connect repository", see [site-hosting.md](site-hosting.md#one-time-github-app-connection-per-app)). Afterwards `get-app` shows the repository and `repositoryCloneMethod: TOKEN`: Amplify holds the GitHub App's installation access. **We hold no token** (no PAT, nothing in SSM or GitHub secrets), and there is no API for this handshake.
- Every deploy after that is started by the repository's own workflow: a push to `main` signs in with GitHub OIDC as `<siteId>-github-deploy` (main only) and runs `amplify start-job --job-type RELEASE --commit-id <sha>`, then waits for it ([amplify-deploy.yml](../.github/workflows/amplify-deploy.yml)). That role is created by the app-shell stack. The Amplify build runs the backend (`ampx pipeline-deploy`) and the Next build.

So the one hand step is the **connection**: an authorization, like giving the registrar the name servers or creating the Google client, not a resource. It is a person-only step, once per app. Everything else is codified: the app, its roles, the branch, the OIDC role and each deploy. The `app-shell-deploy.yml` workflow can run `start-amplify-build` after the stack deploys; leave it false until the app has been connected, because a job on an unconnected app fails.

If a deployment must have no such step at all, the route to evaluate is a token-free CodeCommit mirror (Actions pushes each commit to an AWS CodeCommit repository with short-lived OIDC credentials, and the app builds from CodeCommit with an IAM service role). A spike has to prove it first; nothing here builds it. Amplify Hosting does not support manual deploys for server-side rendered apps (AWS documentation), so the Git-less route is not available for these apps.

### The first build starts by itself

A brand-new site backend is too big for one CloudFormation operation, so its first Amplify build runs twice: pass 1 with the branch variable `PAPYRUS_BOOTSTRAP_STAGE=1`, then pass 2 without it ([site-hosting.md](site-hosting.md#start-a-new-papyrus-site-the-two-deploy-first-backend)). Nobody has to start it or tell anyone. Once the two person-only steps are done, a watcher notices and the first build runs, and then the watcher turns itself off:

1. the Amplify app has a repository connected (see above), and
2. the Google client parameters exist in SSM (`papyrus system site set-google-secrets`, [google-oauth-setup.md](google-oauth-setup.md)).

Two reusable workflows and one script do it, `infra/pipeline/amplify_first_build.py`:

- **`first-build-watch.yml`** is called by a thin scheduled workflow on the repository's default branch every 15 minutes. It signs in as `<prefix>-github-watch` (read-only, default branch only) and runs `amplify_first_build.py check`: the app-shell stack has `CmsAppId`, `get-app` shows a repository, and SSM has parameters named `.../GOOGLE_CLIENT_ID` and `.../GOOGLE_CLIENT_SECRET` under `/amplify/<appId>/`. It reads names, never values, and prints only a plain status line (never the app id). Not ready is not an error: the run just says what is missing. When ready it dispatches `first-build.yml` on `main` and disables its own calling workflow, so it never runs again.
- **`first-build.yml`** runs only for a push or manual dispatch on `main`, as `<prefix>-github-deploy`, and runs `amplify_first_build.py run --commit-id <sha>`. It is idempotent and resumable. It marks its Amplify jobs with the commit message `first-build pass 1` and `first-build pass 2` and decides from the branch's jobs: a pass-2 job succeeded means done; a running first-build job is waited for; a pass-1 job that succeeded means remove `PAPYRUS_BOOTSTRAP_STAGE` (update-branch replaces the whole variable map, so it reads the branch first and keeps every other variable exactly) and start pass 2; no first-build job yet means set the variable, start pass 1, wait, remove the variable, start pass 2, wait. It polls every 20 seconds with an overall timeout of 50 minutes. When pass 2 has succeeded it runs `gh workflow disable` on the watcher, with the job's own token.
- A failed or cancelled pass stops the run with exit 1 and a message, and never loops. A person reads the Amplify job log and fixes the cause. A failed first create can also leave the Amplify backend root stack `amplify-<appId>-<branch>-branch-<hash>` in `ROLLBACK_COMPLETE`; CloudFormation cannot update it, so a person or the pipeline deletes it first. Then dispatch `first-build.yml` with `retry-failed` true to start again. If the timeout runs out, the Amplify job keeps running; running again resumes waiting.

The callers (the file names are the caller's; the watcher needs `actions: write` to dispatch the build and to disable itself):

```yaml
# .github/workflows/first-build-watch.yml  (default branch)
name: first-build-watch
on: { schedule: [{ cron: "*/15 * * * *" }], workflow_dispatch: {} }
jobs:
  watch:
    permissions: { contents: read, id-token: write, actions: write }
    uses: AnthusAI/Papyrus/.github/workflows/first-build-watch.yml@<papyrus tag>
    with:
      prefix: myco
      papyrus-ref: <the same tag>
      aws-account-id: ${{ vars.AWS_ACCOUNT_ID }}
      stack-name: <the app-shell stack name>
      watcher-workflow-file: first-build-watch.yml
      dispatch-workflow: first-build.yml
---
# .github/workflows/first-build.yml  (on main)
name: first-build
on: { workflow_dispatch: { inputs: { retry-failed: { type: boolean, default: false } } } }
jobs:
  first-build:
    permissions: { contents: read, id-token: write }
    uses: AnthusAI/Papyrus/.github/workflows/first-build.yml@<papyrus tag>
    with:
      prefix: myco
      papyrus-ref: <the same tag>
      aws-account-id: ${{ vars.AWS_ACCOUNT_ID }}
      stack-name: <the app-shell stack name>
      retry-failed: ${{ inputs.retry-failed || false }}
```

The deploy role's first-build rights are limited to that one app and branch (`GetApp`, `GetBranch`, `UpdateBranch`, `ListJobs`, `StartJob`, `GetJob`) plus `ssm:DescribeParameters`. `UpdateBranch` can change that branch's environment variables, so it stays on the main-only role.

### Narrowing the Amplify rights to the one app

The baseline's `AmplifyAppId` parameter sets which Amplify app the deploy and first-build rights cover; the seed leaves it `*` because the app does not exist yet. Once the app-shell stack has deployed, the stack config reads the id from the stack output instead, so no id is in Git: `"AmplifyAppId": {"fromStackOutput": {"stack": "<prefix>-app-shell", "output": "CmsAppId", "default": "*"}}`. A source stack that is not in the config (deployed by another workflow) is only read, and `default` keeps a fresh account working until the app exists. The roles-apply role can read stack outputs for this, and the roles job re-applies the baseline when the id appears.

### Google sign-in (person-only)

Signing in with Google also needs a person once: the Cognito domain prefix, the two redirect URIs in the Google console, and `papyrus system site set-google-secrets`. Follow [google-oauth-setup.md](google-oauth-setup.md).

## The budget alert address

`infra/account/stacks/budget.yaml` takes `AlertEmail` as a plain `String` parameter with `NoEcho: true` and an email-shaped `AllowedPattern`. No SSM parameter has to exist and nobody makes anything by hand. The deployment config reads the address from an environment variable and keeps it afterwards:

```json
"parameters": { "BudgetName": "<budget name>", "AlertEmail": { "fromEnv": "BUDGET_ALERT_EMAIL", "keepPrevious": true } }
```

- **Variable set**: its value is passed (the first apply, or to change the address).
- **Variable unset, stack holds the parameter**: the change set says `UsePreviousValue`, so a later apply does not retype it.
- **Variable unset, stack missing or without the parameter**: the deploy stops before any change set and names the variable; `plan` prints a note instead.

For an adopted budget the typed value must equal the live subscriber: `NotificationsWithSubscribers` and `BudgetName` are create-only properties of `AWS::Budgets::Budget`, so a difference would replace the budget and the deployer refuses any Replace.

The budget carries the Prospectus cost tags as `ResourceTags` (`anthus:account=owner`, `anthus:app=papyrus`, `anthus:cost-key=owner/papyrus/`; no deployment, since it watches the whole account). Resource tags update in place, so a stack applied before the tags existed sees one Modify of `MonthlyBudget` (Replacement False). CloudFormation refuses a change set that changes only parameters or the stored template, so that Modify is also what let the Humorus budget, imported with the old SSM-name template, store the new template and a typed address (PPY-2ffab8).

**Local operator**: type it without echo, never on the command line or in shell history, then apply:

```bash
read -rs BUDGET_ALERT_EMAIL && export BUDGET_ALERT_EMAIL
python $PAPYRUS/infra/pipeline/stack_deploy.py local-apply --config infra/stacks.json
```

**GitHub mode**: pass the same environment variable to the job from a secret store of your choice. What is true: the deployer never prints the value (not in the plan, the change set tables, the job summary or an error), and CloudFormation masks a `NoEcho` parameter as `****`. Beyond that, a GitHub repository secret is acceptable only in a private repository; in a public repository the workflow logs are public, so use an external secret store and keep the value out of the repository's secrets and variables.

### Migrating an existing budget stack

The old value of `AlertEmail` was the *name* of an SSM parameter (for example `/<prefix>/budget-alert-email`). That is not an address, so a deployment that still passes it fails the new `AllowedPattern` when the change set is created (loud, nothing is changed). To migrate:

1. Set the config as above (`fromEnv` with `keepPrevious`).
2. Type the address once (`read -rs`, as above) and apply. It must equal the live subscriber, so the change set shows no Replace.
3. From then on the stack keeps the value; later applies need no variable.
4. The old SSM parameter can then be deleted by its owner, and the person-only step disappears.

The baselines still carry the statement `ReadTheBudgetAlertAddress` (`ssm:GetParameter(s)` on `/<prefix>/budget-alert-email`), marked legacy in `baseline.yaml` and `baseline-local.yaml`, for deployments that have not migrated. It is removed one release after the known deployments have migrated.

## Adopting what already exists

A zone, budget or role made by hand is **imported**, never replaced:

- The template has `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`, so deleting the stack never deletes the resource.
- The deployer looks the existing resource up by name (read-only), creates a CloudFormation `IMPORT` change set, and refuses to execute it if any change is not an `Import`. A follow-up update then applies the template's properties under the usual Remove/Replace safety.
- For a zone, the deploy then compares the zone's name servers to `infra/expected-nameservers.json` and fails if they differ. Pull requests show the same check in the read-only plan.
- Imports into a live account are read by a person (the change set is in the job summary) before the first merge that triggers them.

## Narrowed execution policy

Story PPY-5d24eb (gap G6 of the DataParade move). `cdk bootstrap` gives CloudFormation an execution role with `AdministratorAccess` unless told otherwise, so a push that deploys the app shell or the Amplify backend could change anything in the account. In an account that also runs a product that is not acceptable. `infra/account/execution-policy.yaml` makes the policies that replace administrator: **only what a Papyrus newsroom deployment creates**, by service and by name, with an explicit deny on the product's names.

What it makes (stack `<prefix>-execution-policy`):

| Policy | What it is |
| --- | --- |
| `<prefix>-cfn-exec-data-compute` | Allow: Lambda, DynamoDB, S3, Logs, SQS, SNS, EventBridge, Scheduler, Step Functions, SSM, SES, CloudWatch, on the newsroom's names only |
| `<prefix>-cfn-exec-edge-iam` | Allow: nested stacks, AppSync, Cognito, Amplify, CloudFront, ACM, Route 53 records in one zone, Backup, and IAM roles under the newsroom's names **only with the permissions boundary** |
| `<prefix>-cfn-exec-deny-product-compute` | Explicit deny, which no allow overrides: the product's Lambda, S3, DynamoDB, SNS, SQS and log group names |
| `<prefix>-cfn-exec-deny-product-control` | Explicit deny: the product's CloudFront function, EventBridge, SSM, Step Functions and CloudWatch names |
| `<prefix>-cfn-exec-deny` | Explicit deny: the product's IAM role and policy names, its CloudFront distributions and Cognito pools by id, SES beyond the one identity, Route 53 outside the zone and the listed record names, zone administration, RDS, EC2, ECR, role creation without the boundary, and changes to the boundary or to these policies |
| `<prefix>-boundary` | The permissions boundary every role the deploy creates must carry. Attached to nothing by this stack |

There are five execution policies and not one because IAM caps a managed policy at 6144 characters (the product-name denies repeat each name pattern once per service shape, because IAM requires a literal service in every ARN: `arn:*:*:*:*:*name` is refused with "Resource vendor must be fully qualified and cannot contain regexes", found by the first real apply on 2026-11-30, and a test now refuses any Resource whose partition or service is not literal; so `ProductNamePrefixes` takes at most 12 patterns of at most 30 characters and 260 characters in all, which a test checks against the limit with the longest Prefix, BrandId and AmplifyAppId, and the boundary needs the same room: it also holds the role actions of the newsroom's own roles, so its patterns share one deny statement); `cdk bootstrap` takes a comma-separated list, and the stack's `ExecutionPolicyArns` output is that list.

The newsroom owns three name stems and nothing else: `<Prefix>-*` (what the deployment names, for example `acme-news`), `papyrus-<BrandId>-*` (what Papyrus names from the brand id) and `amplify-<AmplifyAppId>-*` (what Amplify Gen 2 names; `*` until the app exists, then set the id on the next apply). Amplify's data tables are named `<Model>-<api id>-NONE`, which no prefix controls, so `table/*-NONE` is allowed and the explicit deny names the product's tables. The prefix has two or more parts and is never a bare product prefix: `Prefix` has a pattern that refuses `acme`, and the template never allows `acme-*`. The newsroom's site id should equal the prefix so that the app shell stack and its roles (`<siteId>-app-shell-...`, `<siteId>-papyrus-authoring`) fall under it.

What is not granted at all: RDS, EC2, ECR, VPC, Route 53 hosted-zone administration, Organizations, the account. IAM is never `iam:*` and never on every resource.

### Apply it first, from code

The policy cannot come from a pipeline that has no role yet, so a person applies it once, before `cdk bootstrap`, with the product's names read first (read-only AWS calls: Lambda, S3, DynamoDB, CloudFront, Cognito, IAM names and ids):

```bash
aws cloudformation deploy --stack-name <prefix>-execution-policy \
  --template-file infra/account/execution-policy.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides Prefix=<prefix> BrandId=<brand id> ZoneId=<zone id> \
    RecordNamePatterns='<newsroom host>,*.<newsroom host>,<mail domain>,*.<mail domain>' SesIdentityDomain=<mail domain> \
    ProductNamePrefixes='<product name patterns, each ending in *>' \
    ProductDistributionIds='<ids or none>' ProductUserPoolIds='<ids or none>'
```

The ids and names are parameters, so none is written in Git. Read the change set before executing it, as for every account change. Then bootstrap with the three policies (a person step; the roles do not exist before it):

```bash
cdk bootstrap aws://<account>/<region> \
  --cloudformation-execution-policies "$(aws cloudformation describe-stacks --stack-name <prefix>-execution-policy \
      --query "Stacks[0].Outputs[?OutputKey=='ExecutionPolicyArns'].OutputValue" --output text)"
```

Roles the deploy creates must carry the boundary: the policy denies `iam:CreateRole` without it, and allows `iam:CreateRole`, `iam:PutRolePolicy` and `iam:AttachRolePolicy` only with it (story PPY-61e96f). The Papyrus CDK apps put it on every role they create when the site opts in:

1. **Name the boundary in `site.json`**: `"aws": { "permissionsBoundaryName": "<prefix>-boundary" }`. It is the policy's *name* (the stack's `${Prefix}-boundary`; the output `BoundaryPolicyArn` ends with it), never an ARN, so no account id is in Git. A name that is empty, has a path or a character IAM does not allow (`A-Za-z0-9+=,.@_-`, at most 128) fails validation, and so does a `PAPYRUS_PERMISSIONS_BOUNDARY_NAME` written by hand in `cms.environment`.
2. **App shell and private chat stack**: `PermissionsBoundary.of(stack).apply(...)`, CDK's own aspect, writes `PermissionsBoundary` on every `AWS::IAM::Role` of the stack, whether it is an L2 `Role`, an L1 `CfnRole` or a raw custom resource provider role (the secure-string parameter provider and its framework role are in the app shell). The ARN is `arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/<name>`, built from the pseudo parameters.
3. **Amplify backend**: the app shell sets `PAPYRUS_PERMISSIONS_BOUNDARY_NAME` on the CMS Amplify app (app-level, like `_BUILD_TIMEOUT`, so every branch's build has it), and `defineSiteBackend` (`amplify/permissions-boundary.ts`) applies the same aspect to the whole CDK app. The aspect is on the app, not on one stack, so the nested stacks (auth, data, functions, storage), the stacks plugins add, the Cognito and AppSync roles, the Lambda execution roles, the custom resource provider roles (`Custom::*`, auto-delete objects, log retention, bucket deployment) and the CDK-generated roles all get it. Set on a shared-tier backend it fails the synth: the shared tier has its own boundary (`amplify/shared-stack/isolation.ts`).
4. **Off by default.** With no `aws.permissionsBoundaryName` the stacks add no resource and no property: every existing site's templates are exactly what they were. An invalid value fails the synth with a message; nothing falls back to no boundary.

5. **What the boundary allows is held to what the roles do (PPY-1f63e8, policy version 4).** A role gets only what its own policy and the boundary both allow, so an action a role is built to use that the boundary lacks fails at run time, after a deploy that looked fine. Besides the runtime services, the boundary allows `sts:AssumeRole` on the account's `cdk-*` bootstrap roles (the build's `ampx pipeline-deploy` and `papyrus-infra backend-deploy`), CloudFormation on the newsroom's own stacks (and reads of the others, for the bootstrap version), DNS-validated certificates (`acm:RequestCertificate`, `DescribeCertificate`, `DeleteCertificate`, `AddTagsToCertificate`), `route53:ChangeResourceRecordSets` and `GetChange` on the one zone only, the account's key-value stores (kept until the retired redirect stores are deleted, PPY-461dbb), the vector indexes (`GetIndex` and the `*Vectors` data calls) and `ssm:DeleteParameter`. The release test reads every action of every role policy of a synthesized dedicated newsroom (the `dedicated-newsroom` fixture site in `infra/amplify-app-shell/fixtures` and both backend passes, one with `distribution.create` and `acm`), plus what an Amplify build uses (`AdministratorAccess` is capped to it), and fails naming any action the boundary does not allow. The statements are written in the fewest characters because the boundary is the largest policy: it holds the product-name deny once, for seven services, and the limit on `ProductNamePrefixes` is 12 patterns of at most 30 characters and 260 characters in all, at the longest `Prefix`, `BrandId` and `AmplifyAppId`. A policy that changes in place needs the new version applied as a reviewed change set before a build that needs it (`execution_policy_version.py check` refuses an older one).

What the aspect cannot reach: a role that something creates at run time through the IAM API (a Lambda that calls `iam:CreateRole`) is not a template resource. The Papyrus backend has none; the pipeline roles in `infra/` are separate account templates, made once by a person. The CDK bootstrap roles are made by `cdk bootstrap`, not by a deploy. Adding the field to a site that is already deployed is a CloudFormation Modify of each role (the boundary is an in-place update, no replacement), and it needs the execution policy stack applied first so the boundary policy exists.

Tests: `infra/amplify-app-shell/features/permissions-boundary.feature`, run by `npm run test:permissions-boundary` (the app shell and chat templates of every example site, and a tree that has every kind of role) and `npm run test:permissions-boundary-backend-synth` (the full backend synthesized with the variable on and off, a CI step of its own because it takes minutes). `python infra/account/execution_policy_coverage.py check` still holds: the setting adds no resource type.

### How it stays current

1. **A release test** (`procedures/newsroom/tests/test_execution_policy.py`) loads the template and the inventory `infra/account/execution-policy-coverage.json`, which `infra/account/execution_policy_coverage.py generate` makes by synthesizing the reference newsroom (the app shell for every example site, and the Amplify backend) and listing every CloudFormation resource type with the IAM actions it needs. The test fails, naming the type, when an allow statement does not cover one. It also holds the limits: the boundary on roles, no IAM wildcard, Route 53 only in the zone, the deny block, no account id. `python infra/account/execution_policy_coverage.py check` synthesizes again and fails when the committed inventory is out of date, so a Papyrus change that adds a resource type cannot reach a release unseen.
2. **A version** `PolicyVersion` (an output of the template). Any change to a statement needs a new version in the same pull request: `infra/account/execution-policy.sha256` lists each version with the digest of the statements, `python infra/account/execution_policy_coverage.py seal` appends the next one, and the test fails when the statements and the last line disagree or when `PolicyVersion` is not the last line's version. The release notes of a release that bumps it say "execution policy changed".
3. **A build that refuses to run on an old policy.** `python infra/pipeline/execution_policy_version.py check --deployed N` exits 2, with a message to apply the new policy first, when `N` is older than the template of the pinned Papyrus needs. `N` is the deployed stack's output:

   ```bash
   aws cloudformation describe-stacks --stack-name <prefix>-execution-policy \
     --query "Stacks[0].Outputs[?OutputKey=='PolicyVersion'].OutputValue" --output text
   ```

   A site's build runs that first. The operator therefore applies the new policy version (a change set, read) **before** bumping the Papyrus pin.

## Shared services in a deployment account

Story PPY-31e4dd. A Papyrus site's backend uses a few things that are not in its own stacks but shared by every site in its account. In papyrus-production Papyrus's release deploys them (`infra/pipeline/stacks.json`). In any other account the deployment repository's account pipeline deploys them, from the `papyrus:` templates of its pinned Papyrus: Papyrus's release never reaches into another account, and the account's roles keep trusting only its own repository (PPY-a73cd8, PPY-1a6aa6).

What a site's backend needs in its account, and why:

| Need | Used by | Without it |
| --- | --- | --- |
| The Lambda `papyrus-procedure-runner` | the wake queue's event source mapping (`amplify/agents/wake-queue.ts`), from Papyrus 5.144 | the backend build fails creating the mapping ("Function does not exist") and rolls back |
| The monitoring table and `/papyrus/monitoring/table-name` | the runner (trigger outcomes, the spend ledger) and the site's functions (spend ledger, automation and monitoring views) | runs cannot record their cost; the views fail |
| `/papyrus/agent-runtime/switch` (the agent runtime) | the runner, to send a switched site's wakes to AgentCore | nothing: every wake runs in the Lambda. Needed only when a site there moves (PPY-632cf4) |

The three stacks, in this order and with these names (the service role's rights name them):

```json
{ "name": "<prefix>-monitoring-table", "template": "papyrus:infra/account/stacks/monitoring-table.yaml", "parameters": { "Prefix": "<prefix>" } },
{ "name": "<prefix>-procedure-runner-repository", "template": "papyrus:infra/procedures/papyrus-procedure-runner-repository.yaml" },
{ "name": "<prefix>-procedure-runner", "template": "papyrus:infra/procedures/papyrus-procedure-runner.yaml", "capabilities": ["CAPABILITY_IAM"],
  "parameters": {
    "MonitoringTableName": { "fromStackOutput": { "stack": "<prefix>-monitoring-table", "output": "TableName" } },
    "NewsroomApiIds": { "fromDiscovery": { "discover": "appsync.amplifyBranchApis", "appShellStacks": ["<prefix>-app-shell"], "branch": "main" } }
  },
  "builds": [ { "parameter": "ImageUri", "script": "papyrus:infra/procedures/build_image.py", "kind": "image", "args": [] } ] }
```

- **The table** has the keys, routing index, time to live, recovery and encryption of the `papyrus-monitoring` table, and is named `papyrus-monitoring-MonitoringTable-<prefix>`, the pattern the site functions are already granted. It is retained if the stack is deleted.
- **The image** is built by the deploy job from the pinned Papyrus checkout (`papyrus:` build scripts run in that checkout) and pushed to the account's own repository, once per set of inputs. `account-stacks.yml` sets up QEMU and buildx for it. An image build needs no `templateBucketFrom`; a zip build still does.
- **The API ids** are never in Git. `appsync.amplifyBranchApis` reads each app shell stack's `CmsAppId` output and finds the one AppSync API tagged with that app and the branch. A site whose backend has not been built yet has no API, so the runner stack stops with that message until the first build has run.
- **The runner follows the pin.** Moving the account pipeline's `papyrus-ref` rebuilds the image from that Papyrus.

**The baseline switch.** Set `"AllowSharedServices": "true"` on the baseline stack in the `roles` group. The roles job applies it from Git like any baseline change (no person, no approval). It adds, and nothing else changes while it is `"false"` (the default):

- to `<prefix>-cloudformation`, the policy `shared-services`: the one table and its index, the one parameter, the `papyrus-procedure-runner` repository, function and log group, queues named `<prefix>-procedure-runner-*`, and IAM only on roles named `<prefix>-procedure-runner-*` (create, inline policies, pass to Lambda; no managed policy can be attached, and no pipeline role matches);
- to `<prefix>-github-deploy`, the policy `build-shared-services`: push to the one repository and list the AppSync APIs (ids and tags, never data);
- to `<prefix>-github-plan`, listing the AppSync APIs, so the plan resolves the same parameters.

A rule refuses `AllowSharedServices` together with a `ZoneId` (an account shared with a product): there the runner's role must carry the permissions boundary first (PPY-f09f5d).

**Order: the runner before the backend.** A backend with the wake queue cannot deploy before the runner exists, so the deployment repository runs its account stacks before it starts the Amplify build. Put both reusable workflows in one caller, with the app-shell job after the account job:

```yaml
jobs:
  account:
    permissions: { contents: read, id-token: write }
    uses: AnthusAI/Papyrus/.github/workflows/account-stacks.yml@<papyrus tag>
    with: { prefix: <prefix>, papyrus-ref: <the same tag>, aws-account-id: "${{ vars.AWS_ACCOUNT_ID }}" }
  app-shell:
    needs: account
    permissions: { contents: read, id-token: write }
    uses: AnthusAI/Papyrus/.github/workflows/app-shell-deploy.yml@<papyrus tag>
    with: { prefix: <prefix>, papyrus-ref: <the same tag>, aws-account-id: "${{ vars.AWS_ACCOUNT_ID }}", stack-name: <stack>, site-id: <siteId>, start-amplify-build: true }
```

On a pull request the account job only plans and the app-shell job only synthesizes, so the order costs nothing there. In local operator mode, `local-apply` the three stacks before the build; the operator's machine needs Docker with buildx for the image, and its role ECR push rights on the repository.

## What a person still does

Nothing else can be automated:

1. The one baseline apply above, and creating the `pipeline-roles` environment with its branch policy (no reviewers).
2. Giving the registrar the zone's four name servers.
3. Creating the Google OAuth client for sign-in.
4. Secret values. `AWS::SSM::Parameter` cannot create a `SecureString`, and values never go in Git, so a person (or `papyrus system site set-google-secrets`) puts the value. The pipeline may manage everything around it.

## Local operator mode (no GitHub Actions)

Use this when the deployment repository is private and has no paid GitHub Actions minutes (story PPY-f19db3). Nothing runs in GitHub: the account is still defined in Git and applied by one repeatable command, but a person runs it from a checkout, signed in with an AWS SSO profile, and reads every change set before it runs. It is the same deployer (`stack_deploy.py`) as the workflow uses, with the same checks: the stack must be in a state that may change, a change set that would Remove or Replace anything not on `infra/allowed-changes.json` is deleted unexecuted, an IMPORT change set may only import, and every parameter is validated. The GitHub Actions mode is unchanged; a deployment can use either.

What you need: a checkout of the deployment repository on a branch that tracks `origin`, a checkout of Papyrus at a release tag (the `papyrus:` templates and these scripts come from it; keep it clean), Python 3 with PyYAML, the AWS CLI, and an SSO profile (`aws sso login --profile <profile>`).

### One-time seed

Create the two service roles once, as a person, with an identity that may create IAM roles (this is the only hand-made apply; it replaces the GitHub baseline's seed). The template has one parameter and creates no OIDC provider:

```bash
aws cloudformation deploy --profile <profile> --stack-name <prefix>-account-roles \
  --template-file infra/account/baseline-local.yaml \
  --capabilities CAPABILITY_NAMED_IAM --parameter-overrides Prefix=<prefix>
```

Review first with `--no-execute-changeset`. After that this stack is changed like any other, through `local-apply` and the roles service role (below). Add it to the deployment's `infra/stacks.json` in its own group so it is applied only on purpose:

```json
{ "name": "<prefix>-account-roles", "group": "roles", "template": "papyrus:infra/account/baseline-local.yaml",
  "capabilities": ["CAPABILITY_NAMED_IAM"], "serviceRoleName": "<prefix>-cloudformation-roles", "tags": {}, "parameters": {"Prefix": "<prefix>"} }
```

The account stacks (`dns`, `budget`, `certificate`, `ses`, `cloudtrail`, `placeholder`, your own) use `"serviceRoleName": "<prefix>-cloudformation"` at the top of the config, exactly as in GitHub mode. `--role-arn <arn>` overrides the service role for every stack the run selects. A stack that another deployer already updates without a service role (a site's edge stack, which its Amplify build updates with `papyrus-infra deploy-edge`) sets `"callerCredentials": true` instead: its change set passes no role, so CloudFormation acts with the operator's own credentials and no role becomes associated with the stack. Only `local-apply` accepts it (the GitHub Actions mode and `--role-arn` beside it are refused).

### The commands

Set the account the profile must be signed in to (an environment variable, not Git) and run from the deployment checkout:

```bash
export PAPYRUS_AWS_ACCOUNT_ID=<12-digit account id>      # AWS_ACCOUNT_ID also works
export AWS_PROFILE=<profile>                              # or pass --profile to each command
PAPYRUS=/path/to/papyrus-checkout-at-a-release-tag

python $PAPYRUS/infra/pipeline/stack_deploy.py plan  --config infra/stacks.json --local            # read-only
python $PAPYRUS/infra/pipeline/stack_deploy.py local-apply --config infra/stacks.json             # the default group
python $PAPYRUS/infra/pipeline/stack_deploy.py local-apply --config infra/stacks.json --stack <prefix>-dns   # only one stack
python $PAPYRUS/infra/pipeline/stack_deploy.py local-apply --config infra/stacks.json --group roles        # the baseline-local stack
```

What `local-apply` does, in order:

1. Needs a terminal. It never runs unattended and has no `--yes` or similar flag.
2. Reads the caller identity (the first and only AWS call before anything else) and stops, exit 2, unless it is the account in `PAPYRUS_AWS_ACCOUNT_ID` / `AWS_ACCOUNT_ID`.
3. Refuses a stale checkout, exit 2. It runs `git fetch`, then compares `HEAD` with the branch's upstream: **behind or diverged means "pull first"**; commits not yet pushed mean "push first" (the account is defined in Git, not on one laptop); uncommitted or untracked files under `infra/` and the config file are refused and named. The Papyrus checkout the templates come from must be clean too. `plan --local` does the same, except unpushed commits are allowed (it changes nothing).
4. For every enabled stack of the group, in config order (all of them: `--stack NAME` narrows it; a stack that waits for delegation or on another stack is skipped with a notice, as in GitHub mode): runs the deployer's checks, creates the change set named `papyrus-release-local-<short sha>-<UTC timestamp>` (the config's `changeSetPrefix` still applies) through the service role, and prints it as a table of action, logical id, type and replacement.
5. A change set with no changes at all (its template and parameters equal what the stack stores) is reported as "no changes", deleted, and the run goes on. One with no resource changes whose stored template or parameters differ (a parameter whose type moved from an SSM name to the value) is shown as "No resource changes; the stored template and parameters change:" with each difference listed (never a value) and asks for the typed name like any other; if CloudFormation refuses it while a parameter differs, the run stops instead of saying "no changes" (PPY-9d5663). A change set that would Remove or Replace something not on the allowed list is deleted and the run stops, **without asking you**.
6. Otherwise it waits. Type the change set name exactly as printed and press return to execute it and watch it finish. Anything else (another name, an empty line, end of input) deletes our own unexecuted change set and stops with a non-zero exit; later stacks are not touched. Each stack asks separately, and an IMPORT change set asks before the follow-up update change set does.

A run that stopped is simply run again: stale change sets of ours are deleted first and the deployer is idempotent.

### The first build, by hand

The order of a first local deployment: the one-time seed, `local-apply` for the account stacks, [`app-shell-local`](#the-app-shell-by-hand) for the app-shell stack, connect the Amplify repository and store the Google client, then the first build below.

There is no scheduled watcher in this mode. After the Amplify repository is connected and the Google client is stored, check by hand, as often as you like, then run:

```bash
python $PAPYRUS/infra/pipeline/stack_deploy.py first-build check --config infra/stacks.json --stack-name <the app-shell stack>
python $PAPYRUS/infra/pipeline/stack_deploy.py first-build run   --config infra/stacks.json --stack-name <the app-shell stack>   # --commit-id defaults to HEAD
```

`check` is read-only and says what is missing (no repository, no Google parameters) without printing the app id. `run` does both passes of [the first build](#the-first-build-starts-by-itself) (idempotent and resumable: run it again after a timeout or after fixing a failed pass with `--retry-failed`) and needs the same account and checkout checks, with `HEAD` pushed, because Amplify builds the commit from GitHub. It is `infra/pipeline/amplify_first_build.py`, which also runs by itself with `--profile` and reads no `GITHUB_*` variable.

### What the operator's own role needs

The operator's SSO role creates and executes change sets; CloudFormation does the work through the two service roles, so the operator needs **no** Route 53, SES, budget, S3 or IAM write rights for the account stacks. On the deployment's stacks (`arn:aws:cloudformation:*:<account>:stack/<prefix>-*/*`):

- `cloudformation:CreateChangeSet`, `DescribeChangeSet`, `ExecuteChangeSet`, `DeleteChangeSet`, `ListChangeSets`, `DescribeStacks`, `DescribeStackEvents`, `DescribeEvents`, `GetTemplate`.
- `iam:PassRole` on `<prefix>-cloudformation` and `<prefix>-cloudformation-roles`, with the condition `iam:PassedToService` = `cloudformation.amazonaws.com`.
- Read-only lookups the deployer makes: `route53:ListHostedZonesByName`, `route53:GetHostedZone`, `budgets:ViewBudget`, and `ecr:DescribeRepositories` if a stack adopts an ECR repository.
- Nothing on SSM for the budget: the alert address is typed at apply time ([The budget alert address](#the-budget-alert-address)). A deployment that still passes the old SSM parameter name (legacy) needs `ssm:GetParameters` on `/<prefix>/budget-alert-email` until it migrates.
- For `first-build`: `amplify:GetApp`, `GetBranch`, `UpdateBranch`, `ListJobs`, `StartJob`, `GetJob` on the one app, `ssm:DescribeParameters`, and `cloudformation:DescribeStacks` on the app-shell stack. `UpdateBranch` can change that branch's environment variables.
- For the one-time seed only: IAM create rights on the two `<prefix>-cloudformation*` roles with `CAPABILITY_NAMED_IAM`.

Residual risk, compared with the GitHub mode: the operator's role can pass the service roles, so whoever holds it can run any change those roles allow. What holds it in check is that the operator reads every change set, the Remove/Replace refusal, and a checkout that must equal Git. The service roles' own limits (`<prefix>-*` names, no IAM on the account stacks) are the same as in GitHub mode.

### The app shell, by hand

The app-shell CDK stack is deployed by the same gate (story PPY-c22f15). It is a CDK stack, not a template in `stacks.json`, so it has its own command, `app-shell-local`, run from the deployment checkout (the working directory, with `package.json` and `infra/site.json`; `npm ci` first):

```bash
python $PAPYRUS/infra/pipeline/stack_deploy.py app-shell-local --site infra/site.json --stack-name <the app-shell stack> --profile <profile>
```

`--stack-name` is the CloudFormation stack name `infra/site.json` produces, the same value the workflow's `stack-name` input takes. `--part chat` deploys the site's private chat data stack (`papyrus-infra synth --part chat`, the stack named by its `chat` block) through the same gate; see `docs/private-newsroom-chat-per-site.md`. There is no `--yes`, no `--force` and no non-interactive path, and the command is not an `npm` script or a `papyrus-infra` command: `papyrus-infra deploy` is the unattended deploy of an Amplify build, and keeping one implementation of the review and the confirmation means the Python deployer is the only entry point. `npm run deploy` in `infra/amplify-app-shell` now refuses and points here.

In order:

1. Needs a terminal, then the account check, then the checkout check, exactly as in `local-apply` (steps 1 to 3 above). Unpushed commits are refused. The files whose changes are refused are `infra/`, the site file, `package.json` and `package-lock.json` (they pin the `papyrus-infra` and CDK versions that synthesize what is deployed); the Papyrus checkout's `infra/pipeline`, `infra/account` and `infra/amplify-app-shell` must be clean.
2. Synthesizes with `npx papyrus-infra synth --site <site> --out <temporary directory>` (no AWS), then `check_cdk_manifest.py` refuses any assembly that is not exactly one CloudFormation stack with the expected name. A synth that names another stack never reaches AWS.
3. Stops when the stack is busy or in a failed state, and deletes our own stale unexecuted change sets (the ones named `papyrus-release-...`).
4. Runs `npx aws-cdk@<pinned version> deploy --all --app <assembly> --method prepare-change-set --change-set-name papyrus-release-local-<short sha>-<UTC timestamp>`. The CDK publishes the assets and creates the change set through its bootstrap roles and **does not execute it**. The pinned CDK version is the same as in `infra/amplify-app-shell/package.json` and `app-shell-deploy.yml`; a test keeps the three equal.
5. Reads the change set, applies the deployer's Remove/Replace review (`allowed-changes.json`; a violation deletes the change set unexecuted and stops, without asking you) and prints the same table as `local-apply`. No changes: the change set is deleted and the command ends.
6. Executes only after you type the change set name back exactly. Anything else, an empty line or the end of input deletes our change set and exits non-zero. Then it watches the stack and prints the **names** of the stack outputs, never their values.

The table lists resources, not IAM statements: read the permissions in the change set's resources before you type the name. The change set of a first create leaves the stack in `REVIEW_IN_PROGRESS` if you cancel; the next run treats that stack as new. The operator's role needs, besides the rights in the next section, the rights `cdk deploy` always needs: to assume the account's CDK bootstrap roles (`cdk-*-deploy-role`, `cdk-*-file-publishing-role`, `cdk-*-lookup-role`) and `cloudformation:DescribeStacks` on the stack. CloudFormation then executes the change set with the bootstrap CloudFormation execution role, which is why narrowing that role (see "Narrowed execution policy") matters.

GitHub Actions mode is unchanged: `app-shell-deploy.yml` still deploys the checked assembly on `main` with `--method direct` and no prompt.

## A deployment account shared with a product

When the newsroom is deployed into an account that also runs a product (its own DNS zone, CloudFront distributions and SES identity), the baseline's CloudFormation service role (`<Prefix>-cloudformation`) must not be able to change the product's resources. Both baselines (`baseline.yaml` and `baseline-local.yaml`, which keep creating identical service roles) take four parameters for this. Their defaults keep every permission exactly as it was, so a deployment that owns its account (for example Humorus, whose stack imports its own zone) passes none of them and its resolved service-role policy is unchanged.

| Parameter | Default | When set |
| --- | --- | --- |
| `Prefix` | none | Lower-case parts joined by single hyphens, 2 to 40 characters (`humorus`, `dataparade-news`). 40 keeps `<Prefix>-cloudformation-roles` within IAM's 64 characters. |
| `ZoneId` | `*` | A hosted zone id. Route 53 record, tag and query-log actions are allowed only on that zone's ARN. `ChangeResourceRecordSets` is also conditioned (`ForAllValues:StringLike` on `route53:ChangeResourceRecordSetsNormalizedRecordNames`) to `RecordNamePatterns`. `CreateHostedZone` and `UpdateHostedZoneComment` are not granted. Budgets are limited to names starting `<Prefix>-`. |
| `RecordNamePatterns` | `*` | Comma-separated record names, no spaces, for example `news.example.com,*.news.example.com`. A wildcard record is normalized by Route 53 to `\052`, which a pattern starting with `*` still matches. Only used when `ZoneId` is a zone id. |
| `AllowPlaceholderSite` | `true` | `false` removes every CloudFront right (the placeholder stack's distribution and functions). |
| `SesIdentityDomains` | `*` | One domain name: the SES identity rights apply to that identity only (one domain today). |

The rule: where IAM can limit a right to this deployment, set the parameter and it does. Three things IAM cannot limit, so they stay on `*` whatever you pass: `ListHostedZones`, `ListHostedZonesByName` and `GetChange` (read-only); ACM certificates (`RequestCertificate` has no resource and the other actions take a certificate id, so the role can still describe or delete any certificate in the account); and CloudFront distributions (no name in the ARN), which is why `AllowPlaceholderSite: false` exists. The statements already named `<Prefix>-*` (CloudTrail trail, trail bucket, SES configuration sets, SNS topics, the budget address parameter) are unchanged. In a shared account name the budget `<Prefix>-...`. The tests are in `procedures/newsroom/tests/test_account_baseline_shared.py`; the scenarios in `features/account-baseline-shared-account.feature`.

## The account as one definition (`infra/account.yaml`)

Epic PPY-0758a1 (plan: `docs/plans/account-operator-experience.md`, story PPY-29a172). A deployment repository holds the whole setup of its account in one checked-in file, `infra/account.yaml`: the execution policies and boundary, the account roles, the CDK bootstrap with every parameter written (`FileAssetsBucketKmsKeyId` included), the budget, CloudTrail and SES, and the order between them (`needs` decides the stages; a cycle is an error). Nothing is copied from a runbook and nothing is typed into a shell.

| Kind of value | Where it lives |
| --- | --- |
| Written: prefix, brand id, region, profile and SSO session names, zone name, record names, product name patterns, SES domain, budget amount, the Papyrus and CDK versions, every stack parameter | the definition, in Git |
| Derived: another stack's output (for example the execution policy ARNs the CDK bootstrap carries) | `$execution-policy.ExecutionPolicyArns` |
| Discovered: the zone id, the product's CloudFront distributions and Cognito pools | code in `infra/pipeline/account_discovery.py`, read-only, run when the command runs; never in Git |
| Secret: the budget alert address | prompted for, kept by the stack (`keepPrevious`), never written; the definition holds only its name and prompt |

The validator refuses a value shaped like an email, a 12-digit account id, an ARN or a key, and an unknown key. The CDK bootstrap template for the pinned CDK version is vendored in `infra/account/cdk-bootstrap/<version>.yaml` (regenerate it with `npx aws-cdk@<version> bootstrap --show-template`, never by bootstrapping the account).

```bash
papyrus system account plan      # read the live account: every stack "no changes", or the stack, the field and the kind of drift
papyrus system account plan --check   # the same, exit 4 on any drift or pending change
papyrus system account apply        # the same read; this version applies nothing and exits 4 when there is something to apply
papyrus system account write-stacks-file    # write infra/stacks.json (the stacks the CloudFormation service role applies) from the definition
```

`plan` and `up` use read calls only (describe, get-template, the discovery lists), create no change set and ask nothing. They check that the checkout is current and that the SSO profile is signed in to the account it is configured for (`sso_account_id`, never in Git). The drift kinds are template drift (the live template is not the pinned release's), parameter drift (a written or defaulted parameter differs, a list compared as a set), discovery drift (a product resource the execution policy does not name, reported as counts and never as ids) and a stack that is missing or in a failed state. A `CDKToolkit` made outside the engine (by `cdk bootstrap` or a hand-made change set) is compared with the definition, every defaulted parameter included, and never replaced. An expired SSO session stops the command with exit 3 and the login to run. The scenarios are in `features/account-as-code.feature`, checked by `procedures/newsroom/tests/test_account_definition.py`. `papyrus system account` runs from a checkout of the pinned Papyrus release until the installed package carries the deployer (PPY-48f191).

## Not covered yet

- The CDK bootstrap stack (`CDKToolkit`) is CDK's own template. The account definition now carries it with its parameters and compares a live one (see above); creating it through the engine on a fresh account is PPY-b9eb86.
- The Anthus accounts' hand-made roles, zones and providers (story PPY-b5ddec): design and dry-run only, each import read by Ryan first.
- Seeding accounts from the organisation level with StackSets (story PPY-a41df9) and the client-owned-account access stack (story PPY-1f6e73): designs in the Humorus epic HUM-be87f4.
