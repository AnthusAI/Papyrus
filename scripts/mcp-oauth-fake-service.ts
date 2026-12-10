import { randomBytes } from "node:crypto";

type Row = { client: string; client_name: string; redirect: string; resource: string; challenge: string; host_state: string; csrf: string; secret: string; status: string; expires: number;
  principal: { kind: "staff" | "reader"; subject?: string; siteSubject?: string } | null; upstream_expiry?: number; upstreamCode?: string; provider?: { state: string; nonce: string; verifier: string } | null };
const id = () => randomBytes(32).toString("base64url");
const challengeOf = (verifier: string) => verifier.split("").reverse().join("");

/** An in-memory stand-in for the private grant service that follows its pending-request rules, for local HTTP and browser checks. */
export function fakeGrantService() {
  const rows = new Map<string, Row>();
  const log: Record<string, unknown>[] = [];
  const clock = { now: Math.floor(Date.now() / 1000) };
  let codes = 0;
  const lookup = (handle: unknown, allow = ["open", "signed_in"]) => {
    const [key, secret] = String(handle).split(".");
    const row = rows.get(key);
    return row && row.secret === secret && allow.includes(row.status) && clock.now < row.expires ? { key, row } : null;
  };
  const gone = { error: "invalid_grant" };
  const invoke = async (request: Record<string, unknown>): Promise<Record<string, unknown>> => {
    log.push(request);
    switch (request.operation) {
      case "pending_create": { const key = id(), secret = id();
        rows.set(key, { client: String(request.client), client_name: String(request.client_name), redirect: String(request.redirect), resource: String(request.resource), challenge: String(request.challenge), host_state: String(request.host_state), csrf: id(), secret, status: "open", expires: clock.now + 600, principal: null });
        return { handle: `${key}.${secret}` }; }
      case "pending_read": { const found = lookup(request.handle); if (!found) return gone; const { row } = found;
        return { client: row.client, client_name: row.client_name, redirect: row.redirect, resource: row.resource, host_state: row.host_state, csrf: row.csrf, status: row.status, expires: row.expires,
          identity: row.principal ? { kind: row.principal.kind, subject: row.principal.subject ?? row.principal.siteSubject } : null }; }
      case "pending_provider_start": { const found = lookup(request.handle, ["open"]); if (!found) return gone;
        found.row.provider = { state: id(), nonce: id(), verifier: id() };
        return { provider_state: found.row.provider.state, nonce: found.row.provider.nonce, code_challenge: challengeOf(found.row.provider.verifier) }; }
      case "pending_provider_complete": { const found = lookup(request.handle, ["open"]); const provider = found?.row.provider;
        if (!found || !provider || provider.state !== request.provider_state || !request.upstream_code) return gone;
        found.row.provider = null; found.row.upstreamCode = String(request.upstream_code); found.row.status = "signed_in";
        found.row.principal = { kind: "staff", subject: "newsroom account" };
        return invoke({ operation: "pending_read", handle: request.handle }); }
      case "pending_approve": { const found = lookup(request.handle); if (!found) return gone; const { row } = found;
        if (!request.principal) {
          if (request.kind !== "staff" || !row.upstreamCode) return gone;
          row.status = "consumed"; row.principal = null; row.upstreamCode = undefined;
          return { code: `code-${++codes}-staff-via-issue_staff` };
        }
        const principal = request.principal as Row["principal"];
        if (!principal || principal.kind !== request.kind) return gone;
        row.status = "consumed"; row.principal = null; row.upstreamCode = undefined;
        return { code: `code-${++codes}-${principal.kind}-${principal.subject ?? principal.siteSubject}` }; }
      case "pending_deny": { const found = lookup(request.handle); if (!found) return gone; 
        found.row.status = "denied"; found.row.principal = null; found.row.upstreamCode = undefined; return {}; }
      default: return {};
    }
  };
  return { invoke, log, clock, rows, operations: (name: string) => log.filter(entry => entry.operation === name) };
}

export const stubClientId = "https://client.test/app.json";
/** A stand-in for the client metadata resolver in the older route checks: the named client IDs resolve to the given redirects. */
export function stubClients(redirects: Record<string, string[]>) {
  return { resolve: async (id: string) => Object.hasOwn(redirects, id) ? { id, name: "Test App", hostname: new URL(id).hostname, redirects: redirects[id] } : { refusal: "unknown client" } };
}
