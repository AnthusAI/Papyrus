/**
 * The newsroom's normal Google sign-in can carry one opaque value through the redirect. This is the only value that sends a
 * returning browser back to MCP consent, and the destination is fixed here: nothing in the URL or the value chooses a path.
 */
export const MCP_RESUME_STATE = "papyrus-mcp-resume";
export const MCP_RESUME_PATH = "/mcp/authorize";

export function mcpResumePath(customState: unknown): string | null {
  return customState === MCP_RESUME_STATE ? MCP_RESUME_PATH : null;
}
