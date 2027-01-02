"""A ci-local report becomes the ts and python commit statuses (infra/pipeline/ci_status.py). Nothing here calls GitHub."""
import importlib.util
import re
from pathlib import Path

from behave import given, when, then

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ci_status_module", ROOT / "infra" / "pipeline" / "ci_status.py")
ci_status = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_status)

TREE = "c" * 40
HEAD = "d" * 40


def _report(overrides=None, omit=()):
    names = [name for groups in ci_status.AGGREGATES.values() for name in groups if name not in omit]
    groups = [{"name": name, "result": (overrides or {}).get(name, "pass"), "seconds": 10.0} for name in names]
    return {"schema": ci_status.SCHEMA, "code_tree": TREE, "head": HEAD, "base": "abcdef1234", "lock_check": {"ok": True, "mismatches": 0}, "groups": groups}


@given('a ci-local report in which every group passed on code tree T')
def every_group_passed(context):
    context.report = _report()


@given('a ci-local report in which the group {name} failed')
def one_group_failed(context, name):
    context.report = _report({name: "fail"})


@given('a ci-local report that has no result for the group {name}')
def one_group_missing(context, name):
    context.report = _report(omit=(name,))


@when('the statuses are worked out')
def statuses_worked_out(context):
    context.posted, context.left_out = ci_status.statuses(context.report)
    context.by_name = {status.context: status for status in context.posted}


@when('the statuses are posted for a head commit')
def statuses_posted(context):
    context.sent = []
    ci_status.post_all("owner/repo", HEAD, context.report, post=lambda repo, sha, status: context.sent.append((repo, sha, status)))


@then('ts and python are both success')
def both_success(context):
    assert {name: s.state for name, s in context.by_name.items()} == {"ts": "success", "python": "success"}, context.by_name


@then('each description names the code tree T')
def descriptions_name_tree(context):
    for status in context.posted:
        assert TREE in status.description, status.description


@then('{name} is failure and its description names {group}')
def check_failed_naming_group(context, name, group):
    assert context.by_name[name].state == "failure", context.by_name[name]
    assert group in context.by_name[name].description, context.by_name[name].description


@then('{name} is success')
def check_is_success(context, name):
    assert context.by_name[name].state == "success", context.by_name[name]


@then('no {name} status is posted and the reason names {group}')
def check_not_posted(context, name, group):
    assert name not in context.by_name, context.by_name
    assert any(reason.startswith(f"{name}:") and group in reason for reason in context.left_out), context.left_out


@then('exactly two statuses reach that commit, named ts and python')
def two_statuses_sent(context):
    assert sorted(status.context for _, _, status in context.sent) == ["python", "ts"], context.sent
    assert {(repo, sha) for repo, sha, _ in context.sent} == {("owner/repo", HEAD)}, context.sent


@then('no description holds a path, a host name or an email address')
def nothing_personal(context):
    for status in context.posted:
        assert not re.search(r"/Users/|/home/|@|\.local\b|\\", status.description), status.description


@when('the groups of ci-local and of the two checks are compared')
def groups_compared(context):
    source = (ROOT / "scripts" / "ci-local").read_text(encoding="utf-8")
    context.ci_local_groups = set(re.findall(r'Group\("([a-z-]+)"', source))


@then('they are the same groups')
def same_groups(context):
    assert context.ci_local_groups == set(ci_status.KNOWN_GROUPS), (context.ci_local_groups, ci_status.KNOWN_GROUPS)
