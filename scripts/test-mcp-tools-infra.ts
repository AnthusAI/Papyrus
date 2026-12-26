import assert from 'node:assert/strict';
import { App, Stack } from 'aws-cdk-lib';
import { Template, Match } from 'aws-cdk-lib/assertions';
import { Code, Function as LambdaFunction, Runtime } from 'aws-cdk-lib/aws-lambda';
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { addMcpTools, BUNDLED_SITE_SETTINGS, mcpBrowserOptions, mcpSiteSettingsFiles, mcpToolsOutput, readerPublication } from '../amplify/mcp-tools/resource';
import { copySiteFiles } from '../amplify/functions/shared/python-bundle';
const app = new App(); const stack = new Stack(app, 'Test', { env: { account: '123456789012', region: 'us-east-1' } });
const reader = new LambdaFunction(stack, 'Reader', { runtime: Runtime.PYTHON_3_12, handler: 'index.handler', code: Code.fromInline('def handler(event, context): pass') });
addMcpTools(stack, { origin: 'https://cms.example', invokerRoleArn: 'arn:aws:iam::123456789012:role/site-compute' }, { endpoint: 'https://graphql.example/graphql', tenant: '', publication: readerPublication('https://public.example'), reader, referenceSingleTenant: true }, Code.fromInline('def handler(event, context): pass'));
const template = Template.fromStack(stack);
template.hasResourceProperties('AWS::Lambda::Function', { Handler: 'handler.handler', Environment: { Variables: { PAPYRUS_GRAPHQL_ENDPOINT: 'https://graphql.example/graphql', PAPYRUS_MCP_STORY_DRAFT_ENABLED: 'true', PAPYRUS_PUBLICATION_ID: 'public.example', PAPYRUS_READER_STEERING_FUNCTION: Match.anyValue(), PAPYRUS_MCP_REFERENCE_SINGLE_TENANT: 'true' } } });
template.hasResourceProperties('AWS::Lambda::Permission', { Action: 'lambda:InvokeFunction', Principal: 'arn:aws:iam::123456789012:role/site-compute' });
template.hasResourceProperties('AWS::IAM::Policy', { PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({ Action: 'lambda:InvokeFunction', Resource: Match.anyValue() })]) } });
assert.equal(readerPublication(undefined), ''); assert.equal(readerPublication('https://example.test/path'), ''); assert.equal(readerPublication('http://example.test'), '');

assert.deepEqual(mcpBrowserOptions({}), { appsEnabled: false, allowedOrigins: [] });
// The draft preview's places to load from travel in the deployment output, never in a function's environment (the tools function holds no site files and reaches the projector through the site).
assert.deepEqual(mcpToolsOutput({ functionArn: 'arn' }, {}, undefined, ['https://news.example', 'https://bucket.s3.us-east-1.amazonaws.com']).previewDomains, ['https://news.example', 'https://bucket.s3.us-east-1.amazonaws.com']);
assert.equal('previewDomains' in mcpToolsOutput({ functionArn: 'arn' }, {}), false);
assert.deepEqual(mcpBrowserOptions({ PAPYRUS_MCP_APPS: 'true', PAPYRUS_MCP_ALLOWED_ORIGINS: 'https://one.example,https://two.example' }).allowedOrigins, ['https://one.example', 'https://two.example']);
for (const bad of ['*', 'http://one.example', 'https://one.example/path']) assert.throws(() => mcpBrowserOptions({ PAPYRUS_MCP_ALLOWED_ORIGINS: bad }));

// A tenant-scoped backend decides References only when it declares one publication; the decision's guard gets the table and only the transactional actions.
import { Table, AttributeType } from 'aws-cdk-lib/aws-dynamodb';
import { wireMcpReferenceDecisionTable } from '../amplify/mcp-tools/reference-availability';
const toolsEnvironment = (options: { tenant: string; singlePublication?: boolean; storyPublishRequests?: boolean }) => {
  const scoped = new Stack(new App(), 'Scoped', { env: { account: '123456789012', region: 'us-east-1' } });
  addMcpTools(scoped, { origin: 'https://cms.example', invokerRoleArn: 'arn:aws:iam::123456789012:role/site-compute' }, { endpoint: 'https://graphql.example/graphql', publication: '', referenceSingleTenant: true, ...options }, Code.fromInline('def handler(event, context): pass'));
  const functions = Object.values(Template.fromStack(scoped).findResources('AWS::Lambda::Function')) as Array<{ Properties: { Environment: { Variables: Record<string, string> } } }>;
  return functions[0].Properties.Environment.Variables;
};
const declared = toolsEnvironment({ tenant: 'tenant-one', singlePublication: true });
assert.equal(declared.PAPYRUS_MCP_REFERENCE_SINGLE_TENANT, 'true');
assert.equal(declared.PAPYRUS_SINGLE_PUBLICATION_BACKEND, 'true');
assert.equal(toolsEnvironment({ tenant: 'tenant-one' }).PAPYRUS_MCP_REFERENCE_SINGLE_TENANT, undefined, 'a tenant-scoped backend that does not declare one publication offers no Reference decision');
assert.equal(toolsEnvironment({ tenant: '' }).PAPYRUS_SINGLE_PUBLICATION_BACKEND, undefined);
// A publish request is offered on a tenant backend only where it declares one publication.
assert.equal(toolsEnvironment({ tenant: 'tenant-one', singlePublication: true, storyPublishRequests: true }).PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED, 'true');
assert.equal(toolsEnvironment({ tenant: 'tenant-one', storyPublishRequests: true }).PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED, undefined);
assert.equal(toolsEnvironment({ tenant: '', storyPublishRequests: true }).PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED, 'true');
const guardStack = new Stack(new App(), 'Guard', { env: { account: '123456789012', region: 'us-east-1' } });
const referenceTable = new Table(guardStack, 'Reference', { partitionKey: { name: 'id', type: AttributeType.STRING } });
const guarded = new LambdaFunction(guardStack, 'Guarded', { runtime: Runtime.NODEJS_20_X, handler: 'index.handler', code: Code.fromInline('exports.handler = async () => {}') });
wireMcpReferenceDecisionTable(guarded, { Reference: referenceTable });
const guardTemplate = Template.fromStack(guardStack);
guardTemplate.hasResourceProperties('AWS::Lambda::Function', { Environment: { Variables: { PAPYRUS_REFERENCE_TABLE: Match.anyValue() } } });
guardTemplate.hasResourceProperties('AWS::IAM::Policy', { PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({
  Action: ['dynamodb:UpdateItem', 'dynamodb:ConditionCheckItem'], Condition: { 'ForAnyValue:StringEquals': { 'dynamodb:EnclosingOperation': ['TransactWriteItems'] } },
})]) } });
assert.throws(() => wireMcpReferenceDecisionTable(guarded, {}), /Reference table/);

// The papyrus tools have no switch: every site with MCP carries the names --site may use when they are given, and never the removed unified-tools variable.
const siteEnvironment = (withNames: boolean) => {
  const stack = new Stack(new App(), 'Names', { env: { account: '123456789012', region: 'us-east-1' } });
  addMcpTools(stack, { origin: 'https://cms.example', invokerRoleArn: 'arn:aws:iam::123456789012:role/site-compute' }, { endpoint: 'https://graphql.example/graphql', tenant: '', publication: withNames ? readerPublication('https://public.example') : '', ...(withNames ? { siteId: 'public-site', publicationName: 'Public Times' } : {}) }, Code.fromInline('def handler(event, context): pass'));
  const functions = Object.values(Template.fromStack(stack).findResources('AWS::Lambda::Function')) as Array<{ Properties: { Environment: { Variables: Record<string, string> } } }>;
  return functions[0].Properties.Environment.Variables;
};
assert.equal(Object.keys(siteEnvironment(true)).some(name => name.includes('UNIFIED')), false);
assert.equal(siteEnvironment(true).PAPYRUS_SITE_HOST, 'public.example');
assert.equal(siteEnvironment(true).PAPYRUS_SITE_ID, 'public-site');
assert.equal(siteEnvironment(true).PAPYRUS_PUBLICATION_NAME, 'Public Times');
assert.equal(siteEnvironment(false).PAPYRUS_SITE_HOST, undefined);
assert.equal(siteEnvironment(false).PAPYRUS_PUBLICATION_NAME, undefined);

// The papyrus system reads (PPY-7f1d9e): the narrow read grants and their environment are wired whenever the site gives its system reads.
const systemReads = {
  cmsAppId: 'cms1', cmsBranch: 'main', stagingEnabled: false, tenant: 'news', siteBucketName: 'site-bucket', siteBucketArn: 'arn:aws:s3:::site-bucket',
  siteConfig: { publication: 'news.example', tenant: 'news', tenancyMode: 'dedicated', cmsAppId: 'cms1', branch: 'main', papyrusVersion: '1.0.0', mcp: { referenceDecisions: false, storyDrafts: true, storyPublishRequests: false } },
};
const systemStack = (withReads: boolean) => {
  const stack = new Stack(new App(), `System${withReads}`, { env: { account: '123456789012', region: 'us-east-1' } });
  addMcpTools(stack, { origin: 'https://cms.example', invokerRoleArn: 'arn:aws:iam::123456789012:role/site-compute' }, { endpoint: 'https://graphql.example/graphql', tenant: 'news', publication: '', ...(withReads ? { systemReads } : {}) }, Code.fromInline('def handler(event, context): pass'));
  return Template.fromStack(stack);
};
const toolsVariables = (template: Template) => (Object.values(template.findResources('AWS::Lambda::Function'))[0] as { Properties: { Environment: { Variables: Record<string, string> } } }).Properties.Environment.Variables;
const policyActions = (template: Template) => Object.values(template.findResources('AWS::IAM::Policy')).flatMap((policy: any) => policy.Properties.PolicyDocument.Statement.flatMap((statement: any) => [statement.Action].flat()));
const on = systemStack(true);
assert.equal(toolsVariables(on).PAPYRUS_CMS_AMPLIFY_APP_ID, 'cms1');
assert.equal(toolsVariables(on).PAPYRUS_SITE_BUCKET, 'site-bucket');
assert.equal('unifiedTools' in JSON.parse(toolsVariables(on).PAPYRUS_SITE_CONFIG).mcp, false);
assert.ok(policyActions(on).includes('amplify:ListJobs') && policyActions(on).includes('dynamodb:GetItem') && policyActions(on).includes('s3:GetObject'));
const off = systemStack(false);
assert.equal(toolsVariables(off).PAPYRUS_CMS_AMPLIFY_APP_ID, undefined);
assert.equal(toolsVariables(off).PAPYRUS_SITE_CONFIG, undefined);
assert.equal(policyActions(off).some((action: string) => ['amplify:ListJobs', 'dynamodb:GetItem', 's3:GetObject', 'ssm:GetParameter'].includes(action)), false);

// The hosted tools function never writes storage (PPY-c0f89e): putting a picture on a Story runs in the image function, which holds the one grant.
import { toolsFunctionStorage } from './picture-storage-grants';
assert.equal(toolsFunctionStorage().some((statement) => statement.actions.some((action) => /^s3:(Put|Delete|Abort|\*)/.test(action))), false, 'the hosted tools function holds no storage write');

// The draft preview needs nothing more in the tools function: no projector settings and no function of the page publisher (the site draws it through storyCommand).
assert.equal(toolsVariables(off).PAPYRUS_CONSOLE_URL, 'https://cms.example/newsroom', 'the console address an answer gives a Story');
assert.equal(Object.keys(toolsVariables(off)).some(name => /PROJECTOR|STATIC_DIR|CONTENT_ACTIONS/.test(name)), false);
assert.equal(Object.keys(toolsVariables(on)).some(name => /PROJECTOR|STATIC_DIR|CONTENT_ACTIONS/.test(name)), false);

// The site's own settings reach the tools function as a file of its bundle (PPY-4b669e): the story checks read them there, as the CLI reads web/projection.json. Never an environment variable.
const siteCheckout = mkdtempSync(join(tmpdir(), 'mcp-site-'));
mkdirSync(join(siteCheckout, 'web'));
assert.equal(mcpSiteSettingsFiles(undefined, siteCheckout), undefined, 'a site with no static directory (a shared stack) bundles nothing');
assert.equal(mcpSiteSettingsFiles('web', siteCheckout), undefined, 'a static directory with no projection.json bundles nothing');
writeFileSync(join(siteCheckout, 'web', 'projection.json'), '{"site":{"name":"Example"},"urls":{"storyAddress":"id"}}');
const settingsFiles = mcpSiteSettingsFiles('web', siteCheckout);
assert.deepEqual(settingsFiles, [{ from: join('web', 'projection.json'), to: 'site_static/projection.json' }]);
assert.equal(BUNDLED_SITE_SETTINGS, 'site_static/projection.json', 'the path papyrus_content/site_settings.py looks in beside the package');
const bundleOut = mkdtempSync(join(tmpdir(), 'mcp-bundle-'));
const previousDirectory = process.cwd();
process.chdir(siteCheckout);
try { copySiteFiles(bundleOut, settingsFiles); } finally { process.chdir(previousDirectory); }
assert.equal(JSON.parse(readFileSync(join(bundleOut, 'site_static', 'projection.json'), 'utf8')).urls.storyAddress, 'id');
const withSettings = new Stack(new App(), 'WithSettings', { env: { account: '123456789012', region: 'us-east-1' } });
addMcpTools(withSettings, { origin: 'https://cms.example', invokerRoleArn: 'arn:aws:iam::123456789012:role/site-compute' }, { endpoint: 'https://graphql.example/graphql', tenant: '', publication: '', siteFiles: settingsFiles }, Code.fromInline('def handler(event, context): pass'));
const settingsVariables = (Object.values(Template.fromStack(withSettings).findResources('AWS::Lambda::Function')) as Array<{ Properties: { Environment: { Variables: Record<string, string> } } }>)[0].Properties.Environment.Variables;
assert.equal(Object.keys(settingsVariables).some(name => /PROJECTION|SITE_URLS|SETTINGS_JSON/.test(name)), false, 'the settings are in the bundle, not the 4 KB environment');

// Checking a procedure file over the connector: the tools function's role may invoke the runner's `check` alias, and nothing else of the runner in any spelling.
import { allowProcedureChecking } from '../amplify/mcp-tools/procedure-check';
type PolicyLine = { Sid?: string; Effect: string; Action: string | string[]; Resource: unknown };
const toolsStack = (checksProcedures: boolean) => {
  const stack = new Stack(new App(), 'Checking', { env: { account: '123456789012', region: 'us-east-1' } });
  const tools = addMcpTools(stack, { origin: 'https://cms.example', invokerRoleArn: 'arn:aws:iam::123456789012:role/site-compute' }, { endpoint: 'https://graphql.example/graphql', tenant: '', publication: '' });
  if (checksProcedures) allowProcedureChecking(tools.fn);
  return Template.fromStack(stack);
};
const linesOfEveryPolicy = (template: Template) => Object.values(template.findResources('AWS::IAM::Policy')).flatMap((policy: any) => policy.Properties.PolicyDocument.Statement as PolicyLine[]);
const linesWithoutChecking = linesOfEveryPolicy(toolsStack(false)).map((line) => JSON.stringify(line));
const checkingTemplate = toolsStack(true);
assert.deepEqual(linesOfEveryPolicy(checkingTemplate).filter((line) => !linesWithoutChecking.includes(JSON.stringify(line))), [{
  Sid: 'CheckProcedureSource', Effect: 'Allow', Action: 'lambda:InvokeFunction',
  Resource: { 'Fn::Join': ['', ['arn:', { Ref: 'AWS::Partition' }, ':lambda:us-east-1:123456789012:function:papyrus-procedure-runner:check']] },
}], 'the only right added is to invoke the check alias');
assert.equal(linesWithoutChecking.some((line) => line.includes('papyrus-procedure-runner')), false);
checkingTemplate.hasResourceProperties('AWS::Lambda::Function', { Environment: { Variables: { PAPYRUS_PROCEDURE_CHECKER_FUNCTION: 'papyrus-procedure-runner:check' } } });
assert.match(readFileSync('amplify/site-backend.ts', 'utf8'), /if \(mcpTools && agentsEnabled && tenancyMode !== "shared"\) allowProcedureChecking\(mcpTools\.fn\);/);
