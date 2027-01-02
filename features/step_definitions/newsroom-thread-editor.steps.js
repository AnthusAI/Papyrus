const assert = require("node:assert/strict");
const { Given, Then, When } = require("@cucumber/cucumber");

const EDITOR = "[data-thread-editor]";
const THREAD = "announcement-demo-tides#x#handle-demo#g1";
const SENT_THREAD = "announcement-demo-sent#x#handle-demo#g1";
const page = (world) => {
  assert.ok(world.page, "Expected an open browser page");
  return world.page;
};
const card = (world, number) => page(world).locator(`[data-thread-card='${number}']`);
const xPost = (world, number) => page(world).locator(`[data-x-post^='${number}/']`);
const SHORT = { timeout: 10_000 };

async function openThread(world, id, width, height) {
  await world.openPath(`/newsroom/announcements/${encodeURIComponent(id)}?demo=1`, width, height);
  await page(world).locator(`${EDITOR} [data-thread-card='1']`).waitFor({ state: "visible", timeout: 30_000 });
  // The preview follows the posts after a short pause; its first answer is part of opening the thread.
  await page(world).locator("[data-thread-preview] [data-x-post]").first().waitFor({ state: "visible", timeout: 30_000 });
}

/** A time in the browser's own zone, the way the picker takes it. */
const pickerTime = (world, milliseconds) => page(world).evaluate((offset) => {
  const date = new Date(Date.now() + offset);
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}, milliseconds);

async function setSendTime(world, milliseconds) {
  await page(world).locator("[data-schedule-input]").fill(await pickerTime(world, milliseconds));
  await page(world).locator("[data-schedule-set]").click();
  await page(world).locator("[data-schedule-message]").waitFor({ state: "visible", timeout: 10_000 });
}

Given("I open the X thread in the draft editor at {int} by {int}", async function (width, height) {
  await openThread(this, THREAD, width, height);
});
Given("I open the X thread that has been sent in the draft editor at {int} by {int}", async function (width, height) {
  await openThread(this, SENT_THREAD, width, height);
});
Given("another editor {string} saves the thread as the next version", async function (who) {
  await page(this).evaluate(([delivery, by]) => window.__papyrusDemoDeliveries.saveThreadAs(delivery, by), [THREAD, who]);
});
Given("the Delivery is locked for sending", async function () {
  await page(this).evaluate((delivery) => window.__papyrusDemoDeliveries.lock(delivery), THREAD);
});

When("I choose {string} on the line of the thread announcement", async function (label) {
  const entry = page(this).locator("[data-announcement-entry='announcement-demo-tides']");
  await entry.getByRole("link", { name: label }).click();
  await page(this).locator(`${EDITOR} [data-thread-card='1']`).waitFor({ state: "visible", timeout: 30_000 });
});

// --- reading the cards ---------------------------------------------------------------------------------------------------------------------------

Then("the thread editor should show {int} post cards", async function (count) {
  await page(this).waitForFunction(([selector, wanted]) => document.querySelectorAll(selector).length === wanted, ["[data-thread-card]", count], SHORT);
});
Then("post {int} should be a {string} and post {int} should be the {string}", async function (first, firstKind, last, lastKind) {
  assert.ok((await card(this, first).locator(".dde-tag").innerText()).includes(firstKind));
  assert.ok((await card(this, last).locator(".dde-tag").innerText()).includes(lastKind));
});
Then("post {int} should be the {string}", async function (number, kind) {
  assert.ok((await card(this, number).locator(".dde-tag").innerText()).includes(kind));
});
Then("there should be no single box of words", async function () {
  assert.equal(await page(this).locator("[data-draft-text]").count(), 0);
});
Then("there should be no thread editor", async function () {
  assert.equal(await page(this).locator(EDITOR).count(), 0);
});
Then("there should be no send time control", async function () {
  assert.equal(await page(this).locator("[data-thread-schedule]").count(), 0);
});
Then("the words of post {int} should read {string}", async function (number, words) {
  assert.equal(await card(this, number).locator("[data-post-text]").inputValue(), words);
});
Then("the new post {int} should be empty and have the cursor", async function (number) {
  assert.equal(await card(this, number).locator("[data-post-text]").inputValue(), "");
  await page(this).waitForFunction((wanted) => document.activeElement === document.querySelector(`[data-thread-card='${wanted}'] [data-post-text]`), number, SHORT);
});
Then("the picture of post {int} should be {string}", async function (number, name) {
  await card(this, number).locator("[data-post-picture]").waitFor({ state: "visible", timeout: 10_000 });
  assert.ok((await card(this, number).locator("[data-post-picture] strong").innerText()).includes(name));
});
Then("post {int} should have no picture and be a {string}", async function (number, kind) {
  assert.equal(await card(this, number).locator("[data-post-picture]").count(), 0);
  assert.ok((await card(this, number).locator(".dde-tag").innerText()).includes(kind));
});
Then("the alt text of post {int} should read {string}", async function (number, words) {
  assert.equal(await card(this, number).locator("[data-post-alt]").inputValue(), words);
});
Then("the {string} control should be disabled", async function (name) {
  assert.equal(await page(this).getByRole("button", { name, exact: true }).isDisabled(), true);
});
Then("the move and delete controls of the link post should be disabled", async function () {
  const last = page(this).locator("[data-thread-card]").last();
  for (const selector of ["[data-post-up]", "[data-post-down]", "[data-post-delete]"]) {
    assert.equal(await last.locator(selector).isDisabled(), true, `${selector} of the link post`);
  }
});
Then("every control on the post cards should have an accessible name", async function () {
  const nameless = await page(this).evaluate(() => [...document.querySelectorAll("[data-thread-editor] button, [data-thread-editor] textarea, [data-thread-editor] input")].filter((node) => {
    const labelled = node.getAttribute("aria-label") || (node.labels && node.labels.length) || node.textContent.trim();
    return !labelled;
  }).map((node) => node.outerHTML.slice(0, 80)));
  assert.deepEqual(nameless, []);
});

// --- editing ---------------------------------------------------------------------------------------------------------------------------------

When("I replace the words of post {int} with {string}", async function (number, words) {
  await card(this, number).locator("[data-post-text]").fill(words);
});
When("I replace the words of post {int} with {int} letters", async function (number, count) {
  await card(this, number).locator("[data-post-text]").fill("x".repeat(count));
});
When("I add a post after post {int}", async function (number) {
  await card(this, number).locator("[data-post-add]").click();
});
When("I delete post {int}", async function (number) {
  await card(this, number).locator("[data-post-delete]").click();
});
When(/^I move post (\d+) (up|down)$/, async function (number, direction) {
  await card(this, Number(number)).locator(direction === "up" ? "[data-post-up]" : "[data-post-down]").click();
});
When("I choose to replace the picture of post {int}", async function (number) {
  await card(this, number).locator("[data-picture-replace]").click();
});
When("I choose to attach a picture to post {int}", async function (number) {
  await card(this, number).locator("[data-picture-attach]").click();
});
When("I choose the picture {string}", async function (name) {
  await page(this).locator("[data-picture-chooser] button", { hasText: name }).first().click();
});
When("I remove the picture of post {int}", async function (number) {
  await card(this, number).locator("[data-picture-remove]").click();
});
When("I replace the alt text of post {int} with {string}", async function (number, words) {
  await card(this, number).locator("[data-post-alt]").fill(words);
});
When("I choose to use the words of version {int}", async function (version) {
  await page(this).locator(`[data-draft-versions] [data-version='${version}'] [data-version-use]`).click();
});
Then("the picture chooser should offer {string} and say this post has its own picture and another is on post {int}", async function (name, other) {
  const chooser = page(this).locator("[data-picture-chooser]");
  await chooser.waitFor({ state: "visible", timeout: 10_000 });
  const offered = chooser.locator("button", { hasText: name });
  assert.equal(await offered.isDisabled(), false, `${name} can be chosen`);
  const text = await chooser.innerText();
  assert.ok(text.includes("On this post") && text.includes(`On post ${other}`), text);
});
Then("the editor should say these are the posts of version {int}", async function (version) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-draft-dirty='false']")?.textContent?.includes(`These are the posts of version ${wanted}`), version, SHORT);
});

// --- the preview -----------------------------------------------------------------------------------------------------------------------------

Then(/^the preview should number the posts (.+)$/, async function (list) {
  const wanted = list.split(", ");
  await page(this).waitForFunction((labels) => JSON.stringify([...document.querySelectorAll("[data-thread-preview] [data-x-label]")].map((node) => node.textContent)) === JSON.stringify(labels), wanted, SHORT);
});
Then("the preview of post {int} should read {string}", async function (number, words) {
  await page(this).waitForFunction(([prefix, wanted]) => document.querySelector(`[data-x-post^='${prefix}/'] [data-x-text]`)?.textContent === wanted, [number, words], SHORT);
});
Then("the meter of post {int} should read {string}", async function (number, words) {
  await page(this).waitForFunction(([selector, wanted]) => document.querySelector(selector)?.textContent?.includes(wanted), [`[data-thread-card='${number}'] [data-card-meter]`, words], SHORT);
});
Then("each post in the preview should show its weight against 280 and its three checks", async function () {
  const posts = page(this).locator("[data-thread-preview] [data-x-post]");
  const count = await posts.count();
  assert.ok(count >= 2);
  for (let index = 0; index < count; index += 1) {
    const one = posts.nth(index);
    assert.match(await one.locator("[data-x-weight]").innerText(), /X weight \d+ of 280/);
    const checks = await one.locator("[data-post-check]").evaluateAll((nodes) => nodes.map((node) => node.getAttribute("data-post-check")));
    assert.deepEqual(checks, ["length", "words", "picture"]);
  }
});
Then("the pictures in the preview of posts {int} and {int} should carry an ALT badge", async function (first, second) {
  for (const number of [first, second]) {
    const badge = xPost(this, number).locator("[data-x-picture] [data-x-alt]");
    await badge.waitFor({ state: "visible", timeout: 10_000 });
    assert.equal((await badge.innerText()).trim(), "ALT");
  }
});
Then("a reply line should join the posts in the preview", async function () {
  const lines = page(this).locator("[data-thread-preview] .dtd-x__line");
  const count = await lines.count();
  assert.ok(count >= 2);
  const shown = await lines.evaluateAll((nodes) => nodes.map((node) => ({ visible: getComputedStyle(node).visibility !== "hidden", width: node.getBoundingClientRect().width })));
  assert.ok(shown.slice(0, -1).every((line) => line.visible && line.width > 0), "a line under every post but the last");
  assert.equal(shown[shown.length - 1].visible, false, "no line under the last post");
});
Then(/^the thread checks "(.*)", "(.*)", "(.*)", "(.*)" and "(.*)" should have passed$/, async function (a, b, c, d, e) {
  const names = [a, b, c, d, e];
  for (const name of names) {
    const line = page(this).locator("[data-thread-check]", { hasText: name }).first();
    await line.waitFor({ state: "visible", timeout: 10_000 });
    assert.equal(await line.getAttribute("data-passed"), "true", `${name} passed`);
  }
});
Then("the thread check {string} should have passed", async function (name) {
  await page(this).waitForFunction((wanted) => [...document.querySelectorAll("[data-thread-check]")].some((node) => node.textContent.includes(wanted) && node.getAttribute("data-passed") === "true"), name, SHORT);
});
Then("the thread check {string} should show {string} with a mark", async function (name, verdict) {
  await page(this).waitForFunction(([wanted, said]) => [...document.querySelectorAll("[data-thread-check]")].some((node) => node.textContent.includes(wanted) && node.textContent.includes(said) && node.querySelector("svg")), [name, verdict], SHORT);
});
Then("the thread check {string} should say {string}", async function (name, words) {
  await page(this).waitForFunction(([wanted, said]) => [...document.querySelectorAll("[data-thread-check]")].some((node) => node.textContent.includes(wanted) && node.textContent.includes(said)), [name, words], SHORT);
});
Then("the preview check {string} of post {int} should show {string} with a mark", async function (name, number, verdict) {
  const key = name.toLowerCase();
  await page(this).waitForFunction(([prefix, which, said]) => {
    const line = document.querySelector(`[data-x-post^='${prefix}/'] [data-post-check='${which}']`);
    return Boolean(line && line.textContent.includes(said) && line.querySelector("svg"));
  }, [number, key, verdict], SHORT);
});
Then("the preview check {string} of post {int} should say {string}", async function (_name, number, words) {
  await page(this).waitForFunction(([prefix, said]) => document.querySelector(`[data-x-post^='${prefix}/'] [data-x-problem]`)?.textContent?.includes(said), [number, words], SHORT);
});
Then("the thread preview should say {string}", async function (words) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-thread-preview]")?.textContent?.includes(wanted), words, SHORT);
});
Then("the estimated cost should say {string}", async function (words) {
  await page(this).waitForFunction((wanted) => document.querySelector("[data-thread-cost]")?.textContent?.includes(wanted), words, SHORT);
});
Then("the preview alt badge of post {int} should have the title {string}", async function (number, title) {
  await page(this).waitForFunction(([prefix, wanted]) => document.querySelector(`[data-x-post^='${prefix}/'] [data-x-alt]`)?.getAttribute("title") === wanted, [number, title], SHORT);
});
Then("the preview should show {string} on the picture of post {int}", async function (words, number) {
  await page(this).waitForFunction(([prefix, wanted]) => document.querySelector(`[data-x-post^='${prefix}/'] [data-x-alt-missing]`)?.textContent?.includes(wanted), [number, words], SHORT);
});

// --- refusals --------------------------------------------------------------------------------------------------------------------------------

Then("post {int} should show the problem {string}", async function (number, words) {
  const problems = page(this).locator(`[data-post-problems='${number}']`);
  await problems.waitFor({ state: "visible", timeout: 10_000 });
  assert.ok((await problems.innerText()).includes(words), await problems.innerText());
  assert.ok(await problems.evaluate((node, selector) => Boolean(node.closest(selector)), `[data-thread-card='${number}']`), "the problem is inside the post's own card");
});
Then("post {int} should show no problem", async function (number) {
  assert.equal(await page(this).locator(`[data-post-problems='${number}']`).count(), 0);
});
Then("the thread problems should say {string}", async function (words) {
  const problems = page(this).locator("[data-thread-problems]");
  await problems.waitFor({ state: "visible", timeout: 10_000 });
  assert.ok((await problems.innerText()).includes(words), await problems.innerText());
});

// --- the send time ---------------------------------------------------------------------------------------------------------------------------

When("I pick a send time {int} hours from now and set it", async function (hours) {
  await setSendTime(this, hours * 3_600_000);
});
When("I pick a send time {int} hours and {int} minutes from now and set it", async function (hours, minutes) {
  await setSendTime(this, hours * 3_600_000 + minutes * 60_000);
});
When("I pick a send time {int} hours ago and set it", async function (hours) {
  await setSendTime(this, -hours * 3_600_000);
});
Then("the send time message should say it goes out", async function () {
  const message = page(this).locator("[data-schedule-message='scheduled']");
  await message.waitFor({ state: "visible", timeout: 10_000 });
  assert.ok((await message.innerText()).includes("Goes out"));
});
Then("the send time should say it is at least {int} minutes from every other post of the account", async function (minutes) {
  assert.ok((await page(this).locator("[data-schedule-clear]").innerText()).includes(`at least ${minutes} minutes`));
});
Then("the send time should name the other post and say how many minutes from this one it is", async function () {
  const conflict = await page(this).locator("[data-schedule-conflict]").first().innerText();
  assert.match(conflict, /announcement-demo-weekly#x#handle-demo#g1 is due at .*, \d+ minutes from this one/);
});
Then("the send time should say the account asks for {int} minutes between posts", async function (minutes) {
  assert.ok((await page(this).locator("[data-schedule-conflict]").first().innerText()).includes(`the account asks for ${minutes} minutes between posts`));
});
Then("the send time should be refused with {string}", async function (words) {
  const message = page(this).locator("[data-schedule-message='refused']");
  await message.waitFor({ state: "visible", timeout: 10_000 });
  assert.ok((await message.innerText()).includes(words), await message.innerText());
});
Then("the send time control should be disabled and say the Delivery is sent", async function () {
  assert.equal(await page(this).locator("[data-schedule-input]").isDisabled(), true);
  assert.equal(await page(this).locator("[data-schedule-set]").isDisabled(), true);
  assert.ok((await page(this).locator("[data-schedule-closed]").innerText()).includes("is sent"));
});
