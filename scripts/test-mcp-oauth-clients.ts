import assert from "node:assert/strict";
import http from "node:http";
import type { AddressInfo } from "node:net";
import { createClientMetadataResolver } from "../lib/mcp/oauth-client-metadata";
import { oauthRoute } from "../lib/mcp/oauth-site";
import { createOAuthHttp } from "../lib/mcp/oauth-http";
import type { MetadataTransport } from "../lib/mcp/oauth-metadata-fetch";
import { fakeGrantService } from "./mcp-oauth-fake-service";

const origin = "https://example.test";
const resource = `${origin}/api/mcp`;
const host = "app.example.test";
const idOf = (path: string) => `https://${host}${path}`;
const goodRedirect = "https://app.example.test/callback";
const readerIdentity = { principal: { kind: "reader" as const, siteSubject: `ss1_${"A".repeat(43)}` }, upstream_expiry: 2000000000, display: "signed-in reader" };

type Served = { status?: number; headers?: Record<string, string>; body: string };
function documentFor(path: string, change: Record<string, unknown> = {}) {
  return JSON.stringify({ client_id: idOf(path), client_name: "Example Agent", redirect_uris: [goodRedirect, "http://127.0.0.1/callback"], token_endpoint_auth_method: "none", ...change });
}

async function main() {
  const hits = new Map<string, number>();
  let flakyCalls = 0;
  const pages: Record<string, () => Served> = {
    "/ok.json": () => ({ headers: { "cache-control": "max-age=60" }, body: documentFor("/ok.json") }),
    "/mismatch.json": () => ({ body: documentFor("/mismatch.json", { client_id: idOf("/other.json") }) }),
    "/redirect.json": () => ({ status: 302, headers: { location: "https://elsewhere.example.test/x" }, body: "" }),
    "/big.json": () => ({ body: documentFor("/big.json", { client_name: "x".repeat(6000) }) }),
    "/missing.json": () => ({ status: 404, body: "{}" }),
    "/secret.json": () => ({ body: documentFor("/secret.json", { client_secret: "s3cret" }) }),
    "/noname.json": () => ({ body: documentFor("/noname.json", { client_name: undefined }) }),
    "/blankname.json": () => ({ body: documentFor("/blankname.json", { client_name: "  " }) }),
    "/basic.json": () => ({ body: documentFor("/basic.json", { token_endpoint_auth_method: "client_secret_basic" }) }),
    "/badredirect.json": () => ({ body: documentFor("/badredirect.json", { redirect_uris: ["http://app.example.test/callback"] }) }),
    "/flaky.json": () => (flakyCalls++ === 0 ? { status: 500, body: "{}" } : { body: documentFor("/flaky.json") }),
    "/private.json": () => ({ body: documentFor("/private.json") }),
  };
  const server = http.createServer((request, response) => {
    const path = new URL(request.url ?? "/", "http://local").pathname;
    hits.set(path, (hits.get(path) ?? 0) + 1);
    const served = pages[path]?.() ?? { status: 404, body: "" };
    response.writeHead(served.status ?? 200, { "content-type": "application/json", ...served.headers });
    response.end(served.body);
  });
  await new Promise<void>(resolve => server.listen(0, "127.0.0.1", resolve));
  const port = (server.address() as AddressInfo).port;

  // The real fetcher runs unchanged. Only DNS (a public address for the test host, a private one for private.example.test) and the last hop
  // (plain HTTP to the local test server instead of TLS to that address) are supplied.
  const transport: MetadataTransport = ({ url }) => new Promise((resolve, reject) => {
    const request = http.request({ host: "127.0.0.1", port, path: `${url.pathname}${url.search}`, headers: { Accept: "application/json", Host: url.host } }, response =>
      resolve({ status: response.statusCode ?? 0, headers: response.headers, body: response, close: () => response.destroy() }));
    request.on("error", reject); request.end();
  });
  const lookup = async (hostname: string) => [{ address: hostname === "private.example.test" ? "10.0.0.5" : "93.184.216.34", family: 4 as const }];
  const refusals: string[] = [];
  const resolver = createClientMetadataResolver({ lookup, transport, onRefusal: reason => refusals.push(reason) });

  const codes = new Map<string, { client: string; redirect: string }>();
  const grant = fakeGrantService();
  const invoke = async (request: Record<string, unknown>) => {
    if (request.operation === "pending_approve") {
      const issued = await grant.invoke(request);
      const read = [...grant.rows.values()].at(-1)!;
      codes.set(String(issued.code), { client: read.client, redirect: read.redirect });
      return issued;
    }
    if (request.operation === "exchange") {
      const row = codes.get(String(request.code));
      if (!row || row.redirect !== request.redirect) return { error: "invalid_grant" };
      if (row.client !== request.client) return { error: "invalid_client" };
      return { access_token: "a", refresh_token: "r", token_type: "Bearer", expires_in: 900 };
    }
    return grant.invoke(request);
  };
  const app = createOAuthHttp({ origin, clients: resolver, invoke, identity: async (_request, kind) => (kind === "reader" ? readerIdentity : null), readerSignIn: async () => new Response(null, { status: 303 }) });

  const authorizeUrl = (clientId: string, redirect = goodRedirect) => `${origin}/api/mcp/oauth/authorize?${new URLSearchParams({ response_type: "code", client_id: clientId, redirect_uri: redirect, resource, code_challenge_method: "S256", code_challenge: "A".repeat(43), state: "abc" })}`;
  const tokenRequest = (body: Record<string, string>) => new Request(`${origin}/api/mcp/oauth/token`, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams(body) });
  const refusedWithSafePage = async (clientId: string, redirect?: string) => {
    const before = grant.operations("pending_create").length;
    const response = await app.authorize(new Request(authorizeUrl(clientId, redirect)));
    assert.equal(response.status, 400, clientId);
    assert.equal(response.headers.get("location"), null, "never redirected to the client");
    assert.equal(response.headers.get("set-cookie"), null);
    assert.match(await response.text(), /could not be verified/);
    assert.equal(grant.operations("pending_create").length, before, "no pending request is stored");
  };

  // A client with a CIMD URL connects end to end: authorize, consent, token.
  const ok = idOf("/ok.json");
  const started = await app.authorize(new Request(authorizeUrl(ok)));
  assert.equal(started.status, 303);
  assert.equal(grant.operations("pending_create").at(-1)?.client_name, "Example Agent");
  const cookie = started.headers.get("set-cookie")!.split(";")[0];
  const consent = await app.consent(new Request(`${origin}/mcp/authorize`, { headers: { cookie } }));
  const html = await consent.text();
  for (const text of ["Example Agent", `from ${host}`, "as the app describes itself", "https://app.example.test/callback"]) assert.ok(html.includes(text), text);
  assert.ok(!html.includes("runs on this computer"));
  const csrf = html.match(/name="csrf" value="([^"]+)"/)![1];
  const approved = await app.consent(new Request(`${origin}/mcp/authorize`, { method: "POST", headers: { cookie, origin, "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ csrf, decision: "allow", identity: "reader" }) }));
  assert.equal(approved.status, 303);
  const back = new URL(approved.headers.get("location")!);
  assert.equal(`${back.origin}${back.pathname}`, goodRedirect);
  assert.equal(back.searchParams.get("iss"), origin);
  const code = back.searchParams.get("code")!;
  const exchange = (client: string) => app.token(tokenRequest({ grant_type: "authorization_code", client_id: client, redirect_uri: goodRedirect, resource, code, code_verifier: "A".repeat(43) }));

  // The token endpoint refuses a client_id other than the grant's with invalid_client, and a name that is not a metadata URL the same way.
  const wrong = await exchange(idOf("/mismatch.json"));
  assert.equal(wrong.status, 401); assert.equal((await wrong.json()).error, "invalid_client");
  const legacy = await exchange("mcp-dev");
  assert.equal(legacy.status, 401); assert.equal((await legacy.json()).error, "invalid_client");
  const accepted = await exchange(ok);
  assert.equal(accepted.status, 200); assert.equal((await accepted.json()).token_type, "Bearer");
  assert.equal((await app.token(tokenRequest({ grant_type: "refresh_token", client_id: "not-a-url", refresh_token: "r" }))).status, 401);

  // Every refusal shows the safe page and never redirects to the client.
  refusals.length = 0;
  await refusedWithSafePage(idOf("/mismatch.json"));
  await refusedWithSafePage(idOf("/redirect.json"));
  await refusedWithSafePage(idOf("/big.json"));
  await refusedWithSafePage(idOf("/missing.json"));
  await refusedWithSafePage(idOf("/secret.json"));
  await refusedWithSafePage(idOf("/basic.json"));
  await refusedWithSafePage(idOf("/noname.json"));
  await refusedWithSafePage(idOf("/blankname.json"));
  await refusedWithSafePage(idOf("/badredirect.json"));
  await refusedWithSafePage(ok, "https://app.example.test/not-registered");
  await refusedWithSafePage(ok, "https://app.example.test:8443/callback");
  await refusedWithSafePage("https://private.example.test/private.json");
  assert.equal(hits.get("/private.json") ?? 0, 0, "a private address is never connected to");
  await refusedWithSafePage("mcp-dev");
  await refusedWithSafePage("http://app.example.test/ok.json");
  assert.deepEqual(refusals.slice(0, 3), ["client_id differs from the URL", "redirect", "too_large"]);

  // A loopback callback may use any port; nothing else may differ.
  const loopback = await app.authorize(new Request(authorizeUrl(ok, "http://127.0.0.1:52341/callback")));
  assert.equal(loopback.status, 303);
  const warning = await (await app.consent(new Request(`${origin}/mcp/authorize`, { headers: { cookie: loopback.headers.get("set-cookie")!.split(";")[0] } }))).text();
  assert.match(warning, /this app runs on this computer/i);
  await refusedWithSafePage(ok, "http://127.0.0.1:52341/other");
  await refusedWithSafePage(ok, "http://localhost:52341/callback");

  // Only valid documents are cached, for the time Cache-Control allows; an error is fetched again.
  assert.equal(hits.get("/ok.json"), 1, "the valid document was fetched once and then served from the cache");
  assert.equal((await app.authorize(new Request(authorizeUrl(idOf("/flaky.json"))))).status, 400);
  assert.equal((await app.authorize(new Request(authorizeUrl(idOf("/flaky.json"))))).status, 303);
  assert.equal(hits.get("/flaky.json"), 2, "the error was not cached");
  const before = hits.get("/mismatch.json");
  await refusedWithSafePage(idOf("/mismatch.json"));
  assert.equal(hits.get("/mismatch.json"), (before ?? 0) + 1, "an invalid document was not cached");

  // Discovery advertises CIMD only: no registration endpoint, and the per-client list is not read.
  const metadata = await (await oauthRoute("metadata", new Request(`${origin}/.well-known/oauth-authorization-server`), { config: () => ({ origin, functionArn: "test" }) })).json();
  assert.equal(metadata.client_id_metadata_document_supported, true);
  assert.equal("registration_endpoint" in metadata, false);
  assert.deepEqual(metadata.token_endpoint_auth_methods_supported, ["none"]);
  const withoutList = await oauthRoute("metadata", new Request(`${origin}/.well-known/oauth-authorization-server`), { config: () => ({ origin, functionArn: "test" }) });
  assert.equal(withoutList.status, 200);

  await new Promise(resolve => server.close(resolve));
  console.log("MCP OAuth client metadata checks passed");
}
main().then(() => process.exit(0), error => { console.error(error); process.exit(1); });
