import { NextRequest } from "next/server";
import { readAmplifyOutputsFile } from "../amplify-outputs-path";
import { logOAuthUnavailable } from "./oauth-log";
import { loadProspectusSessionSealingSecret } from "../prospectus-session";
import { handleProspectusSignInStart } from "../prospectus-sign-in-routes";
import { verifiedSiteIdentity } from "./identity";
import { mcpOAuthClients } from "./oauth-clients";
import { createOAuthHttp, oauthMetadata, type StaffProvider } from "./oauth-http";
import { cognitoStaffProvider } from "./staff-provider";
import { invokeMcpOAuth, mcpOAuthConfig } from "./oauth-runtime";

/** Preserve only the trusted fixed return path, never parameters supplied by the browser. */
export function mcpReaderSignInRequest(origin: string, request: Request): NextRequest {
  const url = new URL("/mcp/authorize", origin);
  url.searchParams.set("returnTo", "/mcp/authorize");
  return new NextRequest(url, { headers: request.headers });
}

/**
 * Renewable staff sign-in is a site opt-in and is off by default. It needs the reviewed MCP app client in the same user pool;
 * when it is not fully configured the site keeps the ordinary newsroom browser sign-in.
 */
export function renewableStaffProvider(origin: string, env: Record<string, string | undefined> = process.env): StaffProvider | undefined {
  if (env.PAPYRUS_MCP_RENEWABLE_STAFF !== "true") return undefined;
  const auth = readAmplifyOutputsFile()?.auth as { user_pool_id?: string; oauth?: { domain?: string } } | undefined;
  const clientId = (env.PAPYRUS_MCP_COGNITO_CLIENT_ID ?? "").trim();
  if (!auth?.user_pool_id || !auth.oauth?.domain || !clientId) return undefined;
  return cognitoStaffProvider({ domain: auth.oauth.domain, clientId, redirectUri: `${origin}/mcp/callback` });
}

/** Configuration is operator-provided; never use Host or client parameters as the issuer. */
export async function siteOAuth() {
  const config = mcpOAuthConfig();
  const clients = mcpOAuthClients();
  if (!config || !clients) return null;
  const secret = await loadProspectusSessionSealingSecret();
  if (!secret) throw new Error("Consent secret unavailable");
  return createOAuthHttp({
    origin: config.origin, clients, staffProvider: renewableStaffProvider(config.origin), readerSignInAvailable: process.env.PAPYRUS_SITE_ORIGIN === config.origin,
    readerSignIn: request => handleProspectusSignInStart(mcpReaderSignInRequest(config.origin, request)),
    invoke: request => invokeMcpOAuth(request),
    identity: (request, kind) => verifiedSiteIdentity(config.origin, secret, request, kind),
  });
}

type HandlerName = "resource" | "metadata" | "authorize" | "consent" | "callback" | "token" | "revoke";
export async function oauthRoute(name: HandlerName, request: Request, dependencies: {
  config?: typeof mcpOAuthConfig;
  clients?: typeof mcpOAuthClients;
  service?: typeof siteOAuth;
} = {}) {
  try {
    const config = (dependencies.config ?? mcpOAuthConfig)();
    if (!config || !(dependencies.clients ?? mcpOAuthClients)()) return new Response(null, { status: 404, headers: { "Cache-Control": "no-store" } });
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
