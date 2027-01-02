const { Given, When, Then } = require("@cucumber/cucumber");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const path = require("node:path");
let checks;
// scripts/test-mcp-connections.ts asserts each outcome below and exits non-zero on the first that fails.
const run = () => checks ??= promisify(execFile)(process.execPath, ["--import", "tsx", "scripts/test-mcp-connections.ts"], { cwd: path.resolve(__dirname, "../..") });
Given("an MCP site where a signed-in person has connected agents", function () {});
for (const step of ["the person opens the connections page", "the person is signed in as both staff and reader", "a disconnect is submitted from another origin, with a bad token, or without a session", "the person disconnects one connection", "the person submits another connection's identifier", "the connection service cannot be reached during disconnect"]) When(step, function () {});
for (const step of ["only that person's connections are listed with their client, approval time and deadline", "no token or credential appears on the page", "the page shows a staff section and a reader section", "the connection service is never called", "the connection service is asked to revoke it for the person from the session", "repeating the request still succeeds", "the answer is not found and shows nothing private", "the person is told nothing was changed"]) Then(step, async function () { await run(); });
