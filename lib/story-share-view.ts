/**
 * What the newsroom's share route answers over HTTP for a signed-in link (docs/story-share-links.md). Pure builders live here so the cases are tested without a server;
 * `story-share-server.ts` is the one place that talks to the newsroom's function, always as the visitor's own signed-in session.
 *
 * A link for anyone is not served here at all: it is a static page on the site. This route exists only for links limited to signed-in editors and admins.
 */

export const SHARE_TOKEN_PATTERN = /^[A-Za-z0-9_-]{43}$/;

export const SHARE_HEADERS = {
  "X-Robots-Tag": "noindex, nofollow",
  "Cache-Control": "no-store",
  "Referrer-Policy": "no-referrer",
} as const;

export type ShareAnswer = { state: "ok"; html: string } | { state: "unavailable" };

const UNAVAILABLE: ShareAnswer = { state: "unavailable" };

/** Anything that is not exactly an ok answer with a page is the plain "not available" one. */
export function parseShareAnswer(raw: unknown): ShareAnswer {
  let value = raw;
  if (typeof value === "string") {
    try {
      value = JSON.parse(value);
    } catch {
      return UNAVAILABLE;
    }
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) return UNAVAILABLE;
  const record = value as Record<string, unknown>;
  return record.state === "ok" && typeof record.html === "string" && record.html !== "" ? { state: "ok", html: record.html } : UNAVAILABLE;
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function htmlResponse(html: string, status: number): Response {
  return new Response(html, { status, headers: { "Content-Type": "text/html; charset=utf-8", ...SHARE_HEADERS } });
}

/** The one page for a link that is unknown, expired, revoked, ended, not for this visitor, or broken: the same words, status and headers. */
export function unavailableResponse(): Response {
  return htmlResponse(
    `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">` +
      `<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="no-referrer"><title>This link is not available</title>` +
      `<style>:root{color-scheme:light dark}body{margin:0;display:grid;min-height:100vh;place-items:center;font:1rem/1.5 system-ui,sans-serif;background:Canvas;color:CanvasText}` +
      `main{max-width:32rem;padding:1.5rem}h1{font-size:1.4rem;margin:0 0 .75rem}</style></head>` +
      `<body><main><h1>This link is not available</h1><p>${escapeHtml("Ask the person who sent it for a new one.")}</p></main></body></html>`,
    404,
  );
}

export function shareResponse(answer: ShareAnswer): Response {
  return answer.state === "ok" ? htmlResponse(answer.html, 200) : unavailableResponse();
}

/** A visitor with no session is sent to the newsroom's sign-in page for this link, which sends them back once they are signed in. */
export function signInRedirect(path: string): Response {
  return new Response(null, { status: 302, headers: { Location: path, ...SHARE_HEADERS } });
}
