import { createHash, timingSafeEqual } from "node:crypto";
import { INTERIM_SUBJECT_PATTERN, SITE_SUBJECT_PATTERN, interimSubjectsAllowed } from "../reader-subject";
import { openProspectusCookie, sealProspectusCookie } from "../prospectus-session";
import type { McpPrincipal } from "./oauth-runtime";

/**
 * Reader sign-in when the public site and the CMS (the MCP origin) are different origins.
 *
 * The reader's Prospectus session cookie is host-only, so the CMS origin can never read it. Instead the public site, which can,
 * hands the CMS one short-lived sealed ticket naming only the reader's per-site subject and the session's original expiry.
 * Three sealed values exist, each under its own key context (so none can be replayed as another or as the Prospectus session):
 *   request  console -> site   "this pending connection wants a reader" (carries only a digest binding to one pending handle)
 *   ticket   site -> console   the verified subject and the Prospectus expiry, valid for two minutes
 *   cookie   console           the same subject for the rest of that pending connection, never past the Prospectus expiry
 * Both origins are configured, never read from a request, and a value is only accepted for that exact issuer and audience.
 * Off unless the site sets PAPYRUS_MCP_SPLIT_READER=true.
 */
export const READER_HANDOFF_PATH = "/mcp/reader-handoff";
const REQUEST_CONTEXT = "__Host-papyrus-mcp-reader-handoff-request";
const TICKET_CONTEXT = "__Host-papyrus-mcp-reader-handoff-ticket";
export const READER_COOKIE = "__Host-papyrus-mcp-reader";
const CONSENT_COOKIE = "__Host-papyrus-mcp-consent";
const TICKET_SECONDS = 120;
const sealedPattern = /^v1\.[A-Za-z0-9_-]{20,2000}$/;

export type SplitReaderConfig = { siteOrigin: string; consoleOrigin: string };
type Env = Record<string, string | undefined>;
type Claims = { purpose: "request" | "ticket" | "cookie"; iss: string; aud: string; bind: string; siteSubject?: string; upstreamExpiry?: number };

/** True when the site opted in. A site that opted in with unusable origins is a configuration error the caller must log and treat as unavailable. */
export const splitReaderRequested = (env: Env = process.env) => env.PAPYRUS_MCP_SPLIT_READER === "true";

export function splitReaderConfig(consoleOrigin: string, env: Env = process.env): SplitReaderConfig {
  const siteOrigin = (env.PAPYRUS_SITE_ORIGIN ?? "").trim();
  let parsed: URL;
  try { parsed = new URL(siteOrigin); } catch { throw new Error("The public site origin is not configured for split-origin reader sign-in"); }
  if (parsed.protocol !== "https:" || parsed.origin !== siteOrigin) throw new Error("The public site origin must be an exact HTTPS origin");
  if (siteOrigin === consoleOrigin) throw new Error("Split-origin reader sign-in needs different site and console origins");
  return { siteOrigin, consoleOrigin };
}

/** A digest of the whole pending handle: the browser's own cookie value, so a value sealed for one pending connection fits no other. */
export const pendingBinding = (handle: string) => createHash("sha256").update(`papyrus-mcp-reader-bind-v1\0${handle}`).digest("base64url");

const equal = (a: string, b: string) => { const x = Buffer.from(a), y = Buffer.from(b); return x.length === y.length && timingSafeEqual(x, y); };
const now = () => Math.floor(Date.now() / 1000);
const validSubject = (value: unknown): value is string => typeof value === "string" && (SITE_SUBJECT_PATTERN.test(value) || (INTERIM_SUBJECT_PATTERN.test(value) && interimSubjectsAllowed()));

function open(secret: string, context: string, purpose: Claims["purpose"], config: SplitReaderConfig, value: string | undefined, bind?: string, at = now()): Claims | null {
  if (!value || !sealedPattern.test(value)) return null;
  const claims = openProspectusCookie<Claims>(secret, context, value, at);
  if (!claims || claims.purpose !== purpose || claims.iss !== config.siteOrigin || claims.aud !== config.consoleOrigin || typeof claims.bind !== "string") return null;
  if (bind !== undefined && !equal(claims.bind, bind)) return null;
  if (purpose !== "request" && (!validSubject(claims.siteSubject) || !Number.isSafeInteger(claims.upstreamExpiry) || (claims.upstreamExpiry as number) <= at)) return null;
  return claims;
}

/** Console side: the value that sends the reader's browser to the public site for one pending connection. */
export const sealHandoffRequest = (secret: string, config: SplitReaderConfig, handle: string, pendingExpires: number) =>
  sealProspectusCookie(secret, REQUEST_CONTEXT, { purpose: "request", iss: config.siteOrigin, aud: config.consoleOrigin, bind: pendingBinding(handle) } satisfies Claims, pendingExpires);

export const handoffStartUrl = (config: SplitReaderConfig, sealedRequest: string) =>
  `${config.siteOrigin}${READER_HANDOFF_PATH}?${new URLSearchParams({ request: sealedRequest })}`;

/** Site side: the request, or null when it is missing, forged, expired or for another origin pair. */
export const openHandoffRequest = (secret: string, config: SplitReaderConfig, value: string | null | undefined, at?: number) =>
  open(secret, REQUEST_CONTEXT, "request", config, value ?? undefined, undefined, at);

/** Site side: seal the verified reader. It lives two minutes at most, never past the Prospectus session. */
/** The console accepts it only for the pending handle its binding names, and no longer than that pending connection lives. */
export function sealHandoffTicket(secret: string, config: SplitReaderConfig, request: Pick<Claims, "bind">, siteSubject: string, upstreamExpiry: number, at = now()) {
  const expires = Math.min(at + TICKET_SECONDS, upstreamExpiry);
  return { sealed: sealProspectusCookie(secret, TICKET_CONTEXT, { purpose: "ticket", iss: config.siteOrigin, aud: config.consoleOrigin, bind: request.bind, siteSubject, upstreamExpiry } satisfies Claims, expires), expires };
}

export const consoleLandingUrl = (config: SplitReaderConfig, ticket: string) => `${config.consoleOrigin}/mcp/authorize?${new URLSearchParams({ handoff: ticket })}`;

/** Console side: check the ticket against this browser's pending handle and return the cookie that carries the reader to consent. */
export function acceptHandoffTicket(secret: string, config: SplitReaderConfig, ticket: string, handle: string, pendingExpires: number, at = now()): string | null {
  const claims = open(secret, TICKET_CONTEXT, "ticket", config, ticket, pendingBinding(handle), at);
  if (!claims) return null;
  const expires = Math.min(claims.upstreamExpiry as number, pendingExpires);
  if (expires <= at) return null;
  const sealed = sealProspectusCookie(secret, READER_COOKIE, { ...claims, purpose: "cookie" } satisfies Claims, expires);
  return `${READER_COOKIE}=${sealed}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${expires - at}`;
}
export const clearReaderCookie = `${READER_COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;

const cookieValue = (request: Request, name: string) => request.headers.get("cookie")?.split(";").map(x => x.trim()).find(x => x.startsWith(`${name}=`))?.slice(name.length + 1);

/** Console side: the reader this browser handed over for its current pending connection, with the original Prospectus expiry; otherwise null. */
export function handoffReaderIdentity(secret: string, config: SplitReaderConfig, request: Request, at = now()): { principal: McpPrincipal; upstream_expiry: number } | null {
  const handle = cookieValue(request, CONSENT_COOKIE);
  if (!handle) return null;
  const claims = open(secret, READER_COOKIE, "cookie", config, cookieValue(request, READER_COOKIE), pendingBinding(handle), at);
  return claims ? { principal: { kind: "reader", siteSubject: claims.siteSubject as string }, upstream_expiry: claims.upstreamExpiry as number } : null;
}
