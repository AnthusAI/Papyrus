const { setDefaultTimeout } = require("@cucumber/cucumber");

// Cucumber gives a step 5 seconds. Most of our steps start a TypeScript script in its own process, which takes longer than that on a Mac running the whole suite at once
// (the first run on a second Mac failed on it, 2026-12-22). A step file that needs more sets its own; it is loaded after this one.
setDefaultTimeout(60_000);
