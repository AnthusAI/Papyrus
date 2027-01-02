import assert from "node:assert/strict";
import { NextRequest } from "next/server";
import { createOAuthHttp } from "../lib/mcp/oauth-http";
import { siteReaderHandoff } from "../lib/mcp/oauth-site";
import { acceptHandoffTicket, handoffReaderIdentity, handoffStartUrl, openHandoffRequest, pendingBinding, sealHandoffRequest, sealHandoffTicket, splitReaderConfig } from "../lib/mcp/reader-handoff";
import { readerHandoffRoute } from "../lib/mcp/reader-handoff-site";
import { PROSPECTUS_SESSION_COOKIE, sealProspectusCookie } from "../lib/prospectus-session";
import { fakeGrantService, stubClients, stubClientId } from "./mcp-oauth-fake-service";

const site = "https://site.example", consoleOrigin = "https://newsroom.example", resource = `${consoleOrigin}/api/mcp`;
const secret = "s".repeat(48), callback = "http://127.0.0.1:4444/callback";
const subject = `ss1_${"B".repeat(43)}`;
const env = { PAPYRUS_MCP_SPLIT_READER: "true", PAPYRUS_SITE_ORIGIN: site };
const now = Math.floor(Date.now() / 1000);
const prospectusExpiry = now + 1800;
const config = splitReaderConfig(consoleOrigin, env);
const outputs = { functionArn: "arn:aws:lambda:us-east-1:123456789012:function:grants", origin: consoleOrigin };
const sessionCookie = (siteSubject: string | null = subject, expiresAt = prospectusExpiry) =>
  `${PROSPECTUS_SESSION_COOKIE}=${sealProspectusCookie(secret, PROSPECTUS_SESSION_COOKIE, { personId: "person", accessToken: "token", accessTokenExpiresAt: expiresAt, ...(siteSubject ? { siteSubject } : {}) }, expiresAt)}`;
const cookieOf = (response: Response) => response.headers.get("set-cookie")!.split(";")[0];
const cookiesOf = (response: Response) => response.headers.getSetCookie();
const location = (response: Response) => new URL(response.headers.get("location")!);
const authorizeUrl = `${consoleOrigin}/api/mcp/oauth/authorize?${new URLSearchParams({ response_type: "code", client_id: stubClientId, redirect_uri: callback, resource, code_challenge_method: "S256", code_challenge: "A".repeat(43), state: "abc" })}`;
const get = (cookie: string | null, path: string, origin = consoleOrigin) => new Request(`${origin}${path}`, cookie ? { headers: { cookie } } : {});
async function capture<T>(run: () => Promise<T>) {
  const lines: string[] = [], original = console.error;
  console.error = (...args: unknown[]) => { lines.push(args.map(String).join(" ")); };
  try { return { value: await run(), lines }; } finally { console.error = original; }
}

function consoleApp() {
  const service = fakeGrantService();
  const split = siteReaderHandoff(consoleOrigin, secret, env);
  assert.ok(split);
  const app = createOAuthHttp({
    origin: consoleOrigin, clients: stubClients({ [stubClientId]: [callback] }), invoke: service.invoke, readerHandoff: split.handoff, readerSignInAvailable: true,
    identity: async (request, kind) => (kind === "reader" ? handoffReaderIdentity(secret, split.config, request) : null),
  });
  const start = async () => cookieOf(await app.authorize(new Request(authorizeUrl)));
  return { app, service, start };
}
const handleOf = (cookie: string) => cookie.split("=")[1];
/** The public-site leg for one pending connection: returns the console landing address, or the response that stopped it. */
async function siteLeg(startLocation: URL, cookie: string | null, extra: Parameters<typeof readerHandoffRoute>[1] = {}) {
  return readerHandoffRoute(get(cookie, `${startLocation.pathname}${startLocation.search}`, site), { config: () => outputs, secret: async () => secret, env, ...extra });
}

async function main() {
  // Off by default: no handoff, no route, no way to land a ticket.
  assert.equal(siteReaderHandoff(consoleOrigin, secret, {}), undefined);
  assert.equal(siteReaderHandoff(consoleOrigin, secret, { PAPYRUS_MCP_SPLIT_READER: "false", PAPYRUS_SITE_ORIGIN: site }), undefined);
  assert.equal((await readerHandoffRoute(get(null, "/mcp/reader-handoff?request=x", site), { config: () => outputs, secret: async () => secret, env: {} })).status, 404);
  assert.equal((await readerHandoffRoute(get(null, "/mcp/reader-handoff?request=x", site), { config: () => null, secret: async () => secret, env })).status, 404);
  {
    const service = fakeGrantService();
    const app = createOAuthHttp({ origin: consoleOrigin, clients: stubClients({ [stubClientId]: [callback] }), invoke: service.invoke, identity: async () => null, readerSignInAvailable: false });
    const cookie = cookieOf(await app.authorize(new Request(authorizeUrl)));
    assert.equal((await app.consent(get(cookie, "/mcp/authorize?handoff=anything"))).status, 404, "a site that has not opted in accepts no ticket");
    assert.match(await (await app.consent(get(cookie, "/mcp/authorize"))).text(), /Reader authorization is unavailable/);
  }

  // An opted-in site with unusable origins is logged and has no reader sign-in at all.
  for (const bad of [{ PAPYRUS_MCP_SPLIT_READER: "true" }, { PAPYRUS_MCP_SPLIT_READER: "true", PAPYRUS_SITE_ORIGIN: consoleOrigin }, { PAPYRUS_MCP_SPLIT_READER: "true", PAPYRUS_SITE_ORIGIN: "http://site.example" }]) {
    const { value, lines } = await capture(async () => siteReaderHandoff(consoleOrigin, secret, bad));
    assert.equal(value, null); assert.equal(lines.length, 1); assert.equal(JSON.parse(lines[0]).step, "reader_handoff_config");
  }

  // The whole flow: consent page -> public site sign-in -> ticket -> console cookie -> one approval with the original Prospectus expiry.
  {
    const { app, service, start } = consoleApp();
    const cookie = await start();
    const page = await app.consent(get(cookie, "/mcp/authorize"));
    assert.equal(page.status, 401);
    assert.ok((await page.text()).includes('href="/mcp/authorize?sign_in=reader"'));
    const toSite = await app.consent(get(cookie, "/mcp/authorize?sign_in=reader"));
    assert.equal(toSite.status, 303);
    const startUrl = location(toSite);
    assert.equal(startUrl.origin, site); assert.equal(startUrl.pathname, "/mcp/reader-handoff");
    assert.equal(toSite.headers.get("cache-control"), "no-store");
    assert.ok(!startUrl.href.includes(handleOf(cookie)), "the pending handle is never sent to the public site");
    assert.equal(openHandoffRequest(secret, config, startUrl.searchParams.get("request"))?.bind, pendingBinding(handleOf(cookie)));

    // A signed-out reader goes through the ordinary Prospectus sign-in and returns to this fixed path with the same sealed request.
    let signInUrl: URL | undefined;
    const signedOut = await siteLeg(startUrl, null, { signIn: async (request: NextRequest) => { signInUrl = request.nextUrl; return new Response(null, { status: 303, headers: { Location: "https://hosted.example/oauth2/authorize" } }); } });
    assert.equal(signedOut.status, 303);
    assert.equal(signInUrl!.searchParams.get("returnTo"), `/mcp/reader-handoff?${new URLSearchParams({ request: startUrl.searchParams.get("request")! })}`);

    // A signed-in reader gets a two-minute ticket addressed to the console, with no tokens in it.
    const toConsole = await siteLeg(startUrl, sessionCookie());
    assert.equal(toConsole.status, 303);
    assert.equal(toConsole.headers.get("cache-control"), "no-store"); assert.equal(toConsole.headers.get("referrer-policy"), "no-referrer");
    const landing = location(toConsole);
    assert.equal(landing.origin, consoleOrigin); assert.equal(landing.pathname, "/mcp/authorize");
    assert.ok(![...landing.searchParams.keys()].some(key => key !== "handoff"));
    assert.ok(!landing.href.includes("token") && !landing.href.includes(subject));

    const landed = await app.consent(get(cookie, `${landing.pathname}${landing.search}`));
    assert.equal(landed.status, 303); assert.equal(location(landed).href, `${consoleOrigin}/mcp/authorize`, "the ticket is not left in the address");
    const readerCookie = landed.headers.get("set-cookie")!;
    assert.match(readerCookie, /^__Host-papyrus-mcp-reader=v1\.[A-Za-z0-9_-]+; Path=\/; HttpOnly; Secure; SameSite=Lax; Max-Age=\d+$/);
    const age = Number(readerCookie.match(/Max-Age=(\d+)/)![1]);
    assert.ok(age > 0 && age <= 600, "never longer than the pending connection");
    assert.ok(!readerCookie.includes(subject) && !/Domain=/i.test(readerCookie));

    const both = `${cookie}; ${cookieOf(landed)}`;
    const consent = await app.consent(get(both, "/mcp/authorize"));
    const html = await consent.text();
    assert.equal(consent.status, 200);
    assert.ok(html.includes("Reader:") && !html.includes("Staff:"), "only the reader identity is offered");
    const csrf = html.match(/name="csrf" value="([^"]+)"/)![1];
    // The reader can never choose a staff identity from this browser.
    const staffAttempt = await app.consent(new Request(`${consoleOrigin}/mcp/authorize`, { method: "POST", headers: { cookie: both, origin: consoleOrigin, "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ csrf, decision: "allow", identity: "staff" }) }));
    assert.equal(staffAttempt.status, 401);
    const done = await app.consent(new Request(`${consoleOrigin}/mcp/authorize`, { method: "POST", headers: { cookie: both, origin: consoleOrigin, "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ csrf, decision: "allow", identity: "reader" }) }));
    assert.equal(done.status, 303);
    assert.match(location(done).searchParams.get("code")!, /^code-1-reader-ss1_/);
    assert.equal(location(done).searchParams.get("iss"), consoleOrigin); assert.equal(location(done).searchParams.get("state"), "abc");
    const cleared = cookiesOf(done);
    assert.ok(cleared.some(c => c.startsWith("__Host-papyrus-mcp-consent=;")) && cleared.some(c => c.startsWith("__Host-papyrus-mcp-reader=;")), "both cookies are cleared");
    const sent = service.operations("pending_approve").at(-1)!;
    assert.deepEqual(sent.principal, { kind: "reader", siteSubject: subject });
    assert.equal(sent.upstream_expiry, prospectusExpiry, "the grant keeps the reader's original Prospectus expiry");
    assert.ok(!JSON.stringify(sent).includes("token"));

    // The same cookies cannot approve again: the pending connection is spent.
    assert.equal((await app.consent(get(both, "/mcp/authorize"))).status, 400);
  }

  // Denial returns access_denied and clears the reader cookie too.
  {
    const { app, start } = consoleApp();
    const cookie = await start();
    const landing = location(await siteLeg(location(await app.consent(get(cookie, "/mcp/authorize?sign_in=reader"))), sessionCookie()));
    const landed = await app.consent(get(cookie, `${landing.pathname}${landing.search}`));
    const both = `${cookie}; ${cookieOf(landed)}`;
    const csrf = (await (await app.consent(get(both, "/mcp/authorize"))).text()).match(/name="csrf" value="([^"]+)"/)![1];
    const denied = await app.consent(new Request(`${consoleOrigin}/mcp/authorize`, { method: "POST", headers: { cookie: both, origin: consoleOrigin, "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ csrf, decision: "deny" }) }));
    assert.equal(location(denied).searchParams.get("error"), "access_denied");
    assert.ok(cookiesOf(denied).some(c => c.startsWith("__Host-papyrus-mcp-reader=;")));
  }

  // The ticket is bound to one pending connection and one origin pair, and cannot outlive the reader's session.
  {
    const { app, start } = consoleApp();
    const mine = await start(), other = await start();
    const ticket = location(await siteLeg(location(await app.consent(get(mine, "/mcp/authorize?sign_in=reader"))), sessionCookie())).searchParams.get("handoff")!;
    const reject = async (cookie: string | null, ticketValue: string) => (await app.consent(get(cookie, `/mcp/authorize?handoff=${encodeURIComponent(ticketValue)}`))).status;
    assert.equal(await reject(other, ticket), 400, "another pending connection (even in the same browser kind) is refused");
    assert.equal(await reject(null, ticket), 400, "no pending connection at all");
    assert.equal(await reject(mine, ticket.slice(0, 30) + (ticket[30] === "A" ? "B" : "A") + ticket.slice(31)), 400, "a tampered ticket");
    assert.equal(await reject(mine, "v1.AAAAAAAAAAAAAAAAAAAAAAAAAAAA"), 400, "garbage");
    assert.equal(await reject(mine, sessionCookie().split("=")[1]), 400, "a Prospectus session cookie is not a ticket");
    assert.equal(await reject(mine, startOf(mine)), 400, "the console's own request is not a ticket");
    assert.equal(await reject(mine, ticket), 303, "the right pending connection accepts it");

    const handle = handleOf(mine), pendingExpires = now + 600;
    const sealed = sealHandoffTicket(secret, config, { bind: pendingBinding(handle) }, subject, prospectusExpiry, now).sealed;
    assert.ok(acceptHandoffTicket(secret, config, sealed, handle, pendingExpires, now));
    assert.equal(acceptHandoffTicket(secret, config, sealed, handle, pendingExpires, now + 121), null, "two minutes");
    const wrongOrigins = splitReaderConfig("https://other-console.example", env);
    assert.equal(acceptHandoffTicket(secret, wrongOrigins, sealed, handle, pendingExpires, now), null, "another console origin");
    assert.equal(acceptHandoffTicket(secret, { ...config, siteOrigin: "https://other-site.example" }, sealed, handle, pendingExpires, now), null, "another public site");
    assert.equal(acceptHandoffTicket("t".repeat(48), config, sealed, handle, pendingExpires, now), null, "another sealing secret");
    // A ticket for a session about to end ends with it, and the cookie never outlives the pending connection.
    const short = sealHandoffTicket(secret, config, { bind: pendingBinding(handle) }, subject, now + 30, now).sealed;
    assert.match(acceptHandoffTicket(secret, config, short, handle, pendingExpires, now)!, /Max-Age=30$/);
    assert.match(acceptHandoffTicket(secret, config, sealed, handle, now + 45, now)!, /Max-Age=45$/);
    assert.equal(acceptHandoffTicket(secret, config, sealHandoffTicket(secret, config, { bind: pendingBinding(handle) }, subject, now - 1, now).sealed, handle, pendingExpires, now), null, "an expired Prospectus session");

    // The reader cookie fits only the pending connection it was issued for and dies with the reader's session.
    const cookieHeader = acceptHandoffTicket(secret, config, sealed, handle, pendingExpires, now)!.split(";")[0];
    const request = (pending: string) => new Request(`${consoleOrigin}/mcp/authorize`, { headers: { cookie: `__Host-papyrus-mcp-consent=${pending}; ${cookieHeader}` } });
    assert.equal(handoffReaderIdentity(secret, config, request(handle), now)?.upstream_expiry, prospectusExpiry);
    assert.equal(handoffReaderIdentity(secret, config, request(handleOf(other)), now), null);
    assert.equal(handoffReaderIdentity(secret, config, request(handle), prospectusExpiry), null);
    assert.equal(handoffReaderIdentity(secret, config, new Request(consoleOrigin), now), null);
  }

  // The site route is strict about its input and logs every unexpected failure by step.
  {
    const request = sealHandoffRequest(secret, config, `${"h".repeat(43)}.${"k".repeat(43)}`, now + 600);
    const url = (query: string) => `/mcp/reader-handoff?${query}`;
    const run = (path: string, cookie: string | null, extra: Parameters<typeof readerHandoffRoute>[1] = {}, method = "GET") =>
      readerHandoffRoute(new Request(`${site}${path}`, { method, ...(cookie ? { headers: { cookie } } : {}) }), { config: () => outputs, secret: async () => secret, env, ...extra });
    assert.equal((await run(url(`request=${request}`), sessionCookie(), {}, "POST")).status, 404);
    for (const bad of ["", "request=garbage", `request=${request}&request=${request}`, `request=${request}&extra=1`, `request=${request}&returnTo=https://evil.example`]) assert.equal((await run(url(bad), sessionCookie())).status, 400, bad);
    assert.equal((await run(url(`request=${sealHandoffTicket(secret, config, { bind: "x" }, subject, prospectusExpiry, now).sealed}`), sessionCookie())).status, 400, "a ticket is not a request");
    assert.equal((await run(url(`request=${request}`), `${PROSPECTUS_SESSION_COOKIE}=v1.forged`, { signIn: async () => new Response(null, { status: 303 }) })).status, 303, "a forged session is signed out");
    const noSubject = await capture(() => run(url(`request=${request}`), sessionCookie(null)));
    assert.equal(noSubject.value.status, 503); assert.equal(JSON.parse(noSubject.lines[0]).step, "reader_handoff"); assert.equal(JSON.parse(noSubject.lines[0]).kind, "reader");
    const noSecret = await capture(() => run(url(`request=${request}`), sessionCookie(), { secret: async () => null }));
    assert.equal(noSecret.value.status, 503); assert.equal(noSecret.lines.length, 1);
    assert.ok(!noSecret.lines[0].includes(request) && !noSubject.lines[0].includes(subject));
  }

  // A failure while building the public-site address is logged by step and answers the safe page.
  {
    const service = fakeGrantService();
    const app = createOAuthHttp({ origin: consoleOrigin, clients: stubClients({ [stubClientId]: [callback] }), invoke: service.invoke, identity: async () => null, readerSignInAvailable: true,
      readerHandoff: { start: () => { throw new Error("sealing failed"); }, accept: () => { throw new Error("open failed"); }, clearCookie: "x=; Max-Age=0" } });
    const cookie = cookieOf(await app.authorize(new Request(authorizeUrl)));
    const started = await capture(() => app.consent(get(cookie, "/mcp/authorize?sign_in=reader")));
    assert.equal(started.value.status, 503); assert.equal(JSON.parse(started.lines[0]).step, "reader_handoff_start");
    const accepted = await capture(() => app.consent(get(cookie, "/mcp/authorize?handoff=x")));
    assert.equal(accepted.value.status, 503); assert.equal(JSON.parse(accepted.lines[0]).step, "reader_handoff_accept");
  }

  // The start address is built from configuration alone.
  assert.equal(handoffStartUrl(config, "v1.abc"), `${site}/mcp/reader-handoff?request=v1.abc`);
  console.log("MCP split-origin reader checks passed");
}

/** The sealed request the console would send for this pending handle. */
function startOf(cookie: string) { return sealHandoffRequest(secret, config, handleOf(cookie), now + 600); }

main().catch(error => { console.error(error); process.exit(1); });
