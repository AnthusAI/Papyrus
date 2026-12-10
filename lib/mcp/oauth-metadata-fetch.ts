import { lookup as dnsLookup } from "node:dns/promises";
import { request as httpsRequest } from "node:https";
import net from "node:net";

/** Every refusal of a client metadata fetch carries one of these reasons; the reason is logged, never shown and never carries a body. */
export type FetchRefusal = "url" | "dns" | "address" | "transport" | "timeout" | "redirect" | "status" | "too_large";
export class MetadataFetchRefused extends Error {
  constructor(readonly reason: FetchRefusal) { super(`Client metadata fetch refused: ${reason}`); }
}

export const METADATA_MAX_BYTES = 5 * 1024;
export const METADATA_TIMEOUT_MS = 4000;
const URL_MAX_LENGTH = 2048;

export type ResolvedAddress = { address: string; family: 4 | 6 };
export type MetadataResponse = { status: number; headers: Record<string, string | string[] | undefined>; body: AsyncIterable<Uint8Array>; close(): void };
/** Opens one connection to exactly the address that was checked and sends the GET. It never resolves a name itself and never follows a redirect. */
export type MetadataTransport = (target: { address: ResolvedAddress; url: URL; signal: AbortSignal }) => Promise<MetadataResponse>;
export type MetadataFetchDependencies = { lookup?: (hostname: string) => Promise<ResolvedAddress[]>; transport?: MetadataTransport; timeoutMs?: number };
export type FetchedMetadata = { text: string; cacheSeconds: number };

function ipv4Bytes(address: string): number[] | null {
  const parts = address.split(".");
  if (parts.length !== 4 || !parts.every(part => /^\d{1,3}$/.test(part) && Number(part) <= 255)) return null;
  return parts.map(Number);
}

function ipv6Bytes(address: string): number[] | null {
  let text = address.split("%")[0].toLowerCase();
  const tail = /(\d+\.\d+\.\d+\.\d+)$/.exec(text);
  if (tail) {
    const v4 = ipv4Bytes(tail[1]);
    if (!v4) return null;
    text = `${text.slice(0, -tail[1].length)}${((v4[0] << 8) | v4[1]).toString(16)}:${((v4[2] << 8) | v4[3]).toString(16)}`;
  }
  const halves = text.split("::");
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(":") : [];
  const rest = halves.length === 2 && halves[1] ? halves[1].split(":") : [];
  const missing = 8 - head.length - rest.length;
  if (halves.length === 1 ? missing !== 0 : missing < 0) return null;
  const groups = [...head, ...Array<string>(missing).fill("0"), ...rest];
  if (groups.length !== 8 || !groups.every(group => /^[0-9a-f]{1,4}$/.test(group))) return null;
  return groups.flatMap(group => { const value = parseInt(group, 16); return [value >> 8, value & 255]; });
}

const inRange = (bytes: number[], prefix: number[], bits: number) => {
  for (let index = 0; index < bits; index += 1) {
    const byte = index >> 3, mask = 0x80 >> (index & 7);
    if (((bytes[byte] ^ (prefix[byte] ?? 0)) & mask) !== 0) return false;
  }
  return true;
};

const IPV4_SPECIAL: [number[], number][] = [
  [[0, 0, 0, 0], 8], [[10, 0, 0, 0], 8], [[100, 64, 0, 0], 10], [[127, 0, 0, 0], 8], [[169, 254, 0, 0], 16], [[172, 16, 0, 0], 12],
  [[192, 0, 0, 0], 24], [[192, 0, 2, 0], 24], [[192, 88, 99, 0], 24], [[192, 168, 0, 0], 16], [[198, 18, 0, 0], 15], [[198, 51, 100, 0], 24],
  [[203, 0, 113, 0], 24], [[224, 0, 0, 0], 4], [[240, 0, 0, 0], 4],
];
const IPV6_SPECIAL: [number[], number][] = [
  [[0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], 128], [[0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1], 128],
  [[0, 0x64, 0xff, 0x9b, 0, 1], 48], [[0x01, 0, 0, 0, 0, 0, 0, 0], 64], [[0x20, 0x01, 0, 0], 23], [[0x20, 0x01, 0x0d, 0xb8], 32],
  [[0xfc, 0], 7], [[0xfe, 0x80], 10], [[0xfe, 0xc0], 10], [[0xff, 0], 8], [[0x3f, 0xff, 0x00], 20],
];

/** True for loopback, private, link-local, CGNAT, multicast, unspecified and every other special-use address (RFC 6890), including IPv4 carried inside IPv6. */
export function specialUseAddress(address: string): boolean {
  if (net.isIPv4(address)) {
    const bytes = ipv4Bytes(address);
    return !bytes || IPV4_SPECIAL.some(([prefix, bits]) => inRange(bytes, prefix, bits));
  }
  if (!net.isIPv6(address)) return true;
  const bytes = ipv6Bytes(address);
  if (!bytes) return true;
  if (IPV6_SPECIAL.some(([prefix, bits]) => inRange(bytes, prefix, bits))) return true;
  const allZeroBefore = (count: number) => bytes.slice(0, count).every(byte => byte === 0);
  if (allZeroBefore(10) && bytes[10] === 0xff && bytes[11] === 0xff) return specialUseAddress(bytes.slice(12).join("."));
  if (allZeroBefore(12)) return specialUseAddress(bytes.slice(12).join("."));
  if (bytes[0] === 0 && bytes[1] === 0x64 && bytes[2] === 0xff && bytes[3] === 0x9b && bytes.slice(4, 12).every(byte => byte === 0)) return specialUseAddress(bytes.slice(12).join("."));
  if (bytes[0] === 0x20 && bytes[1] === 0x02) return specialUseAddress(bytes.slice(2, 6).join("."));
  return false;
}

/** The URL rules of the client ID metadata document draft: HTTPS, a path other than "/", no userinfo, fragment or dot segments, already in normal form. */
export function metadataUrlRefusal(value: string): string | null {
  if (value.length > URL_MAX_LENGTH) return "too long";
  let url: URL;
  try { url = new URL(value); } catch { return "not a URL"; }
  if (url.protocol !== "https:") return "not HTTPS";
  if (url.username || url.password) return "has userinfo";
  if (value.includes("#")) return "has a fragment";
  if (url.pathname === "/") return "path is /";
  if (url.href !== value) return "not in normal form";
  const authorityEnd = value.indexOf("/", "https://".length);
  const rawPath = value.slice(authorityEnd).split(/[?#]/)[0];
  if (rawPath.split("/").some(segment => /^(\.|%2e)(\.|%2e)?$/i.test(segment))) return "has dot segments";
  return null;
}

const systemLookup = async (hostname: string): Promise<ResolvedAddress[]> =>
  (await dnsLookup(hostname, { all: true, verbatim: true })).map(entry => ({ address: entry.address, family: entry.family === 6 ? 6 : 4 }));

/** The real transport: HTTPS to the address that was checked, with the certificate verified against the host name from the URL. */
export const httpsTransport: MetadataTransport = ({ address, url, signal }) => new Promise((resolve, reject) => {
  const request = httpsRequest({
    host: address.address, port: url.port || 443, method: "GET", path: `${url.pathname}${url.search}`, agent: false, signal,
    servername: net.isIP(url.hostname) ? undefined : url.hostname,
    headers: { Host: url.host, Accept: "application/json", "User-Agent": "papyrus-mcp-oauth" },
  }, response => resolve({ status: response.statusCode ?? 0, headers: response.headers, body: response, close: () => response.destroy() }));
  request.on("error", reject);
  request.end();
});

function cacheSecondsOf(headers: MetadataResponse["headers"]): number {
  const raw = headers["cache-control"];
  const value = (Array.isArray(raw) ? raw.join(",") : raw ?? "").toLowerCase();
  if (/(^|[\s,])(no-store|no-cache)([\s,=]|$)/.test(value)) return 0;
  const age = /(?:^|[\s,])max-age=(\d+)/.exec(value);
  return age ? Math.min(Number(age[1]), 24 * 60 * 60) : 0;
}

/**
 * Fetches one client metadata document. The host name is resolved here, every resolved address must be public, and the connection goes to
 * the address that was checked, so a second resolution cannot rebind it. Redirects are never followed; only a 200 within the size and time
 * limits is accepted. Throws MetadataFetchRefused for every refusal.
 */
export async function fetchClientMetadata(value: string, dependencies: MetadataFetchDependencies = {}): Promise<FetchedMetadata> {
  if (metadataUrlRefusal(value)) throw new MetadataFetchRefused("url");
  const url = new URL(value);
  const lookup = dependencies.lookup ?? systemLookup, transport = dependencies.transport ?? httpsTransport;
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => { controller.abort(); reject(new MetadataFetchRefused("timeout")); }, dependencies.timeoutMs ?? METADATA_TIMEOUT_MS);
  });
  let response: MetadataResponse | undefined;
  const work = async (): Promise<FetchedMetadata> => {
    let addresses: ResolvedAddress[];
    try { addresses = await lookup(url.hostname.replace(/^\[|\]$/g, "")); } catch { throw new MetadataFetchRefused("dns"); }
    if (!addresses.length) throw new MetadataFetchRefused("dns");
    if (addresses.some(entry => specialUseAddress(entry.address))) throw new MetadataFetchRefused("address");
    try { response = await transport({ address: addresses[0], url, signal: controller.signal }); } catch { throw new MetadataFetchRefused("transport"); }
    if (response.status >= 300 && response.status < 400) throw new MetadataFetchRefused("redirect");
    if (response.status !== 200) throw new MetadataFetchRefused("status");
    const declared = Number(response.headers["content-length"]);
    if (Number.isFinite(declared) && declared > METADATA_MAX_BYTES) throw new MetadataFetchRefused("too_large");
    const chunks: Uint8Array[] = []; let length = 0;
    try {
      for await (const chunk of response.body) {
        length += chunk.byteLength;
        if (length > METADATA_MAX_BYTES) throw new MetadataFetchRefused("too_large");
        chunks.push(chunk);
      }
    } catch (error) { if (error instanceof MetadataFetchRefused) throw error; throw new MetadataFetchRefused("transport"); }
    return { text: Buffer.concat(chunks).toString("utf8"), cacheSeconds: cacheSecondsOf(response.headers) };
  };
  try { return await Promise.race([work(), deadline]); }
  finally { clearTimeout(timer); controller.abort(); response?.close(); }
}
