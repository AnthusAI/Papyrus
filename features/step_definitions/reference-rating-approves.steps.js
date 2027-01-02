const assert = require("node:assert/strict");
const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const { Given, When, Then } = require("@cucumber/cucumber");

const root = path.resolve(__dirname, "../..");
let report;
// scripts/test-reference-review-api.ts runs the real curation handler; each assertion there prints a line when it holds, and the test passes only when all do.
const run = async () => {
  report ??= (await promisify(execFile)(process.execPath, ["--import", "tsx", "--test", "scripts/test-reference-review-api.ts"], { cwd: root, maxBuffer: 8 * 1024 * 1024 })).stdout;
  return report;
};
const holds = async (line) => {
  const out = await run();
  assert.match(out, /fail 0/);
  assert.ok(out.includes(line), `the handler test did not report: ${line}`);
};

for (const given of [
  "the curation handler and a Reference that is pending, rejected or archived",
  "the curation handler and a Reference the router accepted and another a person accepted",
  "the curation handler and a pending Reference",
  "the curation handler and the hosted MCP agent route for References",
]) Given(given, function () {});
for (const when of [
  "a signed-in editor rates each of them",
  "a signed-in editor rates both",
  "a signed-in editor clears its rating",
  "an agent rates a pending, a rejected, an archived and an automatically accepted Reference",
  "an agent rates a Reference a person rejected",
]) When(when, function () {});
Then("each is accepted by that editor with the note saying the rating accepted it", () => holds("rating: a star accepts a pending, rejected or archived Reference"));
Then("the router's acceptance becomes the editor's and keeps its Section, and the person's acceptance keeps its author and reason", () => holds("leaves a person's acceptance alone"));
Then("the Reference is still pending", () => holds("rating: clearing a rating leaves the status as it was"));
Then("the pending, rejected and archived ones are accepted as agent decisions and the automatic acceptance is left as it was", () => holds("agent-guard: a star from an agent accepts a rejected or archived Reference and leaves an acceptance alone"));
Then("the rating is saved and the Reference stays rejected by that person", () => holds("agent-guard: a star from an agent leaves a person's rejection in place"));
