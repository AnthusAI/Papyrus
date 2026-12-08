import { loadProspectusSessionSealingSecret } from "../prospectus-session";
import { createConnectionsHttp } from "./connections";
import { verifiedSiteIdentity } from "./identity";
import { invokeMcpOAuth, mcpOAuthConfig } from "./oauth-runtime";

/** Same configured-origin rule as authorization: absent configuration is a plain 404, and the origin never comes from Host. */
export async function connectionsRoute(name: "page" | "disconnect", request: Request, dependencies: {
  config?: typeof mcpOAuthConfig;
  secret?: () => Promise<string | null | undefined>;
  invoke?: typeof invokeMcpOAuth;
  identity?: typeof verifiedSiteIdentity;
} = {}) {
  try {
    const config = (dependencies.config ?? mcpOAuthConfig)();
    if (!config) return new Response(null, { status: 404, headers: { "Cache-Control": "no-store" } });
    const secret = await (dependencies.secret ?? loadProspectusSessionSealingSecret)();
    if (!secret) throw new Error("Consent secret unavailable");
    const identity = dependencies.identity ?? verifiedSiteIdentity;
    return createConnectionsHttp({
      origin: config.origin, secret, readerAvailable: process.env.PAPYRUS_SITE_ORIGIN === config.origin,
      invoke: dependencies.invoke ?? (operation => invokeMcpOAuth(operation)),
      identity: (incoming, kind) => identity(config.origin, secret, incoming, kind),
    })[name](request);
  } catch {
    return new Response(null, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
