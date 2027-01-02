export const MCP_CONNECTIONS_PATH = "/mcp/connections";

/** Show the link only where the configured MCP origin is the page's own origin, so the sign-in the page needs is present there. */
export function mcpConnectionsLinkVisible(outputs: { custom?: { mcpOAuth?: { origin?: string } } } | null | undefined, pageOrigin: string): boolean {
  return !!outputs?.custom?.mcpOAuth?.origin && outputs.custom.mcpOAuth.origin === pageOrigin;
}
