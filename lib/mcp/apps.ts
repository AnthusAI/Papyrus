/** Optional MCP Apps. Tool results remain unchanged for hosts without app support.
 *
 * One app, `ui://papyrus/app`, is attached to the `papyrus` tool. It holds the views in `lib/mcp/views` (story, reference, queue, preview) and draws the one the result names in
 * `_meta.papyrus.view`; a result that names none draws nothing. A view reads through `papyrus` and changes records through `papyrus_write`, both with `argv`, so it
 * needs no tool of its own. The commands it may offer come from the tools function in `_meta.papyrus.availableCommands` (the site's grammar words).
 *
 * The preview view draws a Story in the site's own layout, so the resource lists as places to load stylesheets, fonts and pictures from the site's public origin and the picture
 * preview host (`previewDomains` of the deployment output), and nothing else: it adds no connect or frame domain of its own (`connectDomains` holds only the upload host, when the site has one).
 *
 * The app declares the inline and fullscreen display modes and every view opens inline. The expand button, shown only where the host offers fullscreen, asks for it
 * from a click, and Claude shows that beside the conversation; a host that offers only inline draws the compact layout and no expand button.
 *
 * What the view may reach (its `csp`): it loads from the site's public origin and picture preview host only (`resourceDomains`, the draft preview), and it may connect to one host only, the site's own storage host
 * (`uploadOrigin`), so a picture a person drops in the view goes straight to the upload slot `papyrus_write images uploads create` issued (Ryan, 2026-12-11; PPY-c08b0b).
 * Why that is safe: the view holds no credential and can only `PUT` to an address the site signed after the staff and tenant checks, for one private key under
 * `newsroom/payloads/`, one type and one length, for ten minutes; the bytes are checked again when the candidate is recorded, and nothing is public before apply.
 * Why the storage host and not a route on the site: the bytes would otherwise pass through a function (6 MB) or the tools transport (1 MiB), under the 10 MB limit.
 * A site whose outputs name no storage host serves an empty list, and the view says to use the command line. */
import { appHtml } from "./views/app";

const appUri = "ui://papyrus/app";
const mimeType = "text/html;profile=mcp-app";

/** The site's settings the app's description depends on: the storage host its upload slots are on (`uploadOrigin`) and the places the draft preview loads from (`previewDomains`). */
export type McpAppOptions = { uploadOrigin?: string; previewDomains?: string[] };

/** The places the preview may load from: exact HTTPS origins, each once. Anything else is a deployment error, never quietly dropped. */
export function previewResourceDomains(domains: string[] = []): string[] {
  for (const domain of domains) {
    let url: URL;
    try { url = new URL(domain); } catch { throw new Error("MCP App resource domains must be exact HTTPS origins"); }
    if (url.protocol !== "https:" || url.origin !== domain) throw new Error("MCP App resource domains must be exact HTTPS origins");
  }
  return [...new Set(domains)];
}

function appUi(settings: McpAppOptions) { return { csp: { connectDomains: settings.uploadOrigin ? [settings.uploadOrigin] : [], resourceDomains: previewResourceDomains(settings.previewDomains) } }; }

export function listMcpAppResources(options: McpAppOptions = {}) {
  return [{ uri: appUri, name: "Papyrus app", mimeType, _meta: { ui: appUi(options) } }];
}

export function withMcpAppMetadata<T extends { name: string; [key: string]: unknown }>(tool: T): T & { _meta?: { ui: { resourceUri: string } } } {
  if (tool.name !== "papyrus") return tool;
  return { ...tool, _meta: { ...(typeof tool._meta === "object" && tool._meta ? tool._meta : {}), ui: { resourceUri: appUri } } };
}

export function readMcpAppResource(uri: string, options: McpAppOptions = {}) {
  if (uri !== appUri) throw new Error("Unknown MCP App resource");
  return { contents: [{ uri, mimeType, _meta: { ui: appUi(options) }, text: appHtml }] };
}
