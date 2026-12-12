const assert = require("node:assert/strict");
const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const { Given, When, Then } = require("@cucumber/cucumber");

const root = path.resolve(__dirname, "../..");
// Each scenario's checks live in scripts/test-story-localizations.ts (node:test, a fake language-group index that counts requests); a step passes when the named test passes.
const runTest = async (name) => {
  const { stdout } = await promisify(execFile)(process.execPath, ["--import", "tsx", "--test", "--test-name-pattern", name, "scripts/test-story-localizations.ts"], { cwd: root, maxBuffer: 8 * 1024 * 1024 });
  assert.match(stdout, /ℹ fail 0/, stdout);
  assert.doesNotMatch(stdout, /ℹ pass 0/, `no test matched ${name}`);
};
const step = (pattern, name) => Then(pattern, { timeout: 120_000 }, async function () { await runTest(name); });

Given("a Story with a published Spanish translation and a draft Chinese translation", function () {});
When("the board loads the Published column", function () {});
step("the column holds the English Story and not its Spanish translation", "a column leaves out the localizations");
step("the board has one card for the Story", "a Story is one card on the board");

When("the board reads the localizations of its cards", function () {});
step('the badges read "es-419 ✓ published" and "zh-Hans • draft"', "the badges say each language's stage and state");

When("an editor opens the Story on the board", function () {});
step("the Localizations section lists the original, the Spanish translation and the Chinese translation", "the detail view lists each language");
step("each translation shows its status and last change and has a link that opens it", "the detail view lists each language");
step("the section offers a Translate action that reads the site's languages", "the detail view lists each language");

Given("60 Stories on the board and a translation of every other one", function () {});
step("it makes 3 batched requests and none for a single Story", "a board of 60 Stories reads its localizations in three requests");

Given("a Story whose Spanish translation has five saved versions, more than a page", function () {});
step("the Story shows one Spanish translation at its newest version", "a group with more versions than a page");

Given("a Story whose own id ends in two hyphens and a hash", function () {});
step("the Story is a card and its translation is not", "tenant-prefixed group still tells an original");

Given("a published Story whose site translates into Spanish, Chinese and Japanese", function () {});
When("an editor chooses Japanese and presses Translate", function () {});
step('the console asks the Stories operation "localize" for that Story and language', "Translate asks the Stories operation table");
step('the menu was filled from the operation "list_localizations", so it offers only the site\'s languages', "the languages come from the table");

Given("a Story the site will not translate into French", function () {});
When("an editor asks for the French translation", function () {});
step('the refusal "not a language this site translates into" is shown and nothing is requested', "the site's refusals are shown");
