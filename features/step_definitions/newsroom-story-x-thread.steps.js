const assert = require("node:assert/strict");
const { Given, Then, When } = require("@cucumber/cucumber");

const STEP = "[data-story-x-thread]";
const page = (world) => {
  assert.ok(world.page, "Expected an open browser page");
  return world.page;
};

/** The local preview's seeded Story that has no announcement (lib/local-preview-seed.ts, lib/announcements-demo.ts). */
const STORY_WITH_NO_ANNOUNCEMENT = "preview-item-version-copywriting-0";

Given("I open the Story with no X announcement in the editor at {int} by {int}", async function (width, height) {
  await this.openPath(`/newsroom/articles/${STORY_WITH_NO_ANNOUNCEMENT}?demo=1`, width, height);
  await page(this).locator(`${STEP} [data-x-thread-start]`).waitFor({ state: "visible", timeout: 30_000 });
});
Given("I open a new Story in the editor at {int} by {int}", async function (width, height) {
  await this.openPath("/newsroom/articles/new?demo=1", width, height);
  await page(this).locator("[data-newsroom-article-publish]").waitFor({ state: "visible", timeout: 30_000 });
});

When("I write the X thread", async function () {
  await page(this).locator(`${STEP} [data-x-thread-start]`).click();
  await page(this).locator(`${STEP} [data-thread-editor] [data-thread-card='1']`).waitFor({ state: "visible", timeout: 30_000 });
});

Then("the X announcement step should say {string}", async function (words) {
  const step = page(this).locator(STEP);
  await step.waitFor({ state: "visible", timeout: 10_000 });
  assert.ok((await step.innerText()).includes(words), await step.innerText());
});
Then("the X announcement step should offer {string}", async function (label) {
  assert.ok((await page(this).locator(`${STEP} [data-x-thread-start]`).innerText()).includes(label));
});
Then("there should be no X announcement step", async function () {
  assert.equal(await page(this).locator(STEP).count(), 0);
});
