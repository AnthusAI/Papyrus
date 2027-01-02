import { timingSafeEqual } from "node:crypto";
import { redirectMatchesRegistration, safeMcpRedirect } from "./oauth-redirects";
import { metadataUrlRefusal } from "./oauth-metadata-fetch";
import type { ClientMetadataResolver } from "./oauth-client-metadata";
import { logOAuthUnavailable } from "./oauth-log";
import { describeDestination } from "./oauth-destinations";
import type { McpOAuthRequest, McpPrincipal, PendingView } from "./oauth-runtime";

type Principal = McpPrincipal;
type Operation = Exclude<McpOAuthRequest, { operation: "verify" }>;
type Identity = { principal: Principal; upstream_expiry: number; display?: string };
/** Renewable staff sign-in through a dedicated provider client. Absent unless the site opts in; the browser-session path needs none. */
export type StaffProvider = {
  /** The provider's authorization URL. The code it returns is exchanged only by the grant service, after consent. */
  start(values: { state: string; nonce: string; challenge: string }): string;
};
/** Reader sign-in on a separate public-site origin (lib/mcp/reader-handoff.ts). Absent unless the site opts in. */
export type ReaderHandoff = {
  /** The public-site URL that signs the reader in and returns a ticket for exactly this pending connection. */
  start(handle: string, pending: PendingView): string;
  /** The cookie that carries the verified reader to consent, or null when the ticket is not valid for this pending connection. */
  accept(ticket: string, handle: string, pending: PendingView): string | null;
  clearCookie: string;
};
type Options = {
  readerHandoff?: ReaderHandoff;
  readerSignInAvailable?: boolean; readerSignIn?: (request: Request) => Promise<Response>;
  staffSignInPath?: string; staffProvider?: StaffProvider;
  origin: string; clients: Pick<ClientMetadataResolver, "resolve">;
  invoke: (request: Operation) => Promise<Record<string, unknown>>;
  identity: (request: Request, kind: "staff" | "reader") => Promise<Identity | null>;
};
const cookieName = "__Host-papyrus-mcp-consent";
const pendingSeconds = 600;
const handlePattern = /^[A-Za-z0-9_-]{43}\.[A-Za-z0-9_-]{43}$/;
const clientHost = (client: string) => { try { return new URL(client).hostname; } catch { return "an unknown host"; } };
const noStore = { "Cache-Control": "no-store", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff" };
const json = (value: object, status = 200) => Response.json(value, { status, headers: noStore });
const failure = (status: number, error: string, description?: string) => json(description ? { error, error_description: description } : { error }, status);
/**
 * Client authentication for the token and revoke endpoints. Clients are public: they authenticate with client_id alone. Some send it in
 * HTTP Basic with an empty secret (golang.org/x/oauth2 tries that first), and some send client_secret="". Both are accepted; a non-empty
 * secret, any other Authorization scheme, or a Basic client that disagrees with the body is refused.
 */
function publicClient(p: URLSearchParams, request: Request): { client: string } | { problem: string } {
  const secret = p.get("client_secret");
  if (secret !== null && secret !== "") return { problem: "This public client must not send a client_secret." };
  let client = p.get("client_id") ?? "";
  const header = request.headers.get("authorization");
  if (header !== null) {
    const basic = /^Basic\s+([A-Za-z0-9+/=]+)$/i.exec(header.trim());
    if (!basic) return { problem: "Only HTTP Basic with an empty secret is accepted in the Authorization header." };
    const decoded = Buffer.from(basic[1], "base64").toString("utf8"), colon = decoded.indexOf(":");
    if (colon < 0) return { problem: "The Basic credentials are malformed." };
    const id = decodeURIComponent(decoded.slice(0, colon).replace(/\+/g, " ")), basicSecret = decoded.slice(colon + 1);
    if (basicSecret !== "") return { problem: "This public client must not send a client secret." };
    if (client && client !== id) return { problem: "client_id in the body does not match the Basic credentials." };
    client = id;
  }
  return { client };
}
const escapeHtml = (value: string) => value.replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const form = async (request: Request) => {
  if (!/^application\/x-www-form-urlencoded(?:\s*;|\s*$)/i.test(request.headers.get("content-type") ?? "")) return null;
  const reader = request.body?.getReader();
  if (!reader) return null;
  const chunks: Uint8Array[] = []; let length = 0;
  try {
    while (true) { const next = await reader.read(); if (next.done) break; length += next.value.byteLength; if (length > 16384) { await reader.cancel(); return null; } chunks.push(next.value); }
  } catch { return null; }
  const bytes = new Uint8Array(length); let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  let text: string;
  try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes); } catch { return null; }
  const params = new URLSearchParams(text);
  if ([...params.keys()].some(key => params.getAll(key).length !== 1)) return null;
  return params;
};
const readCookie = (request: Request) => request.headers.get("cookie")?.split(";").map(x => x.trim()).find(x => x.startsWith(`${cookieName}=`))?.slice(cookieName.length + 1);
const setCookie = (handle: string) => `${cookieName}=${handle}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${pendingSeconds}`;
const clearCookie = `${cookieName}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;
const baseCsp = "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'";
/** One shape for every visible outcome: no provider text, token or query is ever echoed into a page. */
const page = (status: number, title: string, body: string, headers: Record<string, string> = {}) => new Response(
  `<!doctype html><html><head><meta charset="utf-8"><title>${escapeHtml(title)}</title></head><body><main><h1>${escapeHtml(title)}</h1>${body}</main></body></html>`,
  { status, headers: { ...noStore, "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": baseCsp, "Referrer-Policy": "same-origin", ...headers } });
const restart = "<p>Return to your client and start the connection again.</p>";
const unverifiedClientPage = () => page(400, "This app could not be verified", `<p>This site could not verify the app that asked to connect, so nothing was sent to it.</p>${restart}`);
const expiredPage = () => page(400, "Authorization expired", `<p>This connection request has expired or does not belong to this browser.</p>${restart}`, { "Set-Cookie": clearCookie });
const signInAgainPage = () => page(400, "Sign-in was not accepted", '<p>Your sign-in could not be used for this connection, usually because it was too old or was already used. Nothing was connected.</p><p><a href="/mcp/authorize?sign_in=staff">Sign in again</a></p>');
const notPermittedPage = () => page(403, "This account cannot connect", `<p>This account is signed in, but it is not allowed to connect an app to this publication.</p><p>Ask a site administrator for access.</p>`, { "Set-Cookie": clearCookie });
const unavailablePage = () => page(503, "Authorization unavailable", "<p>Try again later or contact the site administrator, then restart authorization from your client.</p>");
const declinedPage = () => page(400, "Sign-in was not completed", '<p>Sign-in was cancelled or declined.</p><p><a href="/mcp/authorize">Try signing in again</a></p>');
const errorPage = (status = 400) => page(status, "Sign-in could not be completed", '<p>Something went wrong while signing in.</p><p><a href="/mcp/authorize">Return to authorization</a></p>');

export function oauthMetadata(origin: string, name: "resource" | "metadata") {
  const resource = `${origin}/api/mcp`;
  return name === "resource"
    ? json({ resource, authorization_servers: [origin], bearer_methods_supported: ["header"] })
    : json({ issuer: origin, authorization_endpoint: `${origin}/api/mcp/oauth/authorize`, token_endpoint: `${origin}/api/mcp/oauth/token`, revocation_endpoint: `${origin}/api/mcp/oauth/revoke`, response_types_supported: ["code"], grant_types_supported: ["authorization_code", "refresh_token"], token_endpoint_auth_methods_supported: ["none"], client_id_metadata_document_supported: true, code_challenge_methods_supported: ["S256"], authorization_response_iss_parameter_supported: true });
}


/** An identity check failed for a reason other than "not signed in"; already logged. */
class IdentityUnavailable extends Error {}
const guarded = (handler: (request: Request) => Promise<Response>) => async (request: Request) => {
  try { return await handler(request); } catch (error) { if (error instanceof IdentityUnavailable) return unavailablePage(); throw error; }
};

export function createOAuthHttp(options: Options) {
  const { origin, clients, invoke, identity } = options;
  const resource = `${origin}/api/mcp`;
  /** The pending request is the only source of client, redirect, challenge and state: nothing here is read from the browser. */
  const load = async (request: Request): Promise<{ handle: string; pending: PendingView } | { response: Response }> => {
    const handle = readCookie(request);
    if (!handle || !handlePattern.test(handle)) return { response: expiredPage() };
    let result: Record<string, unknown>;
    try { result = await invoke({ operation: "pending_read", handle }); } catch (error) { logOAuthUnavailable("pending_read", error); return { response: unavailablePage() }; }
    const pending = result as unknown as PendingView;
    if (result.error || typeof pending.client !== "string" || pending.resource !== resource || typeof pending.client_name !== "string" || !safeMcpRedirect(pending.redirect)) return { response: expiredPage() };
    return { handle, pending };
  };
  const safely = async (kind: "staff" | "reader", request: Request): Promise<Identity | null> => {
    try {
      const found = await identity(request, kind);
      return found && found.principal.kind === kind && found.upstream_expiry > Math.floor(Date.now() / 1000) ? found : null;
    } catch (error) { logOAuthUnavailable("identity", error, kind); throw new IdentityUnavailable(); }
  };
  const backToHost = (pending: PendingView, outcome: { code: string } | { error: string }) => {
    const target = new URL(pending.redirect);
    target.searchParams.delete("code"); target.searchParams.delete("error"); target.searchParams.delete("state");
    target.searchParams.set("iss", origin);
    if (pending.host_state) target.searchParams.set("state", pending.host_state);
    if ("code" in outcome) target.searchParams.set("code", outcome.code); else target.searchParams.set("error", outcome.error);
    const headers = new Headers({ ...noStore, Location: target.href, "Referrer-Policy": "no-referrer" });
    headers.append("Set-Cookie", clearCookie);
    if (options.readerHandoff) headers.append("Set-Cookie", options.readerHandoff.clearCookie);
    return new Response(null, { status: 303, headers });
  };
  /** Starts the renewable staff sign-in for this pending connection: independent state, nonce and PKCE values stay in the grant service. */
  const startStaffProvider = async (handle: string, provider: StaffProvider): Promise<Response> => {
    try {
      const started = await invoke({ operation: "pending_provider_start", handle }) as { provider_state?: string; nonce?: string; code_challenge?: string };
      if (!started.provider_state || !started.nonce || !started.code_challenge) return unavailablePage();
      const target = provider.start({ state: started.provider_state, nonce: started.nonce, challenge: started.code_challenge });
      return new Response(null, { status: 303, headers: { ...noStore, Location: target, "Referrer-Policy": "no-referrer" } });
    } catch (error) { logOAuthUnavailable("pending_provider_start", error, "staff"); return unavailablePage(); }
  };
  const signInPage = () => {
    const links = [`<p><a href="/mcp/authorize?sign_in=staff">Sign in to the newsroom</a></p>`,
      options.readerSignInAvailable === false || (!options.readerSignIn && !options.readerHandoff) ? "<p>Reader authorization is unavailable on this console.</p>" : '<p><a href="/mcp/authorize?sign_in=reader">Sign in as a reader</a></p>'].join("");
    return page(401, "Sign in to continue", `${links}<p>You will return to this connection in this tab.</p>`);
  };
  return {
    resource: async () => oauthMetadata(origin, "resource"),
    metadata: async () => oauthMetadata(origin, "metadata"),
    authorize: async (request: Request) => {
      const params = new URL(request.url).searchParams;
      const invalid = () => page(400, "Invalid authorization request", "<p>The client sent a request this site cannot accept.</p>");
      if ([...params.keys()].some(key => params.getAll(key).length !== 1)) return invalid();
      const client = params.get("client_id") ?? "", redirect = params.get("redirect_uri") ?? "", challenge = params.get("code_challenge") ?? "", state = params.get("state") ?? "";
      const resolved = client ? await clients.resolve(client) : null;
      if (!resolved || "refusal" in resolved || !redirectMatchesRegistration(resolved.redirects, redirect)) return unverifiedClientPage();
      if (params.get("resource") !== resource || params.get("response_type") !== "code" || params.get("code_challenge_method") !== "S256" || !/^[A-Za-z0-9_-]{43}$/.test(challenge) || state.length > 1024) return invalid();
      let created: Record<string, unknown>;
      try { created = await invoke({ operation: "pending_create", client, redirect, resource, challenge, host_state: state, client_name: resolved.name }); } catch (error) { logOAuthUnavailable("pending_create", error); return unavailablePage(); }
      if (typeof created.handle !== "string" || !handlePattern.test(created.handle)) return unavailablePage();
      return new Response(null, { status: 303, headers: { ...noStore, Location: `${origin}/mcp/authorize`, "Set-Cookie": setCookie(created.handle) } });
    },
    consent: guarded(async (request: Request) => {
      const loaded = await load(request);
      if ("response" in loaded) return loaded.response;
      const { handle, pending } = loaded;
      if (request.method === "GET") {
        const signIn = new URL(request.url).searchParams.get("sign_in");
        if (signIn === "reader") {
          if (options.readerSignInAvailable === false) return failure(404, "invalid_request");
          if (options.readerHandoff) {
            try { return new Response(null, { status: 303, headers: { ...noStore, Location: options.readerHandoff.start(handle, pending), "Referrer-Policy": "no-referrer" } }); }
            catch (error) { logOAuthUnavailable("reader_handoff_start", error, "reader"); return unavailablePage(); }
          }
          if (!options.readerSignIn) return failure(404, "invalid_request");
          return options.readerSignIn(request);
        }
        const ticket = new URL(request.url).searchParams.get("handoff");
        if (ticket !== null) {
          // The ticket arrives in the URL once; it is exchanged for a host-only cookie and the address is replaced so it is never kept in history.
          if (!options.readerHandoff) return failure(404, "invalid_request");
          let cookie: string | null;
          try { cookie = options.readerHandoff.accept(ticket, handle, pending); }
          catch (error) { logOAuthUnavailable("reader_handoff_accept", error, "reader"); return unavailablePage(); }
          if (!cookie) return page(400, "Sign-in could not be completed", '<p>The reader sign-in expired or did not belong to this connection.</p><p><a href="/mcp/authorize">Return to authorization</a></p>');
          const headers = new Headers({ ...noStore, Location: `${origin}/mcp/authorize`, "Referrer-Policy": "no-referrer" });
          headers.append("Set-Cookie", cookie);
          return new Response(null, { status: 303, headers });
        }
        if (signIn === "staff") {
          if (!options.staffProvider) return new Response(null, { status: 303, headers: { ...noStore, Location: options.staffSignInPath ?? "/mcp/sign-in" } });
          return startStaffProvider(handle, options.staffProvider);
        }
        const staff = pending.identity?.kind === "staff" ? { display: pending.identity.subject } : await safely("staff", request);
        const reader = await safely("reader", request);
        // On a site with renewable staff sessions a staff identity comes only from the provider. A newsroom browser session is a hint that this
        // person is staff, never a grant: with no other choice to make, go straight to the provider rather than show a consent for a short grant.
        if (options.staffProvider && staff && pending.identity?.kind !== "staff" && !reader) return startStaffProvider(handle, options.staffProvider);
        const available = [staff && { kind: "staff", label: `Staff: ${staff.display ?? "verified newsroom identity"}` }, reader && { kind: "reader", label: `Reader: ${reader.display ?? "verified site reader"}` }].filter(Boolean) as { kind: string; label: string }[];
        if (!available.length) return signInPage();
        const destination = describeDestination(pending.redirect);
        const choice = available.length === 1
          ? `<p>Signed in as ${escapeHtml(available[0].label)}.</p><input type="hidden" name="identity" value="${available[0].kind}">`
          : `<fieldset><legend>Connect as</legend>${available.map(a => `<label><input type="radio" name="identity" value="${a.kind}" required> ${escapeHtml(a.label)}</label>`).join("")}</fieldset>`;
        const html = `<!doctype html><html><head><meta charset="utf-8"><title>Authorize client</title></head><body><main><h1>Authorize client</h1><p>Allow <strong>${escapeHtml(pending.client_name)}</strong> to access this publication as you?</p><p>Client: ${escapeHtml(pending.client_name)} from ${escapeHtml(clientHost(pending.client))}, as the app describes itself</p>${destination.label === "An app on this computer" ? "<p>Warning: this app runs on this computer, not on a website. Allow it only if you started it.</p>" : ""}<p>Publication: ${escapeHtml(origin)}</p><p>Return address: ${escapeHtml(destination.address)} (${escapeHtml(destination.label)}${destination.verified ? "" : ", not verified"})</p><form method="post"><input type="hidden" name="csrf" value="${escapeHtml(pending.csrf)}">${choice}<button name="decision" value="allow">Allow</button><button name="decision" value="deny" formnovalidate>Deny</button></form></main></body></html>`;
        return new Response(html, { headers: { ...noStore, "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": `default-src 'none'; form-action 'self' ${new URL(pending.redirect).origin}; frame-ancestors 'none'; base-uri 'none'`, "Referrer-Policy": "same-origin" } });
      }
      if (request.method !== "POST") return failure(405, "invalid_request");
      if (request.headers.get("origin") !== origin) return failure(403, "invalid_request");
      const params = await form(request), csrf = params?.get("csrf") ?? "";
      const a = Buffer.from(csrf), b = Buffer.from(pending.csrf);
      if (a.length !== b.length || !timingSafeEqual(a, b) || !["allow", "deny"].includes(params?.get("decision") ?? "")) return failure(403, "invalid_request");
      if (params?.get("decision") === "deny") {
        let denied: Record<string, unknown>;
        try { denied = await invoke({ operation: "pending_deny", handle }); } catch (error) { logOAuthUnavailable("pending_deny", error); return unavailablePage(); }
        if (denied.error) return expiredPage();
        return backToHost(pending, { error: "access_denied" });
      }
      const kind = params?.get("identity");
      if (kind !== "staff" && kind !== "reader") return failure(400, "invalid_request");
      // Choosing staff before the provider has signed the person in starts the provider; the browser session never mints a staff grant here.
      if (kind === "staff" && options.staffProvider && pending.identity?.kind !== "staff") return startStaffProvider(handle, options.staffProvider);
      const chosen = kind === "staff" && pending.identity?.kind === "staff" ? null : await safely(kind, request);
      if (!chosen && !(kind === "staff" && pending.identity?.kind === "staff")) return signInPage();
      try {
        const issued = await invoke({ operation: "pending_approve", handle, kind, ...(chosen ? { principal: chosen.principal, upstream_expiry: chosen.upstream_expiry } : {}) });
        if (issued.error === "sign_in_refused") return signInAgainPage();
        if (issued.error === "not_permitted") return notPermittedPage();
        if (issued.error) return expiredPage();
        if (typeof issued.code !== "string") return unavailablePage();
        return backToHost(pending, { code: issued.code });
      } catch (error) { logOAuthUnavailable("pending_approve", error, kind); return unavailablePage(); }
    }),
    /** The renewable staff provider returns here. The destination afterwards is fixed; nothing the browser sent chooses it. */
    callback: guarded(async (request: Request) => {
      if (!options.staffProvider || request.method !== "GET") return new Response(null, { status: 404, headers: noStore });
      const loaded = await load(request);
      if ("response" in loaded) return loaded.response;
      const params = new URL(request.url).searchParams;
      if (params.has("error")) return declinedPage();
      const code = params.get("code"), state = params.get("state");
      if (!code || !state || [...params.keys()].some(key => params.getAll(key).length !== 1)) return errorPage();
      // The service checks the provider state, escrows the single-use code with the verifier and nonce it kept, and exchanges nothing yet.
      try {
        const attached = await invoke({ operation: "pending_provider_complete", handle: loaded.handle, provider_state: state, upstream_code: code });
        if (attached.error) return errorPage();
      } catch (error) { logOAuthUnavailable("pending_provider_complete", error, "staff"); return unavailablePage(); }
      return new Response(null, { status: 303, headers: { ...noStore, Location: `${origin}/mcp/authorize`, "Referrer-Policy": "no-referrer" } });
    }),
    token: async (request: Request) => {
      const p = await form(request); if (!p) return failure(400, "invalid_request", "The body must be application/x-www-form-urlencoded.");
      const authenticated = publicClient(p, request);
      if ("problem" in authenticated) return failure(400, "invalid_request", authenticated.problem);
      const client = authenticated.client, grant = p.get("grant_type");
      if (metadataUrlRefusal(client)) return failure(401, "invalid_client", "client_id must be a client ID metadata document URL.");
      // RFC 8707: the resource indicator is sent with the authorization request and code exchange. A refresh grant is already bound to the
      // resource it was issued for, and standard clients do not resend it, so it is optional on refresh; a different resource is still refused.
      const tokenResource = p.get("resource");
      if (tokenResource !== null && tokenResource !== resource) return failure(400, "invalid_request", `resource must be ${resource}.`);
      let operation: Operation;
      if (grant === "authorization_code") {
        if (tokenResource === null) return failure(400, "invalid_request", `resource (${resource}) is required when exchanging a code.`);
        const redirect = p.get("redirect_uri") ?? "", verifier = p.get("code_verifier") ?? "", code = p.get("code") ?? "";
        if (!code) return failure(400, "invalid_request", "code is required.");
        if (!safeMcpRedirect(redirect)) return failure(400, "invalid_request", "redirect_uri is not acceptable.");
        if (!/^[A-Za-z0-9._~-]{43,128}$/.test(verifier)) return failure(400, "invalid_request", "code_verifier must be 43 to 128 unreserved characters.");
        operation = { operation: "exchange", code, client, redirect, resource, verifier };
      } else if (grant === "refresh_token") {
        if (!p.get("refresh_token")) return failure(400, "invalid_request", "refresh_token is required.");
        operation = { operation: "refresh", token: p.get("refresh_token")!, client, resource };
      } else return failure(400, "unsupported_grant_type", "Use authorization_code or refresh_token.");
      try { const result = await invoke(operation); return json(result, result.error === "invalid_client" ? 401 : result.error ? 400 : 200); } catch (error) { logOAuthUnavailable(operation.operation, error); return failure(503, "temporarily_unavailable"); }
    },
    revoke: async (request: Request) => {
      const p = await form(request); if (!p) return failure(400, "invalid_request", "The body must be application/x-www-form-urlencoded.");
      const authenticated = publicClient(p, request);
      if ("problem" in authenticated) return failure(400, "invalid_request", authenticated.problem);
      const client = authenticated.client, token = p.get("token") ?? "";
      if (metadataUrlRefusal(client)) return failure(401, "invalid_client", "client_id must be a client ID metadata document URL.");
      if (!token) return failure(400, "invalid_request", "token is required.");
      try { await invoke({ operation: "revoke", token, client }); return new Response(null, { status: 200, headers: noStore }); } catch (error) { logOAuthUnavailable("revoke", error); return failure(503, "temporarily_unavailable"); }
    },
  };
}
