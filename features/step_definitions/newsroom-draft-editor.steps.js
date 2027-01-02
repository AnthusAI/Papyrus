const assert = require("node:assert/strict");
const { Given, Then, When } = require("@cucumber/cucumber");

const EDITOR = "[data-draft-editor]";
const X_DRAFT = "announcement-demo-stuck#x#handle-demo#g1";
const EMAIL_DRAFT = "announcement-demo-roundup#email#site-one#g1";
const page = (world) => {
  assert.ok(world.page, "Expected an open browser page");
  return world.page;
};
const text = (world, selector) => page(world).locator(selector).first().innerText();
const wait = (world, selector) => page(world).locator(selector).first().waitFor({ state: "visible", timeout: 30_000 });

async function openDraft(world, id, width, height) {
  await world.openPath(`/newsroom/announcements/${encodeURIComponent(id)}?demo=1`, width, height);
  await wait(world, `${EDITOR} [data-draft-text]`);
  // The preview follows the words after a short pause; the first answer is part of opening the draft.
  await wait(world, "[data-draft-preview] [data-preview-kind]");
}

Given("I open the X draft in the draft editor at {int} by {int}", async function (width, height) {
  await openDraft(this, X_DRAFT, width, height);
});
Given("I open the email draft in the draft editor at {int} by {int}", async function (width, height) {
  await openDraft(this, EMAIL_DRAFT, width, height);
});
Given("another editor {string} saves the words {string} as the next version", async function (who, words) {
  await page(this).evaluate(([delivery, by, body]) => window.__papyrusDemoDeliveries.saveAs(delivery, by, body), [X_DRAFT, who, words]);
});

When("I replace the words with {string}", async function (words) {
  await page(this).locator("[data-draft-text]").fill(words);
});
When("I replace the words with {int} letters", async function (count) {
  await page(this).locator("[data-draft-text]").fill("x".repeat(count));
});
When("I save a new version", async function () {
  await page(this).locator("[data-draft-save]").click();
  await page(this).locator("[data-draft-message]").waitFor({ state: "visible", timeout: 10_000 });
});
When("I choose to open the newest version", async function () {
  await page(this).locator("[data-draft-open-newest]").click();
  await page(this).waitForFunction(() => !document.querySelector("[data-draft-message]"), null, { timeout: 10_000 });
});

Then("the draft editor should say it is {string} drafted by {string}", async function (version, who) {
  await page(this).waitForFunction(([selector, a, b]) => {
    const found = document.querySelector(selector)?.textContent ?? "";
    return found.includes(a) && found.includes(b);
  }, ["[data-draft-state]", version, who], { timeout: 10_000 });
});
Then("the words should read {string}", async function (words) {
  assert.equal(await page(this).locator("[data-draft-text]").inputValue(), words);
});
Then("the preview should show the X weight {string}", async function (weight) {
  await page(this).waitForFunction(([selector, wanted]) => document.querySelector(selector)?.textContent?.includes(wanted), ["[data-draft-preview] [data-preview-words]", weight], { timeout: 10_000 });
});
Then("the preview should show the card for {string}", async function (link) {
  assert.ok((await text(this, "[data-preview-card]")).includes(link));
});
Then("the check {string} should show {string} with a mark", async function (name, verdict) {
  const key = name === "Length" ? "length" : "rules";
  await page(this).waitForFunction(([selector, wanted]) => document.querySelector(selector)?.textContent?.includes(wanted), [`[data-preview-check='${key}']`, verdict], { timeout: 10_000 });
  const line = page(this).locator(`[data-preview-check='${key}']`);
  assert.ok((await line.locator("svg").count()) >= 1, "the check has a mark");
  assert.ok((await line.innerText()).includes(verdict), "the check has words");
});
Then("the check {string} should say {string}", async function (name, words) {
  const key = name === "Length" ? "length" : "rules";
  await page(this).waitForFunction(([selector, wanted]) => document.querySelector(selector)?.textContent?.includes(wanted), [`[data-preview-check='${key}']`, words], { timeout: 10_000 });
});
Then("the preview should say {string}", async function (words) {
  await page(this).waitForFunction(([selector, wanted]) => document.querySelector(selector)?.textContent?.includes(wanted), ["[data-draft-preview]", words], { timeout: 10_000 });
});
Then("a rule that needs judgement should be listed as not checked here", async function () {
  const found = await text(this, "[data-preview-not-checked]");
  assert.ok(found.includes("Not checked here") && found.includes("needs judgement"), found);
});
Then("the editor should say there are unsaved changes that make version {int}", async function (version) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-draft-dirty='true']")?.textContent?.includes(`Saving makes version ${wanted}`), version, { timeout: 10_000 });
});
Then("the editor should say these are the words of version {int}", async function (version) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-draft-dirty='false']")?.textContent?.includes(`These are the words of version ${wanted}`), version, { timeout: 10_000 });
});
Then("the versions should list only version {int}", async function (version) {
  const numbers = await page(this).locator("[data-draft-versions] [data-version]").evaluateAll((nodes) => nodes.map((node) => Number(node.getAttribute("data-version"))));
  assert.deepEqual(numbers, [version]);
});
Then("the versions should list version {int} as the newest and version {int} as well", async function (newest, older) {
  const numbers = await page(this).locator("[data-draft-versions] [data-version]").evaluateAll((nodes) => nodes.map((node) => Number(node.getAttribute("data-version"))));
  assert.deepEqual(numbers, [newest, older]);
  assert.ok((await page(this).locator(`[data-draft-versions] [data-version='${newest}']`).innerText()).includes("Newest"));
});
Then("the draft editor should say {string}", async function (words) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-draft-message]")?.textContent?.includes(wanted), words, { timeout: 10_000 });
});
Then("the save button should be disabled", async function () {
  assert.equal(await page(this).locator("[data-draft-save]").isDisabled(), true);
});
Then("the draft editor should offer to open the newest version", async function () {
  await page(this).locator("[data-draft-open-newest]").waitFor({ state: "visible" });
});
Then("the preview should show the email subject {string}", async function (subject) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-preview-subject]")?.textContent === wanted, subject, { timeout: 10_000 });
});
Then("the preview should show the email preview line {string}", async function (line) {
  assert.equal(await text(this, "[data-preview-line]"), line);
});
Then("the draft editor should not scroll sideways", async function () {
  const sideways = await page(this).evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(sideways <= 1, `the page is ${sideways}px wider than the screen`);
});

When("I choose {string} on the overdue X line", async function (label) {
  const entry = page(this).locator("[data-announcements-overdue]").locator("[data-delivery-line='x#handle-demo']").first();
  await entry.getByRole("link", { name: label }).click();
  await wait(this, `${EDITOR} [data-draft-text]`);
  await wait(this, "[data-draft-preview] [data-preview-kind]");
});

const LEFT_OUT = "[data-delivery-left-out]";
const leftOutRow = (world, title) => page(world).locator(`${LEFT_OUT} [data-issue-left-out]`).filter({ hasText: title });
Then("the issue should list {int} Stories as left out", async function (count) {
  await page(this).waitForFunction(([selector, wanted]) => document.querySelectorAll(`${selector} [data-issue-left-out]`).length === wanted, [LEFT_OUT, count], { timeout: 10_000 });
  assert.ok((await page(this).locator(`${LEFT_OUT} h2`).innerText()).includes(`Left out (${count})`));
});
Then("the issue should say {string} was left out as {string} because {string}, with a mark", async function (title, kind, reason) {
  const row = leftOutRow(this, title).first();
  const words = await row.innerText();
  assert.ok(words.includes(kind) && words.includes(reason), words);
  assert.ok((await row.locator(".issue__mark svg").count()) === 1, "the kind has a mark");
});
Then("the issue should say {string} was left out as {string}, with a mark", async function (title, kind) {
  const row = leftOutRow(this, title).first();
  const words = await row.innerText();
  assert.equal(words.split(kind).length, 2, `the reason is said once: ${words}`);
  assert.ok((await row.locator(".issue__mark svg").count()) === 1, "the kind has a mark");
});
Then("only {string} should offer to be restored", async function (title) {
  assert.equal(await page(this).locator(LEFT_OUT).getByRole("button", { name: "Restore" }).count(), 1);
  assert.equal(await leftOutRow(this, title).getByRole("button", { name: "Restore" }).count(), 1);
});
When("I restore {string} to the issue", async function (title) {
  await leftOutRow(this, title).getByRole("button", { name: "Restore" }).click();
});
Then("the words should contain {string}", async function (words) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-draft-text]")?.value.includes(wanted), words, { timeout: 10_000 });
});
Then("no left out Story should offer to be restored", async function () {
  await page(this).waitForFunction((selector) => document.querySelectorAll(`${selector} [data-issue-left-out] button`).length === 0, LEFT_OUT, { timeout: 10_000 });
});
Then("the left out list should say {string}", async function (words) {
  assert.ok((await page(this).locator(LEFT_OUT).innerText()).includes(words));
});
Then("there should be no left out list", async function () {
  await wait(this, "[data-draft-versions]");
  assert.equal(await page(this).locator(LEFT_OUT).count(), 0);
});
