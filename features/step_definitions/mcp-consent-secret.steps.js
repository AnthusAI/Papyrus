const { Given, When, Then } = require("@cucumber/cucumber");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const path = require("node:path");
let checks;
const run = () => checks ??= promisify(execFile)(process.execPath, ["--import", "tsx", "scripts/test-mcp-consent-secret.ts"], { cwd: path.resolve(__dirname, "../..") });
for (const step of ["a site with MCP on whose branch has no consent sealing secret", "a site with MCP on, the consent sealing secret and no Prospectus accounts endpoint"]) Given(step, function () {});
for (const step of ["the site backend is planned", "the site backend is planned and a person opens the consent page"]) When(step, function () {});
for (const step of ["the build stops, naming PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER and saying to redeploy the app-shell stack", "the MCP service is planned", "the consent page offers staff sign-in and says reader authorization is unavailable"]) Then(step, async function () { await run(); });
