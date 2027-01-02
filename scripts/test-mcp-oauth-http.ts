import assert from "node:assert/strict";
import { mcpReaderSignInRequest, oauthRoute, renewableStaffProvider } from "../lib/mcp/oauth-site";
import { safeMcpRedirect } from "../lib/mcp/oauth-redirects";
import { createOAuthHttp, type StaffProvider } from "../lib/mcp/oauth-http";
import { describeDestination } from "../lib/mcp/oauth-destinations";
import { cognitoStaffProvider } from "../lib/mcp/staff-provider";
import { mcpResumePath } from "../lib/mcp/sign-in-resume";
import { fakeGrantService, stubClients, stubClientId } from "./mcp-oauth-fake-service";
import { verifiedSiteIdentity } from "../lib/mcp/identity";

const origin = "https://example.test";
const resource = `${origin}/api/mcp`;
const callback = "http://127.0.0.1:4444/callback";
const readerIdentity = { principal: { kind: "reader" as const, siteSubject: `ss1_${"A".repeat(43)}` }, upstream_expiry: 2000000000, display: "signed-in reader" };
const staffIdentity = (subject = "staff-subject") => ({ principal: { kind: "staff" as const, subject, accessToken: "server-token", idToken: "server-id-token" }, upstream_expiry: 2000000000, display: "editor@example.test" });
const authorizeUrl = (extra: Record<string, string> = {}) => `${origin}/api/mcp/oauth/authorize?${new URLSearchParams({ response_type: "code", client_id: stubClientId, redirect_uri: callback, resource, code_challenge_method: "S256", code_challenge: "A".repeat(43), state: "abc", ...extra })}`;
const post = (cookie: string, body: Record<string, string> | string, from = origin) => new Request(`${origin}/mcp/authorize`, { method: "POST", headers: { cookie, origin: from, "content-type": "application/x-www-form-urlencoded" }, body: typeof body === "string" ? body : new URLSearchParams(body) });
const get = (cookie: string | null, path = "/mcp/authorize") => new Request(`${origin}${path}`, cookie ? { headers: { cookie } } : {});
const csrfOf = async (response: Response) => (await response.text()).match(/name="csrf" value="([^"]+)"/)![1];
const cookieOf = (response: Response) => response.headers.get("set-cookie")!.split(";")[0];
const location = (response: Response) => new URL(response.headers.get("location")!);

type Setup = { reader?: () => typeof readerIdentity | null; staff?: () => ReturnType<typeof staffIdentity> | null; provider?: StaffProvider; readerSignIn?: boolean };
function site(setup: Setup = {}) {
  const service = fakeGrantService();
  const app = createOAuthHttp({
    origin, clients: stubClients({ [stubClientId]: [callback] }), invoke: service.invoke, staffProvider: setup.provider,
    readerSignIn: setup.readerSignIn === false ? undefined : async () => new Response(null, { status: 303, headers: { Location: "https://hosted.example/oauth2/authorize" } }),
    identity: async (_request, kind) => (kind === "reader" ? setup.reader?.() : setup.staff?.()) ?? null,
  });
  const start = async (extra: Record<string, string> = {}) => { const response = await app.authorize(new Request(authorizeUrl(extra))); assert.equal(response.status, 303); return cookieOf(response); };
  return { app, service, start };
}

async function main() {
  // Registration and request validation happen before any state exists.
  assert.equal(safeMcpRedirect("https://foo;default-src.example/cb"), false);
  assert.equal(safeMcpRedirect("https://foo%3Bdefault-src.example/cb"), false);
  assert.equal(safeMcpRedirect("http://[::1]:4444/cb"), true);
  {
    const { app, service } = site();
    for (const bad of <Record<string, string>[]>[{ redirect_uri: "https://evil.test/" }, { code_challenge_method: "plain" }, { resource: "https://evil.test/api/mcp" }, { client_id: "other" }, { response_type: "token" }, { code_challenge: "short" }]) {
      const response = await app.authorize(new Request(authorizeUrl(bad)));
      assert.equal(response.status, 400); assert.equal(response.headers.get("cache-control"), "no-store");
    }
    assert.equal((await app.authorize(new Request(authorizeUrl() + "&state=twice"))).status, 400);
    assert.equal(service.log.length, 0, "an invalid request creates no state");
    assert.equal((await (await app.metadata()).json()).authorization_response_iss_parameter_supported, true);
  }

  // Cookie shape: opaque, host-only, ten minutes, and nothing about the request inside it.
  {
    const { app, service } = site({ reader: () => readerIdentity });
    const response = await app.authorize(new Request(authorizeUrl()));
    const header = response.headers.get("set-cookie")!;
    assert.match(header, /^__Host-papyrus-mcp-consent=[A-Za-z0-9_-]{43}\.[A-Za-z0-9_-]{43}; Path=\/; HttpOnly; Secure; SameSite=Lax; Max-Age=600$/);
    assert.ok(!/Domain=/i.test(header)); assert.ok(!header.includes("client") && !header.includes("127.0.0.1"));
    assert.equal(response.headers.get("location"), `${origin}/mcp/authorize`);
    assert.equal(service.operations("pending_create")[0].host_state, "abc");

    // The consent page shows the client, publication, real callback, label and verified identity, with one Allow and Deny.
    const cookie = cookieOf(response);
    const consent = await app.consent(get(cookie)); const html = await consent.text();
    assert.equal(consent.headers.get("content-security-policy"), "default-src 'none'; form-action 'self' http://127.0.0.1:4444; frame-ancestors 'none'; base-uri 'none'");
    assert.equal(consent.headers.get("referrer-policy"), "same-origin"); assert.equal(consent.headers.get("cache-control"), "no-store");
    for (const text of ["client", "Publication: https://example.test", "http://127.0.0.1:4444/callback", "An app on this computer", "Reader: signed-in reader"]) assert.ok(html.includes(text), text);
    assert.match(html, /<form method="post">/); assert.ok(/name="decision" value="allow"/.test(html) && /name="decision" value="deny"/.test(html));
    const csrf = html.match(/name="csrf" value="([^"]+)"/)![1];
    const approve = { csrf, decision: "allow", identity: "reader" };

    // Foreign origin, null origin, bad token and missing identity never reach the service's approve.
    assert.equal((await app.consent(post(cookie, approve, "https://evil.test"))).status, 403);
    assert.equal((await app.consent(post(cookie, approve, "null"))).status, 403);
    assert.equal((await app.consent(post(cookie, { ...approve, csrf: "bad" }))).status, 403);
    assert.equal((await app.consent(post(cookie, "csrf=bad&decision=allow"))).status, 403);
    assert.equal((await app.consent(post(cookie, { csrf, decision: "allow" }))).status, 400);
    assert.equal(service.operations("pending_approve").length, 0);

    // One approval returns to the exact callback with the code, issuer and state, and clears the cookie.
    const done = await app.consent(post(cookie, approve));
    assert.equal(done.status, 303); assert.equal(done.headers.get("referrer-policy"), "no-referrer"); assert.match(done.headers.get("set-cookie")!, /Max-Age=0/);
    const target = location(done);
    assert.equal(target.origin + target.pathname, callback);
    assert.match(target.searchParams.get("code")!, /^code-1-reader-ss1_/); assert.equal(target.searchParams.get("iss"), origin); assert.equal(target.searchParams.get("state"), "abc");
    assert.deepEqual((service.operations("pending_approve")[0].principal as { kind: string }).kind, "reader");
    // A repeat of the same submission, or the page itself, is expired: no second code.
    const repeat = await app.consent(post(cookie, approve));
    assert.equal(repeat.status, 400); assert.equal(repeat.headers.has("location"), false);
    assert.equal((await app.consent(get(cookie))).status, 400);
    assert.equal(service.operations("pending_approve").length, 1);
  }

  // Denial returns access_denied at the exact callback and nothing is issued.
  {
    const { app, service, start } = site({ reader: () => readerIdentity });
    const ownCookie = await start();
    const csrf = await csrfOf(await app.consent(get(ownCookie)));
    const denied = await app.consent(post(ownCookie, { csrf, decision: "deny" }));
    const target = location(denied);
    assert.equal(target.origin + target.pathname, callback);
    assert.equal(target.searchParams.get("error"), "access_denied"); assert.equal(target.searchParams.get("iss"), origin); assert.equal(target.searchParams.get("state"), "abc"); assert.equal(target.searchParams.has("code"), false);
    assert.equal(service.operations("pending_approve").length, 0);
    assert.equal((await app.consent(post(ownCookie, { csrf, decision: "allow", identity: "reader" }))).status, 400);
  }

  // Another browser, a forged or malformed handle, and an expired pending request all get a safe restart and no code.
  {
    const { app, service, start } = site({ reader: () => readerIdentity });
    const cookie = await start();
    const csrf = await csrfOf(await app.consent(get(cookie)));
    const forged = `__Host-papyrus-mcp-consent=${"A".repeat(43)}.${"B".repeat(43)}`;
    for (const bad of [null, forged, "__Host-papyrus-mcp-consent=garbage"]) {
      const page = await app.consent(get(bad)); assert.equal(page.status, 400); assert.match(await page.text(), /start the connection again/);
      assert.equal((await app.consent(post(bad ?? "", { csrf, decision: "allow", identity: "reader" }))).status, 400);
    }
    assert.equal(service.operations("pending_approve").length, 0);
    service.clock.now += 601;
    const expired = await app.consent(post(cookie, { csrf, decision: "allow", identity: "reader" }));
    assert.equal(expired.status, 400); assert.equal(expired.headers.has("location"), false); assert.equal(service.operations("pending_approve").length, 0);
  }

  // Signed-out staff sign in in the same tab and approve once; reader sign-in link stays available.
  {
    let signedIn = false;
    const { app, service, start } = site({ staff: () => (signedIn ? staffIdentity() : null), reader: () => null });
    const cookie = await start();
    const out = await app.consent(get(cookie)); assert.equal(out.status, 401);
    const text = await out.text();
    assert.ok(text.includes('href="/mcp/authorize?sign_in=staff"') && text.includes('href="/mcp/authorize?sign_in=reader"') && !text.includes("target="));
    const next = await app.consent(get(cookie, "/mcp/authorize?sign_in=staff&returnTo=https://evil.test"));
    assert.equal(next.status, 303); assert.equal(next.headers.get("location"), "/mcp/sign-in");
    assert.equal(mcpResumePath("papyrus-mcp-resume"), "/mcp/authorize"); assert.equal(mcpResumePath("https://evil.test"), null); assert.equal(mcpResumePath(undefined), null);
    signedIn = true;
    const consent = await app.consent(get(cookie)); const html = await consent.text();
    assert.ok(html.includes("Staff: editor@example.test") && html.includes('name="identity" value="staff"'));
    const done = await app.consent(post(cookie, { csrf: html.match(/name="csrf" value="([^"]+)"/)![1], decision: "allow", identity: "staff" }));
    assert.match(location(done).searchParams.get("code")!, /^code-1-staff-staff-subject$/);
    assert.equal((service.operations("pending_approve")[0].principal as { kind: string }).kind, "staff");
    // The reader link is refused where reader sign-in is unavailable.
    const noReader = site({ readerSignIn: false });
    assert.match(await (await noReader.app.consent(get(await noReader.start()))).text(), /Reader authorization is unavailable/);
    assert.equal((await noReader.app.consent(get(await noReader.start(), "/mcp/authorize?sign_in=reader"))).status, 404);
  }

  // Reader sign-in starts only from a live pending request and ignores browser-chosen return paths.
  {
    const { app, start } = site();
    const cookie = await start();
    const response = await app.consent(get(cookie, "/mcp/authorize?sign_in=reader&returnTo=https://evil.test"));
    assert.equal(response.status, 303); assert.equal(response.headers.get("location"), "https://hosted.example/oauth2/authorize");
    assert.equal((await app.consent(get(null, "/mcp/authorize?sign_in=reader"))).status, 400);
    const derived = mcpReaderSignInRequest(origin, new Request(`${origin}/mcp/authorize?returnTo=https://evil.test`));
    assert.equal(derived.url, `${origin}/mcp/authorize?returnTo=%2Fmcp%2Fauthorize`);
  }

  // Both identities: the choice is explicit, and the grant carries only the chosen one.
  {
    const { app, service, start } = site({ staff: () => staffIdentity(), reader: () => readerIdentity });
    const cookie = await start();
    const html = await (await app.consent(get(cookie))).text();
    assert.equal((html.match(/type="radio"/g) ?? []).length, 2); assert.ok(!/checked/.test(html));
    const csrf = html.match(/name="csrf" value="([^"]+)"/)![1];
    const done = await app.consent(post(cookie, { csrf, decision: "allow", identity: "reader" }));
    assert.match(location(done).searchParams.get("code")!, /^code-1-reader/);
    const sent = service.operations("pending_approve")[0];
    assert.equal(sent.kind, "reader"); assert.equal((sent.principal as { kind: string }).kind, "reader"); assert.ok(!JSON.stringify(sent).includes("server-token"));
  }

  // The renewable staff provider follows the site's own outputs: on with a complete, matching staff client; off without it or when its redirect is not this site's callback.
  const staffOutputs = (staff: Record<string, unknown>) => ({ custom: { mcpOAuth: { staff } } });
  const cognito = { clientId: "mcp-client", redirectUri: `${origin}/mcp/callback`, authorizeEndpoint: "https://pool.auth.us-east-1.amazoncognito.com/oauth2/authorize" };
  assert.equal(renewableStaffProvider(origin, null), undefined);
  assert.equal(renewableStaffProvider(origin, {}), undefined);
  assert.equal(renewableStaffProvider(origin, { custom: { mcpOAuth: { lambda: "x" } } }), undefined);
  assert.equal(renewableStaffProvider(origin, staffOutputs({ ...cognito, clientId: "" })), undefined);
  assert.equal(renewableStaffProvider(origin, staffOutputs({ ...cognito, authorizeEndpoint: undefined })), undefined);
  assert.equal(renewableStaffProvider(origin, staffOutputs({ ...cognito, redirectUri: "https://other.test/mcp/callback" })), undefined);
  {
    const configured = renewableStaffProvider(origin, staffOutputs(cognito))!;
    const url = new URL(configured.start({ state: "st", nonce: "n1", challenge: "ch" }));
    assert.equal(url.origin + url.pathname, cognito.authorizeEndpoint);
    assert.deepEqual([url.searchParams.get("client_id"), url.searchParams.get("redirect_uri")], ["mcp-client", cognito.redirectUri]);
    // The old environment switch no longer does anything.
    process.env.PAPYRUS_MCP_RENEWABLE_STAFF = "true"; process.env.PAPYRUS_MCP_COGNITO_CLIENT_ID = "env-client";
    assert.equal(renewableStaffProvider(origin, {}), undefined);
    delete process.env.PAPYRUS_MCP_RENEWABLE_STAFF; delete process.env.PAPYRUS_MCP_COGNITO_CLIENT_ID;
  }
  // With the provider configured, a signed-in newsroom staff member goes to the provider, never to a short browser-session grant.
  {
    const provider = renewableStaffProvider(origin, staffOutputs(cognito))!;
    const alone = site({ provider, staff: () => staffIdentity() });
    const handle = await alone.start();
    const redirect = await alone.app.consent(get(handle));
    assert.equal(redirect.status, 303);
    const idp = location(redirect);
    assert.equal(idp.origin + idp.pathname, cognito.authorizeEndpoint); assert.equal(idp.searchParams.get("client_id"), "mcp-client");
    assert.equal(alone.service.operations("pending_provider_start").length, 1); assert.equal(alone.service.operations("pending_approve").length, 0);
    // With a reader session as well the choice is explicit, and choosing staff still starts the provider rather than approving.
    const both = site({ provider, staff: () => staffIdentity(), reader: () => readerIdentity });
    const bothHandle = await both.start();
    const page = await both.app.consent(get(bothHandle)); assert.equal(page.status, 200);
    const csrf = await csrfOf(page);
    const chosen = await both.app.consent(post(bothHandle, { csrf, decision: "allow", identity: "staff" }));
    assert.equal(chosen.status, 303); assert.equal(location(chosen).origin + location(chosen).pathname, cognito.authorizeEndpoint);
    assert.equal(both.service.operations("pending_approve").length, 0);
    // Reader behaviour is unchanged.
    const reader = site({ provider, reader: () => readerIdentity });
    const readerHandle = await reader.start();
    const readerCsrf = await csrfOf(await reader.app.consent(get(readerHandle)));
    const readerDone = await reader.app.consent(post(readerHandle, { csrf: readerCsrf, decision: "allow", identity: "reader" }));
    assert.match(location(readerDone).searchParams.get("code")!, /^code-1-reader/);
  }
  {
    const off = site({ staff: () => null });
    const cookie = await off.start();
    assert.equal((await off.app.callback(get(cookie, "/mcp/callback?code=x&state=y"))).status, 404);
    const seen: { state?: string; nonce?: string } = {};
    const provider: StaffProvider = {
      start: ({ state, nonce, challenge }) => { seen.state = state; seen.nonce = nonce; return `https://idp.example/authorize?state=${state}&nonce=${nonce}&code_challenge=${challenge}`; },
    };
    const on = site({ provider });
    const handle = await on.start();
    const redirect = await on.app.consent(get(handle, "/mcp/authorize?sign_in=staff"));
    const idp = location(redirect);
    assert.equal(idp.origin, "https://idp.example"); assert.equal(redirect.headers.get("referrer-policy"), "no-referrer");
    const values = [idp.searchParams.get("state"), idp.searchParams.get("nonce"), idp.searchParams.get("code_challenge")];
    assert.equal(new Set(values).size, 3);
    assert.equal((await on.app.callback(get(null, `/mcp/callback?code=c&state=${seen.state}`))).status, 400);
    assert.equal((await on.app.callback(get(handle, "/mcp/callback?error=access_denied&error_description=secret-detail"))).status, 400);
    const wrongState = await on.app.callback(get(handle, "/mcp/callback?code=c&state=leaky-state-value")); assert.equal(wrongState.status, 400);
    assert.ok(!(await wrongState.text()).includes("leaky-state-value"));
    // The wrong state did not spend the real one. Only the code and state go to the grant service: no verifier or nonce reaches the CMS.
    await on.app.consent(get(handle, "/mcp/authorize?sign_in=staff"));
    const returned = await on.app.callback(get(handle, `/mcp/callback?code=c&state=${seen.state}`));
    assert.equal(returned.status, 303); assert.equal(returned.headers.get("location"), `${origin}/mcp/authorize`);
    const html = await (await on.app.consent(get(handle))).text();
    assert.ok(html.includes("Staff: newsroom account"));
    const completion = on.service.operations("pending_provider_complete").at(-1)!;
    assert.deepEqual(Object.keys(completion).sort(), ["handle", "operation", "provider_state", "upstream_code"]);
    const csrf = html.match(/name="csrf" value="([^"]+)"/)![1];
    // Deny after escrow discards the unredeemed code; approve (separate request) consumes the escrowed code once.
    const denied = await on.app.consent(post(handle, { csrf, decision: "deny" }));
    assert.equal(location(denied).searchParams.get("error"), "access_denied");
    const second = await on.start(); await on.app.consent(get(second, "/mcp/authorize?sign_in=staff"));
    await on.app.callback(get(second, `/mcp/callback?code=c&state=${seen.state}`));
    const secondCsrf = await csrfOf(await on.app.consent(get(second)));
    const approved = await on.app.consent(post(second, { csrf: secondCsrf, decision: "allow", identity: "staff" }));
    assert.match(location(approved).searchParams.get("code")!, /^code-1-staff-via-issue_staff$/);
    const approve = on.service.operations("pending_approve").at(-1)!; assert.equal(approve.principal, undefined);
    assert.equal((await on.app.consent(post(second, { csrf: secondCsrf, decision: "allow", identity: "staff" }))).status, 400);
  }

  // A staff approval whose sign-in was stale or refused explains itself and offers to sign in again; real expiry keeps its own page.
  {
    const service = fakeGrantService();
    let answer: "sign_in_refused" | "not_permitted" | null = "sign_in_refused";
    const invoke: typeof service.invoke = async request => (request.operation === "pending_approve" && answer ? { error: answer } : service.invoke(request));
    let state = "";
    const provider: StaffProvider = { start: values => { state = values.state; return `https://idp.example/authorize?state=${values.state}`; } };
    const app = createOAuthHttp({ origin, clients: stubClients({ [stubClientId]: [callback] }), invoke, staffProvider: provider, identity: async () => null });
    const cookie = cookieOf(await app.authorize(new Request(authorizeUrl())));
    await app.consent(get(cookie, "/mcp/authorize?sign_in=staff"));
    assert.equal((await app.callback(get(cookie, `/mcp/callback?code=c&state=${state}`))).status, 303);
    const csrf = await csrfOf(await app.consent(get(cookie)));
    const stale = await app.consent(post(cookie, { csrf, decision: "allow", identity: "staff" }));
    const body = await stale.text();
    assert.equal(stale.status, 400); assert.match(body, /Sign-in was not accepted/); assert.ok(body.includes('href="/mcp/authorize?sign_in=staff"'));
    assert.ok(!/expired|does not belong/.test(body)); assert.equal(stale.headers.get("set-cookie"), null, "the pending request stays so the person can retry");
    answer = "not_permitted";
    const denied = await (await app.consent(post(cookie, { csrf, decision: "allow", identity: "staff" }))).text();
    assert.match(denied, /cannot connect/);
    answer = null;
  }

  // Cognito provider: only the authorization URL is built here; the grant service exchanges the code.
  {
    const provider = cognitoStaffProvider({ domain: "auth.example.test", clientId: "mcp-client", redirectUri: `${origin}/mcp/callback` });
    const start = new URL(provider.start({ state: "st", nonce: "n1", challenge: "ch" }));
    assert.equal(start.origin + start.pathname, "https://auth.example.test/oauth2/authorize");
    assert.deepEqual([start.searchParams.get("client_id"), start.searchParams.get("redirect_uri"), start.searchParams.get("code_challenge_method"), start.searchParams.get("identity_provider"), start.searchParams.get("nonce")], ["mcp-client", `${origin}/mcp/callback`, "S256", "Google", "n1"]);
    assert.equal(start.searchParams.get("prompt"), "login");
    assert.deepEqual(Object.keys(provider), ["start"]);
  }

  // Destination labels never replace or imply trust in the real address.
  assert.deepEqual(describeDestination("https://claude.ai/api/mcp/auth_callback"), { label: "Claude", verified: true, address: "https://claude.ai/api/mcp/auth_callback" });
  assert.equal(describeDestination("https://chatgpt.com/connector_platform_oauth_redirect").label, "ChatGPT");
  assert.equal(describeDestination("https://chatgpt.com/connector/oauth/abc123").label, "ChatGPT");
  assert.equal(describeDestination("https://chatgpt.com.evil.test/connector/oauth/abc123").verified, false);
  assert.equal(describeDestination("https://claude.ai/other").verified, false);
  assert.equal(describeDestination("cursor://anysphere.cursor-retrieval/oauth/user-x/callback").label, "Cursor");
  assert.equal(describeDestination("https://client.example/cb?code=1").address, "https://client.example/cb");
  {
    const chat = createOAuthHttp({ origin, clients: stubClients({ [stubClientId]: ["https://claude.ai/other"] }), invoke: fakeGrantService().invoke, identity: async () => readerIdentity });
    const cookie = cookieOf(await chat.authorize(new Request(authorizeUrl({ client_id: stubClientId, redirect_uri: "https://claude.ai/other" }))));
    assert.match(await (await chat.consent(get(cookie))).text(), /Unverified destination, not verified/);
  }

  // Token and revoke endpoints.
  {
    const { app, service } = site();
    const form = (body: Record<string, string>) => new Request(`${origin}/api/mcp/oauth/token`, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams(body) });
    const exchange = await app.token(form({ grant_type: "authorization_code", client_id: stubClientId, redirect_uri: callback, resource, code: "code", code_verifier: "A".repeat(43) }));
    assert.equal(exchange.status, 200); assert.equal(exchange.headers.get("cache-control"), "no-store"); assert.equal(service.log.at(-1)?.operation, "exchange");
    const revoke = await app.revoke(new Request(`${origin}/api/mcp/oauth/revoke`, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ client_id: stubClientId, token: "token" }) }));
    assert.equal(revoke.status, 200); assert.equal(service.log.at(-1)?.operation, "revoke");
    assert.equal((await app.token(form({ grant_type: "refresh_token", client_id: stubClientId, resource, refresh_token: "r", client_secret: "x" }))).status, 400);

    // Standard clients (golang.org/x/oauth2, used by Antigravity) do not resend the RFC 8707 resource on refresh: the grant is already bound to it.
    const refreshed = await app.token(form({ grant_type: "refresh_token", client_id: stubClientId, refresh_token: "r" }));
    assert.equal(refreshed.status, 200); assert.equal(service.log.at(-1)?.operation, "refresh"); assert.equal((service.log.at(-1) as { resource?: string }).resource, resource);
    // A different resource is still refused, and says why.
    const wrong = await app.token(form({ grant_type: "refresh_token", client_id: stubClientId, resource: "https://evil.test/api/mcp", refresh_token: "r" }));
    assert.equal(wrong.status, 400); const wrongBody = await wrong.json(); assert.equal(wrongBody.error, "invalid_request"); assert.match(wrongBody.error_description, /resource must be/);
    // The code exchange still requires the resource.
    const noResource = await app.token(form({ grant_type: "authorization_code", client_id: stubClientId, redirect_uri: callback, code: "code", code_verifier: "A".repeat(43) }));
    assert.equal(noResource.status, 400); assert.match((await noResource.json()).error_description, /resource/);
    // Public-client authentication styles: an empty client_secret, and HTTP Basic with an empty secret, are accepted.
    assert.equal((await app.token(form({ grant_type: "refresh_token", client_id: stubClientId, refresh_token: "r", client_secret: "" }))).status, 200);
    const basic = (credentials: string, body: Record<string, string>) => new Request(`${origin}/api/mcp/oauth/token`, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded", authorization: `Basic ${Buffer.from(credentials).toString("base64")}` }, body: new URLSearchParams(body) });
    assert.equal((await app.token(basic(`${encodeURIComponent(stubClientId)}:`, { grant_type: "refresh_token", refresh_token: "r" }))).status, 200);
    assert.equal(service.log.at(-1)?.operation, "refresh");
    // A non-empty Basic secret, a mismatched Basic client, or another scheme is refused.
    assert.equal((await app.token(basic(`${encodeURIComponent(stubClientId)}:secret`, { grant_type: "refresh_token", refresh_token: "r" }))).status, 400);
    assert.equal((await app.token(basic("other:", { grant_type: "refresh_token", client_id: stubClientId, refresh_token: "r" }))).status, 400);
    const bearer = new Request(`${origin}/api/mcp/oauth/token`, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded", authorization: "Bearer x" }, body: new URLSearchParams({ grant_type: "refresh_token", client_id: stubClientId, refresh_token: "r" }) });
    assert.equal((await app.token(bearer)).status, 400);
    // A missing refresh_token is described, not just refused.
    assert.match((await (await app.token(form({ grant_type: "refresh_token", client_id: stubClientId }))).json()).error_description, /refresh_token is required/);
  }

  // The route reports configuration outages without losing discovery.
  {
    const dependencies = { config: () => ({ origin, functionArn: "test" }), service: async () => { throw new Error("secret unavailable"); } };
    let response = await oauthRoute("metadata", new Request(`${origin}/.well-known/oauth-authorization-server`), dependencies);
    const metadata = await response.json(); assert.equal(metadata.issuer, origin); assert.equal(metadata.authorization_response_iss_parameter_supported, true);
    response = await oauthRoute("resource", new Request(`${origin}/api/mcp/oauth/resource`), dependencies); assert.equal((await response.json()).resource, resource);
    for (const name of ["consent", "callback", "authorize"] as const) {
      response = await oauthRoute(name, new Request(`${origin}/mcp/authorize`), dependencies); assert.equal(response.status, 503); assert.match(await response.text(), /Try again later/); assert.equal(response.headers.get("cache-control"), "no-store");
    }
  }
  // Allow reads the form body before it checks who is signed in; the real identity check must accept that already-read request.
  {
    const submitted = post("pending=x", { decision: "allow", identity: "reader", csrf: "x" });
    await submitted.formData();
    assert.equal(submitted.bodyUsed, true);
    const previous = process.env.PAPYRUS_SITE_ORIGIN; delete process.env.PAPYRUS_SITE_ORIGIN;
    try { assert.equal(await verifiedSiteIdentity(origin, "secret", submitted, "reader"), null); }
    finally { if (previous === undefined) delete process.env.PAPYRUS_SITE_ORIGIN; else process.env.PAPYRUS_SITE_ORIGIN = previous; }
  }
  // The engine ships a route for every path the host and browser use; a consumer must forward exactly these.
  const { existsSync } = await import("node:fs");
  for (const route of ["app/.well-known/oauth-authorization-server/route.ts", "app/api/mcp/route.ts", "app/api/mcp/oauth/authorize/route.ts", "app/api/mcp/oauth/token/route.ts",
    "app/api/mcp/oauth/revoke/route.ts", "app/api/mcp/oauth/resource/route.ts", "app/mcp/authorize/route.ts", "app/mcp/callback/route.ts", "app/mcp/sign-in/page.tsx"]) assert.ok(existsSync(route), route);
  console.log("MCP OAuth HTTP checks passed");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
