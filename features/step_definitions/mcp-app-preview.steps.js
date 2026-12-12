const { Given, When, Then, setDefaultTimeout } = require('@cucumber/cucumber');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const path = require('node:path');
setDefaultTimeout(120000);

// The checks run once each: the resource and the view's exports (test-mcp-cards, test-mcp-integration) and the host fixture drawing the preview (test-mcp-app-preview-browser).
// The server's half of these scenarios is features_backend/mcp/story-preview.feature.
const checks = new Map();
function run(script) {
  if (!checks.has(script)) checks.set(script, promisify(execFile)(process.execPath, ['--import', 'tsx', script], { cwd: path.resolve(__dirname, '../..') }));
  return checks.get(script);
}

for (const step of [
  'the preview of a Story is open in the panel', 'a draft whose body contains a script element and an onclick attribute', 'a host that can show the preview beside the chat',
]) Given(step, function () {});
for (const step of [
  'the agent saves a revision and runs "stories preview show <id>" again', 'the preview view draws it', 'the preview resource is read', 'the editor asks for the draft again from the view',
  'the preview view starts',
]) When(step, function () {});

const browser = [
  'the panel shows the new version number and the new text', 'no script runs and the attribute is absent from the page', 'the view draws the version the site answers with',
  'a link in the header opens the Story\'s card, and Back returns to the preview', 'it asks for fullscreen only from the expand button\'s click',
];
for (const step of browser) Then(step, async function () { await run('scripts/test-mcp-app-preview-browser.ts'); });
const resource = [
  'its resource domains are the site\'s public origin and the picture preview host', 'it declares no connect domains and no frame domains', 'the preview resource does not force fullscreen',
];
for (const step of resource) Then(step, async function () { await run('scripts/test-mcp-cards.ts'); await run('scripts/test-mcp-integration.ts'); });
