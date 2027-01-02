const assert = require("node:assert/strict");
const { Given, Then, When } = require("@cucumber/cucumber");

const ROOT = "[data-learned-rules]";
const openPage = (world) => {
  assert.ok(world.page, "Expected an open browser page");
  return world.page;
};
const ruleItem = (world, guidance) => openPage(world).locator(`${ROOT} [data-learned-rule]`, { hasText: guidance }).first();

Given("I open the learned rules page at {int} by {int}", async function (width, height) {
  await this.openPath("/newsroom/announcements/learned?demo=1", width, height);
  await openPage(this).waitForSelector(ROOT, { state: "visible", timeout: 30_000 });
});

Then("the learned rules page lists a rule waiting for a decision", async function () {
  await openPage(this).locator(`${ROOT} [data-learned-state='proposed']`).first().waitFor({ state: "visible" });
});
Then("the learned rules page lists rules the drafter reads now with how their drafts ended", async function () {
  const inForce = openPage(this).locator(`${ROOT} [data-learned-state='accepted']`);
  assert.ok((await inForce.count()) >= 1);
  assert.match(await inForce.first().locator("[data-learned-health]").innerText(), /drafts written under it/);
});

When("I start to switch off the rule {string}", async function (guidance) {
  await ruleItem(this, guidance).locator("[data-learned-action='retire']").click();
});
When("I confirm without a reason", async function () {
  await openPage(this).locator("[data-learned-confirm-button]").click();
});
When("I switch off the rule {string} because {string}", async function (guidance, reason) {
  await ruleItem(this, guidance).locator("[data-learned-action='retire']").click();
  await openPage(this).locator("[data-learned-reason]").fill(reason);
  await openPage(this).locator("[data-learned-confirm-button]").click();
});

Then("the learned rules page says {string}", async function (words) {
  await openPage(this).waitForFunction(([selector, wanted]) => document.querySelector(selector).innerText.includes(wanted), [ROOT, words], { timeout: 10_000 });
});
Then("the rule {string} is listed under switched off or rejected", async function (guidance) {
  const switchedOff = openPage(this).locator(`${ROOT} [data-learned-section='off'] [data-learned-rule]`, { hasText: guidance });
  await switchedOff.first().waitFor({ state: "visible" });
});
Then("nothing on the learned rules page is wider than the screen", async function () {
  const overflow = await openPage(this).evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(overflow <= 0, `the page is ${overflow}px wider than the screen`);
});
