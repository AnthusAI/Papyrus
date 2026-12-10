const { Given, When, Then } = require("@cucumber/cucumber");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const path = require("node:path");
const root = path.resolve(__dirname, "../..");
const runs = new Map();
const run = script => { if (!runs.has(script)) runs.set(script, promisify(execFile)(process.execPath, ["--import", "tsx", script], { cwd: root })); return runs.get(script); };
const routes = "scripts/test-mcp-oauth-clients.ts", fetcher = "scripts/test-mcp-oauth-metadata-fetch.ts";

for (const step of ["a client whose client_id is the URL of a valid metadata document", "metadata documents that name another client_id, redirect, grow past 5 KB, answer other than 200, hold a secret, lack a client_name or sit on a private address", "a document that lists an HTTPS callback and a loopback callback", "a document served with a Cache-Control lifetime and one that fails and then recovers", "host names that resolve to loopback, private, link-local, carrier-grade NAT, multicast and IPv4-mapped addresses", "a client with a valid document", "a code issued to one client", "the authorization server metadata"]) Given(step, function () {});
for (const step of ["the client starts authorization, the person approves, and the client exchanges the code", "a client starts authorization with each of them", "the client asks for another path, another HTTPS port, or a different loopback port", "authorization starts several times", "the fetcher resolves them", "the person opens the consent page", "another client_id, or a name that is not a metadata URL, presents it", "a client reads it"]) When(step, function () {});
for (const step of ["the client receives a code at a redirect its document lists and then its tokens", "each is refused with the safe page, nothing is stored, and the browser is never sent to the client", "only the loopback port may differ, and the consent page warns that a loopback app runs on this computer", "the valid document is fetched once, and a failure is fetched again next time", "it shows the name the client claims, the host the document came from, and the callback address", "the token endpoint answers invalid_client", "it says client_id_metadata_document_supported is true and names no registration endpoint"]) Then(step, async function () { await run(routes); });
Then("it refuses before connecting, and it connects to the address it checked and follows no redirect", async function () { await run(fetcher); });
