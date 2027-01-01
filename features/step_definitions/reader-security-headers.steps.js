const assert = require('node:assert/strict');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { Given, Then } = require('@cucumber/cucumber');

// The scenarios are checked by scripts/test-reader-security-headers.ts, which inspects the synthesized distribution.
// It runs once per cucumber process and each Then step asserts it passed.
let result;
function checked() {
  if (result === undefined) result = run();
  assert.equal(result.status, 0, result.stdout + result.stderr);
}
function run() {
  const root = path.join(__dirname, '../..');
  return spawnSync('npx', ['tsx', 'scripts/test-reader-security-headers.ts'], { cwd: root, encoding: 'utf8' });
}

Given(/^a site whose publication .*$/, function () { this.checked = true; });
Then(/^the default behavior and every machine file behavior .*$/, checked);
Then('no behavior sends X-Frame-Options', checked);
Then('frame-ancestors names the site and the newsroom origin', checked);
Then('the content policy is sent as report-only and blocks nothing', checked);
Then('the content policy is enforced and there is no report-only header', checked);
Then('the machine file behaviors keep the cross-origin policy', checked);
Then('no frame-ancestors is sent and the build warns', checked);
Then('the newsroom origin may frame the site, and localhost never does', checked);
