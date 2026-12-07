const { Given, When, Then } = require("@cucumber/cucumber");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const path = require("node:path");
let checks;
const run = () => checks ??= promisify(execFile)(process.execPath, ["--import", "tsx", "scripts/test-mcp-oauth-diagnostics.ts"], { cwd: path.resolve(__dirname, "../..") });
for (const step of ["an MCP site whose authorization steps fail", "an MCP site with a configured public client"]) Given(step, function () {});
for (const step of ["a person approves a client, a client exchanges, refreshes or revokes a grant, or a route fails", "a client reads the root and path-inserted protected-resource metadata"]) When(step, function () {});
for (const step of ["each failure logs one line naming the step, error and a redacted message", "the client still receives a temporarily unavailable response", "both answer exactly as the resource route does and are never cached"]) Then(step, async function () { await run(); });
