import { NextRequest } from "next/server";
import { loadProspectusSessionSealingSecret, signedInProspectusSession } from "../prospectus-session";
import { handleProspectusSignInStart } from "../prospectus-sign-in-routes";
import { readerSubject } from "../reader-subject";
import { logOAuthUnavailable } from "./oauth-log";
import { mcpOAuthConfig } from "./oauth-runtime";
import { READER_HANDOFF_PATH, consoleLandingUrl, openHandoffRequest, sealHandoffTicket, splitReaderConfig, splitReaderRequested } from "./reader-handoff";

const noStore = { "Cache-Control": "no-store", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer" };
const html = (status: number, title: string, body: string) => new Response(
  `<!doctype html><html><head><meta charset="utf-8"><title>${title}</title></head><body><main><h1>${title}</h1>${body}</main></body></html>`,
  { status, headers: { ...noStore, "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'" } });

type Dependencies = {
  config?: typeof mcpOAuthConfig;
  secret?: () => Promise<string | null | undefined>;
  signIn?: (request: NextRequest) => Promise<Response>;
  env?: Record<string, string | undefined>;
  now?: () => number;
};

/**
 * Runs on the public site origin. It reads the reader's Prospectus session (which only this origin can see), and sends the browser to
 * the console origin with a short-lived sealed ticket for one pending connection. Without the site's opt-in the route does not exist.
 * A signed-out reader goes through the ordinary Prospectus sign-in and returns here; the return is the fixed handoff path plus the
 * sealed request, never an address a browser chose.
 */
export async function readerHandoffRoute(request: Request, dependencies: Dependencies = {}): Promise<Response> {
  const env = dependencies.env ?? process.env;
  const missing = () => new Response(null, { status: 404, headers: noStore });
  try {
    const console_ = (dependencies.config ?? mcpOAuthConfig)();
    if (!console_ || !splitReaderRequested(env) || request.method !== "GET") return missing();
    const config = splitReaderConfig(console_.origin, env);
    const secret = await (dependencies.secret ?? loadProspectusSessionSealingSecret)();
    if (!secret) throw new Error("Consent secret unavailable");
    const at = dependencies.now?.() ?? Math.floor(Date.now() / 1000);
    const params = new URL(request.url).searchParams;
    const sealedRequest = params.get("request");
    const claims = [...params.keys()].every(key => key === "request" && params.getAll(key).length === 1) ? openHandoffRequest(secret, config, sealedRequest, at) : null;
    if (!claims || !sealedRequest) return html(400, "Connection expired", "<p>This connection request has expired. Return to your client and start the connection again.</p>");
    const next = new NextRequest(request);
    const session = signedInProspectusSession(next, secret, at);
    if (!session || session.accessTokenExpiresAt <= at) {
      const url = new URL(READER_HANDOFF_PATH, config.siteOrigin);
      url.searchParams.set("returnTo", `${READER_HANDOFF_PATH}?${new URLSearchParams({ request: sealedRequest })}`);
      return (dependencies.signIn ?? handleProspectusSignInStart)(new NextRequest(url, { headers: request.headers }));
    }
    const subject = readerSubject(session, env);
    if (!subject) throw new Error("The reader's site subject is unavailable");
    const ticket = sealHandoffTicket(secret, config, claims, subject, session.accessTokenExpiresAt, at);
    return new Response(null, { status: 303, headers: { ...noStore, Location: consoleLandingUrl(config, ticket.sealed) } });
  } catch (error) {
    logOAuthUnavailable("reader_handoff", error, "reader");
    return html(503, "Authorization unavailable", "<p>Try again later or contact the site administrator, then restart authorization from your client.</p>");
  }
}
