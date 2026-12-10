import { fetchClientMetadata, MetadataFetchRefused, metadataUrlRefusal, type MetadataFetchDependencies } from "./oauth-metadata-fetch";
import { safeMcpRedirect } from "./oauth-redirects";

export type ResolvedClient = { id: string; name: string; hostname: string; redirects: string[] };
export type ClientRefusal = { refusal: string };
const NAME_MAX = 200;
const FORBIDDEN_KEYS = ["client_secret", "client_secret_expires_at"];

/** A client ID is a metadata document URL. The document must name the same URL and describe a public client with safe redirects. */
export function parseClientMetadata(clientId: string, text: string): ResolvedClient | ClientRefusal {
  let document: unknown;
  try { document = JSON.parse(text); } catch { return { refusal: "not JSON" }; }
  if (!document || typeof document !== "object" || Array.isArray(document)) return { refusal: "not an object" };
  const value = document as Record<string, unknown>;
  if (value.client_id !== clientId) return { refusal: "client_id differs from the URL" };
  if (FORBIDDEN_KEYS.some(key => key in value)) return { refusal: "has a client secret" };
  if (value.token_endpoint_auth_method !== undefined && value.token_endpoint_auth_method !== "none") return { refusal: "not a public client" };
  const redirects = value.redirect_uris;
  if (!Array.isArray(redirects) || !redirects.length || !redirects.every(entry => typeof entry === "string" && safeMcpRedirect(entry))) return { refusal: "redirect_uris invalid" };
  if (value.grant_types !== undefined && !(Array.isArray(value.grant_types) && value.grant_types.includes("authorization_code"))) return { refusal: "grant_types invalid" };
  if (value.response_types !== undefined && !(Array.isArray(value.response_types) && value.response_types.includes("code"))) return { refusal: "response_types invalid" };
  if (value.client_name !== undefined && typeof value.client_name !== "string") return { refusal: "client_name invalid" };
  const hostname = new URL(clientId).hostname;
  const name = (typeof value.client_name === "string" ? value.client_name.trim().slice(0, NAME_MAX) : "") || hostname;
  return { id: clientId, name, hostname, redirects: redirects as string[] };
}

/** Resolves a CIMD client ID, caching only valid documents for as long as Cache-Control allows, at most one day. Failures are never cached. */
export function createClientMetadataResolver(dependencies: MetadataFetchDependencies & { clock?: () => number; onRefusal?: (reason: string) => void } = {}) {
  const cache = new Map<string, { client: ResolvedClient; until: number }>();
  const clock = dependencies.clock ?? Date.now;
  return {
    async resolve(clientId: string): Promise<ResolvedClient | ClientRefusal> {
      const now = clock();
      for (const [key, entry] of cache) if (entry.until <= now) cache.delete(key);
      const hit = cache.get(clientId);
      if (hit) return hit.client;
      const bad = metadataUrlRefusal(clientId);
      if (bad) return { refusal: bad };
      let fetched;
      try { fetched = await fetchClientMetadata(clientId, dependencies); }
      catch (error) {
        if (error instanceof MetadataFetchRefused) { dependencies.onRefusal?.(error.reason); return { refusal: error.reason }; }
        throw error;
      }
      const parsed = parseClientMetadata(clientId, fetched.text);
      if ("refusal" in parsed) { dependencies.onRefusal?.(parsed.refusal); return parsed; }
      if (fetched.cacheSeconds > 0) cache.set(clientId, { client: parsed, until: now + fetched.cacheSeconds * 1000 });
      return parsed;
    },
  };
}
export type ClientMetadataResolver = ReturnType<typeof createClientMetadataResolver>;
