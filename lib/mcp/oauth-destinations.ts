/**
 * Display labels for known host callbacks. A label is only text on the consent page: it grants nothing, and a callback
 * must still be exactly registered for its client. Anything not listed here is shown as unverified.
 */
const known: { label: string; match: (url: URL) => boolean }[] = [
  { label: "Claude", match: url => url.protocol === "https:" && url.hostname === "claude.ai" && url.pathname === "/api/mcp/auth_callback" },
  // ChatGPT documents one stable callback and callback-ID-specific paths; both are fixed paths on chatgpt.com.
  { label: "ChatGPT", match: url => url.protocol === "https:" && url.hostname === "chatgpt.com" && (url.pathname === "/connector_platform_oauth_redirect" || /^\/connector\/oauth\/[A-Za-z0-9_-]+$/.test(url.pathname)) },
  // Cursor opens its own scheme; a native client may also listen on the loopback interface of this computer.
  { label: "Cursor", match: url => url.protocol === "cursor:" && url.hostname === "anysphere.cursor-retrieval" },
  { label: "An app on this computer", match: url => url.protocol === "http:" && ["127.0.0.1", "[::1]", "localhost"].includes(url.hostname) },
];

export type DestinationDisplay = { label: string; verified: boolean; address: string };

/** The address is always the real callback (without any query); the label never replaces it. */
export function describeDestination(redirect: string): DestinationDisplay {
  try {
    const url = new URL(redirect);
    const address = `${url.origin === "null" ? `${url.protocol}//${url.host}` : url.origin}${url.pathname}`;
    const match = known.find(entry => entry.match(url));
    return match ? { label: match.label, verified: true, address } : { label: "Unverified destination", verified: false, address };
  } catch { return { label: "Unverified destination", verified: false, address: "(unreadable)" }; }
}
