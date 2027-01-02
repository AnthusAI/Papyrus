"""The queue worker and the lease, with GitHub, the clock and the suite replaced by fakes (infra/pipeline/ci_worker.py, ci_lease.py)."""
import itertools
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from behave import given, when, then

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "pipeline"))
import ci_lease  # noqa: E402
import ci_queue  # noqa: E402
import ci_run_guard  # noqa: E402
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
        if path == "git/matching-refs/ci-lease/pr-":
            return [{"ref": f"refs/{ref}", "object": {"sha": sha}} for ref, sha in self.refs.items() if ref.startswith("ci-lease/pr-")]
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
            return {"state": self.prs[n].get("state", "open"), "head": self.prs[n]["head"], "mergeable": self.mergeable.get(n, True), "merge_commit_sha": f"{n:x}".rjust(40, "m")}
        if path.startswith("commits?sha="):
            return []
        if path.startswith("pulls?state=closed"):
            return [{"head": {"sha": sha, "repo": {"full_name": REPO}}} for sha in self.closed_heads]
        raise AssertionError(path)

    def get_all(self, path):
        if path.startswith("pulls?state=open"):
            return [pr for pr in self.prs.values() if pr.get("state", "open") == "open"]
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
        if method == "DELETE":
            del self.refs[path.removeprefix("git/refs/")]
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


def two_workers(context, *numbers):
    fresh(context)
    for n in numbers:
        context.sha[n] = context.repo.add_pr(n, f"2026-12-12T0{n}:00:00Z")
    context.second_result, context.said = [], []

    def see(pr, tick):
        context.said += [(pr.number, n, status_of(context, context.sha[n], "ts").get("description", "")) for n in numbers]

    context.worker_b = make_worker(context, runner=FakeRunner(during=see), holder="b")
    context.runner = FakeRunner(during=lambda pr, tick: context.second_result.append(context.worker_b.poll_once()) or None)
    context.worker_a = make_worker(context, holder="a")


@given('two workers on two machines and two pull requests waiting for a run')
def two_workers_two_prs(context):
    two_workers(context, 1, 2)


@given('two workers on two machines and one pull request waiting for a run')
def two_workers_one_pr(context):
    two_workers(context, 1)


@then('each has run another pull request and both pull requests have their results')
def each_ran_one(context):
    assert context.worker_a.runner.ran == [1] and context.worker_b.runner.ran == [2], (context.worker_a.runner.ran, context.worker_b.runner.ran)
    for n in (1, 2):
        assert {status_of(context, context.sha[n], check)["state"] for check in ci_queue.CHECKS} == {"success"}, n


@then('during the runs neither pull request is called queued')
def both_running(context):
    assert [(during, n) for during, n, _ in context.said] == [(2, 1), (2, 2)], context.said
    assert all(text.startswith("running now") for _, _, text in context.said), context.said


@then('the second runs nothing and says that the pull request is being tested elsewhere')
def second_finds_nothing(context):
    assert context.second_result == ["idle: nothing is waiting; being tested elsewhere: #1"], context.second_result
    assert context.worker_b.runner.ran == [] and context.worker_a.runner.ran == [1]


@given('two workers on two machines that both read the lease of one pull request as free')
def racing(context):
    fresh(context)
    for n in (1, 2):
        context.sha[n] = context.repo.add_pr(n, f"2026-12-12T0{n}:00:00Z")
    context.worker_a, context.worker_b = make_worker(context, holder="a"), make_worker(context, runner=FakeRunner(), holder="b")
    context.taken = {}
    # Worker a is about to write its lease of #1, having read it as free, when worker b does the whole of it first and is still running.
    real_send = context.repo.send

    def send(method, path, **fields):
        if path == "git/refs" and "b" not in context.taken:
            context.taken["b"] = None
            context.taken["b"] = context.worker_b.lease.acquire(1, context.sha[1])
        return real_send(method, path, **fields)

    context.repo.send = send


@when('both try to take it')
def both_take(context):
    context.result = context.worker_a.poll_once()


@then('exactly one gets it and the other goes on to the next pull request')
def one_wins(context):
    assert context.taken["b"] is True
    assert context.worker_a.runner.ran == [2] and context.result.startswith("ran #2"), (context.worker_a.runner.ran, context.result)
    lease = context.worker_b.lease.book.read(1)
    assert lease.live and lease.holder == "b", lease


@given('a worker that read the queue just before another worker finished the first pull request in it')
def finished_a_moment_ago(context):
    fresh(context)
    for n in (1, 2):
        context.sha[n] = context.repo.add_pr(n, f"2026-12-12T0{n}:00:00Z")
    context.worker_a = make_worker(context, holder="a")
    board = ci_queue.read_board(context.repo, REPO, book=context.worker_a.lease.book)
    context.worker_a._mark = lambda: board  # what it read
    for check in ci_queue.CHECKS:
        context.repo.statuses.setdefault(context.sha[1], {})[check] = {"context": check, "state": "failure", "description": "theirs"}


@when('it takes the first pull request')
def takes_first(context):
    context.result = context.worker_a.poll_once()


@then('it runs nothing for it, leaves its result alone and tests the next one')
def leaves_it(context):
    assert context.worker_a.runner.ran == [2], context.worker_a.runner.ran
    assert {s["description"] for s in context.repo.statuses[context.sha[1]].values()} == {"theirs"}
    assert not context.worker_a.lease.book.read(1).held


@given('a worker running on this machine')
def machine_taken(context):
    context.lock_folder = tempfile.TemporaryDirectory()
    context.add_cleanup(context.lock_folder.cleanup)
    context.lock_path = Path(context.lock_folder.name) / "ci-worker.lock"
    context.first_lock = ci_run_guard.MachineLock(context.lock_path)
    assert context.first_lock.acquire()


@when('another worker is started on it')
def another_on_machine(context):
    context.second_lock = ci_run_guard.MachineLock(context.lock_path)
    context.second_started = context.second_lock.acquire()


@then('the second is refused, and it can start once the first has ended')
def second_refused(context):
    assert context.second_started is False and context.second_lock.holder() == str(os.getpid())
    context.first_lock.release()
    assert context.second_lock.acquire()
    context.second_lock.release()


@given('a released lease of a pull request that has been merged and one of a pull request still open')
def leases_to_tidy(context):
    fresh(context)
    for n in (1, 2):
        context.sha[n] = context.repo.add_pr(n, f"2026-12-12T0{n}:00:00Z")
        lease = ci_lease.Lease(context.repo, holder="old", now=context.clock)
        assert lease.acquire(n, context.sha[n])
        lease.release()
    context.repo.prs[1]["state"] = "closed"


@then('only the lease of the merged pull request is deleted')
def tidied(context):
    assert set(context.repo.refs) == {"ci-lease/pr-2"}, context.repo.refs


@given('a run was started on one machine that then stopped without finishing')
def abandoned_run(context):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")
    ghost = ci_lease.Lease(context.repo, holder="ghost", now=context.clock)
    assert ghost.acquire(1, context.sha[1])  # then never refreshed or released
    context.worker_b = make_worker(context)


@given('a run in progress on one machine')
def run_in_progress(context):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")
    context.takeover = {}

    def during(pr, tick):
        context.clock.t += ci_lease.TIME_TO_LIVE_SECONDS + 1  # the machine stalls past the time to live
        context.takeover["taken"] = ci_lease.Lease(context.repo, holder="other", now=context.clock).acquire(pr.number, pr.head_sha)
        context.clock.t += ci_lease.HEARTBEAT_SECONDS  # the next heartbeat is due
        return tick()

    context.runner = FakeRunner(during=during)
    context.worker_a = make_worker(context)


@given('a run in progress for a pull request into {base}')
def run_for_base(context, base):
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z", base=base)

    def during(pr, tick):
        context.happens()
        context.clock.t += 1
        return tick()

    context.happens = lambda: context.repo.push(1)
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


@given('a run that leaves no report')
def leaves_no_report(context):
    fresh(context, FakeRunner(why="ci-local wrote no report (the checkout was incomplete)"))
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")


@then('the pull request is queued again and not failed, and this worker does not take it again')
def queued_again(context):
    for check in ci_queue.CHECKS:
        s = status_of(context, context.sha[1], check)
        assert s["state"] == "pending" and "queued" in s["description"], s
    assert "could not run #1 here" in context.result, context.result
    assert "waiting: no pull request" in context.worker.poll_once()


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


@then('it leaves the pull request alone at first and after the lease expires it runs it with no state copied')
def waits_then_runs(context):
    assert context.before == "idle: nothing is waiting; being tested elsewhere: #1", context.before
    assert context.after.startswith("ran #1"), context.after
    assert context.worker_b.runner is context.runner and context.runner.ran == [1]


@then('the first machine stops its run at the next heartbeat and leaves the statuses to the other')
def first_stops(context):
    assert context.takeover["taken"] is True
    assert context.result.startswith("stopped #1") and "lease was taken over" in context.result, context.result
    said = status_of(context, context.sha[1], "ts")
    assert said["state"] == "pending" and said["description"].startswith("running now"), said


@given('a machine whose last heartbeat reached GitHub but whose answer was lost')
def lost_answer(context):
    fresh(context)
    context.lease = ci_lease.Lease(context.repo, holder="a", now=context.clock)
    assert context.lease.acquire(1, "1" * 40)
    before = context.lease.sha
    assert context.lease.refresh("1" * 40)
    context.lease.sha = before  # it never heard that the ref moved on


@when('the next heartbeat is due')
def next_heartbeat(context):
    context.clock.t += ci_lease.HEARTBEAT_SECONDS
    context.renewed = [context.lease.refresh("1" * 40), context.lease.refresh("1" * 40)]


@then('it still holds the lease')
def still_holds(context):
    lease = context.lease.book.read(1)
    assert context.renewed == [True, True] and lease.holder == "a" and lease.beat == context.clock.t, (context.renewed, lease)


@when('the pull request is merged during the run')
def merged_mid_run(context):
    context.happens = lambda: context.repo.prs[1].update(state="closed")
    context.worker = make_worker(context)
    context.result = context.worker.poll_once()


@then('the run is stopped, no result is posted and the commit says it was not tested')
def merged_stops(context):
    assert context.result.startswith("stopped #1") and "merged or closed" in context.result, context.result
    said = status_of(context, context.sha[1], "ts")
    assert said["state"] == "pending" and said["description"].startswith("not tested"), said
    assert not context.worker.lease.book.read(1).held


@when('an admin posts final ts and python for the commit during the run')
def admin_posts(context):
    def post():
        for check in ci_queue.CHECKS:
            context.repo.statuses[context.sha[1]][check] = {"context": check, "state": "success", "description": "by hand"}
    context.happens = post
    context.worker = make_worker(context)
    context.result = context.worker.poll_once()


@then('the run is stopped and those results stay as they are')
def decided_stops(context):
    assert context.result.startswith("stopped #1") and "already has its results" in context.result, context.result
    assert {s["description"] for s in context.repo.statuses[context.sha[1]].values()} == {"by hand"}


@when('GitHub does not answer for a while during the run')
def github_silent(context):
    real_get, real_send = context.repo.get, context.repo.send

    def silent(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "gh", "", "no network")

    def during(pr, tick):
        context.repo.get = context.repo.send = silent
        context.clock.t += ci_lease.HEARTBEAT_SECONDS
        first = tick()
        context.repo.get, context.repo.send = real_get, real_send
        context.clock.t += 5
        return first or tick()

    context.runner = FakeRunner(during=during)
    context.worker = make_worker(context)
    context.result = context.worker.poll_once()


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


@when('the worker is told to stop during the run')
def told_to_stop(context):
    def stop():
        raise SystemExit(143)  # what the worker's SIGTERM handler raises
    context.happens = stop
    context.worker = make_worker(context)
    try:
        context.worker.poll_once()
        context.stopped = False
    except SystemExit:
        context.stopped = True


@then('the lease is released and the pull request is first in the queue again')
def given_back(context):
    assert context.stopped and not context.worker.lease.book.read(1).held
    assert [pr.number for pr in ci_queue.queue(context.repo, REPO)] == [1]
    assert status_of(context, context.sha[1], "ts")["description"] == "queued again: the worker was stopped"
