/**
 * A fast MCP client check against the local server (`npm run mcp:dev`): the discovery documents, the OAuth gate, then initialize, tools/list
 * (exactly `papyrus` and `papyrus_write`) and a `help` call, with a connected agent's access token minted by the stand-in without a browser.
 */
import assert from "node:assert/strict";
import { request } from "node:https";
import fs from "node:fs";
import path from "node:path";

const origin = process.env.PAPYRUS_MCP_DEV_ORIGIN ?? "https://localhost:3001";
const standIn = process.env.PAPYRUS_MCP_DEV_STANDIN ?? "http://127.0.0.1:4599";
const ca = fs.readFileSync(path.join(process.cwd(), ".mcp-dev", "localhost.pem"));

type Reply = { status: number; headers: Record<string, string | string[] | undefined>; body: string };
const send = (method: string, url: string, headers: Record<string, string> = {}, body?: unknown) => new Promise<Reply>((resolve, reject) => {
  const payload = body === undefined ? undefined : JSON.stringify(body);
  const req = request(url, { method, ca, headers: { ...headers, ...(payload ? { "Content-Type": "application/json", "Content-Length": String(Buffer.byteLength(payload)) } : {}) } }, (res) => {
    let text = ""; res.on("data", (chunk) => (text += chunk)); res.on("end", () => resolve({ status: res.statusCode ?? 0, headers: res.headers, body: text }));
  });
  req.on("error", reject); if (payload) req.write(payload); req.end();
});

async function main() {
  const endpoint = `${origin}/api/mcp`;
  // Discovery: the protected-resource and authorization-server documents name this origin, and a call with no token is asked to sign in.
  const resource = JSON.parse((await send("GET", `${origin}/.well-known/oauth-protected-resource/api/mcp`)).body);
  assert.equal(resource.resource, endpoint);
  const metadata = JSON.parse((await send("GET", `${origin}/api/mcp/oauth/resource`)).body);
  assert.deepEqual(metadata.authorization_servers, [origin]);
  const unauthenticated = await send("POST", endpoint, { Accept: "application/json, text/event-stream" }, { jsonrpc: "2.0", id: 0, method: "ping" });
  assert.equal(unauthenticated.status, 401);
  assert.match(String(unauthenticated.headers["www-authenticate"]), /resource_metadata=/);

  // Starting a connection: the grant stand-in records the request and the browser is sent to the consent page with its cookie; with no newsroom
  // sign-in on this machine the page asks to sign in (the Cognito hosted UI itself is not reachable from here).
  const params = new URLSearchParams({ response_type: "code", client_id: "mcp-dev", redirect_uri: "http://127.0.0.1:8976/callback", resource: endpoint,
    code_challenge_method: "S256", code_challenge: "A".repeat(43), state: "check" });
  const started = await send("GET", `${origin}/api/mcp/oauth/authorize?${params}`);
  assert.equal(started.status, 303, started.body);
  assert.equal(started.headers.location, `${origin}/mcp/authorize`);
  const cookie = String(([] as string[]).concat(started.headers["set-cookie"] ?? [])[0] ?? "").split(";")[0];
  assert.match(cookie, /^__Host-papyrus-mcp-consent=/);
  const consent = await send("GET", `${origin}/mcp/authorize`, { Cookie: cookie });
  assert.match(consent.body, /Sign in to continue/);

  // A connected agent's token, minted through the deployed grant code with memory in place of DynamoDB.
  const minted = await (await fetch(`${standIn}/dev/token`, { method: "POST" })).json() as { access_token: string };
  const headers = { Authorization: `Bearer ${minted.access_token}`, Accept: "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18" };
  const rpc = async (id: number, method: string, params: Record<string, unknown> = {}) => { const reply = await send("POST", endpoint, headers, { jsonrpc: "2.0", id, method, params }); assert.equal(reply.status, 200, `${method}: ${reply.body}`); return JSON.parse(reply.body); };

  const initialized = await rpc(1, "initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "mcp-local-check", version: "1" } });
  assert.equal(initialized.result.serverInfo.name, "papyrus");
  const listed = await rpc(2, "tools/list");
  assert.ok(listed.result, JSON.stringify(listed));
  assert.deepEqual(listed.result.tools.map((tool: { name: string }) => tool.name).sort(), ["papyrus", "papyrus_write"]);
  const help = await rpc(3, "tools/call", { name: "papyrus", arguments: { command: "help" } });
  assert.ok(!help.result.isError, JSON.stringify(help.result));
  assert.match(help.result.content[0].text, /help/i);
  console.log(`ok: ${endpoint} initialize, tools/list [papyrus, papyrus_write], papyrus help`);
}
main().catch((error) => { console.error(error); process.exit(1); });
