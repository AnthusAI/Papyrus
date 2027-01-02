"""Steps for protected-resources-never-removed, allowed-changes-need-approval and authority-digest (PPY-964ed6). Nothing here calls AWS, GitHub or git."""
import importlib.util
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = ROOT / "infra" / "pipeline"
sys.path.insert(0, str(PIPELINE))
import local_operator as lo  # noqa: E402

_spec = importlib.util.spec_from_file_location("stack_deploy_authority", PIPELINE / "stack_deploy.py")
sd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sd)
_spec = importlib.util.spec_from_file_location("allowed_changes_approvals_test", ROOT / "procedures" / "newsroom" / "tests" / "test_allowed_changes_approvals.py")
approvals_test = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(approvals_test)

sys.path.insert(0, str(ROOT / "src"))
from papyrus_content import authority_digest as digest  # noqa: E402

PROTECTED = ["AWS::DynamoDB::Table", "AWS::S3::Bucket", "AWS::Cognito::UserPool", "AWS::Route53::HostedZone", "AWS::KMS::Key", "AWS::AppSync::GraphQLApi"]


def _item(logical, resource_type, action="Remove", replacement="False"):
    return {"Type": "Resource", "ResourceChange": {"Action": action, "LogicalResourceId": logical, "ResourceType": resource_type, "Replacement": replacement}}


# --- protected resources ---------------------------------------------------------------------------------------------------------------------------

@given('allowed-changes.json lists a Remove of the resource "{logical}" in the stack "{stack}"')
def listed_remove(context, logical, stack):
    context.listed = [{"stack": stack, "logicalId": logical, "change": "Remove"}, {"stack": stack, "logicalId": logical, "change": "Replace"}]
    context.stack = stack


@when('a change set would Remove "{logical}", an {resource_type}')
def would_remove(context, logical, resource_type):
    context.violations, _ = sd.review_changes(context.stack, [_item(logical, resource_type)], context.listed)


@when('a change set would Replace a resource of each protected type')
def would_replace_each(context):
    listed = [{"stack": "s", "logicalId": "P", "change": kind} for kind in ("Remove", "Replace")]
    context.results = [sd.review_changes("s", [_item("P", t, "Modify", "True")], listed)[0] for t in PROTECTED]


@then('the review refuses it and says allowed-changes.json cannot allow it')
def refused_plainly(context):
    assert len(context.violations) == 1 and "allowed-changes.json cannot allow it" in context.violations[0], context.violations


@then('the review refuses every one, whatever allowed-changes.json lists')
def refused_every(context):
    assert all(len(v) == 1 and "cannot allow it" in v[0] for v in context.results), context.results


@when('the local operator is asked to execute a change set that would Remove an {resource_type}')
def local_refuses(context, resource_type):
    context.log = Path(tempfile.mkdtemp()) / "runs.jsonl"
    try:
        lo.show_and_record("s", "cs", [_item("P", resource_type)], out=lambda *_: None, log=context.log)
        context.refusal = None
    except lo.Refused as refused:
        context.refusal = str(refused)


@then('it is refused with the plain message')
def local_refused(context):
    assert context.refusal and "cannot allow it" in context.refusal


@then('the run log has no line for it')
def no_log_line(context):
    assert not context.log.exists()


@then('the review has no violation')
def no_violation(context):
    assert context.violations == []


# --- approvals -------------------------------------------------------------------------------------------------------------------------------------

@given('allowed-changes.json lists a Remove of "{logical}" in the stack "{stack}" that was not there on 2026-12-12')
def new_entry(context, logical, stack):
    context.entry = {"stack": stack, "logicalId": logical, "change": "Remove", "reason": "r"}
    context.approvals = []


@given('the approvals file has no entry for it')
def no_approval(context):
    context.approvals = []


@given('the approvals file names that change, a person, a date and a quote')
def full_approval(context):
    context.entry = {"stack": "s", "logicalId": "Gone", "change": "Remove", "reason": "r"}
    context.approvals = [{"change": {"stack": "s", "logicalId": "Gone", "change": "Remove"}, "approvedBy": "A Person", "date": "2026-12-12", "quote": "yes"}]


@given('an approval that leaves out the person, or has no real date, or has an empty quote')
def partial_approvals(context):
    context.entry = {"stack": "s", "logicalId": "Gone", "change": "Remove", "reason": "r"}
    good = {"change": {"stack": "s", "logicalId": "Gone", "change": "Remove"}, "approvedBy": "A Person", "date": "2026-12-12", "quote": "yes"}
    context.variants = [{**good, "approvedBy": ""}, {**good, "date": "soon"}, {**good, "quote": ""}]


@then('the approval check lists it as unapproved')
def lists_unapproved(context):
    assert approvals_test.unapproved([context.entry], context.approvals) == [("s", "Gone", "Remove")]


@then('the approval check lists nothing')
def lists_nothing(context):
    assert approvals_test.unapproved([context.entry], context.approvals) == []


@then('the approval check still lists the entry as unapproved')
def still_unapproved(context):
    assert all(approvals_test.unapproved([context.entry], [v]) == [("s", "Gone", "Remove")] for v in context.variants)


@then('every entry of the real allowed-changes.json is in the 2026-12-12 baseline or approved')
def real_file_covered(context):
    allowed = json.loads(approvals_test.ALLOWED.read_text())["allowed"]
    approvals = json.loads(approvals_test.APPROVALS.read_text())["approvals"]
    assert approvals_test.unapproved(allowed, approvals) == []


# --- the digest ------------------------------------------------------------------------------------------------------------------------------------

NOW = datetime(2026, 12, 12, 18, 0, tzinfo=timezone.utc)
SINCE = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)


def _setup(context):
    if not hasattr(context, "pulls"):
        context.pulls, context.statuses, context.git_log, context.git_files, context.fail_github, context.runs = {}, {}, "", "", False, []


def _run(context):
    def run(argv):
        text = " ".join(argv)
        if context.fail_github and argv[0] == "gh":
            raise RuntimeError("gh could not reach GitHub")
        if "search/issues" in text:
            base = text.split("+base:")[1].split("+")[0]
            return json.dumps([{"items": [{"number": n} for n, p in context.pulls.items() if p["base"]["ref"] == base]}])
        if "/statuses" in text:
            return json.dumps([context.statuses.get(text.split("/commits/")[1].split("/")[0], [])])
        if "/check-runs" in text:
            return json.dumps([{"check_runs": []}])
        if "/pulls/" in text:
            return json.dumps(context.pulls[int(text.rsplit("/", 1)[1])])
        if argv[0] == "git" and "log" in argv:
            return context.git_log
        if argv[0] == "git" and "show" in argv:
            return context.git_files
        raise AssertionError(text)
    return run


def _merge(context, base, checks):
    _setup(context)
    context.pulls[7] = {"number": 7, "title": "A change", "base": {"ref": base}, "merged_at": "2026-12-12T12:00:00Z", "head": {"sha": "h"}, "merged_by": {"login": "an-admin"}, "html_url": "https://x/7"}
    context.statuses["h"] = [{"context": name, "state": state, "created_at": at} for name, state, at in checks]


@given('a pull request merged into develop at noon whose python check was still pending')
def pending(context):
    _merge(context, "develop", [("ts", "success", "2026-12-12T09:00:00Z"), ("python", "pending", "2026-12-12T09:00:00Z")])


@given('a pull request merged into develop at noon with ts and python both success')
def both_green(context):
    _merge(context, "develop", [("ts", "success", "2026-12-12T09:00:00Z"), ("python", "success", "2026-12-12T09:00:00Z")])


@given('a pull request merged into main at noon whose python check succeeded an hour later')
def late_green(context):
    _merge(context, "main", [("ts", "success", "2026-12-12T09:00:00Z"), ("python", "success", "2026-12-12T13:00:00Z")])


@given('the run log holds one change set from yesterday and one from last week')
def run_log(context):
    _setup(context)
    context.state = Path(tempfile.mkdtemp())
    log = context.state / "local-operator-runs.jsonl"
    old = {"at": "2026-12-05T10:00:00Z", "stack": "old-stack", "changeSet": "cs-old", "operator": "me", "changes": []}
    new = {"at": "2026-12-12T10:00:00Z", "stack": "new-stack", "changeSet": "cs-new", "operator": "me", "changes": [{"action": "Modify", "logicalId": "Queue", "type": "AWS::SQS::Queue", "replacement": "False"}]}
    log.write_text(json.dumps(old) + "\n" + json.dumps(new) + "\n")


@given('a commit edited allowed-changes.json but not the approvals file')
def edit_commit(context):
    _setup(context)
    context.git_log = "abcdef123456\x1fA Person\x1f2026-12-12T09:00:00+00:00\x1fchore: allow a remove"
    context.git_files = "infra/pipeline/allowed-changes.json\n"


@given('GitHub cannot be reached')
def github_down(context):
    _setup(context)
    context.fail_github = True


@when('the digest is built for the day')
def build(context):
    _setup(context)
    log = (context.state / "local-operator-runs.jsonl") if hasattr(context, "state") else Path(tempfile.mkdtemp()) / "none.jsonl"
    original = digest._run_log_path
    digest._run_log_path = lambda: log
    try:
        context.digest = digest.build_digest(SINCE, now=NOW, repo="o/r", run=_run(context), policy_reader=lambda since: [])
    finally:
        digest._run_log_path = original
    context.markdown = digest.render_markdown(context.digest)


@then('it lists the pull request, who merged it and "{text}"')
def lists_pr(context, text):
    assert "#7" in context.markdown and "an-admin" in context.markdown and text in context.markdown, context.markdown


@then('the merges section is empty')
def merges_empty(context):
    assert context.digest["adminMerges"]["rows"] == []


@then('it lists the pull request with "{text}"')
def lists_pr_with(context, text):
    assert "#7" in context.markdown and text in context.markdown, context.markdown


@then("it lists yesterday's change set with its stack and each resource change")
def lists_run(context):
    assert "new-stack" in context.markdown and "Modify Queue" in context.markdown and "old-stack" not in context.markdown, context.markdown


@then('the edit is listed as "{text}"')
def edit_listed(context, text):
    assert "abcdef123" in context.markdown and text in context.markdown, context.markdown


@then('the merges section says it is not available and why, and the other sections are still listed')
def merges_unavailable(context):
    assert "gh could not reach GitHub" in context.digest["adminMerges"]["unavailable"]
    assert "rows" in context.digest["localChangeSets"] and "rows" in context.digest["policyChanges"]
