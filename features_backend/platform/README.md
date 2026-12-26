# Platform: safe to release, cheap to run

This is the engineering floor under the newsroom: the limits a release must respect, what reads and builds cost, how releases and deploys are checked, and the rule that one correct path fails clearly. Operators and agents who change the engine rely on these checks to stop a bad release before it reaches a site.

Documentation: [Releasing](../../docs/releasing.md), [Amplify cost check](../../docs/amplify-cost-check.md), [Cost accounting](../../docs/cost-accounting.md), [Remove fallbacks audit](../../docs/plans/remove-fallbacks-audit.md)

## Limits a release must respect

Index counts, function environments and optional features are checked before a deploy can fail on them.

- [The GSI ledger keeps every release to one new index per table](gsi-ledger.feature)
- [A story has exactly one row in the stage head index](story-head-stage-index.feature)
- [A site finds out at synth that a function's environment is too big](lambda-environment-budget.feature)
- [Optional backend features are off unless a site turns them on](optional-features-off.feature)
- [Every package the page-rendering Lambdas import is in their bundle](lambda-bundle-dependencies.feature)

## What reads and publishing cost

Reads are batched and retried, publishing a story costs the same on any site, and the newsroom summary keeps its counts without recounting.

- [Reads for many rows ride in one AppSync request](batched-reads.feature)
- [A read that fails for a moment is sent again; a write is not](graphql-read-retries.feature)
- [Publishing one story costs the same whatever the size of the site](publish-cost.feature)
- [The newsroom summary keeps its counts without recounting](newsroom-summary.feature)
- [Recounting the newsroom summary from the command line](newsroom-summary-recount-command.feature)
- [The monthly Amplify cost is checked from one command](amplify-cost-check.feature)
- [After a release, one read-only command runs the checks that prove it](post-release-verify.feature)
- [A dedicated site reports what each model call used to Prospectus cost accounting](cost-accounting-reports.feature)

## Releases and deploys

A release says whether it affects sites, red changes cannot merge, and a deploy renders only when it could write different pages.

- [Papyrus releases say whether they affect the sites](release-classification.feature)
- [A red change cannot be merged to the release branches or published](merges-and-releases-need-green-tests.feature)
- [A run on our own hardware reports under the names the branch rules require](local-run-posts-required-checks.feature)
- [The local gate runs in shadow beside the hosted one before it is required](local-shadow-results-are-compared-with-hosted.feature)
- [Release and deploy rely on the statuses the local gate posts](release-and-deploy-rely-on-the-local-gate.feature)
- [Agents know how the local gate works](agents-know-how-the-local-gate-works.feature)
- [A database, bucket, user pool, DNS zone, key or API is never removed or replaced by the pipeline](protected-resources-never-removed.feature)
- [allowed-changes.json cannot change without a person's recorded word](allowed-changes-need-approval.feature)
- [A daily record of what ran on delegated authority](authority-digest.feature)
- [A pull request with no result yet is pending with its queue position, never green](pull-requests-wait-pending-for-a-run.feature)
- [Each machine tests one pull request at a time, and no two machines test the same one](each-machine-tests-another-pull-request.feature)
- [A stalled run ends and the queue goes on](a-stalled-run-does-not-block-the-queue.feature)
- [A change to the deploy roles is checked by machine, not by a click](pipeline-role-changes-need-no-approval-click.feature)
- [A Papyrus site gets a pull request when a new release is out](consumer-bump-automation.feature)
- [A failed Amplify build is read before anything is retried](amplify-job-log.feature)
- [A site's build can register the site's own procedures](site-build-registers-procedures.feature)
- [The PyPI wheel carries the data files the commands read at run time](packaged-data-files.feature)
- [A backend deploy brings every stored deck to the dek of its Story](deploy-item-decks.feature)
- [The post-deploy render runs only when it could write different pages](deploy-render-on-change.feature)
- [The post-deploy render waits for the live schema](deploy-render-schema-wait.feature)
- [A deploy's render fits in the function and never holds the lease past it](deploy-render-in-parts.feature)
- [A site behind the shared edge knows its own public address](shared-edge-public-url.feature)

## The newsroom console and editor

This group covers where the console lives and how the editor saves and publishes.

- [A site's newsroom console can live on its own host](console-origin.feature)
- [A console on its own host may make same-origin requests](console-origin-requests.feature)
- [The newsroom editor saves and publishes through content actions](content-actions.feature)
- [The newsroom runtime reads an Assignment's stored text through its publication](newsroom-publication-root.feature)
- [The CLI derives the publication kind and content-actions function from the site](publish-site-derivation.feature)

## Operations: alerts, backfills, copies and moves

Operator commands that change or move data say what they will do first, and a moved newsroom is held so nothing changes in between.

- [Every CloudWatch alarm reaches the operator as one triage-ready email](operator-alerts.feature)
- [A site whose published work is not going live tells the operator](site-freshness-alerts.feature)
- [A backfill that only an operator can run says so before it does anything](operator-backfills.feature)
- [Pruning attachments deletes only what nothing owns](attachment-prune.feature)
- [Copying content from one Papyrus backend to another](copy-backend.feature)
- [A newsroom on hold refuses every write and keeps reading](newsroom-hold.feature)
- [The shared stacks start empty with five isolation layers](shared-stack-bootstrap.feature)

## One correct path that fails clearly

The tools do not quietly take a different path when the right one is missing. They stop and say why.

- [One correct path that fails clearly](no-fallbacks.feature)
- [Knowledge queries count tokens exactly or stop](no-fallbacks-knowledge-query.feature)
- [A backend that lacks a model is an error, not a reason to skip the work](no-fallbacks-missing-models.feature)
- [A site older than the client is refused, not served with fewer fields](no-fallbacks-older-site.feature)
- [A run writes where it is told to, or stops](no-fallbacks-run-directory.feature)
- [Web search providers are named in one place](no-fallbacks-web-search.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [A deploy render that cannot run yet is queued, never reported done](deploy-render-queued.feature)
- [A page build that waits its turn is not a failure](busy-site-builds.feature)
- [A person's single-page update gets a fair turn while the post-deploy drain runs](interactive-page-update-during-drain.feature)
- [The check queue says on the pull request what failed, in one comment it keeps up to date](queue-comments-its-failures-on-the-pull-request.feature)
- [Two server doors do what used to need an AWS login](parity-doors.feature)
<!-- /generated:chapter-features -->
