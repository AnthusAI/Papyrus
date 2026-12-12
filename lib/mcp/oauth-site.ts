import { NextRequest } from "next/server";
import { readAmplifyOutputsFile } from "../amplify-outputs-path";
import { logOAuthUnavailable } from "./oauth-log";
import { PROSPECTUS_ACCOUNTS_ENDPOINT_ENV, loadProspectusSessionSealingSecret } from "../prospectus-session";
import { handleProspectusSignInStart } from "../prospectus-sign-in-routes";
import { verifiedSiteIdentity } from "./identity";
import { createClientMetadataResolver } from "./oauth-client-metadata";
import { createOAuthHttp, oauthMetadata, type StaffProvider } from "./oauth-http";
import { cognitoStaffProvider } from "./staff-provider";
import { invokeMcpOAuth, mcpOAuthConfig } from "./oauth-runtime";
import { acceptHandoffTicket, clearReaderCookie, handoffReaderIdentity, handoffStartUrl, sealHandoffRequest, splitReaderConfig, splitReaderRequested } from "./reader-handoff";

/** Preserve only the trusted fixed return path, never parameters supplied by the browser. */
export function mcpReaderSignInRequest(origin: string, request: Request): NextRequest {
  const url = new URL("/mcp/authorize", origin);
  url.searchParams.set("returnTo", "/mcp/authorize");
  return new NextRequest(url, { headers: request.headers });
}

const clientMetadata = createClientMetadataResolver({ onRefusal: reason => logOAuthUnavailable("client_metadata", new Error(`refused: ${reason}`)) });
let warnedStaffMismatch = false;
/**
 * Renewable staff sign-in is a site opt-in made at deploy time: the backend creates the reviewed `papyrus-mcp-staff` app client and records it as
 * `custom.mcpOAuth.staff` in the site's Amplify outputs. The provider is on exactly when that record is complete, and its redirect URI is the
 * one this site's callback answers (`${origin}/mcp/callback`); otherwise the site keeps the ordinary newsroom browser sign-in. There is no
 * environment switch: the outputs the grant function was deployed with are the single source of truth.
 */
export function renewableStaffProvider(origin: string, outputs: Record<string, unknown> | null = readAmplifyOutputsFile()): StaffProvider | undefined {
  const staff = (outputs?.custom as { mcpOAuth?: { staff?: Record<string, unknown> } } | undefined)?.mcpOAuth?.staff;
  if (!staff) return undefined;
  const { clientId, redirectUri, authorizeEndpoint } = staff;
  if (typeof clientId !== "string" || !clientId || typeof redirectUri !== "string" || typeof authorizeEndpoint !== "string") return undefined;
  let domain: string;
  try {
    const endpoint = new URL(authorizeEndpoint);
    if (endpoint.protocol !== "https:" || endpoint.pathname !== "/oauth2/authorize") return undefined;
    domain = endpoint.host;
  } catch { return undefined; }
  if (redirectUri !== `${origin}/mcp/callback`) {
    if (!warnedStaffMismatch) {
      warnedStaffMismatch = true;
      logOAuthUnavailable("staff_provider_config", new Error("The staff client redirect URI in the site outputs is not this site's /mcp/callback"), "staff");
    }
    return undefined;
  }
  return cognitoStaffProvider({ domain, clientId, redirectUri });
}

/**
 * The reader handoff for a site whose public origin differs from the MCP origin, or undefined when the site has not opted in.
 * An opted-in site with unusable origins is logged and has no reader sign-in: it never falls back to the same-origin path.
 */
export function siteReaderHandoff(origin: string, secret: string, env: Record<string, string | undefined> = process.env) {
  if (!splitReaderRequested(env)) return undefined;
  try {
    const config = splitReaderConfig(origin, env);
    return {
      config,
      handoff: {
        start: (handle: string, pending: { expires: number }) => handoffStartUrl(config, sealHandoffRequest(secret, config, handle, pending.expires)),
        accept: (ticket: string, handle: string, pending: { expires: number }) => acceptHandoffTicket(secret, config, ticket, handle, pending.expires),
        clearCookie: clearReaderCookie,
      },
    };
  } catch (error) { logOAuthUnavailable("reader_handoff_config", error, "reader"); return null; }
}

/** True when the site has Prospectus reader accounts (the app shell sets the endpoint only for a site with cms.prospectusAccountsApiStageArn). */
export function prospectusAccountsConfigured(env: Record<string, string | undefined> = process.env): boolean {
  return Boolean(env[PROSPECTUS_ACCOUNTS_ENDPOINT_ENV]?.trim());
}

/**
 * Whether the consent page offers reader sign-in. It needs Prospectus reader accounts: a site with MCP and no reader accounts offers staff
 * sign-in only. Then a same-origin site offers it when the console is the public site, and a split site when its handoff is usable.
 */
export function readerSignInAvailable(origin: string, split: unknown, env: Record<string, string | undefined> = process.env): boolean {
  if (!prospectusAccountsConfigured(env)) return false;
  return split === undefined ? env.PAPYRUS_SITE_ORIGIN === origin : split !== null;
}

/** Configuration is operator-provided; never use Host or client parameters as the issuer. */
export async function siteOAuth() {
  const config = mcpOAuthConfig();
  if (!config) return null;
  const secret = await loadProspectusSessionSealingSecret();
  if (!secret) throw new Error("Consent secret unavailable");
  const split = siteReaderHandoff(config.origin, secret);
  return createOAuthHttp({
    origin: config.origin, clients: clientMetadata, staffProvider: renewableStaffProvider(config.origin),
    readerSignInAvailable: readerSignInAvailable(config.origin, split),
    ...(split ? { readerHandoff: split.handoff } : { readerSignIn: request => handleProspectusSignInStart(mcpReaderSignInRequest(config.origin, request)) }),
    invoke: request => invokeMcpOAuth(request),
    identity: (request, kind) => split && kind === "reader" ? Promise.resolve(handoffReaderIdentity(secret, split.config, request)) : verifiedSiteIdentity(config.origin, secret, request, kind),
  });
}

type HandlerName = "resource" | "metadata" | "authorize" | "consent" | "callback" | "token" | "revoke";
export async function oauthRoute(name: HandlerName, request: Request, dependencies: {
  config?: typeof mcpOAuthConfig;
  service?: typeof siteOAuth;
} = {}) {
  try {
    const config = (dependencies.config ?? mcpOAuthConfig)();
    if (!config) return new Response(null, { status: 404, headers: { "Cache-Control": "no-store" } });
    if (name === "metadata" || name === "resource") return oauthMetadata(config.origin, name);
    const service = await (dependencies.service ?? siteOAuth)();
    if (!service) return new Response(null, { status: 404, headers: { "Cache-Control": "no-store" } });
    return service[name](request);
  } catch (error) {
    logOAuthUnavailable(`route:${name}`, error);
    if (name === "consent" || name === "authorize" || name === "callback") return new Response("<!doctype html><html><head><title>Authorization unavailable</title></head><body><main><h1>Authorization unavailable</h1><p>Try again later or contact the site administrator, then restart authorization from your client.</p></main></body></html>", { status: 503, headers: { "Cache-Control": "no-store", "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'" } });
    return new Response(null, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
