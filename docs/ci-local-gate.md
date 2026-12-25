# The local CI gate: how it works, how to run it, what to do when it breaks

Merges to `develop` and `main` need two commit statuses on the pull request's head commit, `ts` and `python`. They are computed on our own hardware by the machines in use for coding (Ryan, 2026-12-12), several at once when several run a worker, because the hosted queue took up to 45 minutes. Epic PPY-ee027b. The hosted `tests.yml` is `workflow_dispatch` only, must not be re-enabled, and reports `ts (hosted)` and `python (hosted)`, which no rule requires.

## Who posts what

| Check | Posted by | Where | Required by |
| --- | --- | --- | --- |
| `ts`, `python` | `scripts/ci-worker` (`infra/pipeline/ci_worker.py`), as the person who runs it, with the `gh` login already on that machine | commit statuses on the pull request's head commit; the description holds the code tree, the base and the seconds | the rulesets `develop-needs-green-tests` and `main-needs-green-tests` (`infra/pipeline/protect-branches.sh`) |
| `ts (hosted)`, `python (hosted)` | the hosted `tests.yml`, only when someone dispatches it | check runs | nothing |
| `ts (local, shadow)`, `python (local, shadow)` | the worker in `--mode shadow` | commit statuses | nothing (rehearsal: `scripts/ci-shadow-compare --since <time>`) |

Nobody posts `ts` or `python` by hand except an admin in break-glass (below). Agents never post them, never run the full suite themselves (parallel runs caused the 99-minute timeouts) and never re-enable the hosted triggers. A cheap subset is fine: `scripts/ci-local --only python-checks`.

A status is `success` only when every group of its check ran and passed (`infra/pipeline/ci_status.py`); a report whose lock check did not pass posts nothing, because a pass on packages that differ from `poetry.lock` and `package-lock.json` proves nothing. Package releases rely on the protected pull-request checks before merge; `release.yml` does not independently check the tree after merge. `stack-deploy.yml` separately requires successful `ts` and `python` statuses for the deploy commit's code tree (`infra/pipeline/require_tested_tree.py`); otherwise its `tests` job fails and names the tree.

## See the queue

```
scripts/ci-queue status            # what each machine is running, then the pull requests that wait, in the order they run
scripts/ci-queue enqueue <pr>      # an agent's way to join: marks it pending with its position; it never starts a suite
```

The queue is the open, non-draft pull requests of this repository whose head commit has no final `ts` and `python` yet; pull requests into `main` go first, then the longest waiting. It lives on GitHub, not on any machine. A waiting pull request shows `ts` and `python` as pending with its position among those that wait, and one being tested says `running now` and since when; never as skipped (a skipped required check passes). `status` lists each run with its age, the worker's random id and its last heartbeat. Pull requests from forks never join.

## Start the worker on the current machine

Run it on the machine you are coding on, as yourself, in a terminal or a long-lived session:

```
scripts/ci-worker                  # polls every 60 s; --once polls once; --interval N; --mode gate|shadow (gate is the default)
caffeinate -i scripts/ci-worker    # optional: stops idle sleep while it runs (it does not stop a closed lid on battery)
```

It refuses to start when another worker runs on the same machine (`~/.papyrus/ci-worker.lock`; one machine runs one suite at a time), and when `scripts/ci-local --doctor` finds installed packages that differ from the lock files, console scripts without an interpreter, or a Node older than 22.24.0; fix the first two with `scripts/ci-local --sync` when no other session is mid-run, and Node with `nvm install 22`. One poll marks the queue, takes the lease of the first waiting pull request that nobody else is testing, reuses a success for an identical code tree or runs `scripts/ci-local --report` on GitHub's test merge commit in a throwaway worktree at background priority (`nice`, `taskpolicy -b`), posts the two statuses and releases the lease. Stop it with Ctrl-C or SIGTERM: it ends its run, cleans up, releases its lease and queues the pull request again. Nothing about the queue is kept on the machine, so a worker started on another machine continues it.

To test on several machines at once, start one worker on each. Nothing else is configured: each takes the first pull request that the others are not testing.

### Prefer dedicated mode on the M1 when it is reserved for CI

From the checkout, run one queue poll (at most one suite), or leave the worker running to serve the queue:

```sh
caffeinate -i scripts/ci-worker --once --repo AnthusAI/Papyrus --priority dedicated
caffeinate -i scripts/ci-worker --repo AnthusAI/Papyrus --priority dedicated
```

Use one of these commands, not both. Dedicated mode keeps `nice -n 19` but omits macOS `taskpolicy -b`; the shared-machine default remains `--priority background`. The queue, leases, test groups and status rules are identical. A second worker on the machine is refused; do not run a full `scripts/ci-local` by hand beside a worker either.

If exactly one run must survive a terminal disconnect, use a supervised long-lived terminal or a one-shot launchd plist with `RunAtLoad=true` and `KeepAlive=false`. Set the working directory to the checkout, supply the toolchain PATH and log paths, and pass the worker command above. Do not use `launchctl submit` for a one-shot worker: its job can relaunch after `--once` exits. Check the worker log for the selected mode and result, confirm the lease while the suite runs, and confirm the exact PR head’s statuses afterward.

**Preflight the launcher’s PATH.** launchd does not inherit your interactive shell setup, and `ci-local --doctor`'s lockfile check does not prove that the separate CloudFormation linter is reachable. Using the exact PATH the launcher will pass to the worker, append the bin directory that holds the linter, rather than prepending it and switching the selected Python or Node. On the M1, use:

```sh
export PATH="$PATH:$HOME/miniconda3/bin"
command -v cfn-lint
cfn-lint --version   # match .github/workflows/tests.yml (currently 1.57.1)
```

Carry that resulting PATH into the launchd job. If the executable is missing or its version is wrong, correct the launcher before starting the suite. Also check that `gh`, `git`, `python3`, `node` and `npm` resolve in that same environment; the shared Python virtualenv and Node package binaries are set up separately by the suite.

Each run holds a lease on its pull request: the ref `refs/ci-lease/pr-<n>` on GitHub (`infra/pipeline/ci_lease.py`). The holder refreshes it every minute and any other worker treats a lease older than five minutes as expired. Updates are fast-forward only, so of two workers that reach for the same pull request one gets it and the other goes on to the next. Workers delete the lease of a pull request once it is closed.

### A run that stalls or takes too long

A worker ends its run when the processes of the suite used almost no CPU (under 1% of one core) and wrote no output for 10 minutes (`--stall-minutes`), or after 90 minutes in all (`--max-minutes`); recent suites took 18 to 30 minutes, and time in which the Mac sleeps does not count. It ends the processes it saw the suite start, posts `ts` and `python` as failure with the reason and the groups that had not finished, releases the lease and takes the next pull request. That failure is final like any other: push a commit to run again.

The worktree and every temp file of a run are in one folder, `/tmp/ci-worker-*`, deleted when the run ends; the logs of the newest 20 runs are kept in `~/.papyrus/ci-logs`. A worker that starts also ends the suite and deletes the folder of a worker that was killed. A test process that leaves its process group and loses its parent within a few seconds of starting is not found; look for one with `ps` when a machine stays busy after a run.

## What happens when the machine sleeps or goes away

- **Sleeps with a run in progress.** The worker and the suite are suspended and the lease stops being refreshed. Pull requests keep showing `running now` or their queue position and stay unmerged. When the machine wakes: if no other worker took the lease, the next heartbeat succeeds and the run goes on (a suite that spans a sleep may fail on timeouts; a failure is real and final for that commit, see below). If another machine took the pull request over after five minutes, this one finds its lease taken at the next heartbeat, stops its run, leaves the statuses to the other machine and goes back to polling.
- **Closed or shut down.** Same as sleep for five minutes, then the lease expires and any other worker takes that pull request. The rest of the queue never waited: other workers go on with it meanwhile.
- **A newer push to a pull request during its run** stops the run and queues it again, except on a pull request into `main`: board-only pushes to `develop` land every few minutes, and the release run finishes, then the next poll reuses the same code tree (the board is not part of it).
- **A pull request merged or closed during its run, or a commit that got its final `ts` and `python` some other way**, stops the run within half a minute. Results already posted stay as they are.
- **GitHub does not answer.** The run goes on, and a poll that failed is tried again at the next one.
- **A run that cannot start** (no merge commit, a failed checkout) posts `failure` with the reason; it is never skipped. A pull request with a conflict stays pending until GitHub can compute its merge commit.
- A `failure` is final for that commit. To run again, push a new commit (`git commit --allow-empty -m "chore: rerun the gate"`); the worker reuses only a `success`.

## A status is missing, or the gate is down

1. `scripts/ci-queue status`. It lists the live runs first (a worker between two runs is not listed), then the queue. If the pull request waits and nothing is running for more than a few minutes, no worker is running anywhere.
2. No worker? Start one (above) on any machine with the repository, `gh` logged in and a passing `scripts/ci-local --doctor`.
3. The pull request is not listed and has no status: it is a draft (mark it ready), from a fork (below), or its head already has a final result for one check; read the descriptions on the commit.
4. Do not copy a status from another commit and do not re-enable `tests.yml`.

## Break-glass

For when the gate cannot produce a result and a change must ship (the machine is gone and no other can run the suite, or the suite is wrong). This is Ryan's decision or an admin's; agents stop and ask. Try in this order and stop at the first that works:

1. **Another machine.** Start `scripts/ci-worker` on it. This is the normal answer and needs no bypass.
2. **A hosted second opinion.** `gh workflow run tests.yml --ref <branch>` runs the suite on GitHub's runners and reports `ts (hosted)` and `python (hosted)`. These are not required, so they do not merge anything; they tell you whether the suite is green.
3. **Run it yourself and say so.** An admin runs `scripts/ci-local --report <file>` in a clean worktree of the exact commit, then `scripts/ci-status --report <file> --sha <full head sha>`. Statuses posted this way come from a person with write access, which is the whole trust model (GitHub lets only repository writers post statuses); they carry the same tree description a worker would write.
4. **Admin bypass.** Both rulesets let the repository admin role bypass (`protect-branches.sh`). After the suite passed locally on the exact commit (step 3's report, or `scripts/ci-local`), merge with the admin override (`gh pr merge <n> --merge --admin`). Say in the pull request which step was used and why. Package publishing has no independent post-merge tested-tree check. Do not skip the exact-commit tests or their report. Post the statuses as in step 3: `stack-deploy.yml` independently checks the deploy commit's code tree and stops if it cannot find both successful statuses.

Rollback of the whole gate is reverting the cutover pull request for PPY-213725: hosted gating returns, no ruleset change.

**Rehearsal record.** Break-glass has not yet been tried on a throwaway pull request (PPY-94eec0 asks for one, recorded here). Steps 1 to 3 are exercised by shadow mode and the worker's own tests; step 4 is untried.

## Fork pull requests

Papyrus is public, so a pull request can come from a fork. No fork code runs on the gate machine: the queue filters on head repository, the worker fetches only `refs/pull/<n>/merge` of pull requests whose head is in this repository, and a fork pull request gets no `ts` or `python`, so it cannot merge. A maintainer adopts it by reading the diff, pushing the same content to a branch in this repository and opening a pull request there; a result for the same code tree is reused by the fork's pull request. Only repository writers can post statuses.

## Where things are

`scripts/ci-local` (the suite and its `--report`), `scripts/ci-status`, `scripts/ci-queue`, `scripts/ci-worker`, `scripts/ci-shadow-compare` and their code in `infra/pipeline/ci_*.py` (`ci_run_guard.py` ends and cleans up runs); the stories are `features_backend/platform/*local*`, `each-machine-tests-another-pull-request.feature`, `a-stalled-run-does-not-block-the-queue.feature`, `pull-requests-wait-pending-for-a-run.feature` and `release-and-deploy-rely-on-the-local-gate.feature`.

### Fixture subprocess deadlines

Alexa step fixtures share one deadline across the subprocesses in their step.
The permissions-boundary check stops its owned synth process groups on timeout,
cancellation or sibling failure before removing its scratch data. Both use the
same POSIX group cleanup. A normal successful exit is not a cancellation:
fixtures must wait for any work they intentionally start. After normal exit and
stdio closure, signaling the old group ID would risk targeting a reused ID.
The bounded regression runs in the existing `ts-test` group's
`scripts/test-*.cjs` discovery, and can be run alone with
`node --test scripts/test-ci-owned-process.cjs`.
