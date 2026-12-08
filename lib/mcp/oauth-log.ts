// One structured diagnostic line for an MCP OAuth failure that answers 503.
// Only the step, identity kind, error name and a scrubbed, truncated message are
// logged: never a token, code, cookie, verifier, CSRF value or request body.
const JWT_LIKE = /[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*/g;
const BEARER = /\b(Bearer|Basic)\s+\S+/gi;

export function scrubOAuthMessage(message: string): string {
  return message.replace(JWT_LIKE, "[jwt]").replace(BEARER, "$1 [redacted]").slice(0, 300);
}

export function logOAuthUnavailable(step: string, error: unknown, kind?: "staff" | "reader") {
  const err = error as { name?: unknown; message?: unknown } | null;
  const errorName = typeof err?.name === "string" ? err.name : typeof error;
  const message = scrubOAuthMessage(typeof err?.message === "string" ? err.message : String(error));
  try {
    console.error(JSON.stringify({ event: "papyrus_mcp_oauth_unavailable", step, ...(kind ? { kind } : {}), errorName, message }));
  } catch { /* logging must never change the response */ }
}
