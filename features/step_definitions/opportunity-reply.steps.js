const assert = require("node:assert/strict");
const { After, Given, Then, When } = require("@cucumber/cucumber");
const { build } = require("esbuild");
const { chromium } = require("playwright");

const TARGET = "525001166233403399";
const ROOT = "525001166233403391";
const DRAFT = "Edited: compare the audit & settings.\nSource: https://example.org/report?section=2#table";
let bundle;

async function frontend() {
  return (await build({
    stdin: {
      loader: "tsx", resolveDir: process.cwd(), contents: `
        import { createRoot } from 'react-dom/client';
        import { AnnouncementsPanel } from './components/announcements-panel';
        createRoot(document.getElementById('test')).render(<AnnouncementsPanel isAdmin={false} isDemo={false} sections={[]} />);
      `,
    },
    write: false, bundle: true, format: "iife", jsx: "automatic", define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
    plugins: [{ name: "fixture-apis", setup(build) {
      build.onResolve({ filter: /^next\/image$|announcements-client$|announcements-door-client$|announcement-review-door$|news-desk-taxonomy-client$|\/announcement-lines$/ },
        ({ path }) => ({ path, namespace: "fixture" }));
      build.onLoad({ filter: /.*/, namespace: "fixture" }, ({ path }) => ({ contents:
        path === "next/image" ? "export default () => null;" :
        path.endsWith("announcements-client") ? `
          export const callAnnouncements = async (operation, input) => {
            window.calls.push({operation, input});
            if (operation === "announcementsSettings") return {ok: true, settings: {mode: "off", budget: null, pause: {paused: false},
              rules: [], prices: {createPost: .015, createPostWithUrl: .2, deletePost: .01, readPost: .005, asOf: "2026-11-12"}, opportunities: {enabled: true, budget: ".15", postPrice: ".005", userPrice: ".01"}}};
            if (operation === "announcementsXStatus") return {ok: true, status: {connection: "connected", scopes: [], refreshHealth: {healthy: true}}};
            if (operation === "announcementsXUsage") return {ok: true, usage: {}};
            if (operation === "opportunitiesXSearch") return {ok: true, runId: "test-run", ...(input.brief ? {candidate: {
              reference_id: "ref-a-v1", target_post_id: "${TARGET}", conversation_id: "${ROOT}",
              post_text: "An audit question", reference_title: "Official audit", source_url: "https://example.org/audit",
              supporting_passage: input.brief.evidence, contribution_to_review: input.brief.contribution,
              coverage: {root_seen: false, more_available: true}, source_already_linked: false,
            }} : {}), capture: {audit: {data: [
              {id: "${ROOT}", conversation_id: "${ROOT}", text: "Original audit conversation"},
              {id: "${TARGET}", conversation_id: "${ROOT}", text: "A recent reply in that thread"},
            ], meta: {}}}, receipt: {publicPosts: 2, estimatedUsd: "0.03", reservedUsd: "0.15"}};
            if (operation === "opportunitiesDecide") {
              window.savedOpportunity = {...input, decidedAt: "2026-12-06T15:00:00Z"};
              return {ok: true, outcome: "recorded", decision: window.savedOpportunity};
            }
            if (operation === "opportunitiesInbox") return {ok: true, decisions: window.savedOpportunity ? [window.savedOpportunity] : [], nextCursor: null};
            if (operation === "opportunitiesRunHistory") return {ok: true, runs: [], nextCursor: null};
            throw Error(operation);
          };` :
        path.endsWith("news-desk-taxonomy-client") ? `export const searchReferences = async () => ({items: [{reference: {id: "ref-a-v1", title: "Official audit", starRating: 4}}]});
          export const loadReferenceFeedCorpusIds = async () => ["corpus-fixture"];
          export const readReferenceStarStream = async ({feedStateKey}) => ({nextToken: null, items: feedStateKey.endsWith("#5") ? [
            {id: "old-v1", title: "Old five-star source", starRating: 5, versionState: "current", curationStatus: "accepted", feedArrivalAt: "2020-01-01T00:00:00Z"},
            {id: "five-v1", title: "Recent five-star source", starRating: 5, versionState: "current", curationStatus: "accepted", feedArrivalAt: new Date(Date.now()-3600000).toISOString()},
          ] : [
            {id: "ref-a-v1", title: "Official audit", starRating: 4, versionState: "current", curationStatus: "accepted", feedArrivalAt: new Date(Date.now()-120000).toISOString()},
            {id: "pending-v1", title: "Pending four-star source", starRating: 4, versionState: "current", curationStatus: "pending", feedArrivalAt: new Date(Date.now()-60000).toISOString()},
          ]});` :
        path.endsWith("announcements-door-client") ? "export const announcementsDoor = {};" :
        path.endsWith("announcement-review-door") ? "export const callAnnouncementReview = {};" :
        "export const readDoor = async () => { throw Error('no spend in fixture'); }; export const AnnouncementsList = () => null;",
      }));
    } }],
  })).outputFiles[0].text;
}

Given("a local Opportunities search has captured a reply and its thread root", { timeout: 30000 }, async function () {
  bundle ??= frontend();
  this.replyBrowser = await chromium.launch();
  this.replyPage = await this.replyBrowser.newPage({ viewport: { width: 390, height: 844 } });
  const page = this.replyPage;
  this.network = [];
  page.on("request", (request) => this.network.push(request.url()));
  await page.route("**/*", (route) => route.abort());
  await page.setContent("<meta name='viewport' content='width=device-width'><div id='test'></div>");
  await page.evaluate(() => {
    window.calls = [];
    window.opened = [];
    window.copied = [];
    window.open = (...params) => { window.opened.push(params); return null; };
    Object.defineProperty(navigator, "clipboard", { value: { writeText: async (text) => {
      if (window.denyCopy) throw new Error("Clipboard denied");
      window.copied.push(text);
    } } });
  });
  const fatal = new Promise((_, reject) => page.once("pageerror", reject));
  await Promise.race([fatal, (async () => {
    await page.addScriptTag({ content: await bundle });
    await page.getByLabel("X search query").fill("audit", { timeout: 5000 });
  })()]);
  await page.getByRole("button", { name: /Search X/ }).click();
  await page.getByText("A recent reply in that thread").waitFor();
  await page.waitForFunction(() => window.calls.filter(({ operation }) => operation === "opportunitiesRunHistory").length === 2);
  this.callsBefore = await page.evaluate(() => window.calls);
  assert.equal(this.callsBefore.filter(({ operation }) => operation === "opportunitiesXSearch").length, 1);
});

When("I select the captured reply and edit the draft", async function () {
  const page = this.replyPage;
  await page.getByRole("listitem").filter({ hasText: "A recent reply in that thread" }).getByRole("button", { name: "Prepare reply" }).click();
  assert.equal(await page.getByRole("button", { name: "Open reply composer on X" }).isEnabled(), false);
  await page.getByRole("textbox", { name: "Reply draft" }).fill(DRAFT);
  assert.equal(await page.getByRole("region", { name: "Prepare a reply" }).count(), 1);
  assert.equal(await page.locator("a[href*='/intent/tweet']").count(), 0, "draft text is not in a navigable URL before a click");
  assert.deepEqual(await page.evaluate(() => window.opened), []);
});

Then("I can copy the exact edited text", async function () {
  await this.replyPage.getByRole("button", { name: "Copy reply" }).click();
  await this.replyPage.getByText("Reply copied.").waitFor();
  assert.deepEqual(await this.replyPage.evaluate(() => window.copied), [DRAFT]);
});

Then("the composer opens for the exact reply with the edited text", async function () {
  await this.replyPage.getByRole("button", { name: "Open reply composer on X" }).click();
  const [[address, target, features]] = await this.replyPage.evaluate(() => window.opened);
  const url = new URL(address);
  assert.equal(url.origin + url.pathname, "https://x.com/intent/tweet");
  assert.equal(url.searchParams.get("in_reply_to"), TARGET);
  assert.equal(url.searchParams.get("text"), DRAFT);
  assert.equal(target, "_blank");
  assert.equal(features, "noopener,noreferrer");
});

When("permission to copy the reply is denied", async function () {
  await this.replyPage.evaluate(() => { window.denyCopy = true; });
  await this.replyPage.getByRole("button", { name: "Copy reply" }).click();
});

Then("the reply text is selected for manual copy and the original post remains available", async function () {
  await this.replyPage.getByText(/Clipboard unavailable/).waitFor();
  const selected = await this.replyPage.getByRole("textbox", { name: "Reply draft" }).evaluate(
    (field) => field.value.slice(field.selectionStart, field.selectionEnd),
  );
  assert.equal(selected, DRAFT);
  assert.equal(await this.replyPage.getByRole("link", {name: "Open original post"}).getAttribute("href"), `https://x.com/i/web/status/${TARGET}`);
});

Then("no additional API request is made", async function () {
  assert.deepEqual(await this.replyPage.evaluate(() => window.calls), this.callsBefore);
  assert.deepEqual(this.network, []);
});

After(async function () { await this.replyBrowser?.close(); });

When("I run a ranked search from an accepted Reference and save the edited suggestion", async function () {
  const page = this.replyPage;
  await page.getByLabel("Find a Reference").fill("audit");
  await page.getByRole("button", {name: "Find accepted References"}).click();
  await page.getByLabel("Accepted Reference").selectOption("ref-a-v1");
  await page.getByLabel(/Phrases to match/).fill("audit");
  await page.getByLabel("Supporting passage").fill("The audit names the gap.");
  await page.getByLabel("What we could add").fill("Our original contribution.");
  await page.getByRole("button", {name: /Search X/}).click();
  const offer = page.getByRole("region", {name: "Top opportunity"});
  await offer.getByText("The audit names the gap.", {exact: false}).waitFor();
  await offer.getByRole("textbox", {name: "Reply draft"}).fill("Edited contribution.");
  await offer.getByRole("button", {name: "Save opportunity"}).click();
  await offer.getByText("Saved to the newsroom. Nothing was posted.").waitFor();
});

Then("I can reopen that exact decision without another X search or an outbound request", async function () {
  const page = this.replyPage;
  await page.getByRole("button", {name: "Open opportunity decisions"}).click();
  const inbox = page.getByRole("region", {name: "Saved opportunity decisions"});
  await inbox.getByText("Edited contribution.").waitFor();
  assert.equal(await inbox.getByRole("link", {name: "Open exact post on X"}).getAttribute("href"), `https://x.com/i/web/status/${TARGET}`);
  const calls = await page.evaluate(() => window.calls);
  assert.equal(calls.filter(({operation}) => operation === "opportunitiesXSearch").length, 2);
  const {input} = calls.find(({operation}) => operation === "opportunitiesDecide");
  assert.equal(input.reference_id, "ref-a-v1");
  assert.equal(input.target_post_id, TARGET);
  assert.equal(input.conversation_id, ROOT);
  assert.equal(input.draft, "Edited contribution.");
  assert.deepEqual(this.network, []);
});

When("I open the recent highly rated Reference shortlist", async function () {
  await this.replyPage.getByRole("button", {name: "Show recent 4–5 star References"}).click();
});

Then("it shows recent accepted References with higher ratings first without another X search", async function () {
  const page = this.replyPage;
  const options = await page.getByLabel("Accepted Reference").locator("option").allTextContents();
  assert.deepEqual(options, ["Choose a Reference", "Recent five-star source · 5 stars", "Official audit · 4 stars"]);
  assert.deepEqual(await page.evaluate(() => window.calls), this.callsBefore);
});
