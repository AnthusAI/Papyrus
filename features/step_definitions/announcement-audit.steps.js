const assert = require("node:assert/strict");
const { Then } = require("@cucumber/cucumber");

/** The audit trail on a Delivery's line (PPY-a326aa): the same line in the Story drawer and in the Announcements list, so these steps read whichever page is open. */
const lineWithAttempts = (world, count) => {
  const lines = world.page.locator("[data-delivery-line]").filter({ has: world.page.locator("[data-delivery-attempts] li").nth(count - 1) });
  return lines.filter({ hasNot: world.page.locator("[data-delivery-attempts] li").nth(count) }).first();
};

Then("a Delivery line should list {int} attempts, each with its time", async function (count) {
  this.auditLine = lineWithAttempts(this, count);
  const attempts = this.auditLine.locator("[data-delivery-attempts] li");
  assert.equal(await attempts.count(), count);
  for (let index = 0; index < count; index += 1) assert.match(await attempts.nth(index).innerText(), /\d{1,2} \w{3} \d{2}:\d{2} UTC/);
});
Then("attempt {int} of that line should quote the provider's message {string}", async function (number, message) {
  const attempt = this.auditLine.locator("[data-delivery-attempts] li").nth(number - 1);
  assert.equal((await attempt.locator("[data-delivery-attempt-message]").innerText()).trim(), message);
  assert.equal(await attempt.locator("svg").count() > 0, true, "an attempt is an icon together with words");
});
Then("that line should show its cost {string} with an icon", async function (words) {
  const cost = this.auditLine.locator("[data-delivery-cost]");
  assert.ok((await cost.innerText()).includes(words), await cost.innerText());
  assert.equal(await cost.locator("svg").count(), 1);
});
Then("that line should list the checks it passed {string}", async function (checks) {
  const passed = this.auditLine.locator("[data-delivery-checks]");
  assert.ok((await passed.innerText()).includes(checks), await passed.innerText());
  assert.equal(await passed.locator("svg").count(), 1);
});

async function announcedBy(line, words) {
  const announced = line.locator("[data-delivery-announced]").filter({ hasText: words }).first();
  await announced.waitFor();
  assert.match(await announced.innerText(), /, \d{1,2} \w{3} \d{2}:\d{2} UTC/);
  assert.match(await announced.getByRole("link", { name: "View the post" }).getAttribute("href"), /^https:\/\/x\.com\//);
  assert.equal(await announced.locator("svg").count(), 2, "the line's icon and the outside link's, each with words");
}
Then("that line should say {string} with the time and a link to the post", async function (words) { await announcedBy(this.auditLine, words); });
Then("the drawer should say {string} with the time and a link to the post", async function (words) { await announcedBy(this.page.locator("[data-story-announcements]"), words); });
Then("no X line in the drawer should show the account's number", async function () {
  const accounts = await this.page.locator("[data-story-announcements] [data-delivery-line^='x#'] .ann-line__account").allInnerTexts();
  assert.ok(accounts.length > 0);
  for (const account of accounts) assert.match(account, /^@/);
});
