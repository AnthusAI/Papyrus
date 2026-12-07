import assert from "node:assert/strict";
import { createOAuthHttp } from "../lib/mcp/oauth-http";
import { oauthRoute } from "../lib/mcp/oauth-site";

const JWT = ["eyJhbGciOiJSUzI1NiJ9", "eyJzdWIiOiJzZWNyZXQtc3ViamVjdCJ9", "c2lnbmF0dXJlLXZhbHVl"].join(".");
const callback = "https://chat.example/callback";
const params = new URLSearchParams({ response_type: "code", client_id: "chat", redirect_uri: callback, resource: "https://example.test/api/mcp", code_challenge_method: "S256", code_challenge: "A".repeat(43), state: "state-value" });

async function capture(run: () => Promise<Response>) {
  const lines: string[] = [], original = console.error;
  console.error = (...args: unknown[]) => { lines.push(args.map(String).join(" ")); };
  try { return { response: await run(), lines }; } finally { console.error = original; }
}
function expectLine(lines: string[], step: string, kind: string | undefined, name: string, message: RegExp) {
  assert.equal(lines.length, 1, `one line for ${step}`);
  const line = JSON.parse(lines[0]);
  assert.equal(line.event, "papyrus_mcp_oauth_unavailable"); assert.equal(line.step, step); assert.equal(line.kind, kind); assert.equal(line.errorName, name); assert.match(line.message, message);
  assert.ok(line.message.length <= 300);
  for (const secret of [JWT, "eyJhbGci", "csrf-secret", "code-secret", "verifier-secret", "refresh-secret", "state-value", "cookie"]) assert.ok(!lines[0].includes(secret), `line must not contain ${secret}`);
}

async function consent(options: { identity: () => Promise<never>; invoke: () => Promise<Record<string, unknown>> }, kind: "staff" | "reader") {
  const app = createOAuthHttp({ origin: "https://example.test", clients: { chat: [callback] }, secret: "x".repeat(32), invoke: options.invoke, identity: options.identity });
  const start = await app.authorize(new Request(`https://example.test/api/mcp/oauth/authorize?${params}`));
  const cookie = start.headers.get("set-cookie")!.split(";")[0];
  const page = await (await app.consent(new Request("https://example.test/mcp/authorize", { headers: { cookie } }))).text();
  const csrf = page.match(/name="csrf" value="([^"]+)"/)![1];
  return { app, post: (decision = "allow") => app.consent(new Request("https://example.test/mcp/authorize", { method: "POST", headers: { cookie, origin: "https://example.test", "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ csrf, decision, identity: kind }) })) };
}
const never = async (): Promise<never> => { throw new Error("unused"); };

async function main() {
  // identity step: a verifier-style error keeps its name, a generic error is told apart by message
  class JwtExpiredError extends Error { name = "JwtExpiredError"; }
  let ctx = await consent({ identity: async () => { throw new JwtExpiredError(`Token expired ${JWT}`); }, invoke: never }, "staff");
  let out = await capture(() => ctx.post());
  assert.equal(out.response.status, 503); assert.deepEqual(await out.response.json(), { error: "temporarily_unavailable" });
  expectLine(out.lines, "identity", "staff", "JwtExpiredError", /Token expired \[jwt\]/);
  ctx = await consent({ identity: async () => { throw new Error("Tokens are not from one login"); }, invoke: never }, "staff");
  out = await capture(() => ctx.post()); expectLine(out.lines, "identity", "staff", "Error", /^Tokens are not from one login$/);
  ctx = await consent({ identity: async () => { throw new Error("Staff identity configuration unavailable"); }, invoke: never }, "staff");
  out = await capture(() => ctx.post()); expectLine(out.lines, "identity", "staff", "Error", /configuration unavailable/);
  // very long messages are truncated
  ctx = await consent({ identity: async () => { throw new Error("x".repeat(5000)); }, invoke: never }, "reader");
  out = await capture(() => ctx.post()); expectLine(out.lines, "identity", "reader", "Error", /^x+$/);

  // issue step
  const signedIn = { principal: { kind: "reader", siteSubject: "ss1_test" }, upstream_expiry: 2000000000 };
  const withIdentity = async () => signedIn as never;
  ctx = await consent({ identity: withIdentity, invoke: async () => { throw new Error(`Lambda failed: ${JWT}`); } }, "reader");
  out = await capture(() => ctx.post()); assert.equal(out.response.status, 503);
  expectLine(out.lines, "issue", "reader", "Error", /Lambda failed/);

  // token and revoke steps
  const tokenApp = createOAuthHttp({ origin: "https://example.test", clients: { chat: [callback] }, secret: "x".repeat(32), invoke: async () => { throw new Error("grant store down"); }, identity: async () => null });
  const tokenBody = (extra: Record<string, string>) => new Request("https://example.test/api/mcp/oauth/token", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ client_id: "chat", resource: "https://example.test/api/mcp", ...extra }) });
  out = await capture(() => tokenApp.token(tokenBody({ grant_type: "authorization_code", redirect_uri: callback, code_verifier: "A".repeat(43), code: "code-secret" })));
  assert.equal(out.response.status, 503); expectLine(out.lines, "exchange", undefined, "Error", /grant store down/);
  out = await capture(() => tokenApp.token(tokenBody({ grant_type: "refresh_token", refresh_token: "refresh-secret" })));
  assert.equal(out.response.status, 503); expectLine(out.lines, "refresh", undefined, "Error", /grant store down/);
  out = await capture(() => tokenApp.revoke(new Request("https://example.test/api/mcp/oauth/revoke", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ client_id: "chat", token: "refresh-secret" }) })));
  assert.equal(out.response.status, 503); expectLine(out.lines, "revoke", undefined, "Error", /grant store down/);

  // route catch
  const dependencies = { config: () => ({ origin: "https://example.test", functionArn: "test" }), clients: () => ({ chat: [callback] }), service: async () => { throw new Error("secret unavailable"); } };
  out = await capture(() => oauthRoute("consent", new Request("https://example.test/mcp/authorize"), dependencies));
  assert.equal(out.response.status, 503); expectLine(out.lines, "route:consent", undefined, "Error", /secret unavailable/);
  out = await capture(() => oauthRoute("token", new Request("https://example.test/api/mcp/oauth/token"), dependencies));
  assert.equal(out.response.status, 503); expectLine(out.lines, "route:token", undefined, "Error", /secret unavailable/);

  // discovery routes return what the resource route returns
  process.env.PAPYRUS_ENABLE_MCP = "true";
  const resource = await import("../app/api/mcp/oauth/resource/route");
  const root = await import("../app/.well-known/oauth-protected-resource/route");
  const inserted = await import("../app/.well-known/oauth-protected-resource/api/mcp/route");
  for (const module of [root, inserted]) assert.equal(module.dynamic, "force-dynamic");
  const get = async (module: { GET: (request: Request) => Promise<Response> }, path: string) => { const r = await module.GET(new Request(`https://example.test${path}`)); return { status: r.status, cache: r.headers.get("cache-control"), body: await r.text() }; };
  const expected = await get(resource, "/api/mcp/oauth/resource");
  assert.ok(expected.status === 200 || expected.status === 404 || expected.status === 503, "resource route returns a defined status");
  assert.equal(expected.cache, "no-store");
  assert.deepEqual(await get(root, "/.well-known/oauth-protected-resource"), expected);
  assert.deepEqual(await get(inserted, "/.well-known/oauth-protected-resource/api/mcp"), expected);
  console.log("MCP OAuth diagnostics and discovery checks passed");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
