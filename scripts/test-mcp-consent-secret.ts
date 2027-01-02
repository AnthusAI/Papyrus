// Executes features/mcp/consent-secret.feature: staff MCP sign-in needs the consent sealing secret and never Prospectus reader accounts.
import assert from "node:assert/strict";
import { planMcpOAuth } from "../amplify/mcp-oauth/resource";
import { prospectusAccountsConfigured, readerSignInAvailable } from "../lib/mcp/oauth-site";

const complete = {
  PAPYRUS_CONSOLE_ORIGIN: "https://newsroom.example.test",
  PAPYRUS_MCP_INVOKER_ROLE_ARN: "arn:aws:iam::123456789012:role/site-compute",
  PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER: "/papyrus/site/prospectus-session-sealing",
};

// The backend build refuses MCP without the consent sealing secret, and says how to get it.
for (const secret of [undefined, "", "   "]) {
  assert.throws(() => planMcpOAuth(true, { ...complete, PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER: secret }),
    /MCP needs PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER .*redeploy the site's app-shell stack/);
}
// With the secret and no Prospectus accounts endpoint the plan is complete: staff MCP never depends on reader accounts.
assert.deepEqual(planMcpOAuth(true, complete), { origin: "https://newsroom.example.test", invokerRoleArn: complete.PAPYRUS_MCP_INVOKER_ROLE_ARN });
// MCP off needs nothing.
assert.equal(planMcpOAuth(false, {}), undefined);

// Reader sign-in is offered only on a site with Prospectus reader accounts.
assert.equal(prospectusAccountsConfigured({}), false);
assert.equal(prospectusAccountsConfigured({ PAPYRUS_PROSPECTUS_ACCOUNTS_ENDPOINT: " " }), false);
assert.equal(prospectusAccountsConfigured({ PAPYRUS_PROSPECTUS_ACCOUNTS_ENDPOINT: "https://abc.execute-api.us-east-1.amazonaws.com/api/" }), true);

const origin = "https://site.example";
const accounts = { PAPYRUS_PROSPECTUS_ACCOUNTS_ENDPOINT: "https://abc.execute-api.us-east-1.amazonaws.com/api/" };
assert.equal(readerSignInAvailable(origin, undefined, { PAPYRUS_SITE_ORIGIN: origin }), false, "same origin, no reader accounts: staff only");
assert.equal(readerSignInAvailable(origin, { config: {} }, { PAPYRUS_SITE_ORIGIN: "https://other.example" }), false, "split handoff, no reader accounts: staff only");
assert.equal(readerSignInAvailable(origin, undefined, { ...accounts, PAPYRUS_SITE_ORIGIN: origin }), true, "same origin with reader accounts");
assert.equal(readerSignInAvailable(origin, undefined, { ...accounts, PAPYRUS_SITE_ORIGIN: "https://other.example" }), false, "console on another origin without a handoff");
assert.equal(readerSignInAvailable(origin, { config: {} }, accounts), true, "usable split handoff with reader accounts");
assert.equal(readerSignInAvailable(origin, null, accounts), false, "unusable split handoff");

console.log("MCP consent secret checks passed");
