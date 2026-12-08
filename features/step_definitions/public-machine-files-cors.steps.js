const assert = require('node:assert/strict');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { Given, Then } = require('@cucumber/cucumber');

// The scenarios are checked by scripts/test-public-machine-files-cors.ts, which inspects the synthesized distribution and
// the edge templates. It runs once per cucumber process and each Then step asserts it passed.
let result;
function checked() {
  if (result === undefined) result = run();
  assert.equal(result.status, 0, result.stdout + result.stderr);
}
function run() {
  const root = path.join(__dirname, '../..');
  return spawnSync('npx', ['tsx', 'scripts/test-public-machine-files-cors.ts'], { cwd: root, encoding: 'utf8' });
}

Given('a site whose publication creates its own distribution', function () { this.checked = true; });
Given('the edge template {string}', function (template) { this.template = template; });
Then(/^the distribution has a cache behavior for .*$/, checked);
Then('each of those behaviors attaches the cross-origin policy', checked);
Then(/^the cross-origin policy (?:allows|does not allow|lets) .*$/, checked);
Then(/^the cross-origin policy does not override .*$/, checked);
Then('the default behavior has no cross-origin policy', checked);
Then(/^every public machine file behavior .*$/, checked);
Then(/^no behavior for the CMS origin .*$/, checked);
Then(/^the public machine file behaviors come after .*$/, checked);
