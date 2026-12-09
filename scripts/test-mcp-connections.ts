import assert from "node:assert/strict";
import { createConnectionsHttp } from "../lib/mcp/connections";
import { connectionsRoute } from "../lib/mcp/connections-site";
import { mcpConnectionsLinkVisible } from "../lib/mcp/connections-link";
import type { McpOAuthRequest, McpOAuthResult, McpPrincipal } from "../lib/mcp/oauth-runtime";

const origin = "https://example.test", secret = "x".repeat(32), expiry = 2000000000;
const staff: McpPrincipal = { kind: "staff", subject: "staff-1", accessToken: "SECRET-ACCESS", idToken: "SECRET-ID" };
const reader: McpPrincipal = { kind: "reader", siteSubject: "ss1_" + "r".repeat(43) };
const grant = (n: number) => String(n).repeat(43).slice(0, 43);
let sessions: Record<string, McpPrincipal | null> = { staff, reader: null };
let calls: McpOAuthRequest[] = [];
let outcome: McpOAuthResult | Error = { disconnected: true };
const connection = (id: string, state: "active" | "revoked" = "active") => ({ id, client: "Example <Agent>", approved: 1700000000, expires: 1700600000, state });
const invoke = async (request: McpOAuthRequest): Promise<McpOAuthResult> => {
  calls.push(request);
  if (request.operation === "list") return { connections: [connection(grant(1)), connection(grant(2), "revoked")], next: request.kind === "staff" ? "cursor-1" : null };
  if (outcome instanceof Error) throw outcome;
  return outcome;
};
const app = createConnectionsHttp({ origin, secret, invoke, identity: async (_request, kind) => sessions[kind] ? { principal: sessions[kind]!, upstream_expiry: expiry } : null });
const get = (url = `${origin}/mcp/connections`) => app.page(new Request(url, { headers: { cookie: "session=1" } }));
const post = (body: Record<string, string>, headers: Record<string, string> = { origin }) => app.disconnect(new Request(`${origin}/mcp/connections`, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded", ...headers }, body: new URLSearchParams(body) }));
const fields = (html: string, index = 0) => ({ csrf: [...html.matchAll(/name="csrf" value="([^"]+)"/g)][index][1], kind: [...html.matchAll(/name="kind" value="([^"]+)"/g)][index][1], grant: [...html.matchAll(/name="grant" value="([^"]+)"/g)][index][1] });

async function main() {
  // Signed out: nothing is listed and no service call is made.
  sessions = { staff: null, reader: null };
  let response = await get(); assert.equal(response.status, 401); assert.equal(calls.length, 0);
  assert.equal((await post({ csrf: "x", kind: "staff", grant: grant(1) })).status, 401); assert.equal(calls.length, 0);

  // Staff view: display fields only, no token material, owner taken from the session, never from the query.
  sessions = { staff, reader: null };
  response = await get(`${origin}/mcp/connections?kind=reader&subject=ss1_other&staff_cursor=abc`);
  assert.equal(response.status, 200); assert.match(response.headers.get("cache-control")!, /no-store/);
  const html = await response.text();
  assert.match(html, /Staff connections/); assert.doesNotMatch(html, /Reader connections/);
  assert.match(html, /Example &lt;Agent&gt;/); assert.doesNotMatch(html, /SECRET|Example <Agent>/);
  assert.deepEqual(calls.at(-1), { operation: "list", kind: "staff", subject: "staff-1", cursor: "abc" });
  assert.match(html, /staff_cursor=cursor-1/); assert.equal((html.match(/>Disconnect</g) ?? []).length, 1);

  // Both sessions present: separate views.
  sessions = { staff, reader };
  const both = await (await get()).text();
  assert.match(both, /Staff connections/); assert.match(both, /Reader connections/);
  assert.deepEqual(calls.slice(-2).map(c => c.operation === "list" ? c.kind : ""), ["staff", "reader"]);

  // Disconnect: foreign Origin, missing/foreign CSRF, other kind or person all refused before the service is called.
  const before = calls.length;
  const ok = fields(both, 0), readerForm = fields(both, 1);
  assert.equal((await post(ok, { origin: "https://evil.test" })).status, 403);
  assert.equal((await post(ok, {})).status, 403);
  assert.equal((await post({ ...ok, csrf: "bad" })).status, 403);
  assert.equal((await post({ ...ok, csrf: readerForm.csrf })).status, 403, "a CSRF value minted for another person or kind is refused");
  assert.equal((await post({ ...ok, kind: "reader" })).status, 403);
  assert.equal((await app.disconnect(new Request(`${origin}/mcp/connections`, { method: "POST", headers: { origin, "content-type": "text/plain" }, body: "x" }))).status, 400);
  assert.equal(calls.length, before);
  sessions = { staff: { ...staff, subject: "staff-2" } as McpPrincipal, reader: null };
  assert.equal((await post(ok)).status, 403, "a CSRF value minted for a different person is refused");
  sessions = { staff, reader };
  // A stale session (expired upstream) is not a fresh owner session.
  const stale = createConnectionsHttp({ origin, secret, invoke, now: () => expiry + 1, identity: async () => ({ principal: staff, upstream_expiry: expiry }) });
  assert.equal((await stale.page(new Request(`${origin}/mcp/connections`))).status, 401);

  // Success: the owner comes from the session; the submitted value is only the grant identifier.
  outcome = { disconnected: true };
  response = await post(ok);
  assert.equal(response.status, 303); assert.equal(response.headers.get("location"), `${origin}/mcp/connections?result=disconnected`);
  assert.deepEqual(calls.at(-1), { operation: "disconnect", kind: "staff", subject: "staff-1", grant: ok.grant });
  response = await post(ok); assert.equal(response.status, 303, "a repeat is idempotent");

  // Someone else's grant: not found, nothing private is returned.
  outcome = { error: "not_found" };
  response = await post({ ...ok, grant: grant(9) });
  assert.equal(response.status, 404); assert.equal(await response.text(), "");

  // The service is unreachable: the person is told nothing changed.
  outcome = new Error("offline");
  response = await post(ok);
  assert.equal(response.headers.get("location"), `${origin}/mcp/connections?result=unavailable`);
  assert.match(await (await app.page(new Request(`${origin}/mcp/connections?result=unavailable`))).text(), /Nothing was changed/);
  const down = createConnectionsHttp({ origin, secret, identity: async () => ({ principal: staff, upstream_expiry: expiry }), invoke: async () => { throw new Error("offline"); } });
  assert.equal((await down.page(new Request(`${origin}/mcp/connections`))).status, 503);

  // Reader connections are unavailable on a console that does not host the reader session.
  const noReader = createConnectionsHttp({ origin, secret, invoke, readerAvailable: false, identity: async (_r, kind) => ({ principal: kind === "staff" ? staff : reader, upstream_expiry: expiry }) });
  assert.doesNotMatch(await (await noReader.page(new Request(`${origin}/mcp/connections`))).text(), /Reader connections/);

  // Route wiring: unconfigured is 404, unavailable secret is 503, and GET never changes anything.
  assert.equal((await connectionsRoute("page", new Request(`${origin}/mcp/connections`), { config: () => null })).status, 404);
  assert.equal((await connectionsRoute("page", new Request(`${origin}/mcp/connections`), { config: () => ({ origin, functionArn: "arn" }), secret: async () => null })).status, 503);
  assert.equal((await app.page(new Request(`${origin}/mcp/connections`, { method: "POST" }))).status, 405);
  assert.equal((await app.disconnect(new Request(`${origin}/mcp/connections`))).status, 405);

  // The signed-in UI links only where MCP is hosted on this origin.
  assert.equal(mcpConnectionsLinkVisible({ custom: { mcpOAuth: { origin } } }, origin), true);
  assert.equal(mcpConnectionsLinkVisible({ custom: { mcpOAuth: { origin } } }, "https://public.test"), false);
  assert.equal(mcpConnectionsLinkVisible({}, origin), false);
  console.log("MCP connection management checks passed");
}
main().catch(error => { console.error(error); process.exit(1); });
