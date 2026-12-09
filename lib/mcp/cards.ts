/** Optional MCP Apps. Tool results remain unchanged for hosts without app support.
 *
 * One card, `ui://papyrus/card`, is attached to the `papyrus` tool. It renders a Story or a Reference when the result holds one and nothing for any other
 * result. It reads through `papyrus` and changes records through `papyrus_write`, both with `argv`, so it needs no tool of its own. The commands it may offer
 * come from the tools function in `_meta.papyrus.availableCommands` (the site's grammar words). */
import { readFileSync } from "node:fs";
import path from "node:path";

const cardUri = "ui://papyrus/card";
const mimeType = "text/html;profile=mcp-app";
const ui = { csp: { connectDomains: [], resourceDomains: [] } };

export function listMcpAppResources() {
  return [{ uri: cardUri, name: "Papyrus card", mimeType, _meta: { ui } }];
}

export function withMcpAppMetadata<T extends { name: string; [key: string]: unknown }>(tool: T): T & { _meta?: { ui: { resourceUri: string } } } {
  if (tool.name !== "papyrus") return tool;
  return { ...tool, _meta: { ...(typeof tool._meta === "object" && tool._meta ? tool._meta : {}), ui: { resourceUri: cardUri } } };
}

export function readMcpAppResource(uri: string) {
  if (uri !== cardUri) throw new Error("Unknown MCP App resource");
  return { contents: [{ uri, mimeType, _meta: { ui }, text: cardHtml() }] };
}

function cardHtml() {
  return readFileSync(path.join(process.cwd(), "lib", "mcp", "views", "card.html"), "utf8");
}
