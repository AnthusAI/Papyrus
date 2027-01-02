/**
 * Fixture-only browser acceptance for moving around the Stories board (PPY-29fd75, PPY-c672b5): an editor can scroll a long column to its last Story while the board
 * plays its normal card motion, and an open Story's panel never scrolls sideways, whatever it holds. No network, no production reads. Run one scenario with
 * `tsx scripts/test-story-board-scroll-ui.ts column_scrolls_to_its_end`.
 */
import assert from "node:assert/strict";
import { build } from "esbuild";
import { chromium, type Page } from "playwright";
import fs from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const origin = "http://story-board-scroll.test";
const PUBLISHED_COUNT = 60;
const PAGE = 25;
const lineageOf = (index: number) => `board-story-${String(index).padStart(3, "0")}`;
/** A web address as long as the ones on real Stories: nothing in it is a place to break a line. */
const LONG = `https://news.example.org/${"averylongaddresswithoutanybreaks".repeat(5)}`;
const FIXTURE = {
  schema: "papyrus-story-board-fixture/1",
  stories: Array.from({ length: PUBLISHED_COUNT }, (_, index) => ({
    id: `${lineageOf(index)}-v1`, lineageId: lineageOf(index), title: `Published Story ${index + 1} has a headline long enough to take two or three lines`, slug: lineageOf(index),
    section: "news", type: "article", stage: "published", status: "published", language: "en", updatedAt: new Date(Date.UTC(2026, 11, 20) - index * 3_600_000).toISOString(),
  })),
  articles: [], announcements: {},
};
let bundle: Promise<string> | undefined;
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
import { addLocalPreviewStoryStepNote, createLocalPreviewContentItemVersions, createLocalPreviewStoryChecklist, dismissLocalPreviewFlag, localPreviewCopyEditFlags, setLocalPreviewStoryStep } from ${JSON.stringify(root + "lib/local-preview-seed")};
export const CONTENT_ITEM_COLUMN_PAGE_LIMIT = 25;
export const loadNewsroomContentItemStagePage = async (stage, nextToken) => {
  const all = createLocalPreviewContentItemVersions().filter((version) => version.stage === stage), from = Number(nextToken ?? 0), to = from + 25;
  await new Promise((resolve) => setTimeout(resolve, 60));
  return { versions: all.slice(from, to), nextToken: to < all.length ? String(to) : null };
};
export const loadNewsroomStoryByLineage = async (lineageId) => createLocalPreviewContentItemVersions().find((version) => version.lineageId === lineageId) ?? null;
export const loadNewsroomContentItemsChangedSince = async () => [];
export const loadStoryChecklistSteps = async (lineageId) => createLocalPreviewStoryChecklist(lineageId);
export const addStoryChecklistNote = async (lineageId, stepKey, text) => { window.fixtureSaves.push({ lineageId, stepKey, note: text }); addLocalPreviewStoryStepNote(lineageId, stepKey, text); };
export const saveStoryChecklistStep = async (lineageId, stepKey, state, input) => { window.fixtureSaves.push({ lineageId, stepKey, state, ...input }); setLocalPreviewStoryStep(lineageId, stepKey, state, input); };
export const loadCopyEditFlags = async (lineageId) => localPreviewCopyEditFlags(lineageId);
export const dismissCopyEditFlag = async (versionId, lineageId, findingId, reason) => { window.fixtureSaves.push({ lineageId, findingId, dismissReason: reason }); dismissLocalPreviewFlag(lineageId, findingId, reason); };
export const loadNewsroomAssignmentPage = async () => ({ items: [], nextToken: null });
export const loadEditorNewsroomSections = async () => [];
export const saveNewsroomAssignmentDesk = async () => undefined;
`;
const STUBS: Record<string, string> = {
  "news-desk-client-provider": "export const useOptionalNewsDeskClient = () => ({ shell: { phase: 'ready', auth: { status: 'signedIn' }, dashboard: { newsroomSections: [] } } });",
  "newsroom-access-gate": "export const NewsDeskAccessGate = () => null;",
  "newsroom-assignment-detail": "export const NewsroomAssignmentDetail = () => null;",
  "newsroom-ops-shell": "export const NewsroomOpsShell = ({ children, headerActions, pageTitle }) => <div className='newsroom-organizer' data-kanbus-theme='newspaper-gothic' data-color-mode={document.documentElement.dataset.colorMode || 'light'} data-sidebar-collapsed='true'><div className='organizer-workspace'><header className='organizer-topbar'><h1>{pageTitle}</h1><div className='organizer-header-actions'>{headerActions}</div></header><main className='organizer-main'>{children}</main></div></div>; export const NewsroomOpsStatusBanner = ({ children }) => <p role='alert'>{children}</p>;",
};

function browserBundle(): Promise<string> {
  bundle ??= build({
    absWorkingDir: root, bundle: true, write: false, platform: "browser", jsx: "automatic", logLevel: "silent",
    loader: { ".css": "empty", ".woff2": "empty", ".woff": "empty" },
    define: { "process.env.NODE_ENV": '"development"' },
    banner: { js: 'window.process = { env: { NODE_ENV: "development", NEXT_PUBLIC_PAPYRUS_LOCAL_PREVIEW: "1" } };' },
    plugins: [{ name: "fixture-boundaries", setup(builder) {
      builder.onResolve({ filter: /^next\/navigation$/ }, () => ({ path: "navigation", namespace: "fixture" }));
      builder.onResolve({ filter: /news-desk-taxonomy-client$/ }, (args) => /newsroom-board-view|use-linked-story|use-paged-content-item-versions|use-newsroom-desk-sections/.test(args.importer) ? { path: "board-client", namespace: "fixture" } : undefined);
      builder.onResolve({ filter: /story-checklist-client$/ }, () => ({ path: "board-client", namespace: "fixture" }));
      builder.onResolve({ filter: new RegExp(`/(${Object.keys(STUBS).join("|")})$`) }, (args) => ({ path: args.path.split("/").pop()!, namespace: "fixture-stub" }));
      builder.onLoad({ filter: /.*/, namespace: "fixture" }, ({ path }) => ({ contents: path === "navigation" ? NAVIGATION : BOARD_CLIENT, loader: "js", resolveDir: root }));
      builder.onLoad({ filter: /.*/, namespace: "fixture-stub" }, ({ path }) => ({ contents: STUBS[path], loader: "jsx", resolveDir: root }));
    } }],
    stdin: { resolveDir: root, loader: "tsx", sourcefile: "story-board-scroll-fixture.tsx", contents: `
import { createRoot } from "react-dom/client";
window.fixtureSaves = [];
import { NewsroomBoardView } from "./components/newsroom-board-view";
createRoot(document.getElementById("root")).render(<NewsroomBoardView subject="contentItem" />);
` },
  }).then((result) => result.outputFiles[0].text);
  return bundle;
}

async function setup(path: string, width = 1440, height = 1000, mode: "light" | "dark" = "light") {
  const script = await browserBundle();
  const styles = await stylesheet();
  const browser = await chromium.launch({ args: ["--no-proxy-server"], executablePath: process.env.PAPYRUS_CHROMIUM_PATH || undefined });
  const page = await browser.newPage({ viewport: { width, height } });
  page.setDefaultTimeout(15_000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  // Normal motion on purpose: the board's card animation is what took the scroll position away.
  await page.addInitScript((fixture) => { (window as unknown as Record<string, unknown>).__PAPYRUS_STORY_FIXTURE__ = fixture; }, FIXTURE);
  await page.emulateMedia({ colorScheme: mode });
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/fixture.js") return route.fulfill({ contentType: "text/javascript", body: script });
    return route.fulfill({ contentType: "text/html", body: `<html data-color-mode="${mode}" class="${mode === "dark" ? "dark" : "light-theme"}"><head><meta name="viewport" content="width=device-width"><style>${styles}</style></head><body><div id="root"></div><script src="/fixture.js"></script></body></html>` });
  });
  await page.goto(`${origin}${path}`);
  return { browser, page, errors };
}

const board = "/newsroom/articles";
const column = (page: Page) => page.locator('.kb-column[data-column-key$="published"] .kb-column-scroll');

const scenarios: Record<string, () => Promise<void>> = {
  /** Steady wheel scrolling reaches the last Story, through two more pages of cards, and never jumps back. */
  async column_scrolls_to_its_end() {
    const { browser, page, errors } = await setup(board);
    try {
      await column(page).locator(".issue-card").first().waitFor();
      await page.waitForTimeout(700);
      await column(page).hover();
      const last = column(page).locator(`.issue-card[data-issue-id="contentItem:${lineageOf(PUBLISHED_COUNT - 1)}"]`);
      let before = 0;
      for (let turn = 0; turn < 150 && !(await last.count()); turn += 1) {
        await page.mouse.wheel(0, 200);
        await page.waitForTimeout(50);
        const now = await column(page).evaluate((element) => element.scrollTop);
        assert.ok(now >= before - 20, `the column jumped back from ${Math.round(before)}px to ${Math.round(now)}px`);
        before = now;
      }
      assert.equal(await last.count(), 1, `the last of ${PUBLISHED_COUNT} Stories (pages of ${PAGE}) is reached`);
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },
  /** A column stays a scroller, at its place, while Kanbus animates cards. */
  async moving_cards_keep_the_place() {
    const { browser, page } = await setup(board);
    try {
      await column(page).locator(".issue-card").first().waitFor();
      await page.waitForTimeout(700);
      const top = await column(page).evaluate((element) => {
        element.scrollTop = 600;
        element.closest(".kb-grid")!.classList.add("is-flipping");
        return { top: element.scrollTop, overflow: getComputedStyle(element).overflowY };
      });
      assert.deepEqual(top, { top: 600, overflow: "auto" });
    } finally { await browser.close(); }
  },
  /** A link to a Story further down than the loaded page opens its panel; the column is not read to its end for it, and closing the panel leaves the plain board. */
  async link_opens_a_story_not_loaded() {
    const old = lineageOf(PUBLISHED_COUNT - 5);
    for (const width of [375, 1440]) {
      const { browser, page, errors } = await setup(`${board}?open=${encodeURIComponent(`contentItem:${old}`)}`, width);
      try {
        const panel = page.locator(".kb-issue-detail");
        await panel.locator("[data-newsroom-article-headline]").first().waitFor();
        assert.match(await panel.innerText(), new RegExp(`Published Story ${PUBLISHED_COUNT - 4} `));
        assert.equal(await page.locator(`.issue-card[data-issue-id="contentItem:${old}"]`).count(), 0, "its column was not read down to it");
        assert.equal(await page.locator("[data-board-link-problem]").count(), 0);
        await panel.locator(".kb-detail-close").click();
        await panel.waitFor({ state: "detached" });
        assert.equal(new URL(page.url()).search, "");
        assert.deepEqual(errors, []);
      } finally { await browser.close(); }
    }
  },
  /** A link that names no Story says so above the board instead of showing the bare board. */
  async link_to_no_story_says_so() {
    const { browser, page, errors } = await setup(`${board}?open=${encodeURIComponent("contentItem:no-such-story")}`);
    try {
      const problem = page.locator("[data-board-link-problem]");
      await problem.waitFor();
      assert.match(await problem.innerText(), /not on the board/);
      assert.ok(await page.locator(".issue-card").count() > 0, "the board is still there");
      assert.equal(await page.locator(".kb-issue-detail").count(), 0);
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  },
  /** Each piece of text in the open Story's panel in turn becomes a long web address: the panel is never wider than its frame, and controls keep whole words. */
  async panel_never_scrolls_sideways() {
    for (const width of [375, 1024, 1440]) {
      const { browser, page } = await setup(`${board}?open=${encodeURIComponent(`contentItem:${lineageOf(0)}`)}`, width);
      try {
        const panel = page.locator(".kb-issue-detail");
        await panel.locator("[data-newsroom-article-view=preview]").waitFor();
        await panel.locator("[data-story-checklist] [data-step-key]").first().waitFor();
        for (const step of await panel.locator("[data-step-toggle]").all()) await step.click();   // the folded details must fit too
        for (const view of ["preview", "edit", "trail", "references"]) {
          await panel.locator(`[data-newsroom-article-view=${view}]`).click();
          await page.waitForTimeout(300);
          const found = await panel.evaluate((element, long) => {
            element.querySelectorAll("details").forEach((details) => { details.open = true; });
            const wide: string[] = element.scrollWidth - element.clientWidth > 1 ? ["as it opens"] : [];
            const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
            const texts: Text[] = [];
            while (walker.nextNode()) if ((walker.currentNode as Text).data.trim()) texts.push(walker.currentNode as Text);
            for (const text of texts) {
              if (!text.parentElement?.getClientRects().length || text.parentElement.closest("option,textarea,script,style,button")) continue;   // a button's words are ours and short
              const words = text.data;
              text.data = long;
              if (element.scrollWidth - element.clientWidth > 1) wide.push(words.trim().slice(0, 60));
              text.data = words;
            }
            const close = element.querySelector(".kb-detail-close")!.getBoundingClientRect();
            const split = [...element.querySelectorAll<HTMLElement>("[data-newsroom-article-view]")].filter((button) => button.getBoundingClientRect().height > 50).map((button) => button.innerText);
            return { wide, checked: texts.length, split, closeIsUpright: close.width >= close.height };
          }, LONG);
          assert.ok(found.checked > 50, `${width}px ${view}: the panel has text to check`);
          assert.deepEqual({ wide: found.wide, split: found.split, closeIsUpright: found.closeIsUpright }, { wide: [], split: [], closeIsUpright: true }, `${width}px ${view}`);
        }
      } finally { await browser.close(); }
    }
  },
  /** The preview is set for reading (PPY-85699f): the body at the 18px published articles use, the headline and deck above it in size. */
  async preview_is_at_reading_size() {
    for (const width of [375, 1440]) {
      const { browser, page } = await setup(`${board}?open=${encodeURIComponent(`contentItem:${lineageOf(0)}`)}`, width);
      try {
        const size = (selector: string) => page.locator(`[data-newsroom-article-preview] ${selector}`).first().evaluate((element) => parseFloat(getComputedStyle(element).fontSize));
        await page.locator("[data-newsroom-article-preview] [data-markus-preview] p").first().waitFor();
        const body = await size("[data-markus-preview] p");
        assert.ok(body >= 18, `${width}px: the body is ${body}px`);
        assert.ok(await size("[data-newsroom-article-headline]") > body * 1.5, `${width}px: the headline stands above the body`);
      } finally { await browser.close(); }
    }
  },
};

void (async () => {
  const wanted = process.argv[2] ?? "all";
  for (const name of wanted === "all" ? Object.keys(scenarios) : [wanted]) {
    assert(scenarios[name], `unknown scenario ${name}`);
    await scenarios[name]();
    console.log(`Story board scroll scenario passed: ${name}`);
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
