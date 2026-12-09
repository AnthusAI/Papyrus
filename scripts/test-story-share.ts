import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { SHARE_HEADERS, SHARE_TOKEN_PATTERN, parseShareAnswer, shareResponse, signInRedirect, unavailableResponse } from "../lib/story-share-view";
import {
  DEFAULT_SHARE_EXPIRY_DAYS,
  SHARE_EXPIRY_DAYS,
  StoryShareFailure,
  createStoryShareClient,
  describePage,
  describeShown,
  describeState,
  describeViewers,
  shareUrl,
  type StoryShareTransport,
} from "../lib/story-share-client";
import { createDemoStoryShareClient } from "../lib/story-share-demo";
import { toPublicNewsroomPath } from "../lib/newsroom-base-path";

const TOKEN = "A".repeat(43);

async function snapshot(response: Response) {
  return { status: response.status, headers: Object.fromEntries([...response.headers.entries()].sort()), body: await response.text() };
}

test("a token has exactly the shape of 256 random bits", () => {
  assert.ok(SHARE_TOKEN_PATTERN.test(TOKEN));
  for (const bad of ["", "a", "A".repeat(42), "A".repeat(44), `${"A".repeat(42)}/`, `${"A".repeat(41)}..`, `${"A".repeat(40)}%2e%2e`, "../".repeat(20), `${"A".repeat(42)}\n`, "é".repeat(43)]) {
    assert.equal(SHARE_TOKEN_PATTERN.test(bad), false, JSON.stringify(bad));
  }
});

test("every answer of the signed-in share route carries the three privacy headers", () => {
  const answers = [shareResponse({ state: "ok", html: "<p>draft</p>" }), shareResponse({ state: "unavailable" }), signInRedirect(`/newsroom/share/${TOKEN}/sign-in`), unavailableResponse()];
  for (const response of answers) {
    for (const [name, value] of Object.entries(SHARE_HEADERS)) assert.equal(response.headers.get(name), value, `${response.status} ${name}`);
  }
  assert.equal(SHARE_HEADERS["X-Robots-Tag"], "noindex, nofollow");
  assert.equal(SHARE_HEADERS["Cache-Control"], "no-store");
  assert.equal(SHARE_HEADERS["Referrer-Policy"], "no-referrer");
});

test("an unknown, expired, revoked, wrong-viewer or malformed answer is one and the same page", async () => {
  const reference = await snapshot(unavailableResponse());
  assert.equal(reference.status, 404);
  assert.match(reference.body, /This link is not available/);
  for (const raw of [null, undefined, "", "not json", "[]", 7, { state: "unavailable" }, { state: "expired" }, { state: "revoked" }, { state: "sign-in" }, { state: "published", address: "https://x.org/" }, { state: "ok" }, { state: "ok", html: "" }, { state: "ok", html: 5 }, { state: "surprise", html: "<p>x</p>" }, JSON.stringify({ state: "nope" })]) {
    assert.deepEqual(await snapshot(shareResponse(parseShareAnswer(raw))), reference, JSON.stringify(raw));
  }
  assert.ok(!/revoked|expired|unknown|no such/i.test(reference.body.replace(/<style>.*<\/style>/s, "")));
});

test("a signed-in link's page passes through and a visitor with no session is sent to sign in and back", async () => {
  const page = await snapshot(shareResponse(parseShareAnswer(JSON.stringify({ state: "ok", html: "<p>draft</p>" }))));
  assert.deepEqual([page.status, page.body, page.headers["content-type"]], [200, "<p>draft</p>", "text/html; charset=utf-8"]);
  const redirect = signInRedirect(toPublicNewsroomPath(`/newsroom/share/${TOKEN}/sign-in`));
  assert.equal(redirect.status, 302);
  assert.equal(redirect.headers.get("location"), `/newsroom/share/${TOKEN}/sign-in`);
  assert.equal(await redirect.text(), "");
});

test("the expiry is a choice of 7, 30 or 90 days and the client asks the newsroom to create, list and revoke", async () => {
  assert.deepEqual([...SHARE_EXPIRY_DAYS], [7, 30, 90]);
  assert.equal(DEFAULT_SHARE_EXPIRY_DAYS, 30);
  const sent: Record<string, unknown>[] = [];
  const respond = (value: unknown) => async (args: { input: string }) => { sent.push(JSON.parse(args.input)); return { data: JSON.stringify(value) }; };
  const share = { shareId: "abc", viewers: "anyone", version: "current", createdAt: "2026-11-04T12:00:00Z", createdBy: "Ed", expiresAt: "2026-12-04T12:00:00Z", state: "active", endedReason: null, pageState: "live", shows: 1, url: `https://site.example/drafts/${TOKEN}/` };
  const transport: StoryShareTransport = {
    mutations: { createStoryShare: respond({ ok: true, url: share.url, share }), revokeStoryShare: respond({ ok: true, share: { ...share, state: "revoked", pageState: "removed" } }) },
    queries: { listStoryShares: respond({ ok: true, shares: [share] }) },
  };
  const client = createStoryShareClient(transport);
  const made = await client.create({ lineageId: "l1", viewers: "anyone", version: 3, expiresInDays: 7 });
  assert.deepEqual(sent[0], { lineageId: "l1", viewers: "anyone", expiresInDays: 7, version: 3 });
  assert.equal(made.url, share.url);
  await client.create({ lineageId: "l1", viewers: "signed-in", version: null, expiresInDays: 30 });
  assert.deepEqual(sent[1], { lineageId: "l1", viewers: "signed-in", expiresInDays: 30 }); // no version: it follows the current one
  assert.equal((await client.list("l1"))[0].url, share.url); // the address can be copied again while the link lasts
  assert.equal((await client.revoke("l1", "abc")).state, "revoked");
  const refusing = createStoryShareClient({ ...transport, mutations: { ...transport.mutations, createStoryShare: respond({ ok: false, errors: [{ message: "Only editors and admins can share a draft." }] }) } });
  await assert.rejects(refusing.create({ lineageId: "l1", viewers: "anyone", expiresInDays: 30 }), (error: unknown) => error instanceof StoryShareFailure && /Only editors and admins/.test(error.message));
  assert.equal(shareUrl("https://console.example.org/", { url: share.url }), share.url);
  assert.equal(shareUrl("https://console.example.org/", { path: `/newsroom/share/${TOKEN}` }), `https://console.example.org/newsroom/share/${TOKEN}`);
  assert.equal(describeViewers("anyone"), "Anyone with the link");
  assert.equal(describeShown(2), "Version 2 only");
  assert.equal(describeShown("current"), "Current version, follows new versions");
  assert.equal(describeState({ state: "ended", endedReason: "published" }), "Ended: the Story was published");
  assert.match(describePage({ viewers: "anyone", pageState: "live", state: "revoked" }) ?? "", /being removed/);
  assert.equal(describePage({ viewers: "signed-in", pageState: null, state: "active" }), null);
});

test("the local preview stand-in makes, lists and revokes links", async () => {
  const demo = createDemoStoryShareClient(() => new Date("2026-11-04T12:00:00Z"));
  const made = await demo.create({ lineageId: "l", viewers: "anyone", expiresInDays: 90 });
  assert.equal(made.share.expiresAt, "2027-02-02T12:00:00Z");
  assert.equal((await demo.list("l")).length, 1);
  assert.equal((await demo.revoke("l", made.share.shareId)).state, "revoked");
  const closed = await demo.create({ lineageId: "l", viewers: "signed-in", expiresInDays: 7 });
  assert.equal(closed.share.openCount, 0); // opens are counted for a signed-in link only
  assert.equal("openCount" in made.share, false);
});

test("the newsroom serves no public share route and opens no guest operation for share links", () => {
  const root = path.resolve(__dirname, "..");
  assert.equal(fs.existsSync(path.join(root, "app/api/share")), false);
  assert.equal(fs.existsSync(path.join(root, "app/newsroom/share/[token]/route.ts")), true);
  for (const file of ["amplify/data/schema.ts", "amplify/data/resource.ts"]) {
    const text = fs.readFileSync(path.join(root, file), "utf8");
    assert.equal(/viewStoryShare/.test(text), false, file);
    const block = text.slice(text.indexOf("renderStoryShare: a"), text.indexOf("knowledgeQuery: a"));
    assert.ok(block.includes("allow.groups(contentWriteGroups)") && !block.includes("allow.guest"), file);
  }
});
