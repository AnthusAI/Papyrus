"""DKIM records of app-shell sending domains: template-level checks of the records, the stacks and the pipeline roles.

Nothing here calls AWS or DNS. "the release stack list" and "the release roles template" are defined in dmarc_report_steps.py.
"""
import importlib.util
import json
import re
from pathlib import Path

from behave import given, then

REPO_ROOT = Path(__file__).resolve().parents[2]
PIPELINE = REPO_ROOT / 'infra' / 'pipeline'
TEMPLATE = REPO_ROOT / 'infra' / 'email' / 'papyrus-dkim.yaml'
DKIM_STACK = re.compile(r'stack/papyrus-dkim-\*/\*')
RECORDS = ['DkimRecord1', 'DkimRecord2', 'DkimRecord3']

_spec = importlib.util.spec_from_file_location('stack_deploy', PIPELINE / 'stack_deploy.py')
stack_deploy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stack_deploy)


def _template() -> dict:
    return stack_deploy.parse_template(TEMPLATE.read_text())


def _dkim_stack(domain: str) -> dict:
    stacks = json.loads((PIPELINE / 'stacks.json').read_text())['stacks']
    found = [s for s in stacks if s['name'].startswith('papyrus-dkim-') and s['parameters'].get('DomainName') == domain]
    assert len(found) == 1, (domain, [s['name'] for s in stacks])
    return found[0]


def _role_block(name: str) -> str:
    text = (PIPELINE / 'papyrus-stack-pipeline.yaml').read_text()
    start = text.index(f'\n  {name}:\n')
    following = re.search(r'\n  [A-Z][A-Za-z]+:\n', text[start + 1:])
    return text[start:start + 1 + following.start()] if following else text[start:]


@given('the DKIM template')
def dkim_template(context):
    context.template = _template()


@then('it makes exactly three CNAME records, each named by a record-name parameter and pointing at its record-value parameter')
def three_records(context):
    resources = context.template['Resources']
    assert list(resources) == RECORDS, list(resources)
    for n, logical in enumerate(RECORDS, start=1):
        props = resources[logical]['Properties']
        assert props['Type'] == 'CNAME', props
        assert props['Name'] == {'Ref': f'DkimRecord{n}Name'}, props
        assert props['ResourceRecords'] == [{'Ref': f'DkimRecord{n}Value'}], props
        assert props['HostedZoneId'] == {'Ref': 'HostedZoneId'}, props


@then('every record name must look like "<token>._domainkey.<domain>" and every value like "<token>.dkim.amazonses.com"')
def patterns(context):
    good_name = 'abcdefghijklmnopqrstuvwxyz012345._domainkey.mail.example.test'
    good_value = 'abcdefghijklmnopqrstuvwxyz012345.dkim.amazonses.com'
    for n in (1, 2, 3):
        name = re.compile(context.template['Parameters'][f'DkimRecord{n}Name']['AllowedPattern'])
        value = re.compile(context.template['Parameters'][f'DkimRecord{n}Value']['AllowedPattern'])
        assert name.fullmatch(good_name) and not name.fullmatch('mail.example.test'), n
        assert value.fullmatch(good_value) and not value.fullmatch('example.test'), n


@then('there is a DKIM stack for the domain "{first}" and one for the domain "{second}"')
def dkim_stacks(context, first, second):
    context.domains = [first, second]
    for domain in context.domains:
        _dkim_stack(domain)


@then('both use the DKIM template and look up the zone "{zone}"')
def both_use_template(context, zone):
    for domain in context.domains:
        stack = _dkim_stack(domain)
        assert stack['template'] == 'infra/email/papyrus-dkim.yaml', stack
        assert stack['lookups'] == {'HostedZoneId': {'hostedZone': zone}}, stack


@then("each reads all six record names and values from its site's app shell outputs, never from a literal")
def from_outputs(context):
    for domain in context.domains:
        params = _dkim_stack(domain)['parameters']
        sources = set()
        for n in (1, 2, 3):
            for kind in ('Name', 'Value'):
                spec = params[f'DkimRecord{n}{kind}']
                assert isinstance(spec, dict) and spec['fromStackOutput']['output'] == f'EmailDkimRecord{n}{kind}', (domain, spec)
                sources.add(spec['fromStackOutput']['stack'])
        assert len(sources) == 1 and next(iter(sources)).startswith('amplify-app-shell-'), (domain, sources)


@then('the plan role may read the DKIM stacks')
def plan_reads(context):
    assert DKIM_STACK.search(_role_block('PlanRole')), 'PlanRole'


@then('the deploy role may drive the DKIM stacks only through the service role')
def deploy_drives(context):
    block = _role_block('DeployRole')
    assert len(DKIM_STACK.findall(block)) == 2, 'named once for driving a change set and once for creating it'
    creating = block[block.index('CreateChangeSetsOnlyThroughTheServiceRole'):]
    assert DKIM_STACK.search(creating) and 'cloudformation:RoleArn' in creating[:creating.index('HandOverTheServiceRoleToCloudFormationOnly')]
