const LOOPBACK_HOSTS = ["127.0.0.1", "[::1]", "localhost"];

/** A callback the consent page can show and a CSP host-source can carry: HTTPS, or HTTP on this computer; no credentials or fragment. */
export function safeMcpRedirect(value: string): boolean {
  try {
    const url = new URL(value);
    // URL accepts host characters such as semicolons that are not safe in a CSP host-source.
    if (url.hostname !== "[::1]" && !/^[a-z0-9.-]+$/.test(url.hostname)) return false;
    return !url.username && !url.password && !url.hash && (url.protocol === "https:" || (url.protocol === "http:" && LOOPBACK_HOSTS.includes(url.hostname)));
  } catch { return false; }
}

const isLoopback = (url: URL) => url.protocol === "http:" && LOOPBACK_HOSTS.includes(url.hostname);

/** Exact match against what the client registered, except that a loopback callback may use any port (RFC 8252 section 7.3). */
export function redirectMatchesRegistration(registered: readonly string[], requested: string): boolean {
  if (!safeMcpRedirect(requested)) return false;
  if (registered.includes(requested)) return true;
  const wanted = new URL(requested);
  if (!isLoopback(wanted)) return false;
  return registered.some(entry => {
    if (!safeMcpRedirect(entry)) return false;
    const url = new URL(entry);
    return isLoopback(url) && url.hostname === wanted.hostname && url.pathname === wanted.pathname && url.search === wanted.search;
  });
}
