/** Optional MCP Apps. Tool results remain unchanged for hosts without app support.
 *
 * One app, `ui://papyrus/app`, is attached to the `papyrus` tool. It holds the views in `lib/mcp/views` (story, reference, queue) and draws the one the result names in
 * `_meta.papyrus.view`; a result that names none draws nothing. A view reads through `papyrus` and changes records through `papyrus_write`, both with `argv`, so it
 * needs no tool of its own. The commands it may offer come from the tools function in `_meta.papyrus.availableCommands` (the site's grammar words).
 *
 * The app declares the inline and fullscreen display modes and every view opens inline. The expand button, shown only where the host offers fullscreen, asks for it
 * from a click, and Claude shows that beside the conversation; a host that offers only inline draws the compact layout and no expand button. */
import { appHtml } from "./views/app";

const appUri = "ui://papyrus/app";
const mimeType = "text/html;profile=mcp-app";
const ui = { csp: { connectDomains: [], resourceDomains: [] } };

export function listMcpAppResources() {
  return [{ uri: appUri, name: "Papyrus app", mimeType, _meta: { ui } }];
}

export function withMcpAppMetadata<T extends { name: string; [key: string]: unknown }>(tool: T): T & { _meta?: { ui: { resourceUri: string } } } {
  if (tool.name !== "papyrus") return tool;
  return { ...tool, _meta: { ...(typeof tool._meta === "object" && tool._meta ? tool._meta : {}), ui: { resourceUri: appUri } } };
}

export function readMcpAppResource(uri: string) {
  if (uri !== appUri) throw new Error("Unknown MCP App resource");
  return { contents: [{ uri, mimeType, _meta: { ui }, text: appHtml }] };
}
