import assert from "node:assert/strict";
import { createServer, type Server } from "node:http";
import { once } from "node:events";
import { chromium } from "playwright";
import { createOAuthHttp, type StaffProvider } from "../lib/mcp/oauth-http";
import { fakeGrantService, stubClients, stubClientId } from "./mcp-oauth-fake-service";

async function listen(server: Server): Promise<string> {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("Missing listener address");
  return `http://127.0.0.1:${address.port}`;
}

async function main() {
  const callback = createServer((request, response) => {
    response.writeHead(200, { "Content-Type": "text/plain" });
    response.end(`Arrived ${request.url}`);
  });
  const callbackOrigin = await listen(callback);
  let origin = "";
  // A stand-in identity provider: it sends the browser straight back to the site's callback with the state it was given.
  const idp = createServer((request, response) => {
    const url = new URL(request.url!, "http://idp.invalid");
    response.writeHead(303, { Location: `${origin}/mcp/callback?code=idp-code&state=${url.searchParams.get("state")}` });
    response.end();
  });
  const idpOrigin = await listen(idp);
  let staffSignedIn = false;
  const service = fakeGrantService();
  const provider: StaffProvider = {
    start: ({ state }) => `${idpOrigin}/authorize?state=${state}`,
  };
  const make = (staffProvider?: StaffProvider) => createOAuthHttp({ origin, clients: stubClients({ [stubClientId]: [`${callbackOrigin}/callback`] }), invoke: service.invoke, staffProvider,
    identity: async (_request, kind) => kind === "staff" && staffSignedIn ? { principal: { kind: "staff", subject: "newsroom-subject", accessToken: "t", idToken: "i" }, upstream_expiry: 4102444800, display: "the signed-in editor" } : null });
  let oauth: ReturnType<typeof make>;
  const server = createServer(async (request, response) => {
    try {
      const chunks: Buffer[] = [];
      for await (const chunk of request) chunks.push(Buffer.from(chunk));
      const url = `${origin}${request.url}`;
      const headers = new Headers();
      for (const [name, value] of Object.entries(request.headers)) if (value !== undefined) headers.set(name, Array.isArray(value) ? value.join(", ") : value);
      const webRequest = new Request(url, { method: request.method, headers, ...(request.method === "POST" ? { body: Buffer.concat(chunks) } : {}) });
      const path = new URL(url).pathname;
      const result = path === "/api/mcp/oauth/authorize" ? await oauth.authorize(webRequest)
        : path === "/mcp/callback" ? await oauth.callback(webRequest)
        // The site's own newsroom sign-in page, in this tab: it signs the editor in and returns to consent.
        : path === "/mcp/sign-in" ? (staffSignedIn = true, new Response(null, { status: 303, headers: { Location: "/mcp/authorize" } }))
        : await oauth.consent(webRequest);
      const out = new Headers(result.headers);
      response.writeHead(result.status, Object.fromEntries(out));
      response.end(Buffer.from(await result.arrayBuffer()));
    } catch { response.writeHead(500); response.end(); }
  });
  origin = await listen(server);
  oauth = make();
  const redirect = `${callbackOrigin}/callback`;
  const params = new URLSearchParams({ response_type: "code", client_id: stubClientId, redirect_uri: redirect,
    resource: `${origin}/api/mcp`, code_challenge_method: "S256", code_challenge: "A".repeat(43), state: "browser-state" });
  const authorizeUrl = `${origin}/api/mcp/oauth/authorize?${params}`;
  let browser: Awaited<ReturnType<typeof chromium.launch>> | undefined;
  try {
    browser = await chromium.launch({ headless: true, ...(process.env.PAPYRUS_CHROMIUM_PATH ? { executablePath: process.env.PAPYRUS_CHROMIUM_PATH } : {}) });
    const newPage = async () => { const context = await browser!.newContext(); const page = await context.newPage(); page.setDefaultTimeout(7000); page.setDefaultNavigationTimeout(7000); return { context, page }; };
    const arrived = (page: Awaited<ReturnType<typeof newPage>>["page"]) => new URL(page.url());

    // A signed-out editor signs in in the same tab and approves once; the browser reaches the registered callback.
    {
      const { context, page } = await newPage();
      await page.goto(authorizeUrl);
      assert.match(await page.locator("body").innerText(), /Sign in to continue/);
      await page.getByRole("link", { name: "Sign in to the newsroom" }).click();
      await page.waitForURL(`${origin}/mcp/authorize`);
      assert.equal(context.pages().length, 1, "sign-in stays in the same tab");
      const text = await page.locator("body").innerText();
      assert.match(text, /Signed in as Staff: the signed-in editor/); assert.match(text, new RegExp(`${callbackOrigin.replace(/[.]/g, "\\.")}/callback`)); assert.match(text, /An app on this computer/);
      const cookies = await context.cookies();
      assert.equal(cookies.length, 1); assert.deepEqual([cookies[0].name, cookies[0].httpOnly, cookies[0].secure, cookies[0].sameSite], ["__Host-papyrus-mcp-consent", true, true, "Lax"]);
      await Promise.all([page.waitForURL(url => url.origin === callbackOrigin), page.getByRole("button", { name: "Allow" }).click()]);
      assert.match(arrived(page).searchParams.get("code") ?? "", /^code-\d+-staff-newsroom-subject$/);
      assert.equal(arrived(page).searchParams.get("state"), "browser-state"); assert.equal(arrived(page).searchParams.get("iss"), origin);
      assert.match(await page.locator("body").innerText(), /Arrived/);
      assert.equal((await context.cookies()).length, 0, "the pending handle is cleared");
      await context.close();
    }
    // Another browser profile cannot finish a pending connection it never started, and sees a way to restart.
    {
      const first = await newPage();
      await first.page.goto(authorizeUrl);
      const other = await newPage();
      await other.page.goto(`${origin}/mcp/authorize`);
      assert.match(await other.page.locator("body").innerText(), /start the connection again/);
      assert.equal((await other.context.cookies()).length, 0);
      assert.equal(service.operations("pending_approve").length, 1);
      await first.context.close(); await other.context.close();
    }
    // Declining returns access_denied at the exact callback.
    {
      const { context, page } = await newPage();
      await page.goto(authorizeUrl);
      assert.match(await page.locator("body").innerText(), /Signed in as/);
      await Promise.all([page.waitForURL(url => url.origin === callbackOrigin), page.getByRole("button", { name: "Deny" }).click()]);
      assert.equal(arrived(page).searchParams.get("error"), "access_denied"); assert.equal(arrived(page).searchParams.get("iss"), origin); assert.equal(arrived(page).searchParams.has("code"), false);
      assert.equal(service.operations("pending_approve").length, 1);
      await context.close();
    }
    // The renewable provider path: real redirects and cookies out to the provider and back, then one consent.
    {
      staffSignedIn = false; oauth = make(provider);
      const { context, page } = await newPage();
      await page.goto(authorizeUrl);
      await page.getByRole("link", { name: "Sign in to the newsroom" }).click();
      await page.waitForURL(`${origin}/mcp/authorize`);
      assert.match(await page.locator("body").innerText(), /Signed in as Staff: newsroom account/);
      await Promise.all([page.waitForURL(url => url.origin === callbackOrigin), page.getByRole("button", { name: "Allow" }).click()]);
      assert.match(arrived(page).searchParams.get("code") ?? "", /^code-\d+-staff-via-issue_staff$/);
      assert.equal(service.operations("pending_provider_complete").length, 1);
      await context.close();
    }
  } finally {
    await browser?.close();
    await Promise.all([server, callback, idp].map(item => new Promise<void>(resolve => item.close(() => resolve()))));
  }
  console.log("MCP OAuth browser checks passed");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
