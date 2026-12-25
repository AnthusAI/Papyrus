import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:https";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { chromium } from "playwright";
import { pendingReviewShell, pendingStoryPreview } from "../lib/pending-story-preview";

test("same-site split-host preview sends the staff cookie only to the frame and keeps the publication URL", async () => {
  const temporary = mkdtempSync(join(tmpdir(), "papyrus-review-test-"));
  const key = join(temporary, "key.pem"), certificate = join(temporary, "cert.pem");
  execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key,
    "-out", certificate, "-days", "1", "-subj", "/CN=publication.test"], { stdio: "ignore" });
  let publication = "", consoleOrigin = "", unrelatedOrigin = "", rendered = 0;
  let shellReceivedStaffCookie = false;
  const live = "<!doctype html><p>Already-published canonical</p>";
  const pin = "a".repeat(64), params = { id: "deadbeef", version: "5" };
  const publicPath = "/api/story-preview/deadbeef/5", renderPath = "/api/story-preview-render/deadbeef/5";
  const launcherPath = "/api/story-preview-link/deadbeef/5";
  const server = createServer({ key: readFileSync(key), cert: readFileSync(certificate) }, async (incoming, outgoing) => {
    const url = new URL(`https://${incoming.headers.host}${incoming.url}`);
    const cookie = incoming.headers.cookie === "fixture_staff=staff";
    const request = new Request(url);
    let response: Response;
    if (url.origin === publication && url.pathname === publicPath) {
      shellReceivedStaffCookie ||= cookie;
      response = pendingReviewShell(request, params, publication, consoleOrigin);
    } else if (url.origin === consoleOrigin && (url.pathname === renderPath || url.pathname === launcherPath)) {
      response = await pendingStoryPreview(request, params, {
        origin: publication, ...(url.pathname === renderPath ? { frameOrigin: publication } : { mintOnly: true }),
        authorized: async () => cookie, load: async args => {
          if (args.revision) rendered++;
          return { ok: true, revision: pin, version: 5, publishedVersion: 1, origin: publication,
            markup: '<article><h1>Private exact draft</h1><figure><img src="/cover.svg" alt="Draft cover"></figure></article>',
            stylesheets: [`${publication}/review.css`],
            changes: [{ removed: ["Old published wording."], added: ["A precise new wording."] }],
          };
        },
      });
    } else if (url.origin === unrelatedOrigin && url.pathname === "/fixture-frame") {
      response = new Response(`<iframe src="${consoleOrigin}${renderPath}?revision=${pin}"></iframe>`, { headers: { "Content-Type": "text/html" } });
    } else if (url.origin === consoleOrigin && url.pathname === "/fixture-sign-in") {
      response = new Response("Fixture newsroom signed in", { headers: { "Set-Cookie": "fixture_staff=staff; Path=/; Secure; HttpOnly; SameSite=Lax" } });
    } else if (url.origin === publication && url.pathname === "/review.css") {
      response = new Response("article h1 {color: rgb(34, 91, 128)}", { headers: { "Content-Type": "text/css" } });
    } else if (url.origin === publication && url.pathname === "/cover.svg") {
      response = new Response('<svg xmlns="http://www.w3.org/2000/svg" height="8" width="8"/>', { headers: { "Content-Type": "image/svg+xml" } });
    } else response = new Response(live, { headers: { "Content-Type": "text/html" } });
    outgoing.writeHead(response.status, Object.fromEntries(response.headers));
    outgoing.end(Buffer.from(await response.arrayBuffer()));
  });
  try {
    await new Promise<void>(resolve => server.listen(0, "127.0.0.1", resolve));
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("No fixture server");
    publication = `https://publication.test:${address.port}`;
    consoleOrigin = `https://newsroom.publication.test:${address.port}`;
    unrelatedOrigin = `https://not-the-publication.publication.test:${address.port}`;
    const browser = await chromium.launch({ args: ["--no-proxy-server", "--host-resolver-rules=MAP publication.test 127.0.0.1, MAP newsroom.publication.test 127.0.0.1, MAP not-the-publication.publication.test 127.0.0.1"] });
    try {
      const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 375, height: 667 } });
      const page = await context.newPage();
      const url = `${publication}${publicPath}?revision=${pin}`;
      const frame = page.frameLocator("iframe");
      await page.goto(url);
      await frame.getByText("Sign in as an editor", { exact: false }).waitFor();
      assert.equal(rendered, 0);

      await page.goto(`${consoleOrigin}/fixture-sign-in`);
      await page.goto(`${consoleOrigin}${launcherPath}`);
      await frame.getByRole("heading", { name: "Private exact draft" }).waitFor();
      assert.equal(page.url(), url);
      assert.equal(shellReceivedStaffCookie, false);
      assert.doesNotMatch(await page.content(), /Private exact draft/);
      await frame.getByRole("img", { name: "Draft cover" }).evaluate(async image => (image as HTMLImageElement).decode());
      assert.equal(await frame.getByRole("heading", { name: "Private exact draft" }).evaluate(el => getComputedStyle(el).color), "rgb(34, 91, 128)");
      assert.equal(await frame.getByText("Old published wording.").count(), 0);

      await frame.getByRole("link", { name: "Show changes" }).click();
      await frame.getByText("Old published wording.").waitFor();
      assert.equal(page.url(), `${url}&mode=changes`);
      await page.reload();
      await frame.getByText("A precise new wording.").waitFor();
      await frame.getByRole("link", { name: "Hide changes" }).click();
      await frame.getByRole("heading", { name: "Private exact draft" }).waitFor();
      assert.equal(page.url(), url);
      assert.equal(await (await page.goto(`${publication}/articles/deadbeef/`))?.text(), live);
      const frameRefused = page.waitForEvent("console", { predicate: msg => msg.text().includes("frame-ancestors"), timeout: 5000 });
      await page.goto(`${unrelatedOrigin}/fixture-frame`);
      assert.match((await frameRefused).text(), /frame-ancestors/);
      assert.equal(await frame.getByText("Private exact draft").count(), 0);
      await context.close();
    } finally { await browser.close(); }
  } finally {
    await new Promise<void>(resolve => server.close(() => resolve()));
    rmSync(temporary, { recursive: true, force: true });
  }
});
