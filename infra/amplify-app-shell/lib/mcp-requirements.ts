/**
 * What a site's production branch must carry when `cms.mcp.enabled` is true (docs/mcp.md "Turn it on for a site"). The stack checks its
 * own production variables against this list at synth, so a change that drops one fails `papyrus-infra synth` instead of shipping a
 * console whose consent page answers "Authorization unavailable". The backend repeats the check when it builds (planMcpOAuth).
 */
export const MCP_REQUIRED_VARIABLES = [
  "PAPYRUS_ENABLE_MCP",
  "PAPYRUS_MCP_INVOKER_ROLE_ARN",
  "PAPYRUS_MCP_OAUTH_CLIENTS",
  // The consent and staff sign-in sealing secret. The stack creates it whenever MCP is on, with or without Prospectus reader accounts.
  "PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER",
] as const;

/** The names MCP needs that `environment` lacks, plus "a console origin" when neither origin variable is set. Empty means complete. */
export function missingMcpRequirements(environment: Record<string, unknown>): string[] {
  const present = (name: string) => {
    const value = environment[name];
    return value !== undefined && value !== null && !(typeof value === "string" && value.trim() === "");
  };
  const missing: string[] = MCP_REQUIRED_VARIABLES.filter(name => !present(name));
  if (!present("PAPYRUS_CONSOLE_ORIGIN") && !present("PAPYRUS_SITE_ORIGIN")) missing.push("PAPYRUS_CONSOLE_ORIGIN or PAPYRUS_SITE_ORIGIN");
  return missing;
}

/** Throws at synth when MCP is on and the production branch would lack something it needs. */
export function assertMcpRequirements(siteId: string, mcpEnabled: boolean, environment: Record<string, unknown>): void {
  if (!mcpEnabled) return;
  const missing = missingMcpRequirements(environment);
  if (missing.length > 0) {
    throw new Error(`${siteId}: cms.mcp.enabled is true but the production branch would lack ${missing.join(", ")}; MCP sign-in would be unavailable. Nothing was synthesized.`);
  }
}
