import { timingSafeEqual } from "node:crypto";
import { openProspectusCookie, sealProspectusCookie } from "../prospectus-session";
import type { McpConnection, McpOAuthRequest, McpOAuthResult, McpPrincipal } from "./oauth-runtime";

type Kind = "staff" | "reader";
type Owner = { kind: Kind; subject: string };
type Options = {
  origin: string; secret: string;
  invoke: (request: McpOAuthRequest) => Promise<McpOAuthResult>;
  /** The verified person for one identity kind from this browser request's current session, or null. Never read from query or form values. */
  identity: (request: Request, kind: Kind) => Promise<{ principal: McpPrincipal; upstream_expiry: number } | null>;
  readerAvailable?: boolean;
  now?: () => number;
};
const CSRF_PURPOSE = "papyrus-mcp-connections-csrf";
const CSRF_SECONDS = 900;
const noStore = { "Cache-Control": "no-store", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff" };
const pageHeaders = { ...noStore, "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", "Referrer-Policy": "same-origin" };
const escapeHtml = (value: string) => value.replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const ownerOf = (principal: McpPrincipal): Owner => principal.kind === "staff" ? { kind: "staff", subject: principal.subject } : { kind: "reader", subject: principal.siteSubject };
const messages: Record<string, string> = { disconnected: "Connection disconnected. It can no longer be used.", unavailable: "The connection could not be disconnected right now. Nothing was changed; try again." };
const styles = "body{font:16px/1.5 system-ui,sans-serif;margin:0;background:#fafaf7;color:#16160f}main{max-width:44rem;margin:0 auto;padding:1.5rem 1rem}h1{font-size:1.5rem;margin:0 0 .5rem}h2{font-size:1.1rem;margin:1.5rem 0 .5rem}.card{display:flex;gap:1rem;justify-content:space-between;align-items:center;border:1px solid #d8d8cc;border-radius:.5rem;padding:.75rem 1rem;margin:.5rem 0;background:#fff}.card small{display:block;color:#5a5a4c}.state{font-size:.8rem;font-weight:600}button{font:inherit;padding:.4rem .9rem;border-radius:.4rem;border:1px solid #16160f;background:#fff;cursor:pointer}button:hover{background:#C6F432}.note{padding:.5rem 1rem;border-radius:.4rem;background:#eef8c8}a{color:inherit}@media (prefers-color-scheme:dark){body{background:#121210;color:#f1f1e6}.card{background:#1c1c18;border-color:#3a3a30}.card small{color:#b4b4a4}button{background:#1c1c18;color:inherit;border-color:#f1f1e6}button:hover{color:#16160f}.note{background:#2a3410}}";
const shell = (title: string, body: string, status = 200) => new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHtml(title)}</title><style>${styles}</style></head><body><main>${body}</main></body></html>`, { status, headers: pageHeaders });
const formBody = async (request: Request) => {
  if (!/^application\/x-www-form-urlencoded(?:\s*;|\s*$)/i.test(request.headers.get("content-type") ?? "")) return null;
  const text = await request.text(); if (text.length > 4096) return null;
  const params = new URLSearchParams(text);
  return [...params.keys()].some(key => params.getAll(key).length !== 1) ? null : params;
};
const date = (seconds: number) => new Date(seconds * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC";
const same = (a: string, b: string) => { const x = Buffer.from(a), y = Buffer.from(b); return x.length === y.length && timingSafeEqual(x, y); };

export function createConnectionsHttp(options: Options) {
  const { origin, secret, invoke, identity } = options;
  const now = options.now ?? (() => Math.floor(Date.now() / 1000));
  const csrfFor = (owner: Owner) => sealProspectusCookie(secret, CSRF_PURPOSE, { ...owner }, now() + CSRF_SECONDS);
  const csrfValid = (token: string, owner: Owner) => { const claim = openProspectusCookie<Owner>(secret, CSRF_PURPOSE, token, now()); return !!claim && claim.kind === owner.kind && claim.subject === owner.subject; };
  const owners = async (request: Request) => {
    const found: Owner[] = [];
    for (const kind of ["staff", "reader"] as const) {
      if (kind === "reader" && options.readerAvailable === false) continue;
      const signedIn = await identity(request, kind);
      if (signedIn && signedIn.upstream_expiry > now()) found.push(ownerOf(signedIn.principal));
    }
    return found;
  };
  const section = (owner: Owner, connections: McpConnection[], next: string | null) => {
    const label = owner.kind === "staff" ? "Staff connections" : "Reader connections";
    const rows = connections.map(c => `<div class="card"><div><strong>${escapeHtml(c.client)}</strong><small>Approved ${date(c.approved)} · ${c.state === "active" || c.state === "pending" ? "Ends" : "Ended"} ${date(c.expires)}</small><span class="state">${c.state === "active" ? "Active" : c.state === "pending" ? "Waiting to finish connecting" : c.state === "expired" ? "Expired" : "Disconnected"}</span></div>${c.state === "active" || c.state === "pending" ? `<form method="post" action="/mcp/connections"><input type="hidden" name="csrf" value="${escapeHtml(csrfFor(owner))}"><input type="hidden" name="kind" value="${owner.kind}"><input type="hidden" name="grant" value="${escapeHtml(c.id)}"><button type="submit">Disconnect</button></form>` : ""}</div>`).join("");
    return `<section aria-labelledby="${owner.kind}-connections"><h2 id="${owner.kind}-connections">${label}</h2>${rows || "<p>No connections yet.</p>"}${next ? `<p><a href="/mcp/connections?${owner.kind}_cursor=${encodeURIComponent(next)}">Show more</a></p>` : ""}</section>`;
  };
  return {
    page: async (request: Request) => {
      if (request.method !== "GET") return new Response(null, { status: 405, headers: { ...noStore, Allow: "GET, POST" } });
      let found: Owner[];
      try { found = await owners(request); } catch { return shell("Connections unavailable", "<h1>Connections unavailable</h1><p>Try again later.</p>", 503); }
      if (!found.length) return shell("Sign in", '<h1>Sign in to manage connections</h1><p>Sign in to this site, then return to this page. <a href="/newsroom">Newsroom sign-in</a> · <a href="/">Reader sign-in</a></p>', 401);
      const url = new URL(request.url);
      const notice = messages[url.searchParams.get("result") ?? ""];
      let sections = "";
      try {
        for (const owner of found) {
          const cursor = url.searchParams.get(`${owner.kind}_cursor`) ?? undefined;
          const result = await invoke({ operation: "list", kind: owner.kind, subject: owner.subject, ...(cursor && cursor.length <= 2048 ? { cursor } : {}) });
          if (!("connections" in result)) return shell("Connections unavailable", "<h1>Connections unavailable</h1><p>Try again later.</p>", 503);
          sections += section(owner, result.connections, result.next);
        }
      } catch { return shell("Connections unavailable", "<h1>Connections unavailable</h1><p>Try again later.</p>", 503); }
      return shell("Agent connections", `<h1>Agent connections</h1><p>Agents you have connected to this publication. Disconnecting one ends only that connection; your browser stays signed in. To connect again, add the same endpoint in your agent and approve it.</p>${notice ? `<p class="note" role="status">${escapeHtml(notice)}</p>` : ""}${sections}`);
    },
    disconnect: async (request: Request) => {
      if (request.method !== "POST") return new Response(null, { status: 405, headers: { ...noStore, Allow: "GET, POST" } });
      if (request.headers.get("origin") !== origin) return new Response(null, { status: 403, headers: noStore });
      const params = await formBody(request);
      const kind = params?.get("kind"), grant = params?.get("grant") ?? "", csrf = params?.get("csrf") ?? "";
      if (!params || (kind !== "staff" && kind !== "reader") || !grant || !csrf || grant.length > 128) return new Response(null, { status: 400, headers: noStore });
      let owner: Owner | undefined;
      try {
        const signedIn = kind === "reader" && options.readerAvailable === false ? null : await identity(request, kind);
        if (signedIn && signedIn.upstream_expiry > now()) owner = ownerOf(signedIn.principal);
      } catch { return new Response(null, { status: 503, headers: noStore }); }
      if (!owner || owner.kind !== kind) return new Response(null, { status: 401, headers: noStore });
      if (!csrfValid(csrf, owner)) return new Response(null, { status: 403, headers: noStore });
      let result: McpOAuthResult;
      try { result = await invoke({ operation: "disconnect", kind: owner.kind, subject: owner.subject, grant }); }
      catch { return new Response(null, { status: 303, headers: { ...noStore, Location: `${origin}/mcp/connections?result=unavailable` } }); }
      if ("error" in result) return new Response(null, { status: 404, headers: noStore });
      return new Response(null, { status: 303, headers: { ...noStore, Location: `${origin}/mcp/connections?result=disconnected` } });
    },
  };
}
