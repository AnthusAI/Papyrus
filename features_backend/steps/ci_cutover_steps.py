"""The cutover: release.yml and stack-deploy.yml require the local gate's result for the code tree (infra/pipeline/require_tested_tree.py). GitHub is a fake."""
import sys
from pathlib import Path

import yaml
from behave import given, when, then

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "pipeline"))
import ci_queue  # noqa: E402
import ci_worker  # noqa: E402
import require_tested_tree  # noqa: E402

REPO = "owner/repo"
TREE = "7" * 40
OTHER = "8" * 40
MERGE = "a" * 40
HEAD = "b" * 40


class Github:
    def __init__(self, statuses=None, closed=()):
        self.statuses = statuses or {}
        self.closed = closed

    def get(self, path):
        if path == f"commits/{MERGE}/pulls":
            return [{"number": 5}]
        if path.startswith("commits/") and path.endswith("/status"):
            sha = path.split("/")[1]
            return {"statuses": [{"context": c, "state": s, "description": d} for c, (s, d) in self.statuses.get(sha, {}).items()]}
        if path.startswith("pulls?state=closed"):
            return [{"head": {"sha": sha, "repo": {"full_name": REPO}}} for sha in self.closed]
        if path.startswith("commits?sha="):
            return []
        raise AssertionError(path)

    def get_all(self, path):
        if path == "pulls/5/commits":
            return [{"sha": HEAD}]
        if path.startswith("pulls?state=open"):
            return []
        if path == "pulls/9/commits":
            return [{"sha": "c" * 40}]
        raise AssertionError(path)


def results(ts="success", python="success", tree=TREE):
    return {"ts": (ts, f"every ts group passed; tree {tree}"), "python": (python, f"every python group passed; tree {tree}")}


def gate(context):
    context.found = require_tested_tree.find(context.github, REPO, MERGE, tree_of=lambda sha: TREE)
    context.message = require_tested_tree.message(MERGE, *context.found)


@given("a merged release whose code tree has ts and python success on the pull request's head")
def tested(context):
    context.github = Github({HEAD: results()})


@given('a merged release whose code tree has no success status')
def untested(context):
    context.github = Github({})


@given('a merged release whose code tree differs from the tree the successes name')
def other_tree(context):
    context.github = Github({HEAD: results(tree=OTHER)})


@given('a merged release whose ts is success and whose python is failure for its code tree')
def python_failed(context):
    context.github = Github({HEAD: results(python="failure")})


@when('the release and the stack deploy check the gate')
def check(context):
    gate(context)  # both workflows run the same script


@then('both proceed without running the hosted suite')
def proceed(context):
    assert context.found[1] and context.found[1]["sha"] == HEAD, context.found
    assert f"tree {TREE}" in context.message and "success" in context.message


@then('both stop and the message names the code tree and the way to get a result')
def stop(context):
    assert context.found[1] is None
    assert TREE in context.message and "No success for ts and python" in context.message and "scripts/ci-queue status" in context.message, context.message


@then('both stop')
def stop_plain(context):
    assert context.found[1] is None, context.found


@given('the release workflow and the stack deploy workflow')
def both_workflows(context):
    context.workflows = {name: yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text()) for name in ("release.yml", "stack-deploy.yml")}


@then('the stack deploy has a tests job that runs infra/pipeline/require_tested_tree.py with read access to statuses and calls no workflow')
def tests_jobs(context):
    job = context.workflows["stack-deploy.yml"]["jobs"]["tests"]
    assert "uses" not in job and job["permissions"]["statuses"] == "read"
    assert any("python3 infra/pipeline/require_tested_tree.py" in step.get("run", "") for step in job["steps"])


@then('the release publishes only after a gate job that runs infra/pipeline/require_tested_tree.py with read access to statuses and calls no workflow')
def release_waits_for_the_gate_job(context):
    jobs = context.workflows["release.yml"]["jobs"]
    gate_job = jobs["gate"]
    assert "uses" not in gate_job and gate_job["permissions"]["statuses"] == "read"
    assert any("python3 infra/pipeline/require_tested_tree.py" in step.get("run", "") for step in gate_job["steps"])
    jobs_the_release_waits_for = jobs["release"]["needs"]
    assert "gate" in ([jobs_the_release_waits_for] if isinstance(jobs_the_release_waits_for, str) else jobs_the_release_waits_for)


@then('neither starts tests.yml')
def no_tests_yml(context):
    for name in context.workflows:
        text = (ROOT / ".github" / "workflows" / name).read_text()
        assert "gh workflow run tests.yml" not in text and "uses: ./.github/workflows/tests.yml" not in text, name


@given('the workflows of this repository')
def all_workflows(context):
    context.workflow_files = {path.name: yaml.safe_load(path.read_text()) for path in (ROOT / ".github" / "workflows").glob("*.yml")}


@then('no workflow other than the worker\'s statuses produces a check named ts or python on a pull request')
def only_one_ts(context):
    assert "tests-board-only.yml" not in context.workflow_files
    for name, workflow in context.workflow_files.items():
        triggers = workflow.get(True) or workflow.get("on") or {}
        if name == "tests.yml":
            assert set(triggers) == {"workflow_dispatch"}
        for job_id, job in workflow["jobs"].items():
            label = job.get("name", job_id)
            if "pull_request" in triggers and "uses" not in job:
                assert label not in ("ts", "python"), (name, job_id)
    hosted = context.workflow_files["tests.yml"]["jobs"]
    assert [hosted[j]["name"] for j in ("ts", "python")] == ["ts (hosted)", "python (hosted)"]


@then('the worker posts ts and python by default')
def default_gate(context):
    import subprocess
    out = subprocess.run([sys.executable, str(ROOT / "infra" / "pipeline" / "ci_worker.py"), "--help"], capture_output=True, text=True).stdout
    assert "gate (default)" in out, out
    assert ci_queue.MODES["gate"] == {"ts": "ts", "python": "python"}


@given('a pull request that changes only the board, and a merged pull request with success for the same code tree')
def board_only(context):
    merged = "d" * 40
    context.github = Github({merged: results()}, closed=[merged])
    context.merged = merged
    context.pr = ci_queue.PullRequest(9, "e" * 40, REPO, "develop", "f" * 40, "2026-12-12T08:00:00Z", "1" * 40)


@when("the worker looks for an earlier success")
def worker_looks(context):
    context.hit = ci_worker.earlier_success(context.github, REPO, TREE, context.pr)


@then("it finds the merged pull request's head and runs no suite")
def finds_merged(context):
    assert context.hit and context.hit["sha"] == context.merged, context.hit
