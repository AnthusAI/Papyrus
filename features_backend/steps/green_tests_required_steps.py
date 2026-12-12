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


@then('the tests job requires the local gate\'s success for the code tree instead of calling the hosted suite')
def tests_job_requires_local_gate(context):
    job = context.workflow['jobs']['tests']
    assert 'uses' not in job, "the hosted suite must not be called"
    assert any('infra/pipeline/require_tested_tree.py' in step.get('run', '') for step in job['steps']), job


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


@then('only the repository admin role may bypass the main ruleset')
def main_admin_bypass_only(context):
    assert context.rulesets['refs/heads/main']['bypass_actors'] == [{'actor_id': 5, 'actor_type': 'RepositoryRole', 'bypass_mode': 'always'}]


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


@then('it dispatches nothing and turns on auto-merge, because the worker queues every open pull request of this repository')
def back_merge_dispatches_nothing(context):
    script = context.back_merge_script
    assert 'gh workflow run' not in script and '--auto' in script


@then('it can only be started by a dispatch')
def tests_dispatch_only(context):
    triggers = context.workflow.get(True) or context.workflow.get('on')
    assert set(triggers) == {'workflow_dispatch'}, triggers


@then('its aggregates are named "ts (hosted)" and "python (hosted)"')
def hosted_names(context):
    assert [context.workflow['jobs'][name]['name'] for name in ('ts', 'python')] == ['ts (hosted)', 'python (hosted)']


@given('the workflow tests.yml')
def tests_workflow_loaded(context):
    context.workflow = _workflow('tests.yml')


@then('its ts and python jobs run unless the run is cancelled')
def tests_aggregates_never_skipped(context):
    for name in ('ts', 'python'):
        assert context.workflow['jobs'][name]['if'] == '${{ !cancelled() }}', f"{name}: a skipped check passes a required check"


@then('they pass only when every test job passed or an earlier green run on the same code tree was reused')
def tests_aggregates_pass_on_green_or_reuse(context):
    import os
    for name in ('ts', 'python'):
        step = context.workflow['jobs'][name]['steps'][0]
        script = step['run']
        def outcome(reuse, reused, results):
            env = {**os.environ, 'REUSE': reuse, 'REUSED': reused, 'RESULTS': results}
            return subprocess.run(['bash', '-ec', script], env=env, capture_output=True).returncode
        assert outcome('success', 'true', 'success skipped skipped') == 0
        assert outcome('success', 'false', 'success success success') == 0
        assert outcome('success', 'false', 'success failure success') != 0
        assert outcome('failure', '', 'failure skipped skipped') != 0
