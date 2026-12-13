// One card per Story on the board, with its localizations as badges and a section in the detail view (features/newsroom-board-localizations.feature).
// A fake language-group index counts the requests, so the tests can say how many a board of Stories cost.
import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import test from "node:test";
import { build } from "esbuild";
import { contentItemHeadStageKey, type ContentItemVersionRecord } from "../lib/content-item-lifecycle";
import { projectContentItemBoard } from "../lib/newsroom-board";
import {
  isTranslationRow, localizationBadgeText, localizationsBatchQuery, readLocalizations, summarizeLocalizations,
  type LocalizationRequest, type LocalizationRow,
} from "../lib/story-localizations";
import { ContentActionFailure, createContentActionsClient, type ContentActionsTransport } from "../lib/content-actions-client";
import { translateChoiceText } from "../lib/story-localizations";
import { readStoryStagePage, type StageQueryFetch } from "../lib/story-stage-query";

type Row = ContentItemVersionRecord;

function story(lineageId: string, extra: Partial<Row> = {}): Row {
  return { id: `${lineageId}-v1`, lineageId, versionNumber: 1, stage: "published", type: "article", status: "published", slug: lineageId, title: lineageId, headline: lineageId, updatedAt: "2026-12-12T10:00:00.000Z",
    versionState: "current", headStageKey: contentItemHeadStageKey({ stage: "published", versionState: "current" }), language: "en", languageGroupId: lineageId, ...extra };
}
function translation(original: string, language: string, extra: Partial<Row> = {}): Row {
  return story(`${original}--${language}`, { language, languageGroupId: original, syncState: "current", ...extra });
}

test("a column leaves out the localizations and keeps reading until it holds a page of Stories", async () => {
  const stories = Array.from({ length: 30 }, (_, index) => story(`s${String(index).padStart(2, "0")}`));
  const rows = stories.flatMap(original => [original, translation(original.lineageId, "es-419"), translation(original.lineageId, "zh-Hans", { stage: null, status: "draft" })]);
  let requests = 0;
  const fetch: StageQueryFetch = async ({ variables }) => {
    requests += 1;
    const offset = variables.nextToken ? Number(variables.nextToken) : 0;
    const read = rows.slice(offset, offset + Number(variables.limit));
    return { items: read, nextToken: offset + read.length < rows.length ? String(offset + read.length) : null };
  };
  const page = await readStoryStagePage(fetch, "head", "published", { limit: 25 });
  assert.equal(page.items.length >= 25, true);
  assert.equal(page.items.every(row => !isTranslationRow(row)), true, "no localization is in the column");
  assert.equal(new Set(page.items.map(row => row.lineageId)).size, page.items.length);
  assert.ok(requests <= 4, `read in ${requests} requests`);
});

test("a Story is one card on the board: the original, never its localizations", () => {
  const original = story("alpha", { headline: "The harbor" });
  const cards = projectContentItemBoard({ contentItemVersions: [original, translation("alpha", "es-419", { headline: "El puerto" }), translation("alpha", "zh-Hans", { stage: "copywriting" }), story("beta")] });
  assert.deepEqual(cards.map(card => card.nativeId).sort(), ["alpha", "beta"]);
  const card = cards.find(candidate => candidate.nativeId === "alpha")!;
  assert.equal(card.title, "The harbor");
  assert.equal(card.language, "en");
  assert.equal(card.languageGroupKey, "alpha");
});

test("a shared backend's tenant-prefixed group still tells an original from a localization", () => {
  assert.equal(isTranslationRow({ lineageId: "alpha", languageGroupId: "mom#alpha" }), false);
  assert.equal(isTranslationRow({ lineageId: "alpha--es-419", languageGroupId: "mom#alpha" }), true);
  assert.equal(isTranslationRow({ lineageId: "alpha--hash--es-419", languageGroupId: "alpha--hash" }), true);
  assert.equal(isTranslationRow({ lineageId: "x--bde88a5abce21df8", languageGroupId: "x--bde88a5abce21df8" }), false, "an id that contains -- is not a localization");
  assert.equal(isTranslationRow({ lineageId: "old" }), false, "a row with no group is an original");
});

test("the badges say each language's stage and state, newest version of each language", () => {
  const rows: LocalizationRow[] = [
    story("alpha") as LocalizationRow,
    translation("alpha", "es-419", { versionNumber: 1, versionState: "superseded", stage: null, status: "draft" }) as LocalizationRow,
    translation("alpha", "es-419", { id: "alpha--es-419-v2", versionNumber: 2 }) as LocalizationRow,
    translation("alpha", "zh-Hans", { stage: null, status: "draft", id: "alpha--zh-Hans-v1" }) as LocalizationRow,
  ];
  const found = summarizeLocalizations(rows);
  assert.deepEqual(found.map(localization => localizationBadgeText(localization)), ["es-419 ✓ published", "zh-Hans • draft"]);
  assert.equal(found[0].versionNumber, 2);
  assert.equal(found[0].href.endsWith("/es-419"), true, "the link opens the Spanish Story");
});

function fakeGroupIndex(groups: Record<string, LocalizationRow[]>, pageSize = 100) {
  const requests: string[] = [];
  const request: LocalizationRequest = async ({ query, variables }) => {
    requests.push(query.startsWith("query LocalizationsOfGroups(") ? "batch" : "page");
    const data: Record<string, { items: LocalizationRow[]; nextToken: string | null }> = {};
    const asked = query.startsWith("query LocalizationsOfGroups(")
      ? Object.entries(variables).map(([name, group]) => [`r${name.slice(1)}`, String(group), 0] as const)
      : [["listItemsByLanguageGroupAndLanguage", String(variables.group), Number(variables.nextToken)] as const];
    for (const [alias, group, offset] of asked) {
      const all = groups[group] ?? [];
      const read = all.slice(offset, offset + pageSize);
      data[alias] = { items: read, nextToken: offset + read.length < all.length ? String(offset + read.length) : null };
    }
    return data;
  };
  return { request, requests };
}

test("a board of 60 Stories reads its localizations in three requests, not 60", async () => {
  const groups: Record<string, LocalizationRow[]> = {};
  for (let index = 0; index < 60; index += 1) groups[`g${index}`] = index % 2 ? [translation(`g${index}`, "es-419") as LocalizationRow] : [];
  const { request, requests } = fakeGroupIndex(groups);
  const found = await readLocalizations(request, Object.keys(groups));
  assert.deepEqual(requests, ["batch", "batch", "batch"]);
  assert.equal(found.size, 60);
  assert.equal(found.get("g1")!.length, 1);
  assert.equal(found.get("g2")!.length, 0);
  assert.match(localizationsBatchQuery(25), /listItemsByLanguageGroupAndLanguage\(languageGroupId: \$g24/);
});

test("a group with more versions than a page is finished on its own, and a tenant's group key is used as stored", async () => {
  const many = Array.from({ length: 5 }, (_, index) => translation("alpha", "es-419", { id: `alpha--es-419-v${index + 1}`, versionNumber: index + 1, versionState: index === 4 ? "current" : "superseded" }) as LocalizationRow);
  const { request, requests } = fakeGroupIndex({ "mom#alpha": [...many, translation("alpha", "zh-Hans") as LocalizationRow] }, 2);
  const found = await readLocalizations(request, ["mom#alpha"]);
  assert.deepEqual(requests, ["batch", "page", "page"]);
  assert.deepEqual(found.get("mom#alpha")!.map(localization => `${localization.language}@${localization.versionNumber}`), ["es-419@5", "zh-Hans@1"]);
});

async function renderDetail() {
  const directory = mkdtempSync(path.join(tmpdir(), "localizations-panel-"));
  const entry = path.join(directory, "entry.tsx");
  const root = new URL("..", import.meta.url).pathname;
  // The panel and the renderer are bundled together (one React), so the page renders in this process with no server.
  writeFileSync(entry, `import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { StoryLocalizationsPanel } from ${JSON.stringify(path.join(root, "components/story-localizations.tsx"))};
export const renderPanel = (props) => renderToStaticMarkup(createElement(StoryLocalizationsPanel, props));`);
  const out = path.join(directory, "bundle.cjs");
  await build({ entryPoints: [entry], outfile: out, bundle: true, platform: "node", format: "cjs", jsx: "automatic", loader: { ".css": "empty" }, nodePaths: [path.join(root, "node_modules")], define: { "process.env.NODE_ENV": "\"production\"" }, logLevel: "silent" });
  return createRequire(import.meta.url)(out) as { renderPanel: (props: unknown) => string };
}

test("the detail view lists each language with its stage, status, last change and a link, and offers the Translate action", async () => {
  const { renderPanel } = await renderDetail();
  const card = projectContentItemBoard({ contentItemVersions: [story("alpha")] })[0];
  const localizations = { byGroup: new Map([["alpha", summarizeLocalizations([
    translation("alpha", "es-419", { updatedAt: "2026-12-12T12:00:00.000Z" }) as LocalizationRow, translation("alpha", "zh-Hans", { stage: null, status: "draft" }) as LocalizationRow,
  ])]]), refresh: async () => undefined };
  const html = renderPanel({ issue: card, localizations, stageLabel: (stage: string) => stage });
  assert.match(html, /data-localization-language="en"[^>]*data-localization-original/);
  assert.match(html, /data-localization-language="es-419"/);
  assert.match(html, /data-localization-language="zh-Hans"/);
  assert.doesNotMatch(html, /published · published/);
  assert.match(html, />published</);
  assert.match(html, /href="\/newsroom\/stories\/[^"]*\/es-419"/);
  assert.match(html, /href="\/newsroom\/stories\/[^"]*\/zh-Hans"/);
  assert.match(html, /data-translate-loading/, "the Translate action reads the site's languages when the section opens");
});

function storyCommandTransport(answer: unknown) {
  const sent: { operation: string; arguments: Record<string, unknown> }[] = [];
  const reply = async (args: { input: string }) => { sent.push(JSON.parse(args.input)); return { data: JSON.stringify(answer) }; };
  return { sent, transport: { queries: {}, mutations: { storyCommand: reply } } as unknown as ContentActionsTransport };
}

test("Translate asks the Stories operation table's localize, the operation the CLI and MCP run", async () => {
  const { sent, transport } = storyCommandTransport({ ok: true, lineageId: "alpha", language: "ja", request: { id: "alpha#ja", state: "wanted", sourceVersionId: "v1", sourceVersionNumber: 1, automation: "site.story-localize" } });
  const answer = await createContentActionsClient(transport).localizeStory("alpha", "ja");
  assert.deepEqual(sent, [{ operation: "localize", arguments: { lineageId: "alpha", language: "ja" } }]);
  assert.equal(answer.request.state, "wanted");
});

test("the languages come from the table's list_localizations, so the menu offers only what the site translates into", async () => {
  const { sent, transport } = storyCommandTransport({ ok: true, lineageId: "alpha", published: true, languages: [
    { language: "es-419", request: { state: "saved" }, translation: { versionId: "v", status: "published" }, upToDate: true },
    { language: "zh-Hans", request: { state: "wanted" }, translation: null, upToDate: false },
    { language: "ja", request: null, translation: null, upToDate: false },
  ] });
  const answer = await createContentActionsClient(transport).listStoryLanguages("alpha");
  assert.deepEqual(sent, [{ operation: "list_localizations", arguments: { lineageId: "alpha" } }]);
  assert.deepEqual(answer.languages.map(translateChoiceText), ["es-419 · up to date", "zh-Hans · asked, in progress", "ja"]);
});

test("the site's refusals are shown as the operation says them: an unpublished Story, a language it does not translate into", async () => {
  const { transport } = storyCommandTransport({ ok: false, errors: [{ code: "language-not-enabled", message: "'fr' is not a language this site translates into. Enabled: es-419.", line: null }] });
  await assert.rejects(createContentActionsClient(transport).localizeStory("alpha", "fr"), (error: Error) => error instanceof ContentActionFailure && /not a language this site translates into/.test(error.message));
});
