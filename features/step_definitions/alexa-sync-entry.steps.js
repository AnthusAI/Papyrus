const assert = require("node:assert/strict");
const path = require("node:path");
const { runOwned, stepDeadline } = require("./alexa-fixture.cjs");
const { When, Then } = require("@cucumber/cucumber");

async function behaviour(deadline, name) {
  const result = await runOwned(process.execPath, ["--import", "tsx", "scripts/test-alexa-sync-entry.ts", name], { deadline, cwd: path.resolve(__dirname, "../..") });
  return JSON.parse(result.stdout.trim().split("\n").pop()).behaviour;
}

When("the sync's command-line entry point runs for a site without the alexa plugin", { timeout: 120_000 }, async function () {
  this.passed = await behaviour(stepDeadline(), "the build's sync entry point starts and skips a site without the plugin");
});
When("the by-hand sync script runs for a site without the alexa plugin", { timeout: 120_000 }, async function () {
  this.passed = await behaviour(stepDeadline(), "the by-hand sync script starts too");
});
Then("it says it skipped and exits successfully", function () {
  assert.ok(this.passed);
});
