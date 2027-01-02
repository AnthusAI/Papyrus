const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const { Given, When, Then } = require("@cucumber/cucumber");

const root = path.resolve(__dirname, "../..");
const run = (script, ...args) => promisify(execFile)(process.execPath, ["--import", "tsx", script, ...args], { cwd: root, maxBuffer: 8 * 1024 * 1024 });

Given("a Story with one version in the local preview", function () {});
Given("a site whose claims and Stories are in a fake data API", function () {});
Given("a site that answers the Stories operations", function () {});
Given("a board whose Published column holds more Stories than it loads at first", function () {});
for (const when of [
  "the editor presses \"Copy preview link\"",
  "the editor presses \"Copy preview link\" where the browser refuses to copy",
  "the editor opens the newsroom address of a published Story",
  "the editor opens its newsroom address",
  "a second version is saved and the editor opens the Story's newsroom address and then the link of version 1",
  "the editor opens the newsroom address of an id no Story holds",
  "the editor follows the board link of a Story further down than the loaded ones",
  "the editor follows a board link that names no Story",
]) When(when, function () {});

// Each outcome runs the named scenario of scripts/test-story-address-ui.ts (a real browser over the local-preview data) or the resolver test.
const outcomes = {
  "the Story's panel opens over the board, without reading the column down to it, and closing it leaves the plain board": ["scripts/test-story-board-scroll-ui.ts", "link_opens_a_story_not_loaded"],
  "the board says the Story is not there instead of showing nothing": ["scripts/test-story-board-scroll-ui.ts", "link_to_no_story_says_so"],
  "its current version is one small read, and a translation, a page or an unknown id is no Story of the board": ["--test", "scripts/test-board-head-index.ts"],
  "the Story's preview address is copied and shown, with who can read it": ["scripts/test-story-address-ui.ts", "preview_link_copied"],
  "the preview address is shown to copy by hand, and nothing says it was copied": ["scripts/test-story-address-ui.ts", "preview_link_by_hand"],
  "there is no preview link to copy": ["scripts/test-story-address-ui.ts", "preview_link_published"],
  "the newsroom asks the same operation as \"papyrus stories preview link\" and passes a refusal on in the site's words": ["scripts/test-story-preview-link.ts"],
  "the Story opens and its link to share is its newsroom address": ["scripts/test-story-address-ui.ts", "current_version"],
  "the address opens the second version, and version 1's page says a newer version exists and links to the current one": ["scripts/test-story-address-ui.ts", "newer_version"],
  "the page says no Story has that id and opens no editor": ["scripts/test-story-address-ui.ts", "unknown_id"],
  "the claim names the Story, a language picks its translation, a version number picks that version, and an unknown id or version is a plain not-found": ["scripts/test-story-address-resolve.ts"],
};
for (const [outcome, command] of Object.entries(outcomes)) Then(outcome, { timeout: 120000 }, async function () { await run(...command); });
