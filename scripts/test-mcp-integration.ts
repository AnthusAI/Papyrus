import assert from 'node:assert/strict';
import { createSiteMcpHandler } from '../lib/mcp/server';
import type { McpPrincipal } from '../lib/mcp/oauth-runtime';

const staff = { kind: 'staff', subject: 'staff-1', accessToken: 'private-token', idToken: 'private-id-token' } as McpPrincipal;
const reader: McpPrincipal = { kind: 'reader', siteSubject: 'ss1_' + 'a'.repeat(43) };
const requests: Array<Record<string, unknown>> = [];
const config = { oauth: { origin: 'https://example.test', functionArn: 'arn:aws:lambda:us-east-1:123456789012:function:oauth' }, domain: { functionArn: 'arn:aws:lambda:us-east-1:123456789012:function:tools', appsEnabled: true, allowedOrigins: ['https://client.example'], previewDomains: ['https://news.example', 'https://bucket.s3.us-east-1.amazonaws.com'] } };
const handler = createSiteMcpHandler({ ...config,
  verify: async request => { assert.deepEqual(request, { operation: 'verify', token: 'staff', resource: 'https://example.test/api/mcp' }); return { principal: staff }; },
  invoke: async (_arn, request) => { requests.push(request); return request.operation === 'list' ? { tools: [{ name: 'papyrus', inputSchema: { type: 'object' } }, { name: 'papyrus_write', inputSchema: { type: 'object' } }] } : { content: [{ type: 'text', text: 'Seeded story' }], structuredContent: { ok: true, result: { story: { title: 'Seeded story' } } }, _meta: { papyrus: { view: 'story', availableCommands: ['stories show', 'stories procedure show'] } } }; },
});
const post = (h: typeof handler, method: string, params = {}, token = 'staff', extra: Record<string, string> = {}) => h(new Request('https://example.test/api/mcp', { method: 'POST', headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json', accept: 'application/json, text/event-stream', ...extra }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) }));
async function main() {
  const list = await (await post(handler, 'tools/list')).json();
  assert.deepEqual(list.result.tools.map((tool: { name: string }) => tool.name), ['papyrus', 'papyrus_write']);
  assert.equal(list.result.tools[0]._meta.ui.resourceUri, 'ui://papyrus/app'); assert.equal(list.result.tools[1]._meta, undefined);
  const call = await (await post(handler, 'tools/call', { name: 'papyrus', arguments: { argv: ['stories', 'show', '1'] } })).json();
  assert.equal(call.result.content[0].text, 'Seeded story'); assert.equal(call.result.structuredContent.result.story.title, 'Seeded story');
  assert.deepEqual(call.result._meta.papyrus, { view: 'story', availableCommands: ['stories show', 'stories procedure show'] });
  assert.ok(!JSON.stringify(call).includes('private-token')); assert.ok(!JSON.stringify(call).includes('private-id-token'));
  assert.deepEqual(requests.find(x => x.operation === 'call')?.principal, { kind: 'staff', subject: 'staff-1', idToken: 'private-id-token' });
  assert.deepEqual(requests.find(x => x.operation === 'call')?.arguments, { argv: ['stories', 'show', '1'] });
  assert.equal(requests.filter(x => x.operation === 'list').length, 2); // one for discovery, one before the call; none after it
  let discoveryCount = 0;
  const write = createSiteMcpHandler({ ...config, verify: async () => ({ principal: staff }), invoke: async (_arn, request) => {
    if (request.operation === 'list') { if (++discoveryCount > 1) throw Error('discovery offline'); return { tools: [{ name: 'papyrus_write', inputSchema: { type: 'object' } }] }; }
    return { content: [{ type: 'text', text: 'Saved' }] };
  } });
  assert.equal((await (await post(write, 'tools/call', { name: 'papyrus_write', arguments: { argv: ['stories', 'save-revision', 's1'] } })).json()).result.content[0].text, 'Saved');
  assert.equal(discoveryCount, 1);
  const annotated = createSiteMcpHandler({ ...config, verify: async () => ({ principal: staff }), invoke: async () => ({ tools: [{ name: 'papyrus', inputSchema: { type: 'object' }, annotations: { readOnlyHint: true, destructiveHint: false } }] }) });
  const listed = (await (await post(annotated, 'tools/list')).json()).result.tools.find((tool: { name: string }) => tool.name === 'papyrus');
  assert.equal(listed.annotations.readOnlyHint, true); assert.equal(listed.annotations.destructiveHint, false);
  const noApps = createSiteMcpHandler({ ...config, domain: { ...config.domain, appsEnabled: false }, verify: async () => ({ principal: staff }), invoke: async (_arn, request) => request.operation === 'list' ? { tools: [{ name: 'papyrus', inputSchema: { type: 'object' } }] } : { content: [{ type: 'text', text: 'Seeded story' }], structuredContent: { ok: true, result: { story: { title: 'Seeded story' } } }, _meta: { papyrus: { view: 'story', availableCommands: ['stories show'] } } } });
  assert.ok((await (await post(noApps, 'resources/list')).json()).error);
  assert.equal((await (await post(noApps, 'tools/list')).json()).result.tools[0]._meta, undefined);
  const plain = (await (await post(noApps, 'tools/call', { name: 'papyrus', arguments: { argv: ['stories', 'show', '1'] } })).json()).result;
  assert.equal(plain._meta, undefined); assert.equal(plain.structuredContent.result.story.title, 'Seeded story'); assert.ok(!JSON.stringify(plain).includes('view'));
  const preflight = await handler(new Request('https://example.test/api/mcp', { method: 'OPTIONS', headers: { origin: 'https://client.example' } }));
  assert.equal(preflight.status, 204); assert.equal(preflight.headers.get('access-control-allow-origin'), 'https://client.example');
  assert.match(String(preflight.headers.get("Access-Control-Allow-Headers")), /X-Papyrus-Provenance/i);
  const actor = {actorKind: "agent", executionMode: "autonomous", agentVendor: "Fixture", agentProduct: "Host", modelName: "Model", modelVersionStatus: "unavailable"};
  await post(handler, "tools/call", {name:"papyrus", arguments:{command:"sites list"}}, "staff", {"X-Papyrus-Provenance": JSON.stringify(actor)});
  const domain = requests.at(-1)!;
  assert.deepEqual(domain.arguments, {command:"sites list", provenance:actor});
  assert.deepEqual(domain.principal, {kind:"staff", subject:"staff-1", idToken:"private-id-token"});
  const denied = await handler(new Request('https://example.test/api/mcp', { method: 'OPTIONS', headers: { origin: 'https://other.example' } })); assert.equal(denied.status, 403);
  const resources = await (await post(handler, 'resources/read', { uri: 'ui://papyrus/app' })).json(); assert.match(resources.result.contents[0].mimeType, /mcp-app/); assert.equal(resources.result.contents[0]._meta.ui.preferredDisplayMode, undefined); assert.deepEqual(resources.result.contents[0]._meta.ui.csp, { connectDomains: [], resourceDomains: ['https://news.example', 'https://bucket.s3.us-east-1.amazonaws.com'] });
  assert.ok((await (await post(handler, 'resources/read', { uri: 'ui://papyrus/card' })).json()).error);
  const readerHandler = createSiteMcpHandler({ ...config, verify: async () => ({ principal: reader }), invoke: async (_arn, request) => { assert.deepEqual(request.principal, reader); return { tools: [{ name: 'reader_submit', inputSchema: { type: 'object' } }] }; } });
  assert.equal((await (await post(readerHandler, 'tools/list')).json()).result.tools[0].name, 'reader_submit');
  assert.ok((await (await post(readerHandler, 'tools/call', { name: 'papyrus' })).json()).error);
  const missing = createSiteMcpHandler({ ...config, domain: null }); assert.equal((await post(missing, 'tools/list')).status, 404);
  const invalid = createSiteMcpHandler({ ...config, verify: async () => ({ principal: null }) }); const challenge = await post(invalid, 'tools/list'); assert.equal(challenge.status, 401); assert.match(challenge.headers.get('www-authenticate')!, /\/api\/mcp\/oauth\/resource/);
  const unavailable = createSiteMcpHandler({ ...config, verify: async () => { throw Error('unavailable'); } }); assert.equal((await post(unavailable, 'tools/list')).status, 503);
}
main().catch(error => { console.error(error); process.exitCode = 1; });
