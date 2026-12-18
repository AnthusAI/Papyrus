const { Given, When, Then } = require("@cucumber/cucumber");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const path = require("node:path");
// The first applicable Then runs the whole local fixture; later steps share its
// result. Give the child its own deadline before Cucumber can abandon the wait.
const fixtureTimeoutMs = 30_000;
const assertionTimeoutMs = fixtureTimeoutMs + 2_000;
let checks;
const run = () => checks ??= promisify(execFile)(process.execPath, ["--import", "tsx", "scripts/test-mcp-oauth-diagnostics.ts"], {
  cwd: path.resolve(__dirname, "../.."),
  timeout: fixtureTimeoutMs,
  killSignal: "SIGKILL",
}).catch(error => {
  if (error.killed && error.signal === "SIGKILL") {
    throw new Error(`Local MCP OAuth diagnostics fixture exceeded ${fixtureTimeoutMs} ms`, { cause: error });
  }
  throw error;
});
for (const step of ["an MCP site whose authorization steps fail", "an MCP site with a configured public client", "an MCP site whose newsroom is mounted at the site root"]) Given(step, function () {});
for (const step of ["a person approves a client, a client exchanges, refreshes or revokes a grant, or a route fails", "a client reads the root and path-inserted protected-resource metadata", "a client opens the OAuth discovery documents or a person opens the consent and sign-in pages"]) When(step, function () {});
for (const step of ["each failure logs one line naming the step, error and a redacted message", "the client still receives a temporarily unavailable response", "both answer exactly as the resource route does and are never cached", "those paths are served where they are and are not rewritten under the newsroom"]) Then(step, { timeout: assertionTimeoutMs }, async function () { await run(); });
