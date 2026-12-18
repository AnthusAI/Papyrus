import { allowedOrigins } from "./allowed-origins";

type Change = { added: string[]; removed: string[] };
export type PreviewResult = {
  ok: boolean; revision?: string; version?: number; publishedVersion?: number;
  markup?: string; stylesheets?: string[]; bodyClass?: string; origin?: string;
  changes?: Change[]; errors?: { code?: string }[];
};

export function pendingReviewHost(siteOrigin: string, consoleSetting: string | undefined, viewerHost: string,
  surface: "publication" | "launch" | "render"): { status: 200 | 404 | 503; consoleOrigin?: string } {
  const configured = consoleSetting?.trim();
  const origins = allowedOrigins(siteOrigin, { PAPYRUS_CONSOLE_ORIGIN: configured });
  if (configured && !origins.includes(configured)) return { status: 503 };
  const [, consoleOrigin] = origins;
  if (surface === "render" && !consoleOrigin) return { status: 404 };
  const intendedHost = new URL(surface === "publication" ? siteOrigin : (consoleOrigin ?? siteOrigin)).host;
  if (viewerHost.toLowerCase() !== intendedHost) return { status: 404 };
  return { status: 200, consoleOrigin };
}

const headers = {
  "Cache-Control": "private, no-store, max-age=0",
  "Content-Type": "text/html; charset=utf-8",
  "X-Robots-Tag": "noindex, nofollow, noarchive",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; sandbox allow-popups allow-top-navigation-by-user-activation",
};

const escape = (value: string) => value.replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]!);
const explain = (message: string, status: number, link = "", extraHeaders = headers) =>
  new Response(`<!doctype html><html lang="en"><title>Story preview</title><main><h1>Story preview</h1><p>${escape(message)}</p>${link}</main></html>`, { status, headers: extraHeaders });

export async function pendingStoryPreview(request: Request, params: { id: string; version: string }, deps: {
  origin: string;
  authorized: () => Promise<boolean>;
  load: (args: Record<string, string>) => Promise<PreviewResult>;
  frameOrigin?: string;
  mintOnly?: boolean;
}): Promise<Response> {
  const url = new URL(request.url);
  const { id, version } = params;
  const policy = deps.frameOrigin ? { ...headers,
    "Content-Security-Policy": `default-src 'none'; img-src ${deps.origin} data:; style-src ${deps.origin} 'unsafe-inline'; font-src ${deps.origin} data:; base-uri ${deps.origin}; form-action 'none'; frame-ancestors ${deps.frameOrigin}; sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-top-navigation-by-user-activation`,
  } : headers;
  if (!/^[0-9a-f]{8}$/.test(id) || !/^[1-9][0-9]{0,8}$/.test(version)) return explain("No pending review at this address.", 404);
  try {
    if (!await deps.authorized()) return explain("Sign in as an editor on this publication, then return to this address.", 401,
      `<p><a href="${escape(new URL("/newsroom", deps.origin).href)}" target="_blank" rel="noopener noreferrer">Open newsroom sign-in</a></p>`, policy);
    const revision = url.searchParams.get("revision");
    const mode = url.searchParams.get("mode");
    if ((revision && !/^[0-9a-f]{64}$/.test(revision)) || (mode && mode !== "changes")) return explain("Invalid preview link.", 400);
    if ((deps.frameOrigin && !revision) || (deps.mintOnly && (revision || mode))) return explain("Invalid preview link.", 400);
    const result = await deps.load({ publicId: id, version, ...(revision ? { revision } : {}), ...(mode ? { mode } : {}) });
    if (!result.ok) {
      const stale = result.errors?.[0]?.code === "stale_version";
      return explain(stale ? "This review link no longer matches the draft and published revision. Ask for a new preview link." : "No pending review at this address.", stale ? 409 : 404, "", policy);
    }
    const href = new URL(`/api/story-preview/${id}/${version}`, deps.origin);
    if (!revision) {
      if (!result.revision || !/^[0-9a-f]{64}$/.test(result.revision)) throw new Error("Missing pinned revision");
      href.searchParams.set("revision", result.revision);
      return new Response(null, { status: 303, headers: { ...headers, Location: href.href } });
    }
    if (result.origin !== deps.origin || result.revision !== revision || String(result.version) !== version ||
        !result.markup || !result.publishedVersion) throw new Error("The renderer returned a different review pair");
    href.searchParams.set("revision", revision);
    if (!mode) href.searchParams.set("mode", "changes");
    const styleLinks = (result.stylesheets ?? []).filter(path => new URL(path).origin === deps.origin)
      .map(path => `<link rel="stylesheet" href="${escape(path)}">`).join("");
    const changes = mode ? `<aside class="review-diff" aria-label="Changes from the published version"><h2>Changes from published revision ${result.publishedVersion}</h2>
      ${result.changes?.length ? result.changes.map(change => `<div class="review-block">
        ${change.removed.map(t => `<p><strong>Removed: </strong><del>${escape(t)}</del></p>`).join("")}
        ${change.added.map(t => `<p><strong>Added: </strong><ins>${escape(t)}</ins></p>`).join("")}
      </div>`).join("") : "<p>No changed text blocks.</p>"}</aside>` : "";
    const page = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Pending Story preview</title>
      ${deps.frameOrigin ? `<base href="${escape(deps.origin)}/">` : ""}${styleLinks}<style>.review-bar,.review-diff{max-width:72rem;margin:1rem auto;padding:1rem}.review-bar{border:2px solid}.review-block{margin:1rem 0}.review-block ins,.review-block del{white-space:pre-wrap}.review-block ins{background:#cef6d6;color:#131313}.review-block del{background:#ffdfdc;color:#131313}</style></head>
      <body class="${escape(result.bodyClass ?? "")}"><header class="review-bar"><strong>Unpublished preview</strong> · Draft ${result.version}, compared with published revision ${result.publishedVersion} ·
      <a href="${escape(href.href)}"${deps.frameOrigin ? ' target="_top"' : ""}>${mode ? "Hide changes" : "Show changes"}</a></header>
      ${result.markup}${changes}</body></html>`;
    return new Response(page, { headers: policy });
  } catch {
    return explain("The preview could not be drawn safely. Please try again later.", 503, "", policy);
  }
}


/** Only an isolated frame address travels through the publication host. It never reads editorial data or cookies. */
export function pendingReviewShell(request: Request, params: { id: string; version: string }, origin: string, consoleOrigin: string): Response {
  const url = new URL(request.url);
  const revision = url.searchParams.get("revision");
  const mode = url.searchParams.get("mode");
  if (!/^[0-9a-f]{8}$/.test(params.id) || !/^[1-9][0-9]{0,8}$/.test(params.version) ||
      !revision || !/^[0-9a-f]{64}$/.test(revision) || (mode && mode !== "changes")) {
    return explain("Open this preview from the saved draft in the newsroom.", 400);
  }
  const frame = new URL(`/api/story-preview-render/${params.id}/${params.version}`, consoleOrigin);
  frame.searchParams.set("revision", revision);
  if (mode) frame.searchParams.set("mode", mode);
  const policy = { ...headers,
    "Content-Security-Policy": `default-src 'none'; style-src 'unsafe-inline'; frame-src ${consoleOrigin}; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`,
  };
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Unpublished Story preview</title><style>body{margin:0}iframe{display:block;width:100%;height:93dvh;border:0}nav{padding:.5rem;font:1rem system-ui}</style></head>
    <body><nav aria-label="Preview account"><a href="${escape(new URL("/newsroom", consoleOrigin).href)}" target="_blank" rel="noopener noreferrer">Newsroom sign-in</a> ·
    <a href="${escape(new URL(url.pathname + url.search, origin).href)}">Reload preview</a></nav>
    <iframe title="Unpublished Story preview" src="${escape(frame.href)}" sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-top-navigation-by-user-activation"></iframe></body></html>`, { headers: policy });
}
