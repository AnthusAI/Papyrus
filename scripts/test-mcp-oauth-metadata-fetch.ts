import assert from "node:assert/strict";
import { fetchClientMetadata, METADATA_MAX_BYTES, MetadataFetchRefused, metadataUrlRefusal, specialUseAddress, type MetadataTransport, type ResolvedAddress } from "../lib/mcp/oauth-metadata-fetch";

const url = "https://app.example.test/client.json";
const publicAddress: ResolvedAddress = { address: "93.184.216.34", family: 4 };
const chunks = async function* (...parts: string[]) { for (const part of parts) yield new TextEncoder().encode(part); };
const respond = (status: number, body: AsyncIterable<Uint8Array>, headers: Record<string, string> = {}): MetadataTransport => async () => ({ status, headers, body, close() {} });

async function refusal(promise: Promise<unknown>) {
  try { await promise; } catch (error) { assert.ok(error instanceof MetadataFetchRefused, String(error)); return error.reason; }
  assert.fail("the fetch was accepted");
}

async function main() {
  // URL rules: HTTPS, a path other than "/", no userinfo, fragment or dot segments, already in normal form.
  assert.equal(metadataUrlRefusal(url), null);
  assert.equal(metadataUrlRefusal("https://app.example.test/path/client.json?v=1"), null);
  for (const bad of ["http://app.example.test/c.json", "https://app.example.test", "https://app.example.test/", "https://user:pw@app.example.test/c.json", "https://app.example.test/c.json#x",
    "https://app.example.test/a/../c.json", "https://app.example.test/a/./c.json", "https://app.example.test/a/%2e%2e/c.json", "HTTPS://APP.example.test/c.json", "not a url", `https://app.example.test/${"a".repeat(2100)}`]) {
    assert.notEqual(metadataUrlRefusal(bad), null, bad);
  }

  // Special-use addresses, IPv4 and IPv6, including IPv4 carried in IPv6.
  for (const bad of ["127.0.0.1", "127.255.255.254", "10.1.2.3", "172.16.0.1", "172.31.255.255", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255", "192.0.2.1", "198.18.0.1",
    "::1", "::", "fe80::1", "fc00::1", "fd12:3456::1", "ff02::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "::ffff:7f00:1", "64:ff9b::7f00:1", "2001:db8::1", "2002:7f00:1::1", "::127.0.0.1", "not an address"]) {
    assert.equal(specialUseAddress(bad), true, bad);
  }
  for (const good of ["93.184.216.34", "8.8.8.8", "172.32.0.1", "100.63.255.255", "2606:4700:4700::1111", "2a00:1450:4001:81b::200e", "::ffff:8.8.8.8"]) assert.equal(specialUseAddress(good), false, good);

  // A good document is returned with its cache lifetime, capped at one day.
  const ok = await fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(200, chunks("{}"), { "cache-control": "public, max-age=999999" }) });
  assert.deepEqual(ok, { text: "{}", cacheSeconds: 86400 });
  assert.equal((await fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(200, chunks("{}"), { "cache-control": "no-store" }) })).cacheSeconds, 0);
  assert.equal((await fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(200, chunks("{}")) })).cacheSeconds, 0);

  // The connection goes to the checked address, once, and the transport is never reached for a refused address.
  let seen: string[] = [];
  const watching: MetadataTransport = async ({ address }) => { seen.push(address.address); return { status: 200, headers: {}, body: chunks("{}"), close() {} }; };
  await fetchClientMetadata(url, { lookup: async () => [publicAddress, { address: "93.184.216.35", family: 4 }], transport: watching });
  assert.deepEqual(seen, ["93.184.216.34"]);
  seen = [];
  for (const addresses of [[{ address: "10.0.0.5", family: 4 }], [publicAddress, { address: "127.0.0.1", family: 4 }], [{ address: "::ffff:169.254.169.254", family: 6 }]] as ResolvedAddress[][]) {
    assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => addresses, transport: watching })), "address");
  }
  assert.deepEqual(seen, []);
  assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => [], transport: watching })), "dns");
  assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => { throw new Error("no such host"); }, transport: watching })), "dns");
  assert.equal(await refusal(fetchClientMetadata("http://app.example.test/c.json", { lookup: async () => [publicAddress], transport: watching })), "url");

  // Redirects are not followed; only 200 is accepted.
  for (const status of [301, 302, 307, 308]) assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(status, chunks(""), { location: "https://other.test/" }) })), "redirect");
  for (const status of [201, 204, 400, 404, 500]) assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(status, chunks("{}")) })), "status");

  // At most 5 KB: a declared length or a stream over the limit is refused, and the stream is closed early.
  assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(200, chunks("{}"), { "content-length": String(METADATA_MAX_BYTES + 1) }) })), "too_large");
  let closed = false, produced = 0;
  const endless = async function* () { while (true) { produced += 1024; yield new Uint8Array(1024); } };
  const streaming: MetadataTransport = async () => ({ status: 200, headers: {}, body: endless(), close: () => { closed = true; } });
  assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: streaming })), "too_large");
  assert.ok(closed && produced <= METADATA_MAX_BYTES + 1024, "reading stopped at the limit and the connection was closed");
  assert.equal((await fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(200, chunks("x".repeat(METADATA_MAX_BYTES))) })).text.length, METADATA_MAX_BYTES);

  // A slow server and a failing connection are refused.
  const never = async function* () { await new Promise(() => {}); yield new Uint8Array(); };
  assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: respond(200, never()), timeoutMs: 50 })), "timeout");
  assert.equal(await refusal(fetchClientMetadata(url, { lookup: async () => [publicAddress], transport: async () => { throw new Error("connect refused"); } })), "transport");
  console.log("MCP client metadata fetcher checks passed");
}
main().then(() => process.exit(0), error => { console.error(error); process.exit(1); });
