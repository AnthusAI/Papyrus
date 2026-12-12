"""ci_shadow_compare: the pure comparison, with the GitHub reads replaced by plain data (infra/pipeline/ci_shadow_compare.py)."""
import sys
from pathlib import Path

from behave import given, when, then

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "pipeline"))
import ci_shadow_compare as compare  # noqa: E402

SHA = "a" * 40


def pr(number=1, base="develop"):
    return {"number": number, "head": {"sha": SHA, "repo": {"full_name": "o/r"}}, "base": {"ref": base}}


def status(context_name, state, at, description="every group passed; tree " + "7" * 40):
    return {"context": context_name, "state": state, "description": description, "created_at": at}


def run(name, conclusion, started, completed):
    return {"name": name, "status": "completed" if conclusion else "in_progress", "conclusion": conclusion, "started_at": started, "completed_at": completed}


def local(ts="success", python="success", python_description=None):
    statuses = []
    for name, state in (("ts (local, shadow)", ts), ("python (local, shadow)", python)):
        description = python_description if name.startswith("python") and python_description else "every group passed; tree " + "7" * 40
        statuses.append(status(name, state, "2026-12-12T10:20:00Z" if state != "pending" else "2026-12-12T10:01:00Z", description))
    for name in ("ts (local, shadow)", "python (local, shadow)"):  # the queue's pending post came first; the list is newest first
        statuses.append(status(name, "pending", "2026-12-12T10:01:00Z", "queued: position 1 of 1"))
    return statuses


def hosted(ts="success", python="success", names=("ts", "python")):
    return [run(names[0], ts, "2026-12-12T10:00:00Z", "2026-12-12T10:30:00Z"), run(names[1], python, "2026-12-12T10:00:00Z", "2026-12-12T10:40:00Z")]


@given('a commit whose local shadow results and hosted results are both success')
def both_success(context):
    context.commits = [compare.compare_commit(pr(), local(), hosted(), False)]


@given('a commit whose local python is success and whose hosted python is failure')
def python_differs(context):
    context.commits = [compare.compare_commit(pr(), local(python_description="the suite could not run: ci-local wrote no report"), hosted(python="failure"), False)]


@given('a commit whose local python and hosted python are both failure')
def both_fail(context):
    context.commits = [compare.compare_commit(pr(), local(python="failure"), hosted(python="failure"), False)]


@given('a commit whose local results are pending and whose hosted results are success')
def local_pending(context):
    context.commits = [compare.compare_commit(pr(), local(ts="pending", python="pending"), hosted(), False)]


@given('a commit whose hosted checks are named ts (hosted) and python (hosted)')
def renamed_hosted(context):
    context.commits = [compare.compare_commit(pr(), local(), hosted(names=("ts (hosted)", "python (hosted)")), False)]


@given('two commits with both sides final')
def two_commits(context):
    context.commits = [compare.compare_commit(pr(1), local(), hosted(), False), compare.compare_commit(pr(2), local(), hosted(), True)]


@when('the results are compared')
def compared(context):
    context.output, context.code = compare.report(context.commits)


@when('the times 2026-12-12T08:00:00Z and 90m and 2d are read')
def times_read(context):
    context.now = 1_800_000_000.0
    context.read = [compare.parse_since("2026-12-12T08:00:00Z", context.now), compare.parse_since("90m", context.now), compare.parse_since("2d", context.now)]


@then('the commit agrees and no disagreement is listed')
def agrees(context):
    assert context.commits[0].verdict == "agree" and context.code == 0 and "DISAGREEMENTS" not in context.output, context.output


@then('the commit disagrees on python, the report lists it with the local description, and the exit status is 1')
def disagrees(context):
    assert context.commits[0].verdict == "disagree" and context.code == 1, context.output
    assert "python: local success, hosted failure" in context.output and "ci-local wrote no report" in context.output, context.output
    assert "ts: local success, hosted success" not in context.output


@then('the commit agrees')
def agrees_plain(context):
    assert context.commits[0].verdict == "agree" and context.code == 0, context.output


@then('the commit is incomplete and counts as neither agreeing nor disagreeing')
def incomplete(context):
    assert context.commits[0].verdict == "incomplete" and context.code == 0, context.output
    assert "0 agree, 0 disagree, 1 incomplete" in context.output, context.output


@then('they are compared like the hosted ts and python')
def renamed_compared(context):
    assert context.commits[0].verdict == "agree", context.output


@then('they are those moments counted from the date, or back from now')
def times_ok(context):
    assert context.read == [1797062400.0, context.now - 5400, context.now - 172800], context.read


@then('the report gives the median and 90th percentile minutes for hosted and local')
def clocks(context):
    assert "median 40.0  p90 40.0" in context.output and "median 19.0  p90 19.0" in context.output, context.output
    assert "2 commits with both sides final" in context.output and "1 board-only" in context.output, context.output
