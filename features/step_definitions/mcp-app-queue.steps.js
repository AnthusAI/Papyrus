const { Given, When, Then, setDefaultTimeout } = require('@cucumber/cucumber');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const path = require('node:path');
setDefaultTimeout(120000);

// The checks run once each: the resource and the views (test-mcp-cards), the host fixture drawing the queue (test-mcp-app-queue-browser) and the server's
// answer through the MCP handler (test-mcp-integration). The server's own half of these scenarios is features_backend/mcp/mcp-views.feature, through call_unified_tool.
const checks = new Map();
function run(script) {
  if (!checks.has(script)) checks.set(script, promisify(execFile)(process.execPath, ['--import', 'tsx', script], { cwd: path.resolve(__dirname, '../..') }));
  return checks.get(script);
}

for (const step of [
  'a site has MCP Apps on', 'a host that does not render MCP Apps', 'a host that offers the fullscreen display mode', 'a host that offers only the inline display mode', 'a Story in the reporting stage and a Story in the copywriting stage',
  'the queue shows an open review request on a Story', 'someone else answered the review after the queue was drawn', 'the queue shows a review raised by the publish gate',
  'a site whose commands do not include "reviews answer"',
]) Given(step, function () {});
for (const step of [
  'a staff member\'s agent runs "today" on the papyrus tool', 'the agent runs "today"', 'the queue view starts', 'the editor chooses Accept with the feedback "Ready"',
  'the editor chooses Accept', 'the queue is drawn', 'the view checks run',
]) When(step, function () {});

const server = ['the result\'s text and structured content are what the command line prints for "papyrus today"', 'the result names the view "queue"', 'the text result lists what needs a person', 'nothing in the result depends on a view'];
for (const step of server) Then(step, async function () { await run('scripts/test-mcp-integration.ts'); });
const resource = ['it has declared inline and fullscreen', 'its resource does not force fullscreen', 'it shows an expand button that asks for fullscreen from a click', 'both Stories appear under drafts in progress, newest first'];
for (const step of resource) Then(step, async function () { await run('scripts/test-mcp-cards.ts'); await run('scripts/test-mcp-app-queue-browser.ts'); });
const queue = [
  'it draws the compact layout', 'it shows no expand button', '"reviews answer" is sent on papyrus_write with the review\'s revision', 'the queue shows the review as answered',
  'the agent is told which review was answered and how', 'the write is refused as stale', 'the queue refreshes and says the review changed', 'the row has no answer control',
  'no answer control appears',
];
for (const step of queue) Then(step, async function () { await run('scripts/test-mcp-app-queue-browser.ts'); });
Then('a "reviews answer" call sent anyway is refused by the server', async function () { await run('scripts/test-mcp-app-queue-browser.ts'); });
Then('each command line exported by a view parses through the grammar', async function () { await run('scripts/test-mcp-cards.ts'); });
Then('each view named by a verb has a file, and each file is named by a verb', async function () { await run('scripts/test-mcp-cards.ts'); });
