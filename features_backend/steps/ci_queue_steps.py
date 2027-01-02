"""The queue of pull requests waiting for a run, with GitHub replaced by an in-memory fake (infra/pipeline/ci_queue.py)."""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from behave import given, when, then

ROOT = Path(__file__).resolve().parents[2]
REPO = "owner/repo"


sys.path.insert(0, str(ROOT / "infra" / "pipeline"))
import ci_lease  # noqa: E402
import ci_queue  # noqa: E402

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc).timestamp()


class FakeGitHub:
    def __init__(self):
        self.repo = REPO
        self.prs = {}
        self.statuses = {}  # sha -> context -> status
        self.posted = []
        self.leases = {}  # pull request -> lease commit
        self.lease_commits = {}

    def lease(self, number, sha, started, beat, state="held"):
        self.leases[number] = commit = f"{number:040d}"
        at = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
        self.lease_commits[commit] = {"message": f"ci lease {state}\n\nholder: worker{number}\nrunning: {sha}\nstarted: {at(started)}\n", "committer": {"date": at(beat)}}

    def add_pr(self, number, updated, base="develop", head_repo=REPO, sha=None, draft=False):
        sha = sha or f"{number:040x}"
        self.prs[number] = {"number": number, "draft": draft, "updated_at": updated, "base": {"ref": base, "sha": "b" * 40}, "head": {"sha": sha, "repo": {"full_name": head_repo}}}
        return sha

    def get(self, path):
        m = re.fullmatch(r"commits/([0-9a-f]+)/status", path)
        if m:
            return {"statuses": list(self.statuses.get(m.group(1), {}).values())}
        if path == "git/matching-refs/ci-lease/pr-":
            return [{"ref": f"refs/ci-lease/pr-{n}", "object": {"sha": sha}} for n, sha in self.leases.items()]
        if path.startswith("git/commits/"):
            return self.lease_commits[path.rsplit("/", 1)[1]]
        raise AssertionError(path)

    def get_all(self, path):
        assert path.startswith("pulls?state=open")
        return list(self.prs.values())

    def send(self, method, path, **fields):
        sha = path.split("/", 1)[1]
        self.posted.append((sha, fields["context"], fields["state"], fields["description"]))
        self.statuses.setdefault(sha, {})[fields["context"]] = {"context": fields["context"], "state": fields["state"], "description": fields["description"]}
        return {}


def finish(github, sha, state="success"):
    for check in ci_queue.CHECKS:
        github.statuses.setdefault(sha, {})[check] = {"context": check, "state": state, "description": "x"}


@given('three open pull requests from this repository with no results')
def three_open(context):
    context.github = FakeGitHub()
    for number, updated in ((11, "2026-12-12T10:00:00Z"), (12, "2026-12-12T08:00:00Z"), (13, "2026-12-12T09:00:00Z")):
        context.github.add_pr(number, updated)


@given('a pull request into develop updated long ago and a pull request into main updated just now')
def develop_and_main(context):
    context.github = FakeGitHub()
    context.github.add_pr(20, "2026-12-01T00:00:00Z", base="develop")
    context.github.add_pr(21, "2026-12-12T11:59:00Z", base="main")


@given('a pull request whose head commit already has success for ts and python')
def finished_pr(context):
    context.github = FakeGitHub()
    sha = context.github.add_pr(30, "2026-12-12T10:00:00Z")
    finish(context.github, sha)


@given('a pull request already pending at its position')
def already_pending(context):
    context.github = FakeGitHub()
    context.github.add_pr(40, "2026-12-12T10:00:00Z")
    ci_queue.mark_pending(context.github, REPO)
    context.posted_before = len(context.github.posted)


@given('a pull request with results on its old head commit')
def old_results(context):
    context.github = FakeGitHub()
    old = context.github.add_pr(50, "2026-12-12T10:00:00Z", sha="a" * 40)
    finish(context.github, old)


@given('an open pull request whose head repository is a fork')
def fork_pr(context):
    context.github = FakeGitHub()
    context.github.add_pr(60, "2026-12-12T10:00:00Z", head_repo="someone/repo")


@given('an open pull request from this repository with no results')
def one_open(context):
    context.github = FakeGitHub()
    context.github.add_pr(70, "2026-12-12T10:00:00Z")


def board_now(context):
    return ci_queue.read_board(context.github, REPO, book=ci_lease.LeaseBook(context.github, now=lambda: NOW))


def mark(context):
    context.marked = ci_queue.mark_pending(context.github, REPO, board=board_now(context))


@when('the queue is marked')
def queue_marked(context):
    mark(context)


@when('the queue is marked again')
def queue_marked_again(context):
    context.marked = ci_queue.mark_pending(context.github, REPO)


@when('its head commit changes')
def head_changes(context):
    context.github.prs[50]["head"]["sha"] = "c" * 40
    context.marked = ci_queue.mark_pending(context.github, REPO)


@when('an agent enqueues that pull request')
def agent_enqueues(context):
    started = []
    real_run = ci_queue.subprocess.run
    ci_queue.subprocess.run = lambda *args, **kwargs: started.append(args) or real_run(*args, **kwargs)
    try:
        context.marked = ci_queue.mark_pending(context.github, REPO, only=70)
    finally:
        ci_queue.subprocess.run = real_run
    context.started = started


@then('ts and python are pending on each of them')
def pending_on_each(context):
    for sha in (f"{n:040x}" for n in (11, 12, 13)):
        got = {c: s["state"] for c, s in context.github.statuses[sha].items()}
        assert got == {"ts": "pending", "python": "pending"}, (sha, got)


@then('their descriptions say position 1 of 3, 2 of 3 and 3 of 3 in the order the oldest update runs first')
def positions_in_order(context):
    expected = {12: "position 1 of 3", 13: "position 2 of 3", 11: "position 3 of 3"}
    for number, words in expected.items():
        for check in ci_queue.CHECKS:
            description = context.github.statuses[f"{number:040x}"][check]["description"]
            assert words in description, (number, description)


@then('the pull request into main is position 1')
def main_first(context):
    assert context.marked[0] == (21, 1), context.marked


@then('it is not in the queue and nothing is posted to it')
def not_queued(context):
    assert context.marked == [], context.marked
    assert context.github.posted == [], context.github.posted


@then('no new status is posted')
def nothing_new(context):
    assert len(context.github.posted) == context.posted_before, context.github.posted


@then('the new head commit is pending at its position')
def new_head_pending(context):
    assert context.marked == [(50, 1)], context.marked
    assert {c: s["state"] for c, s in context.github.statuses["c" * 40].items()} == {"ts": "pending", "python": "pending"}


@then('it is pending at its position and no suite was started')
def pending_no_suite(context):
    assert context.marked == [(70, 1)], context.marked
    assert {c: s["state"] for c, s in context.github.statuses[f"{70:040x}"].items()} == {"ts": "pending", "python": "pending"}
    assert context.started == [], context.started


@given('a draft pull request from this repository with no results')
def draft_pr(context):
    context.github = FakeGitHub()
    context.github.add_pr(80, "2026-12-12T10:00:00Z", draft=True)


@when('it is marked ready for review')
def marked_ready(context):
    context.github.prs[80]["draft"] = False
    context.marked = ci_queue.mark_pending(context.github, REPO)


@then('it is in the queue at position 1')
def in_queue_first(context):
    assert context.marked == [(80, 1)], context.marked


@given('three open pull requests from this repository of which two machines are testing the first two')
def two_running(context):
    context.github = FakeGitHub()
    for number, updated in ((11, "2026-12-22T08:00:00Z"), (12, "2026-12-22T09:00:00Z"), (13, "2026-12-22T10:00:00Z")):
        context.github.add_pr(number, updated)
    context.github.lease(11, f"{11:040x}", started=NOW - 600, beat=NOW - 20)
    context.github.lease(12, f"{12:040x}", started=NOW - 300, beat=NOW - 40)


@then('the first two say they are running and since when, and the third is position 1 of 1')
def running_and_waiting(context):
    said = {n: {context.github.statuses[f"{n:040x}"][c]["description"] for c in ci_queue.CHECKS} for n in (11, 12, 13)}
    assert said[11] == {"running now on our own hardware, started 2026-12-22 11:50 UTC"}, said
    assert said[12] == {"running now on our own hardware, started 2026-12-22 11:55 UTC"}, said
    assert len(said[13]) == 1 and "position 1 of 1;" in next(iter(said[13])), said
    assert {s["state"] for n in (11, 12, 13) for s in context.github.statuses[f"{n:040x}"].values()} == {"pending"}


@when("someone runs the queue's status command")
def status_command(context):
    context.lines = ci_queue.status_lines(board_now(context), NOW)


@then('it lists the two runs with how long each has run and its last heartbeat, then the third as waiting')
def status_text(context):
    assert context.lines == [
        "running (2):",
        "  #11 into develop, for 10 min, worker worker11, last heartbeat 20 s ago",
        "  #12 into develop, for 5 min, worker worker12, last heartbeat 40 s ago",
        "waiting (1):",
        "  1. #13 into develop, updated 2026-12-22T10:00:00Z",
    ], context.lines


@given('a pull request that says it is running on a machine whose lease has expired')
def expired_run(context):
    context.github = FakeGitHub()
    sha = context.github.add_pr(40, "2026-12-22T08:00:00Z")
    context.github.lease(40, sha, started=NOW - 3600, beat=NOW - ci_lease.TIME_TO_LIVE_SECONDS - 1)
    for check in ci_queue.CHECKS:
        context.github.send("POST", f"statuses/{sha}", state="pending", context=check, description=ci_queue.running_description(NOW - 3600))


@then('it is pending at its position again')
def waiting_again(context):
    assert context.marked == [(40, 1)], context.marked
    for status in context.github.statuses[f"{40:040x}"].values():
        assert status["state"] == "pending" and "position 1 of 1;" in status["description"], status


@given('a pull request that gets its results between the reading of the queue and the marking')
def result_in_between(context):
    context.github = FakeGitHub()
    sha = context.github.add_pr(90, "2026-12-22T08:00:00Z")
    context.board = board_now(context)
    finish(context.github, sha)


@when('that queue is marked')
def stale_queue_marked(context):
    ci_queue.mark_pending(context.github, REPO, board=context.board)


@then('its results stay as they are')
def results_stay(context):
    assert context.github.posted == [], context.github.posted
    assert {s["state"] for s in context.github.statuses[f"{90:040x}"].values()} == {"success"}
