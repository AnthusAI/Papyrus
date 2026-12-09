"""Release and branch rules that keep red changes out (reads the workflow files and the protect-branches script; calls no GitHub API)."""
import json
import subprocess
from pathlib import Path

import yaml
from behave import given, when, then

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / '.github' / 'workflows'
PROTECT_BRANCHES_SCRIPT = REPO_ROOT / 'infra' / 'pipeline' / 'protect-branches.sh'


def _workflow(file_name):
    return yaml.safe_load((WORKFLOWS / file_name).read_text(encoding='utf-8'))


@given('the release workflow')
def release_workflow_loaded(context):
    context.workflow = _workflow('release.yml')


@when('its release job is read')
def release_job_read(context):
    context.release_job = context.workflow['jobs']['release']


@then('it needs the jobs smoke and tests')
def release_needs_smoke_and_tests(context):
    assert set(context.release_job['needs']) == {'smoke', 'tests'}, context.release_job['needs']


@then('the tests job calls the test workflow tests.yml')
def tests_job_calls_test_workflow(context):
    assert context.workflow['jobs']['tests']['uses'] == './.github/workflows/tests.yml'


@given('the test workflow tests.yml')
def test_workflow_loaded(context):
    context.workflow = _workflow('tests.yml')


@when('its concurrency group is read')
def concurrency_group_read(context):
    context.concurrency_group = context.workflow['concurrency']['group']


@then('the group includes the name of the calling workflow')
def group_includes_workflow_name(context):
    assert '${{ github.workflow }}' in context.concurrency_group, context.concurrency_group


@given('the branch rulesets the protect-branches script would create')
def rulesets_from_script(context):
    output = subprocess.run(['bash', str(PROTECT_BRANCHES_SCRIPT), '--dry-run'], capture_output=True, text=True, check=True).stdout
    context.rulesets = {ruleset['conditions']['ref_name']['include'][0]: ruleset for ruleset in json.loads(output)}


def _rules_by_type(ruleset):
    return {rule['type']: rule.get('parameters', {}) for rule in ruleset['rules']}


@then('there is one ruleset for main and one for develop')
def one_ruleset_per_branch(context):
    assert sorted(context.rulesets) == ['refs/heads/develop', 'refs/heads/main']
    assert all(ruleset['enforcement'] == 'active' for ruleset in context.rulesets.values())


@then('each requires the checks ts and python')
def each_requires_ts_and_python(context):
    for ruleset in context.rulesets.values():
        checks = _rules_by_type(ruleset)['required_status_checks']['required_status_checks']
        assert sorted(check['context'] for check in checks) == ['python', 'ts'], ruleset['name']


@then('each requires a pull request with no approving reviews')
def each_requires_pull_request(context):
    for ruleset in context.rulesets.values():
        assert _rules_by_type(ruleset)['pull_request']['required_approving_review_count'] == 0, ruleset['name']


@then('each refuses force pushes and deletion')
def each_refuses_force_push_and_deletion(context):
    for ruleset in context.rulesets.values():
        assert {'non_fast_forward', 'deletion'} <= set(_rules_by_type(ruleset)), ruleset['name']


@then('nobody may bypass the main ruleset')
def main_has_no_bypass(context):
    assert context.rulesets['refs/heads/main']['bypass_actors'] == []


@then('only the repository admin role may bypass the develop ruleset')
def develop_admin_bypass_only(context):
    assert context.rulesets['refs/heads/develop']['bypass_actors'] == [{'actor_id': 5, 'actor_type': 'RepositoryRole', 'bypass_mode': 'always'}]


def _unattributed_hold(ruleset):
    return _rules_by_type(ruleset)['pull_request']['require_extra_approval_for_unattributed_changes']


@then('develop does not hold pull requests whose commits no person authored')
def develop_no_unattributed_hold(context):
    assert _unattributed_hold(context.rulesets['refs/heads/develop']) is False


@then('main holds pull requests whose commits no person authored')
def main_unattributed_hold(context):
    assert _unattributed_hold(context.rulesets['refs/heads/main']) is True


@when('its back-merge job is read')
def back_merge_job_read(context):
    job = context.workflow['jobs']['back-merge']
    context.back_merge_script = '\n'.join(step.get('run', '') for step in job['steps'])


@then('it pushes a back-merge branch and opens a pull request into develop instead of pushing develop')
def back_merge_opens_pull_request(context):
    script = context.back_merge_script
    assert 'git push origin "$branch"' in script and 'gh pr create --base develop' in script
    assert 'HEAD:develop' not in script


@then('it dispatches the tests workflow on that branch and turns on auto-merge')
def back_merge_dispatches_tests(context):
    script = context.back_merge_script
    assert 'gh workflow run tests.yml --ref "$branch"' in script and '--auto' in script


@then('tests.yml can be started by a dispatch')
def tests_can_be_dispatched(context):
    triggers = _workflow('tests.yml')
    assert 'workflow_dispatch' in (triggers.get(True) or triggers.get('on'))


@given('the workflow tests-board-only.yml')
def board_only_workflow_loaded(context):
    context.workflow = _workflow('tests-board-only.yml')


@when('its jobs are read')
def board_only_jobs_read(context):
    context.jobs = context.workflow['jobs']


@then('it reports checks named ts and python')
def board_only_reports_both_checks(context):
    assert {'ts', 'python'} <= set(context.jobs)


@then('it runs them only for pull requests whose every changed file is under project')
def board_only_checks_are_conditional(context):
    for name in ('ts', 'python'):
        assert "board_only == 'true'" in context.jobs[name]['if']
    assert context.workflow[True]['pull_request']['paths'] == ['project/**']
