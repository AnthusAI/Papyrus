# Operating Papyrus without an AWS login

An operator signs in with `papyrus login`. The site API holds narrow server-side permissions, checks staff groups and does the work. An AWS login on a person's machine is the exception, because it grants far more than any one task needs.

The rule (Ryan): every feature works from both the CLI and the hosted MCP server, and none needs an AWS login. A command is declared once, in one file in `src/papyrus_content/parity/`, and is on both surfaces. The only lasting exceptions are `local` (works on this machine's files and reaches no AWS), `machine` (run by a job's own role, never by a person) and `break-glass` (the owner's decision); each needs a ledger entry with a written reason and a board item in `src/papyrus_content/data/cli_only/<ITEM>.json`. `move` and `delete` entries are temporary and their count may only go down. Moving a verb is adding one parity file and removing its ledger entry ([the parity brief](agent-briefs.md#parity-brief-moving-a-verb)); `scripts/parity_integrate.py` merges the work-item branches and does the shared bookkeeping.

This page is the inventory behind epic PPY-2069d6. Each operation has one home:

- **Existing CLI:** already works on the signed-in lane.
- **New CLI and server API:** needs a command and a narrow server endpoint.
- **Pipeline:** deploys and infrastructure, run by CI/CD and not by a person.
- **Break-glass:** stays on AWS, for the reason given.

## Monitoring and routing

| Operation | Today | Home |
|---|---|---|
| Read runs, queue, routing state and decision counts | `papyrus monitors list` and `page` | Existing CLI |
| Waiting jobs, job ages, router failures | DynamoDB and CloudWatch | New CLI and server API (PPY-1cb311) |
| Pause, resume or sweep a router; seed router and web monitor config | `infra/monitoring/seed_*.py`, `aws lambda invoke` | New CLI and server API (PPY-2df137) |
| Draft and store web-search queries | `papyrus monitors draft-web-queries` (reads SSM and DynamoDB) | New CLI and server API |
| Decision-relation and history backfills | `papyrus monitors backfill-history*` | Break-glass: one-off repairs over raw rows |
| Local monitor worker | `papyrus monitors run-worker --auth iam` | Pipeline: a scheduled job |
| Stack changes and Lambda bundles | Change sets, `build.py --upload` | Pipeline |

## Knowledge runs

| Operation | Today | Home |
|---|---|---|
| Start a run, read runs and cost | `aws stepfunctions start-execution`, `papyrus knowledge runs list` | New CLI and server API (PPY-e529c4) |
| Knowledge query | `papyrus knowledge corpus query` | Existing CLI. Remote queries run on the `papyrus login` session; `--execution local` still reads S3 and S3 Vectors with AWS credentials (PPY-544564) |
| Publish-run, entity and cluster review | `papyrus knowledge ... --auth user` | Existing CLI |
| Snapshot and archive file writes | `papyrus knowledge snapshot write`, `archive` | New CLI and server API (PPY-029a99) |
| Vector index | `papyrus knowledge corpus update-vector-index` | New CLI and server API, or a job |
| Finding a site's outputs, bucket and distribution | `ampx generate outputs`, `aws lambda get-function-configuration` | New: the CLI discovery document `papyrus login` already reads |
| Stacks and images | `cdk deploy`, `build_image.sh` | Pipeline |

## Content and projection

| Operation | Today | Home |
|---|---|---|
| Publish, unpublish, set a slug | `papyrus system content`, `stories` | Existing CLI |
| Upload story images | `stories save-revision-from-files --images`, `images` | Existing CLI, sign-in only ([Pictures](#pictures)) |
| Re-project a site, home-page snapshot, reader snapshot | `system pages project`, `system pages write-home-page-snapshot`, `readers publish-proposals` | New CLI and server API (PPY-029a99) |
| Automations | `papyrus procedures list\|show\|runs\|run` | Existing CLI. Signed in, it asks the site's `automationOverview` and `runAutomation`; `run --dry-run` and `runs --limit` above the site's default are refused there (PPY-544564) |
| Markus import and export, procedure registration, reference text and corpora sync | Direct S3 from the laptop | New CLI and server API, with signed URLs |
| Renditions backfill | `system pages create-renditions` | New CLI and server API, or a job |
| App rebuild, preview upload | `system content rebuild`, `upload-preview` | Pipeline |
| Stuck projection lease | `aws dynamodb` | Break-glass, with a server command later |
| Whole-site and cross-account copies | `system site copy`, `system content copy-backend` | Break-glass: they bypass the API across accounts |

## Editor work

What an editor or an editor's agent does should need `papyrus login` and nothing else, on the command line and on the hosted tools (epic PPY-83bba1).

| Operation | Today | Home |
|---|---|---|
| See what is paused | `papyrus procedures pauses list` | Existing CLI and hosted tools, sign-in only |
| Merge a duplicate Concept, change a Concept's kind | `papyrus knowledge concepts merge`, `change-kind` | Existing CLI and hosted tools, sign-in only |
| Raise or withdraw a review request, mark steering applied, set who is told, list reader submissions | `papyrus reviews raise`, `withdraw`, `mark-applied`, `set-recipients`, `list-submissions`, AWS credentials | Editorial lane with a server check (PPY-1f0e1e) |
| Mark a reader submission handled | `papyrus reviews mark-submission-handled` | Existing CLI and hosted tools, sign-in only, for editors and admins: the staff door writes it |
| Apply a finished reporting packet to an Assignment | `papyrus assignments apply-reporting-packet` | Existing CLI and hosted tools, sign-in only, for editors and admins: the staff door writes the packet's Message |
| Create or change an automation | `papyrus procedures create-automation`, `update-automation`, AWS credentials | Editorial lane with a server check (PPY-1f0e1e) |
| Label a Reference, save one as a draft article, merge identifiers that name one work | `papyrus references add-label`, `remove-label`, `promote-to-article`, `merge-duplicate-identifiers`, AWS credentials | Editorial lane with a server check (PPY-1f0e1e) |
| Send steering and corpus files to the site | `aws s3 cp` and `aws s3 sync` | New CLI over the upload slots (PPY-cdd930) |

## Pictures

Picture work runs on a person's sign-in, for operators too (Ryan, 2026-12-11; PPY-7ddedb). The site's image door admits the editors group through a sign-in token and records the client the person came through (command line, MCP or the newsroom); AWS credentials carry neither, so there is no AWS way to put a picture on a Story.

| Operation | Today | Home |
|---|---|---|
| Bring a picture in, choose it, put it on a Story or take it off; the visual style and its examples | `papyrus images ...` | Existing CLI, sign-in only |
| Save a Story with a folder of pictures | `papyrus stories save-revision-from-files --images DIR` | Existing CLI, sign-in only |

| Save a translated figure and its dark picture | `papyrus figures variants save-revision` writes the bucket with the person's identity-pool credentials; not on the hosted tools | New server API: the upload slots and the server's save (PPY-5ec66a) |
| Store the preview picture, description and site name of a Reference's page | `papyrus references enrich-images` | Existing CLI and hosted tools, sign-in only: the staff door reads the page through the site's safe fetch |
| Make a picture's missing sizes again | `papyrus system pages create-renditions`, AWS credentials | New server API: the site asks, on `stories page refresh` (PPY-f0befb) |
| Add an example picture to the visual style from a chat host | `papyrus images pictures create` takes a file on the machine; not on the hosted tools | New server API: an upload or an address (PPY-bcdb0a) |
| Insert image in the newsroom | The browser writes `media/*` with the editor's identity-pool credentials | The upload slots, then the groups lose that write (PPY-0c2afc) |

Every `images` command and `stories save-revision-from-files` refuses the IAM lane before it reaches the site. `papyrus --auth iam images apply ...` (or the same with `PAPYRUS_GRAPHQL_AUTH=iam`) answers:

```text
forbidden: papyrus images apply is picture work, which runs on your sign-in and not with AWS credentials ...
usage: papyrus login <site>
```

Sign in with `papyrus login <site>`, unset `PAPYRUS_GRAPHQL_AUTH`, and run the command again without `--auth iam`. Each of these commands' help says "sign-in only". The other picture writers that still use AWS (figure variants, Reference thumbnails, renditions, style example uploads from MCP) are listed in epic PPY-83bba1 and move onto the same upload slots. Executable spec: `features_backend/cli/picture-work-needs-sign-in.feature`.

## Secrets, identity, email and debugging

| Operation | Today | Home |
|---|---|---|
| Model and search keys read on the laptop | SSM fallback in several commands | New: the server makes the call (PPY-6bdd4c) |
| Rotating generated secrets | `aws ssm put-parameter` | Pipeline |
| First-time secrets from a person; Google sign-in secrets | `aws ssm put-parameter`, `papyrus system site set-google-secrets` | Break-glass: the first value has to come from a person, and sign-in can't depend on itself |
| Sign in | `papyrus login`, `whoami`, `doctor` | Existing CLI |
| Email replay, console chat triage | `aws lambda invoke`, `logs tail`, `dynamodb` | New CLI and server API |
| SES and console-chat smoke checks | `scripts/` | Pipeline |
| SES identities during sandbox | `aws sesv2` | Break-glass until SES leaves the sandbox |
| App-shell, edge, newsletter and chat stacks; Amplify builds and logs | `stack_deploy.py app-shell-local`, change sets, `aws amplify` | Pipeline |
| GitHub OIDC provider, DNS, personal sandboxes | `cdk deploy`, `aws route53`, `ampx sandbox` | Break-glass: pipeline bootstrap, rare, and personal development |

## Commands that use AWS without saying so

Remove these first, because they contradict the sign-in rule:

- `knowledge runs` ignores the user session.
- `readers publish-proposals` calls Lambda or the monitoring table directly. `papyrus procedures` (`list`, `show`, `list-runs`, `run`) and `papyrus knowledge corpus query` (remote) no longer do when signed in (PPY-544564); `procedures create-automation` and `update-automation` already use the authoring client.
- `knowledge snapshot`, `archive` and `system pages write-home-page-snapshot --auth user` take a user session for GraphQL but still write S3, CloudFront and the key-value store with AWS credentials.

The final step, in PPY-ba1f31, is updating the manuals and proposing reduced operator permissions. That IAM change is Ryan's decision.
