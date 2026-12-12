import type { Browser, Page } from "playwright";

/** A host for the MCP app, in a Playwright page: it answers the app's `ui/initialize` with a host context, posts the tool input and result once the app says it is
 * initialized, answers `ui/request-display-mode` and `ui/update-model-context`, and sends every `tools/call` to `onToolCall`, which runs in Node. The messages the app
 * sent are in `calls()`. */
export type HostOptions = {
  hostContext?: Record<string, unknown>;
  toolInput?: Record<string, unknown>;
  toolResult?: Record<string, unknown>;
  onToolCall?: (tool: string, argv: string[]) => unknown;
  width?: number;
  height?: number;
  deviceScaleFactor?: number;
  colorScheme?: "light" | "dark";
  /** Runs on the page before the app loads, to answer the network requests the app makes (the preview loads the site's stylesheets and pictures). */
  onPage?: (page: Page) => Promise<void>;
  /** Open the host page on localhost (a secure context, as a real host's page is), so the app can use `crypto.subtle`. */
  secure?: boolean;
};

export async function openHost(browser: Browser, html: string, options: HostOptions): Promise<{ page: Page; frame: ReturnType<Page["frameLocator"]>; calls: () => Promise<any[]> }> {
  const page = await (await browser.newContext({ deviceScaleFactor: options.deviceScaleFactor ?? 1, colorScheme: options.colorScheme ?? "light" })).newPage();
  page.setDefaultTimeout(5000);
  page.on("pageerror", error => console.error(error));
  if (options.onPage) await options.onPage(page);
  await page.exposeFunction("hostToolCall", (tool: string, argv: string[]) => (options.onToolCall ?? (() => ({ isError: true, structuredContent: { ok: false, error: { code: "unexpected", message: "Unexpected call", usage: "" } } })))(tool, argv));
  if (options.secure) { await page.route("http://localhost/", route => route.fulfill({ contentType: "text/html", body: "<!doctype html>" })); await page.goto("http://localhost/"); }
  await page.setContent(`<iframe title="app" style="width:${options.width ?? 800}px;height:${options.height ?? 700}px"></iframe>`);
  await page.evaluate(() => { (window as any).__name = (value: unknown) => value; });
  await page.evaluate(({ source, hostContext, toolInput, toolResult }) => {
    const frame = document.querySelector("iframe")!;
    (window as any).calls = [];
    window.addEventListener("message", async event => {
      const msg = event.data;
      (window as any).calls.push(msg);
      const reply = (result: unknown) => frame.contentWindow!.postMessage({ jsonrpc: "2.0", id: msg.id, result }, "*");
      if (msg.method === "ui/initialize") reply({ protocolVersion: "2026-01-26", hostCapabilities: {}, hostInfo: { name: "fixture", version: "1" }, hostContext });
      if (msg.method === "ui/request-display-mode") reply({ mode: msg.params.mode });
      if (msg.method === "ui/update-model-context") reply({});
      if (msg.method === "ui/notifications/initialized") {
        if (toolInput) frame.contentWindow!.postMessage({ jsonrpc: "2.0", method: "ui/notifications/tool-input", params: { arguments: toolInput } }, "*");
        if (toolResult) frame.contentWindow!.postMessage({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params: toolResult }, "*");
      }
      if (msg.method === "tools/call") reply(await (window as any).hostToolCall(msg.params.name, msg.params.arguments.argv));
    });
    frame.srcdoc = source;
  }, { source: html, hostContext: options.hostContext ?? {}, toolInput: options.toolInput ?? null, toolResult: options.toolResult ?? null });
  return { page, frame: page.frameLocator("iframe"), calls: () => page.evaluate(() => (window as any).calls) };
}
