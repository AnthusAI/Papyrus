const assert = require("node:assert/strict");
const { Then, When } = require("@cucumber/cucumber");

const page = (world) => {
  assert.ok(world.page, "Expected an open browser page");
  return world.page;
};
const LINKEDIN = "[data-announcements-linkedin]";

Then("the LinkedIn redirect address should end with {string} and have a Copy button", async function (suffix) {
  assert.ok((await page(this).locator("[data-linkedin-callback-url]").innerText()).endsWith(suffix));
  await page(this).locator("[data-linkedin-copy]").waitFor({ state: "visible" });
});
When("I enter the LinkedIn client ID {string} and the client secret {string} and save the keys", async function (id, secret) {
  await page(this).locator("[data-linkedin-client-id]").fill(id);
  await page(this).locator("[data-linkedin-secret-input]").fill(secret);
  await page(this).locator("[data-linkedin-save-app]").click();
  await page(this).locator("[data-linkedin-secret-saved]").waitFor({ state: "visible" });
});
Then("the LinkedIn secret should be reported saved and the text {string} should not appear anywhere on the page", async function (secret) {
  await page(this).locator("[data-linkedin-secret-saved]").waitFor({ state: "visible" });
  assert.ok(!(await page(this).content()).includes(secret));
});
Then("Connect LinkedIn should be unavailable until a Company Page ID number is saved", async function () {
  assert.equal(await page(this).locator("[data-linkedin-connect]").isDisabled(), true);
});
When("I save the LinkedIn Company Page ID {string}", async function (id) {
  await page(this).locator("[data-linkedin-page-id]").fill(id);
  await page(this).locator("[data-linkedin-save-author]").click();
  await page(this).waitForFunction((selector) => !document.querySelector(selector).disabled, "[data-linkedin-connect]", { timeout: 10_000 });
});
Then("Connect LinkedIn should be available", async function () {
  assert.equal(await page(this).locator("[data-linkedin-connect]").isDisabled(), false);
});
When("I choose Connect LinkedIn", async function () {
  await page(this).locator("[data-linkedin-connect]").click();
  await page(this).locator("[data-linkedin-disconnect]").waitFor({ state: "visible" });
});
When("I choose Disconnect LinkedIn", async function () {
  await page(this).locator("[data-linkedin-disconnect]").click();
  await page(this).locator("[data-linkedin-connect]").waitFor({ state: "visible" });
});
Then("the LinkedIn connection should read {string}", async function (words) {
  await page(this).waitForFunction(([selector, wanted]) => document.querySelector(selector).innerText.includes(wanted), ["[data-linkedin-connection]", words], { timeout: 10_000 });
});
