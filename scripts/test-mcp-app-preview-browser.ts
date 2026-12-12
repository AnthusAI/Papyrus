import assert from "node:assert/strict";
import { chromium } from "playwright";
import { listMcpAppResources, readMcpAppResource } from "../lib/mcp/apps";
import { openHost } from "./mcp-app-host-fixture";

const origin = "https://news.example";
const html = readMcpAppResource(listMcpAppResources()[0].uri, { previewDomains: [origin] }).contents[0].text;
const commands = ["stories preview show", "stories show"];
const previewMeta = { papyrus: { view: "preview", availableCommands: commands } };
const stylesheets = [`${origin}/css/markus-vendor.css?v=1`, `${origin}/css/site-theme.css?v=1`, "https://elsewhere.example/css/other.css"];
const preview = (version: number, markup: string, extra: Record<string, unknown> = {}) => ({ preview: { lineageId: "story-1", title: "Fords and Crossings", dek: "Where roads meet rivers.", versionNumber: version, versionId: `story-1-v${version}`, versionState: "current", revision: `["t${version}",null]`, markup, stylesheets, bodyClass: "markus-body markus-site", origin, ...extra } });
const result = (version: number, markup: string, extra: Record<string, unknown> = {}) => ({ structuredContent: { ok: true, result: preview(version, markup, extra) }, _meta: previewMeta });
const article = (text: string) => `<nav class="markus-breadcrumbs"><ol><li><a href="/essays/">Essays</a></li></ol></nav><article class="markus-document"><h1>Fords and Crossings</h1><p>${text}</p><img src="/images/cover.png" alt="A ford at dawn"></article>`;
const hostile = `<article class="markus-document"><h1>Fords</h1><script>window.__ran = true</script><p id="clicky" onclick="window.__ran = true" onmouseover="window.__ran = true">Text of the draft.</p><a id="js" href="javascript:window.__ran = true">bad link</a><img src="x" onerror="window.__ran = true" alt=""><iframe src="https://elsewhere.example/frame"></iframe><object data="https://elsewhere.example/o"></object><form action="javascript:window.__ran = true"><button formaction="javascript:window.__ran = true">go</button></form></article>`;

async function onPage(page: import("playwright").Page, requested: string[] = []) {
  await page.route(`${origin}/**`, route => { requested.push(route.request().url()); return route.fulfill({ status: 200, contentType: route.request().url().endsWith(".png") ? "image/png" : "text/css", body: "" }); });
  await page.route("https://elsewhere.example/**", route => { requested.push(route.request().url()); return route.abort(); });
}

function previewHost(options: { current?: { version: number; markup: string }; width?: number; mode?: "inline" | "fullscreen" } = {}) {
  const asked: string[][] = [];
  let version = options.current?.version ?? 4;
  const toolCall = (tool: string, argv: string[]): unknown => {
    asked.push([tool, ...argv]);
    if (tool === "papyrus" && argv.join(" ").startsWith("stories preview show")) return result(version, article(`Text of version ${version}.`));
    if (tool === "papyrus" && argv.join(" ").startsWith("stories show")) return { structuredContent: { ok: true, result: { story: { id: "story-1-v3", lineageId: "story-1", title: "Fords and Crossings", stage: "copywriting", status: "draft", updatedAt: "2026-12-11T10:00:00Z" } } }, _meta: { papyrus: { view: "story", availableCommands: ["stories show"] } } };
    return { isError: true, structuredContent: { ok: false, error: { code: "unexpected", message: "Unexpected", usage: "" } } };
  };
  return { asked, toolCall, setVersion: (next: number) => { version = next; }, hostContext: { availableDisplayModes: ["inline", "fullscreen"], displayMode: options.mode ?? "inline", containerDimensions: { width: options.width ?? 700 } } };
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  try {
    // The saved version is drawn in the page, with the site's stylesheets loaded and the version in the header.
    const requested: string[] = [];
    const site = previewHost();
    const host = await openHost(browser, html, { hostContext: site.hostContext, toolInput: { argv: ["stories", "preview", "show", "story-1"] }, toolResult: result(3, article("Text of version 3.")), onToolCall: site.toolCall, onPage: page => onPage(page, requested) });
    const frame = host.frame;
    await frame.getByRole("heading", { name: "Fords and Crossings", level: 1 }).first().waitFor();
    await frame.getByText("Version 3", { exact: true }).waitFor();
    await frame.getByText("Text of version 3.").waitFor();
    assert.deepEqual(await frame.locator("link[data-preview]").evaluateAll(links => links.map(link => (link as HTMLLinkElement).href)), stylesheets.slice(0, 2), "only stylesheets on the site's own origin are loaded");
    assert.ok(requested.includes(`${origin}/css/site-theme.css?v=1`) && !requested.some(address => address.includes("elsewhere.example")), requested.join(", "));
    assert.equal(await frame.locator(".draft-site.markus-site").count(), 1, "the site's body classes are on the article's wrapper, not on the view's own page");
    assert.equal(await frame.locator("body").evaluate(body => body.classList.contains("markus-site")), false);
    assert.equal(await frame.locator("img[alt='A ford at dawn']").getAttribute("src"), `${origin}/images/cover.png`, "a relative picture address is made absolute on the site's origin");

    // A new result for the same Story replaces what is shown: the new version number and the new text.
    await host.page.evaluate(params => document.querySelector("iframe")!.contentWindow!.postMessage({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params }, "*"), result(4, article("Text of version 4.")));
    await frame.getByText("Version 4", { exact: true }).waitFor();
    await frame.getByText("Text of version 4.").waitFor();
    assert.equal(await frame.getByText("Text of version 3.").count(), 0);
    assert.equal(await frame.getByText("Version 3", { exact: true }).count(), 0);
    assert.equal(await frame.locator("link[data-preview]").count(), 2, "the stylesheets are not added again");

    // Refresh asks for the draft again and draws what comes back.
    site.setVersion(5);
    await frame.getByRole("button", { name: "Refresh" }).click();
    await frame.getByText("Version 5", { exact: true }).waitFor();
    await frame.getByText("Text of version 5.").waitFor();
    assert.deepEqual(site.asked.at(-1), ["papyrus", "stories", "preview", "show", "story-1"]);

    // The header's link opens the Story's card in the same view, the site's styles are taken off, and Back returns to the preview.
    await frame.getByRole("button", { name: "Story card" }).click();
    await frame.getByText("Copywriting").or(frame.getByText("copywriting")).first().waitFor();
    assert.equal(await frame.locator("link[data-preview]").count(), 0);
    assert.equal(await frame.locator("body").evaluate(body => body.classList.contains("previewing")), false);
    await frame.getByRole("button", { name: "Back" }).click();
    await frame.getByText("Text of version 5.").waitFor();
    assert.equal(await frame.locator("link[data-preview]").count(), 2);

    // A link in the article opens through the host, never in the view.
    await frame.getByRole("link", { name: "Essays" }).click();
    await host.page.waitForFunction(() => (window as any).calls.some((message: any) => message.method === "ui/open-link"));
    assert.deepEqual((await host.calls()).filter(message => message.method === "ui/open-link").at(-1).params, { url: `${origin}/essays/` });
    assert.doesNotMatch(JSON.stringify(await host.calls()), /Bearer|authorization/i);

    // Expand asks for the fullscreen mode from a click, like the other views.
    await frame.getByRole("button", { name: "Expand" }).click();
    await host.page.waitForFunction(() => (window as any).calls.some((message: any) => message.method === "ui/request-display-mode"));
    assert.deepEqual((await host.calls()).find(message => message.method === "ui/request-display-mode").params, { mode: "fullscreen" });
    await host.page.close();

    // A script, an event attribute, a frame, an object or an address that runs code in a draft never reaches the page.
    const quiet = previewHost();
    const unsafe = await openHost(browser, html, { hostContext: quiet.hostContext, toolResult: result(3, hostile), onToolCall: quiet.toolCall, onPage: page => onPage(page) });
    await unsafe.frame.getByText("Text of the draft.").waitFor();
    const inside = unsafe.frame.locator(".draft-article");
    for (const selector of ["script", "iframe", "object", "[onclick]", "[onmouseover]", "[onerror]"]) assert.equal(await inside.locator(selector).count(), 0, selector);
    assert.equal(await inside.locator("#js").getAttribute("href"), null);
    assert.equal(await inside.locator("form").getAttribute("action"), null);
    assert.equal(await inside.locator("button").getAttribute("formaction"), null);
    await unsafe.frame.locator("#clicky").click();
    await unsafe.frame.locator("#js").click();
    assert.equal(await unsafe.frame.locator("body").evaluate(() => (window as any).__ran), undefined, "nothing in the draft ran");
    await unsafe.page.close();

    // In a narrow panel the compact layout draws the same article.
    const panel = previewHost({ width: 380 });
    const narrow = await openHost(browser, html, { hostContext: panel.hostContext, toolResult: result(3, article("Text of version 3.")), onToolCall: panel.toolCall, width: 380, onPage: page => onPage(page) });
    await narrow.frame.getByText("Text of version 3.").waitFor();
    assert.equal(await narrow.frame.locator("body").evaluate(body => body.classList.contains("compact")), true);
    await narrow.page.close();

    // A result that is not a preview draws nothing and does not leave the site's styles behind.
    const plain = previewHost();
    const none = await openHost(browser, html, { hostContext: plain.hostContext, toolResult: { structuredContent: { ok: true, result: { text: "hello" } }, _meta: { papyrus: { view: "nothing", availableCommands: [] } } }, onToolCall: plain.toolCall, onPage: page => onPage(page) });
    assert.equal(await none.frame.locator("link[data-preview]").count(), 0);
    await none.page.close();
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
