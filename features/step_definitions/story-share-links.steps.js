const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const { Given, When, Then } = require("@cucumber/cucumber");

const root = path.resolve(__dirname, "../..");
let report;
const run = async () => {
  report ??= (await promisify(execFile)(process.execPath, ["--import", "tsx", "--test", "scripts/test-story-share.ts"], { cwd: root, maxBuffer: 8 * 1024 * 1024 })).stdout;
  return report;
};
const passed = async (pattern) => {
  if (!pattern.test(await run())) throw new Error(`Expected a passing test matching ${pattern}`);
};

for (const given of [
  "the signed-in share route answers a page, a redirect and a refusal",
  "the newsroom's function answers unknown, expired, revoked, wrong-viewer, malformed or nothing at all",
  "a visitor with no newsroom session opens a signed-in link",
  "the newsroom app and its data schema",
  "the Share a draft client in the newsroom",
]) Given(given, function () {});
for (const when of [
  "their headers are read",
  "the signed-in share route builds its response",
  "their share routes and operations are read",
  "a link is made, listed and revoked",
]) When(when, function () {});

Then("each one says noindex, no-store and no-referrer", () => passed(/✔ every answer of the signed-in share route carries the three privacy headers/));
Then("the status, headers and body are identical and say only that the link is not available", () => passed(/✔ an unknown, expired, revoked, wrong-viewer or malformed answer is one and the same page/));
Then("the visitor is redirected to the newsroom's sign-in page for that link and no draft is sent", () => passed(/✔ a signed-in link's page passes through and a visitor with no session is sent to sign in and back/));
Then("there is no public share route and no operation a guest can call", () => passed(/✔ the newsroom serves no public share route and opens no guest operation for share links/));
Then("the newsroom is asked with the chosen expiry, the version only when pinned, the address comes back in the list, and a refusal is shown in its own words", () => passed(/✔ the expiry is a choice of 7, 30 or 90 days and the client asks the newsroom to create, list and revoke/));
