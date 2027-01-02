const { Given, When, Then, setDefaultTimeout } = require('@cucumber/cucumber');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const path = require('node:path');
setDefaultTimeout(120000);

// The checks run once each: the view in a host fixture (test-mcp-app-upload-browser) and the app's page (test-mcp-cards). Spec: features/mcp/upload-widget.feature.
const checks = new Map();
function run(script, expected) {
  if (!checks.has(script)) checks.set(script, promisify(execFile)(process.execPath, ['--import', 'tsx', script], { cwd: path.resolve(__dirname, '../..') }).then(({ stdout }) => { if (!expected.test(stdout)) throw new Error(stdout); }));
  return checks.get(script);
}
const browser = () => run('scripts/test-mcp-app-upload-browser.ts', /mcp app upload view: ok/);
const page = () => run('scripts/test-mcp-cards.ts', /MCP App resource checks passed/);

for (const step of ['the upload view is open for a Story\'s cover', 'the upload view is open in a host that blocks the app\'s request to storage', 'the upload view is open in a host with no way to read the picture', 'the app\'s page']) Given(step, function () {});
for (const step of ['the person drops a PNG and gives its credit', 'the person drops a PNG without a credit', 'the person drops a text file, then a picture over 10 MB',
  'the site refuses the slot, or the candidate for an expired slot, or storage refuses the picture', 'the person uploads a picture']) When(step, function () {});
for (const step of ['the view asks for a slot with the picture\'s SHA-256, length and type', 'the picture is sent once, to the slot\'s address, with the headers the slot gave', 'the candidate is recorded from the upload id with the credit',
  'the agent is given the candidate id', 'the view asks for the credit before it asks the site for anything', 'ticking that the picture is ours records the candidate with "--ours"',
  'each is refused in plain words and the site is asked for nothing', 'the view shows the reason and no candidate is claimed', 'the view says the host did not let it reach the site\'s storage',
  'it gives the "images candidates create --file" command to run on the command line', 'no other route is tried', 'the view says so before it asks the site for anything',
  'a site that does not serve the upload commands is told to use the command line']) Then(step, async function () { await browser(); });
for (const step of ['it holds exactly one request, a PUT to the upload address the site answered with', 'it holds no other way to reach the network']) Then(step, async function () { await page(); });
