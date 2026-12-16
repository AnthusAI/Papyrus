"""The queue worker and the lease, with GitHub, the clock and the suite replaced by fakes (infra/pipeline/ci_worker.py, ci_lease.py)."""
import itertools
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from behave import given, when, then

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "pipeline"))
import ci_lease  # noqa: E402
import ci_queue  # noqa: E402
import ci_worker  # noqa: E402

REPO = "owner/repo"
TREE = "7" * 40


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


class FakeRepo:
    """Just enough of GitHub: pull requests, commit statuses, commits and refs with fast-forward-only updates."""

    def __init__(self, clock):
        self.clock = clock
        self.prs, self.statuses, self.pr_commits, self.mergeable = {}, {}, {}, {}
        self.refs, self.commits = {}, {"d" * 40: {"message": "tip", "tree": {"sha": "e" * 40}, "parents": [], "date": 0}}
        self.ids = itertools.count(1)
        self.posted = []
        self.closed_heads = []

    def add_pr(self, number, updated, base="develop", head_repo=REPO):
        sha = f"{number:040x}"
        self.prs[number] = {"number": number, "updated_at": updated, "base": {"ref": base, "sha": "b" * 40}, "head": {"sha": sha, "repo": {"full_name": head_repo}}}
        self.pr_commits[number] = [sha]
        return sha

    def push(self, number):
        sha = f"{number:040x}"[:-2] + f"{next(self.ids):02x}"
        self.prs[number]["head"]["sha"] = sha
        self.pr_commits[number].append(sha)
        return sha

    def get(self, path):
        if path == "git/ref/heads/develop":
            return {"object": {"sha": "d" * 40}}
        if path.startswith("git/ref/refs/") or path.startswith("git/ref/ci-lease"):
            ref = path.removeprefix("git/ref/")
            if ref not in self.refs:
                raise ci_queue.NotFound(ref)
            return {"object": {"sha": self.refs[ref]}}
        if path.startswith("git/commits/"):
            c = self.commits[path.rsplit("/", 1)[1]]
            return {"message": c["message"], "tree": c["tree"], "committer": {"date": datetime.fromtimestamp(c["date"], timezone.utc).isoformat()}}
        m = re.fullmatch(r"commits/([0-9a-f]+)/status", path)
        if m:
            return {"statuses": list(self.statuses.get(m.group(1), {}).values())}
        m = re.fullmatch(r"pulls/(\d+)", path)
        if m:
            n = int(m.group(1))
            return {"head": self.prs[n]["head"], "mergeable": self.mergeable.get(n, True), "merge_commit_sha": f"{n:x}".rjust(40, "m")}
        if path.startswith("commits?sha="):
            return []
        if path.startswith("pulls?state=closed"):
            return [{"head": {"sha": sha, "repo": {"full_name": REPO}}} for sha in self.closed_heads]
        raise AssertionError(path)

    def get_all(self, path):
        if path.startswith("pulls?state=open"):
            return list(self.prs.values())
        m = re.fullmatch(r"pulls/(\d+)/commits", path)
        if m:
            return [{"sha": s} for s in self.pr_commits[int(m.group(1))]]
        raise AssertionError(path)

    def send(self, method, path, **fields):
        if path.startswith("statuses/"):
            sha = path.split("/", 1)[1]
            self.posted.append((sha, fields["context"], fields["state"], fields["description"]))
            self.statuses.setdefault(sha, {})[fields["context"]] = {"context": fields["context"], "state": fields["state"], "description": fields["description"]}
            return {}
        if path == "git/commits":
            sha = f"{next(self.ids):040x}".replace("0", "c", 1)
            self.commits[sha] = {"message": fields["message"], "tree": {"sha": fields["tree"]}, "parents": fields.get("parents", []), "date": self.clock()}
            return {"sha": sha}
        if path == "git/refs":
            ref = fields["ref"].removeprefix("refs/")
            if ref in self.refs:
                raise ci_queue.Conflict(ref)
            self.refs[ref] = fields["sha"]
            return {}
        if method == "PATCH":
            ref = path.removeprefix("git/refs/")
            if self.refs[ref] not in self.commits[fields["sha"]]["parents"]:
                raise ci_queue.Conflict("not a fast-forward")
            self.refs[ref] = fields["sha"]
            return {}
        raise AssertionError((method, path))


def all_pass(tree=TREE, failed=()):
    names = [n for g in ci_worker.ci_status.AGGREGATES.values() for n in g]
    return {"schema": 1, "code_tree": tree, "head": "h" * 40, "base": "", "lock_check": {"ok": True, "mismatches": 0}, "groups": [{"name": n, "result": "fail" if n in failed else "pass", "seconds": 1} for n in names]}


class FakeRunner:
    def __init__(self, during=None, report=None, why=""):
        self.ran, self.during, self.report, self.why = [], during, report if report is not None else all_pass(), why

    def run(self, pr, tick):
        self.ran.append(pr.number)
        if self.during:
            stop = self.during(pr, tick)
            if stop:
                return None, f"{ci_worker.ABORT}: {stop}"
        if self.why:
            return None, self.why
        return self.report, ""


def make_worker(context, runner=None, holder=None):
    lease = ci_lease.Lease(context.repo, holder=holder, now=context.clock)
    return ci_worker.Worker(context.repo, REPO, runner or context.runner, lease, tree_of=lambda sha: context.trees.get(sha, TREE), now=context.clock, names=context.names)


def fresh(context, runner=None):
    context.clock = Clock()
    context.names = ci_queue.GATE_NAMES
    context.repo = FakeRepo(context.clock)
    context.trees = {}
    context.runner = runner or FakeRunner()
    context.sha = {}


def status_of(context, sha, check):
    return context.repo.statuses.get(sha, {}).get(check, {})


@given('three pull requests of this repository waiting for a run')
def three_prs(context):
    fresh(context)
    for n, updated in ((11, "2026-12-12T10:00:00Z"), (12, "2026-12-12T08:00:00Z"), (13, "2026-12-12T09:00:00Z")):
        context.sha[n] = context.repo.add_pr(n, updated)


@given('two workers on two machines polling the same queue')
def two_workers(context):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")
    context.second_result = []
    context.worker_b = make_worker(context, runner=FakeRunner())
    context.runner = FakeRunner(during=lambda pr, tick: context.second_result.append(context.worker_b.poll_once()) or None)
    context.worker_a = make_worker(context)


@given('a run was started on one machine that then stopped without finishing')
def abandoned_run(context):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")
    ghost = ci_lease.Lease(context.repo, holder="ghost", now=context.clock)
    assert ghost.acquire(context.sha[1])  # then never refreshed or released
    context.worker_b = make_worker(context)


@given('a run in progress on one machine')
def run_in_progress(context):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")
    context.takeover = {}

    def during(pr, tick):
        context.clock.t += ci_lease.TIME_TO_LIVE_SECONDS + 1  # the machine stalls past the time to live
        context.takeover["taken"] = ci_lease.Lease(context.repo, holder="other", now=context.clock).acquire(pr.head_sha)
        context.clock.t += ci_lease.HEARTBEAT_SECONDS  # the next heartbeat is due
        return tick()

    context.runner = FakeRunner(during=during)
    context.worker_a = make_worker(context)


@given('a run in progress for a pull request into {base}')
def run_for_base(context, base):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z", base=base)

    def during(pr, tick):
        context.new_head = context.repo.push(1)
        context.clock.t += 1
        return tick()

    context.runner = FakeRunner(during=during)


@given('a commit whose ts and python are success for code tree T and another pull request whose test merge has code tree T')
def tested_tree(context):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T07:00:00Z")
    context.sha[2] = context.repo.add_pr(2, "2026-12-12T08:00:00Z")
    for check in ci_queue.CHECKS:
        context.repo.statuses[context.sha[1]] = {c: {"context": c, "state": "success", "description": f"every {c} group passed; tree {TREE}"} for c in ci_queue.CHECKS}
    context.trees = {f"{1:x}".rjust(40, "m"): TREE, f"{2:x}".rjust(40, "m"): TREE}


@given('a pull request from a fork waiting for a run')
def fork_pr(context):
    fresh(context)
    context.repo.add_pr(5, "2026-12-12T08:00:00Z", head_repo="someone/repo")


@given('a run in which the group {name} fails')
def failing_group(context, name):
    fresh(context, FakeRunner(report=all_pass(failed=(name,))))
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")


@given('a run that cannot be prepared')
def cannot_prepare(context):
    fresh(context, FakeRunner(why="could not prepare the run (git failed)"))
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")


@when('the worker polls once')
def poll_once(context):
    context.worker = getattr(context, "worker", None) or make_worker(context)
    context.result = context.worker.poll_once()


@when('the first starts a run and the second polls during it')
def first_and_second(context):
    context.result = context.worker_a.poll_once()


@when('a worker on another machine polls before and after the lease expires')
def poll_before_after(context):
    context.before = context.worker_b.poll_once()
    context.clock.t += ci_lease.TIME_TO_LIVE_SECONDS + 1
    context.after = context.worker_b.poll_once()


@when('its lease expires and another machine takes it over')
def lease_taken(context):
    context.result = context.worker_a.poll_once()


@when('the suite command is made for a Mac with ten cores')
def command_made(context):
    context.mac = ci_worker.suite_command(10, which=lambda name: "/usr/bin/" + name)
    context.other = ci_worker.suite_command(10, which=lambda name: None)


@when('the author pushes a newer commit during the run')
def author_pushes(context):
    context.worker = make_worker(context)
    context.result = context.worker.poll_once()


@when('a newer commit lands on its head during the run')
def commit_lands(context):
    context.worker = make_worker(context)
    context.result = context.worker.poll_once()


@then('the oldest pull request was run and the other two are pending at positions 1 and 2')
def oldest_ran(context):
    assert context.runner.ran == [12], context.runner.ran
    assert status_of(context, context.sha[12], "ts")["state"] == "success"
    for n, words in ((13, "position 1 of 2"), (11, "position 2 of 2")):
        s = status_of(context, context.sha[n], "ts")
        assert s["state"] == "pending" and words in s["description"], (n, s)


@then('the second reports that another machine holds the lease and runs nothing')
def second_waits(context):
    assert len(context.second_result) == 1 and context.second_result[0].startswith("waiting: another machine"), context.second_result
    assert context.worker_b.runner.ran == []


@then('it waits at first and after the lease expires it runs the queue with no state copied')
def waits_then_runs(context):
    assert context.before.startswith("waiting: another machine"), context.before
    assert context.after.startswith("ran #1"), context.after
    assert context.worker_b.runner is context.runner and context.runner.ran == [1]


@then('the first machine stops its run at the next heartbeat')
def first_stops(context):
    assert context.takeover["taken"] is True
    assert context.result.startswith("stopped #1") and "lease was taken over" in context.result, context.result
    assert status_of(context, context.sha[1], "ts")["state"] == "pending"


@then('it runs niced and at background priority and sizes the suite to the cores')
def mac_command(context):
    prefix, env = context.mac
    assert prefix == ["nice", "-n", "19", "taskpolicy", "-b"], prefix
    assert env["CI_LOCAL_SCALE_TO_CORES"] == "10", env


@then('on a machine without the background class it is niced only')
def other_command(context):
    assert context.other[0] == ["nice", "-n", "19"], context.other


@then('the run is stopped, nothing is posted as its result and the pull request is queued again')
def run_stopped(context):
    assert context.result.startswith("stopped #1") and "newer push" in context.result, context.result
    assert all(state != "success" for _, _, state, _ in context.repo.posted), context.repo.posted
    assert status_of(context, context.sha[1], "ts")["state"] == "pending"
    assert [pr.number for pr in ci_queue.queue(context.repo, REPO)] == [1]


@then('the run finishes and its result is posted')
def run_finishes(context):
    assert context.result.startswith("ran #1"), context.result
    assert status_of(context, context.sha[1], "ts")["state"] == "success"


@then('no suite is run and that pull request gets success naming tree T')
def no_suite(context):
    assert context.runner.ran == [], context.runner.ran
    s = status_of(context, context.sha[2], "ts")
    assert s["state"] == "success" and f"tree {TREE}" in s["description"], s


@then('nothing is run or fetched')
def nothing_run(context):
    assert context.runner.ran == [] and context.repo.posted == [], (context.runner.ran, context.repo.posted)
    assert context.result.startswith("idle"), context.result


@then('python is failure naming python-behave and ts is success')
def python_fails(context):
    py, ts = status_of(context, context.sha[1], "python"), status_of(context, context.sha[1], "ts")
    assert py["state"] == "failure" and "python-behave" in py["description"], py
    assert ts["state"] == "success", ts


@then('ts and python are failure and say why')
def both_fail(context):
    for check in ci_queue.CHECKS:
        s = status_of(context, context.sha[1], check)
        assert s["state"] == "failure" and "could not run" in s["description"] and "could not prepare" in s["description"], s


@given('a pull request waiting for a run and a worker in shadow mode')
def shadow_waiting(context):
    fresh(context)
    context.names = ci_queue.SHADOW_NAMES
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")


@given('a pull request with a deliberately failing test and a worker in shadow mode')
def shadow_failing(context):
    fresh(context, FakeRunner(report=all_pass(failed=("python-behave",))))
    context.names = ci_queue.SHADOW_NAMES
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")


@given('a pull request whose real ts and python are already success and a worker in shadow mode')
def shadow_after_real(context):
    fresh(context)
    context.names = ci_queue.SHADOW_NAMES
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")
    context.repo.statuses[context.sha[1]] = {c: {"context": c, "state": "success", "description": "hosted"} for c in ci_queue.CHECKS}


@then('ts (local, shadow) and python (local, shadow) are success and no status named ts or python was posted')
def shadow_names_only(context):
    for name in ci_queue.SHADOW_NAMES.values():
        assert status_of(context, context.sha[1], name)["state"] == "success", name
    assert not {c for _, c, _, _ in context.repo.posted} & {"ts", "python"}, context.repo.posted


@then('the shadow python status is failure naming python-behave and the shadow ts status is success')
def shadow_python_fails(context):
    py = status_of(context, context.sha[1], "python (local, shadow)")
    assert py["state"] == "failure" and "python-behave" in py["description"], py
    assert status_of(context, context.sha[1], "ts (local, shadow)")["state"] == "success"
    assert not {c for _, c, _, _ in context.repo.posted} & {"ts", "python"}, context.repo.posted


@then('the pull request is still run and given shadow results')
def shadow_still_runs(context):
    assert context.runner.ran == [1], context.runner.ran
    assert status_of(context, context.sha[1], "ts (local, shadow)")["state"] == "success"
    assert status_of(context, context.sha[1], "ts")["description"] == "hosted"


@when('the suite command is made for a dedicated Mac with ten cores')
def dedicated_command_made(context):
    context.dedicated = ci_worker.suite_command(10, which=lambda name: "/usr/bin/" + name, priority="dedicated")


@then('it keeps nice and core scaling without the background class')
def dedicated_is_still_niced(context):
    prefix, env = context.dedicated
    assert prefix == ["nice", "-n", "19"], prefix
    assert env == {"CI_LOCAL_SCALE_TO_CORES": "10"}, env
