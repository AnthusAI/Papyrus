/**
 * Fixture-only browser acceptance for a Story's newsroom address (PPY-7800ce, PPY-b6aa31; features/newsroom-story-address.feature): the real Story page and
 * editor over the local-preview data. `/newsroom/stories/<public id>` opens the current version, `.../versions/<n>` one version and says when a newer one
 * exists, and an id no Story has is a plain not-found. No network. Run one scenario with `tsx scripts/test-story-address-ui.ts current_version`.
 */
import assert from "node:assert/strict";
import { build } from "esbuild";
import { chromium, type Page } from "playwright";
import fs from "node:fs";
import { fileURLToPath } from "node:url";
import { computedPublicId } from "../lib/story-public-id";

const root = fileURLToPath(new URL("..", import.meta.url));
const origin = "http://story-address.test";
let css: Promise<string> | undefined;

function stylesheet(): Promise<string> {
  css ??= (async () => {
    const file = `${root}app/tailwind.css`;
    const { default: postcss } = await import("postcss");
    const { default: tailwind } = await import("@tailwindcss/postcss");
    const tailwindCss = (await postcss([tailwind() as never]).process(fs.readFileSync(file, "utf8"), { from: file })).css;
    const bundled = await build({
      absWorkingDir: root, bundle: true, write: false, logLevel: "silent", loader: { ".woff2": "empty", ".woff": "empty" },
      entryPoints: ["node_modules/@kanbus/ui/dist/styles/kanban.css", "node_modules/@kanbus/ui/dist/styles/themes/index.css", "components/newsroom-theme.css", "components/newsroom-organizer.css"],
      outdir: "out",
    });
    return [tailwindCss, ...bundled.outputFiles.map((output) => output.text)].join("\n");
  })();
  return css;
}

const NAVIGATION = `
import { useMemo, useSyncExternalStore } from 'react';
const listeners = new Set();
const notify = () => listeners.forEach((listener) => listener());
const subscribe = (listener) => { listeners.add(listener); window.addEventListener('popstate', listener); return () => { listeners.delete(listener); window.removeEventListener('popstate', listener); }; };
export const usePathname = () => useSyncExternalStore(subscribe, () => location.pathname);
export const useSearchParams = () => { const search = useSyncExternalStore(subscribe, () => location.search); return useMemo(() => new URLSearchParams(search), [search]); };
export const useRouter = () => useMemo(() => ({ push: (url) => { history.pushState({}, '', url); notify(); }, replace: (url) => { history.replaceState({}, '', url); notify(); } }), []);
`;
const BOARD_CLIENT = `
import { createLocalPreviewContentItemVersions } from ${JSON.stringify(root + "lib/local-preview-seed")};
export const CONTENT_ITEM_COLUMN_PAGE_LIMIT = 25;
export const loadNewsroomContentItemStagePage = async (stage) => ({ versions: createLocalPreviewContentItemVersions().filter((version) => version.stage === stage), nextToken: null });
export const loadNewsroomStoryByLineage = async (lineageId) => createLocalPreviewContentItemVersions().find((version) => version.lineageId === lineageId) ?? null;
export const loadNewsroomContentItemsChangedSince = async () => [];
export const loadNewsroomAssignmentPage = async () => ({ items: [], nextToken: null });
export const loadEditorNewsroomSections = async () => [];
export const saveNewsroomAssignmentDesk = async () => undefined;
`;
const STUBS: Record<string, string> = {
  "news-desk-client-provider": "export const useOptionalNewsDeskClient = () => ({ shell: { phase: 'ready', auth: { status: 'signedIn' }, dashboard: { newsroomSections: [] } } });",
  "newsroom-access-gate": "export const NewsDeskAccessGate = () => null;",
  "newsroom-assignment-detail": "export const NewsroomAssignmentDetail = () => null;",
  "newsroom-ops-shell": "export const NewsroomOpsShell = ({ children, headerActions, pageTitle }) => <div className='newsroom-organizer' data-kanbus-theme='newspaper-gothic' data-color-mode='light' data-sidebar-collapsed='true'><div className='organizer-workspace'><header className='organizer-topbar'><h1>{pageTitle}</h1><div className='organizer-header-actions'>{headerActions}</div></header><main className='organizer-main'>{children}</main></div></div>; export const NewsroomOpsStatusBanner = ({ children }) => <p role='alert'>{children}</p>;",
};


/** lib/local-preview-seed.ts: review-0 is a one-version Story; its public id is the hash of its lineage. */
const SEED = { lineage: "preview-item-lineage-review-0", version: "preview-item-version-review-0", publicId: "f0789e32" };
const PUBLISHED_ID = computedPublicId("preview-item-lineage-published-0");
let bundle: Promise<string> | undefined;

function browserBundle(): Promise<string> {
  bundle ??= build({
    absWorkingDir: root, bundle: true, write: false, platform: "browser", jsx: "automatic", logLevel: "silent",
    loader: { ".css": "empty", ".woff2": "empty", ".woff": "empty" },
    define: { "process.env.NODE_ENV": '"development"' },
    banner: { js: 'window.process = { env: { NODE_ENV: "development", NEXT_PUBLIC_PAPYRUS_LOCAL_PREVIEW: "1" } };' },
    plugins: [{ name: "fixture-boundaries", setup(builder) {
      builder.onResolve({ filter: /^next\/navigation$/ }, () => ({ path: "navigation", namespace: "fixture" }));
      builder.onResolve({ filter: /news-desk-taxonomy-client$/ }, (args) => /newsroom-board-view|use-linked-story|use-paged-content-item-versions|use-newsroom-desk-sections/.test(args.importer) ? { path: "board-client", namespace: "fixture" } : undefined);
      builder.onResolve({ filter: new RegExp(`/(${Object.keys(STUBS).join("|")})$`) }, (args) => ({ path: args.path.split("/").pop()!, namespace: "fixture-stub" }));
      builder.onLoad({ filter: /.*/, namespace: "fixture" }, ({ path }) => ({ contents: path === "navigation" ? NAVIGATION : BOARD_CLIENT, loader: "js", resolveDir: root }));
      builder.onLoad({ filter: /.*/, namespace: "fixture-stub" }, ({ path }) => ({ contents: STUBS[path], loader: "jsx", resolveDir: root }));
    } }],
    stdin: { resolveDir: root, loader: "tsx", sourcefile: "story-address-fixture.tsx", contents: `
import { createRoot } from "react-dom/client";
import { NewsroomStoryPage } from "./components/newsroom-story-page";
import { resolveArticlesBackend } from "./lib/newsroom-articles";
import { parseStoryAddress } from "./lib/story-newsroom-address";
async function start() {
  // ?saved=1: an editor saved a second version of the seeded Story before the link was followed.
  if (new URLSearchParams(location.search).get("saved") === "1") {
    await resolveArticlesBackend(true).loadArticle(${JSON.stringify("preview-item-version-review-0")});   // the demo backend saves a record it has read
    await resolveArticlesBackend(true).actions.saveItemDraft({ id: ${JSON.stringify("preview-item-version-review-0")}, type: "article", slug: "second-slug", section: "news",
      frontMatterYaml: "title: The second version", bodyMarkus: "The second version.", aliases: [], expectedContentHash: null, newVersion: true, changeReason: "second" });
  }
  const address = parseStoryAddress(location.pathname.replace(/^\\/newsroom\\/stories\\//, "").split("/"));
  createRoot(document.getElementById("root")).render(address ? <NewsroomStoryPage address={address} claimId={address.publicId} tenantId={null} /> : <p data-route-not-found>404</p>);
}
void start();
` },
  }).then((result) => result.outputFiles[0].text);
  return bundle;
}

async function setup(path: string, width = 1440, height = 1000, clipboard?: "allowed" | "refused") {
  const script = await browserBundle();
  const styles = await stylesheet();
  const browser = await chromium.launch({ args: ["--no-proxy-server"], executablePath: process.env.PAPYRUS_CHROMIUM_PATH || undefined });
  const page = await browser.newPage({ viewport: { width, height } });
  page.setDefaultTimeout(15_000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  // Low motion: the board's staggered card animation otherwise stacks cards above the phone drawer while it plays, which says nothing about stars.
  await page.addInitScript(() => window.localStorage.setItem("papyrus:reader-settings", JSON.stringify({ motion: "low" })));
  if (clipboard) await page.addInitScript(`Object.defineProperty(navigator, "clipboard", { value: { writeText: async (text) => { ${clipboard === "refused" ? 'throw new Error("not allowed");' : "window.copied = text;"} } } });`);
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/fixture.js") return route.fulfill({ contentType: "text/javascript", body: script });
    return route.fulfill({ contentType: "text/html", body: `<html><head><meta name="viewport" content="width=device-width"><style>${styles}</style></head><body><div id="root"></div><script src="/fixture.js"></script></body></html>` });
  });
  await page.goto(`${origin}${path}`);
  return { browser, page, errors };
}


const storyLink = (page: Page) => page.locator("[data-newsroom-story-link-href]");

const scenarios: Record<string, () => Promise<void>> = {
  /** The id alone opens the Story's current version, and the page offers that same address to share. */
  async current_version() {
    const { browser, page, errors } = await setup(`/newsroom/stories/${SEED.publicId}`);
    try {
      await storyLink(page).waitFor().catch(async (error) => { throw new Error(`${error}\n${(await page.locator("#root").innerText()).slice(0, 800)}\n${errors.join("\n")}`); });
      assert.equal(await storyLink(page).getAttribute("href"), `/newsroom/stories/${SEED.publicId}`, "the link to share is the id address");
      assert.equal(await page.locator("[data-newsroom-article-older-version]").count(), 0, "the current version is not called older");
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },

  /** After a new version is saved the same address opens it; the link of version 1 still opens version 1 and says a newer version exists, linking to the current one. */
  async newer_version() {
    const { browser, page, errors } = await setup(`/newsroom/stories/${SEED.publicId}?saved=1`);
    try {
      await storyLink(page).waitFor();
      assert.equal(await page.locator("[data-newsroom-article-older-version]").count(), 0, "the current-version address opens the newest version");
      await page.goto(`${origin}/newsroom/stories/${SEED.publicId}/versions/1?saved=1`);
      const note = page.locator("[data-newsroom-article-older-version]");
      await note.waitFor();
      assert.match(await note.innerText(), /version 1 of 2.*newer version exists/i, "the version page says a newer version exists");
      assert.equal(await note.locator("[data-newsroom-article-current-version]").getAttribute("href"), `/newsroom/stories/${SEED.publicId}`, "and links to the current version");
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },

  /** An unpublished Story's page copies its preview address, says who can read it and shows the address; nothing is asked for until the button is pressed. */
  async preview_link_copied() {
    const { browser, page, errors } = await setup(`/newsroom/stories/${SEED.publicId}`, 1440, 1000, "allowed");
    try {
      const button = page.locator("[data-story-preview-link-copy]");
      await button.waitFor();
      assert.equal(await button.innerText(), "Copy preview link");
      assert.equal(await page.locator("[data-story-preview-link-state]").count(), 0, "nothing is read before the button is pressed");
      await button.click();
      const state = page.locator('[data-story-preview-link-state="draft-preview"]');
      await state.waitFor();
      const address = `https://publication.example/articles/${SEED.publicId}/`;
      assert.equal(await page.evaluate(() => (window as unknown as { copied: string }).copied), address, "the preview address is on the clipboard");
      assert.equal(await page.locator("[data-story-preview-link-href]").getAttribute("href"), address);
      assert.equal(await button.innerText(), "Preview link copied");
      assert.match(await state.innerText(), /Anyone with this address can read the draft/);
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },

  /** Where the browser refuses the clipboard, the address is still on screen and the page says so instead of claiming it was copied. */
  async preview_link_by_hand() {
    const { browser, page, errors } = await setup(`/newsroom/stories/${SEED.publicId}`, 375, 812, "refused");
    try {
      const button = page.locator("[data-story-preview-link-copy]");
      await button.click();
      const state = page.locator('[data-story-preview-link-state="draft-preview"]');
      await state.waitFor();
      assert.equal(await button.innerText(), "Copy preview link", "it is not called copied");
      assert.match(await state.innerText(), /did not allow copying; copy the address above/);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "the page does not scroll sideways on a phone");
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },

  /** A published Story has a live page, so there is no preview to copy. */
  async preview_link_published() {
    const { browser, page, errors } = await setup(`/newsroom/stories/${PUBLISHED_ID}`);
    try {
      await storyLink(page).waitFor();
      assert.equal(await page.locator("[data-story-preview-link]").count(), 0);
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },

  /** An id no Story has is a plain not-found, never another Story. */
  async unknown_id() {
    const { browser, page, errors } = await setup("/newsroom/stories/ffffffff");
    try {
      const problem = page.locator('[data-newsroom-story-address-problem="not-found"]');
      await problem.waitFor();
      assert.match(await problem.innerText(), /No Story has the id ffffffff/);
      assert.equal(await page.locator("[data-newsroom-story-link]").count(), 0, "no editor opens");
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },
};

async function main() {
  const wanted = process.argv[2];
  const names = wanted ? [wanted] : Object.keys(scenarios);
  for (const name of names) {
    const scenario = scenarios[name];
    if (!scenario) throw new Error(`No scenario ${name}`);
    await scenario();
    console.log(`story address ui: ${name} ok`);
  }
}

void main().catch((error) => { console.error(error); process.exitCode = 1; });
