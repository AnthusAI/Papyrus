"""Runs that stall, run too long or leave things behind: the real runner on a small repository whose scripts/ci-local misbehaves (infra/pipeline/ci_run_guard.py)."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

from behave import given, when, then

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "pipeline"))
import ci_queue  # noqa: E402
import ci_run_guard  # noqa: E402
import ci_worker  # noqa: E402
from ci_worker_steps import REPO, FakeRunner, all_pass, fresh, make_worker, status_of  # noqa: E402

START = """
import json, os, subprocess, sys, time
logs = os.path.join(os.environ["TMPDIR"], "ci-local-x"); os.makedirs(logs)
log = open(os.path.join(logs, "ts-test.log"), "w")
print("=== [ts-test] npm test", file=log, flush=True)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], start_new_session=True)
open(PIDS, "w").write(f"{os.getpid()} {child.pid}")
report = sys.argv[sys.argv.index("--report") + 1]
"""
HANG = "time.sleep(600)"
BUSY = "while True:\n    print('still going', file=log, flush=True); time.sleep(0.05)"
PASS = "time.sleep(1); open(report, 'w').write(REPORT)"


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(folder), *args], check=True, capture_output=True)


def suite(context, ending, stall=120.0, maximum=300.0):
    """A repository whose pull request 1 has a scripts/ci-local that ends this way, and a worker that watches it closely.
    The limits leave a busy machine time to start the script: a limit of 2 seconds ended runs that had not begun."""
    fresh(context)
    context.sha[1] = context.repo.add_pr(1, "2026-12-12T08:00:00Z")
    context.sha[2] = context.repo.add_pr(2, "2026-12-12T09:00:00Z")
    folder = tempfile.TemporaryDirectory()
    context.add_cleanup(folder.cleanup)
    home = Path(folder.name).resolve()
    context.pids, context.scratch_base, context.logs, context.checkout = home / "pids", home / "scratch", home / "logs", home / "checkout"
    context.scratch_base.mkdir()
    (context.checkout / "scripts").mkdir(parents=True)
    script = START.replace("PIDS", repr(str(context.pids))) + ending.replace("REPORT", repr(json.dumps(all_pass())))
    (context.checkout / "scripts" / "ci-local").write_text(script, encoding="utf-8")
    git(context.checkout, "init", "--quiet")
    git(context.checkout, "add", ".")
    git(context.checkout, "commit", "--quiet", "-m", "a suite")
    git(context.checkout, "update-ref", "refs/pull/1/merge", "HEAD")
    git(context.checkout, "remote", "add", "origin", str(context.checkout))
    context.suite_runner = ci_worker.SuiteRunner(REPO, context.checkout, 0.1, priority="dedicated", look_seconds=0.2, stall_seconds=stall, maximum_seconds=maximum,
                                                 base=context.scratch_base, logs=context.logs)
    context.worker = make_worker(context, runner=context.suite_runner)


def running(pid):
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


def assert_nothing_left(context):
    pids = [int(pid) for pid in context.pids.read_text().split()]
    assert len(pids) == 2 and not [pid for pid in pids if running(pid)], pids
    assert not list(context.scratch_base.glob("ci-worker-*/ci-worker-owner")), list(context.scratch_base.iterdir())
    trees = subprocess.run(["git", "-C", str(context.checkout), "worktree", "list"], capture_output=True, text=True).stdout.splitlines()
    assert len(trees) == 1, trees


@given('a pull request whose suite hangs in the group ts-test, with a child process in a process group of its own')
def hanging(context):
    suite(context, HANG, stall=20.0)


@given('a pull request whose suite writes output without end')
def endless(context):
    suite(context, BUSY, maximum=20.0)


@given('a pull request whose suite passes and leaves a process and temp files behind')
def untidy(context):
    suite(context, PASS)


@given('a pull request whose suite passes only when it finds no model key')
def keyless(context):
    suite(context, "sys.exit(3) if 'OPENAI_API_KEY' in os.environ else None\n" + PASS)


@given("the worker's own environment has a model key")
def key_in_the_terminal(context):
    held = mock.patch.dict(os.environ, {"OPENAI_API_KEY": "not-a-key"})
    held.start()
    context.add_cleanup(held.stop)


def failure_says(context, words):
    for check in ci_queue.CHECKS:
        said = status_of(context, context.sha[1], check)
        assert said["state"] == "failure" and words in said["description"], said


@then('ts and python are failure and say that the run stalled in ts-test')
def says_stalled(context):
    failure_says(context, "the run was ended, stalled: no CPU use or new output for")
    failure_says(context, "(in ts-test)")


@then('ts and python are failure and say that the run was over the time limit')
def says_too_long(context):
    failure_says(context, "the run was ended, over the time limit of")


@then('ts and python are success')
def says_success(context):
    for check in ci_queue.CHECKS:
        assert status_of(context, context.sha[1], check)["state"] == "success", (check, context.result)


@then('no process of the run is left, its temp folder and worktree are gone and its logs are kept')
def nothing_left_but_logs(context):
    assert_nothing_left(context)
    kept = list(context.logs.iterdir())
    assert len(kept) == 1 and "pr-1-" in kept[0].name, kept
    assert "=== [ts-test] npm test" in (kept[0] / "ts-test.log").read_text(), kept
    assert (kept[0] / "ci-local.log").is_file()


@then('the lease is released and the next poll tests the next pull request')
def goes_on(context):
    assert not context.worker.lease.book.read(1).held
    context.worker.runner = FakeRunner()
    assert context.worker.poll_once().startswith("ran #2") and context.worker.runner.ran == [2]


@given('a watched run with a stall limit of 10 minutes')
def watched(context):
    context.watch = lambda: ci_run_guard.Watchdog(0.0, 600, 90 * 60)


def verdicts(context, minutes, cpu_per_minute, bytes_per_minute):
    dog = context.watch()
    dog.observe(0, 50.0, 1000)
    return [dog.observe(60 * m, 50.0 + cpu_per_minute * m, 1000 + bytes_per_minute * m) for m in range(1, minutes + 1)]


@then('9 quiet minutes do not end it')
def nine_quiet(context):
    assert verdicts(context, 9, 0, 0) == [None] * 9
    assert verdicts(context, 10, 0, 0)[-1] == "stalled: no CPU use or new output for 10 min"


@then('CPU use without output for an hour does not end it')
def cpu_only(context):
    assert verdicts(context, 60, 30, 0) == [None] * 60


@then('output without CPU use for an hour does not end it')
def output_only(context):
    assert verdicts(context, 60, 0, 10) == [None] * 60


@then('a few hundredths of a second of CPU a minute from idle timers do not count as progress')
def idle_timers(context):
    assert verdicts(context, 10, 0.05, 0)[-1].startswith("stalled")


@given('a worker that was killed in the middle of a run on this machine')
def killed_worker(context):
    suite(context, HANG, stall=20.0)
    program = (
        "import sys; sys.path.insert(0, sys.argv[1]); import ci_worker, ci_queue; from pathlib import Path\n"
        "p = Path(sys.argv[2]); r = ci_worker.SuiteRunner('owner/repo', p / 'checkout', 0.1, priority='dedicated', base=p / 'scratch', logs=p / 'logs')\n"
        "r.run(ci_queue.PullRequest(1, 'a' * 40, 'owner/repo', 'develop', 'b' * 40, '', None), lambda: None)\n"
    )
    victim = subprocess.Popen([sys.executable, "-c", program, str(ROOT / "infra" / "pipeline"), str(context.checkout.parent)])
    deadline = time.monotonic() + 120
    while not (context.pids.exists() and len(context.pids.read_text().split()) == 2):
        assert time.monotonic() < deadline and victim.poll() is None, "the run did not begin"
        time.sleep(0.05)
    victim.send_signal(signal.SIGKILL)
    victim.wait()
    assert all(running(int(pid)) for pid in context.pids.read_text().split()), "the suite should have outlived its worker"
    (context.scratch_base / "ci-worker-unmarked").mkdir()


@when('a worker starts on this machine')
def next_worker(context):
    context.cleared = ci_run_guard.clear_leftovers(context.scratch_base, context.checkout)


@then('no process of the run is left, its temp folder and worktree are gone')
def nothing_left(context):
    assert len(context.cleared) == 1, context.cleared
    assert_nothing_left(context)


@then('a folder that no worker marked is left alone')
def unmarked_stays(context):
    assert [p.name for p in context.scratch_base.iterdir()] == ["ci-worker-unmarked"], list(context.scratch_base.iterdir())
