import assert from "node:assert/strict";
import test from "node:test";
import { pendingReviewHost, pendingReviewShell, pendingStoryPreview } from "../lib/pending-story-preview";

const origin = "https://publication.example";
const id = "deadbeef";
const version = "5";
const revision = "a".repeat(64);
const path = `${origin}/api/story-preview/${id}/${version}`;
const draftMarkup = '<article><h1>Pending title</h1><figure><img src="/image.png" alt="Existing figure"></figure><a href="/articles/source/">Source</a></article>';
const result = { ok: true, revision, version: 5, publishedVersion: 1, markup: draftMarkup, origin, changes: [
  { removed: ["Prior published wording."], added: ["Pending <script> wording."] },
] };
const call = (params: string, authorized = true, load = async () => result) =>
  pendingStoryPreview(new Request(path + params), { id, version }, { origin, authorized: async () => authorized, load });

test("an anonymous request never invokes the renderer, even with a known pinned revision", async () => {
  const response = await call(`?revision=${revision}`, false, async () => { assert.fail("disclosed pending version"); });
  assert.equal(response.status, 401);
  assert.match(response.headers.get("cache-control")!, /private.*no-store/);
  assert.doesNotMatch(await response.text(), /Pending title/);
});

test("the version entry redirects to a pinned address with caching off", async () => {
  const response = await call("");
  assert.equal(response.status, 303);
  assert.equal(response.headers.get("location"), `${path}?revision=${revision}`);
  assert.match(response.headers.get("x-robots-tag")!, /noindex/);
});

test("clean is default; changes are labelled and escaped without flattening the article", async () => {
  const clean = await call(`?revision=${revision}`);
  assert.equal(clean.status, 200);
  assert.match(clean.headers.get("content-security-policy")!, /default-src 'none'/);
  const html = await clean.text();
  assert.ok(html.includes(draftMarkup));
  assert.doesNotMatch(html, /Prior published wording/);
  assert.match(html, /Show changes/);
  const diff = await (await call(`?revision=${revision}&mode=changes`)).text();
  assert.ok(diff.includes(draftMarkup));
  assert.match(diff, /Removed:.*<del>Prior published wording/);
  assert.match(diff, /Added:.*<ins>Pending &lt;script&gt; wording/);
  assert.match(diff, /Hide changes/);
});

test("a changed pair cannot substitute a different revision", async () => {
  const response = await pendingStoryPreview(new Request(path + `?revision=${revision}`), { id, version }, {
    origin, authorized: async () => true, load: async () => ({ ok: false, errors: [{ code: "stale_version" }] }),
  });
  assert.equal(response.status, 409);
  assert.doesNotMatch(await response.text(), /Pending title/);
});

test("split-host shell carries only the pinned address and frames the exact configured console", async () => {
  const consoleOrigin = "https://newsroom.publication.example";
  const shell = pendingReviewShell(new Request(path + `?revision=${revision}&mode=changes`), { id, version }, origin, consoleOrigin);
  assert.equal(shell.status, 200);
  assert.match(shell.headers.get("cache-control")!, /private.*no-store/);
  assert.match(shell.headers.get("content-security-policy")!, /frame-src https:\/\/newsroom\.publication\.example; frame-ancestors 'none'/);
  const markup = await shell.text();
  assert.ok(markup.includes(`${consoleOrigin}/api/story-preview-render/${id}/${version}?revision=${revision}&amp;mode=changes`));
  assert.doesNotMatch(markup, /Pending title|Prior published wording/);
  assert.equal(pendingReviewShell(new Request(path), { id, version }, origin, consoleOrigin).status, 400);
});

test("split-host renderer refuses absent, malformed, wrong and multiple viewer hosts", () => {
  const consoleOrigin = "https://newsroom.publication.example";
  assert.equal(pendingReviewHost(origin, undefined, "newsroom.publication.example", "render").status, 404);
  assert.equal(pendingReviewHost(origin, "https://*.publication.example/path", "newsroom.publication.example", "render").status, 503);
  assert.equal(pendingReviewHost(origin, consoleOrigin, "unknown.publication.example", "render").status, 404);
  assert.equal(pendingReviewHost(origin, consoleOrigin, "newsroom.publication.example, another.example", "render").status, 404);
  assert.equal(pendingReviewHost(origin, consoleOrigin, "publication.example", "render").status, 404);
  assert.deepEqual(pendingReviewHost(origin, consoleOrigin, "newsroom.publication.example", "render"), { status: 200, consoleOrigin });
  assert.equal(pendingReviewHost(origin, undefined, "publication.example", "publication").status, 200);
});
