# ChatGPT MCP host trial

This is a trial plan, not evidence of a completed host test. No account has been configured and no package has been uploaded as part of these checks. Use an explicitly authorized test site and test records after the normal site release. The server's [configuration and limits](mcp.md) and [OAuth contract](mcp-oauth.md) apply.

## Prerequisites and registered public client

The host needs a reachable HTTPS console origin with the MCP endpoint and every discovery and OAuth route forwarded to the CMS. Configure the site's OAuth client allowlist with a chosen public client ID and the **exact** callback URI shown by the ChatGPT connection. The current OAuth implementation advertises RFC 9207 issuer identification and returns the issuer with authorization responses; the [OpenAI authentication guide](https://developers.openai.com/plugins/build/auth) describes when ChatGPT uses its stable callback. Confirm the actual callback in the connection rather than substituting one from an example. A separate public origin currently prevents reader consent; use the same canonical origin for a reader trial.

For a packaged plugin using an already registered public client, the following illustrates the relevant `mcp.json` structure from the [OpenAI packaging reference](https://developers.openai.com/plugins/build/plugins#configure-mcp-authentication). Replace both placeholders with the site's values. This is an example to prepare and review, not an uploaded or validated package; any surrounding `plugin.json` and assets still need their own validation.

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
  "mcpServers": {
    "papyrus": {
      "type": "streamable-http",
      "url": "https://cms.example/api/mcp",
      "extensions": {
        "com.openai": {
          "auth": {
            "type": "oauth",
            "client": {
              "mode": "provided",
              "clientId": "papyrus-trial",
              "tokenEndpointAuthMethod": "none"
            }
          }
        }
      }
    }
  }
}
```

Do not include a client secret, bearer token, or account credentials in the package. The example uses discovery and no requested scopes; do not assume that a custom-server connection form offers the same settings as a packaged plugin. Papyrus does not implement dynamic registration or Client ID Metadata Document registration. If the host cannot configure a provided public client, record that as a host compatibility blocker rather than weakening the server. See the [OpenAI submission authentication instructions](https://developers.openai.com/plugins/deploy/submission#configure-authentication-for-submission).

## Checks available without a site

Run `npm run test:mcp-integration`, `npx cucumber-js --profile mcpTransport`, `npx cucumber-js --profile mcpOAuth`, and `npx cucumber-js --profile mcpCards`. The integration harness uses real HTTP Request/Response objects with a fake OAuth verifier and fake private tool service. The card profile runs a local Playwright host fixture (`scripts/mcp-app-host-fixture.ts`), which offers display modes and answers `ui/request-display-mode` and `ui/update-model-context`. These checks cover protocol, authorization boundaries, optional Apps and browser origins, card navigation, stale updates and failure responses; they do not prove ChatGPT interoperability or exercise AWS, real consent, or real publication data. The focused CI job runs these profiles with the Python grant and domain tests. Bundling can be synthesized without AWS using `scripts/verify-mcp-bundle.ts` with `MCP_TEST_OUTPUT` set; test both checkout and installed-wheel modes on Linux ARM64 to execute the actual native dependencies.

## Trial on a configured HTTPS site

1. With a test staff identity, verify an unauthenticated POST to `/api/mcp` returns a 401 challenge pointing to `/api/mcp/oauth/resource`; check that this metadata identifies the configured console origin and the same issuer appears in authorization-server metadata. Check that S256 and the public token authentication method are advertised. Do not record tokens or authorization codes.
2. In ChatGPT on the web, follow the current [custom MCP server instructions](https://developers.openai.com/api/docs/guides/custom-mcp-server) for the authorized test connection, selecting OAuth and the provided public client where the chosen flow supports it. Confirm the callback shown by that connection matches the exact allowlist entry. Complete sign-in and consent, including a denial and retry. Verify the connection lists only tools the staff identity can use.
3. In a new chat, explicitly ask the host to use `papyrus` with `stories show <id>` for a known test Story. Check text and structured results. With Apps enabled, confirm the Story card renders, navigation and a permitted action use the same Story, and a stale revision prompts refresh before retry. A publish gate must never gain an answer control. A `papyrus` result that is neither a Story nor a Reference (`help`, `stories list`) must show no card, or only an empty frame of zero height. Accept, Reject and Stars on a Reference card must go through `papyrus_write` (`references approve|reject|set-rating`). Without Apps, verify the text result remains usable.
4. Repeat with a reader identity on a same-origin site. Confirm discovery contains only permitted reader tools and that a staff call is rejected. Reader writes remain subject to the site's production reader switch; do not enable or bypass it to make this trial pass.
5. Verify expired, revoked, wrong-resource and wrong-identity grants cannot obtain data; confirm an unavailable verifier gives a service failure and never exposes tools. If allowed in the test environment, exercise refresh and reconnect, then remove the test connection according to its normal lifecycle. Record observed status, connection mode, tool names, fixture IDs and the result, without secrets.

The local fixture covers a subset of MCP Apps bridge messages. Real ChatGPT initialization, tool metadata interpretation, authorization redirects, OAuth refresh, and iframe behavior remain unverified until this trial is actually run. `resources/read` and rendering alone do not establish that a particular host accepts the package or selects the App.

## Trial of the newsroom queue beside the chat

The queue is the `queue` view of the app ([App views](mcp.md#app-views)). Run it once on Shipped, the first site with Apps on, and record on the Kanbus issue whether the side panel opened or the view stayed inline. Nothing here is verified until it is run.

**Claude on the web** (claude.ai):
1. Settings, Connectors: confirm the Shipped connector is connected (remove it and add it again if the host says the app could not be verified). Start a new chat so the tool list is fresh.
2. Ask "What needs me today?" Claude calls `papyrus` with `today`. The queue draws inline under the answer; no view opens in the panel by itself.
3. If the expand button shows, click it: the queue opens beside the chat in the side panel. If the button is missing, or the view opens full screen, or stays inline, record which; the commands and results are the same in all three.
4. In the panel, answer an open review with Accept and a note. Check that the row reads Answered, that the chat shows the agent was told which review was answered and how, and that the Story still shows the review answered after Back.
5. Answer a review that someone else answered meanwhile: the view says the review changed and refreshes.
6. A publish approval shows no Accept or Reject.

**Claude Desktop**: the same steps in the desktop app. The side panel needs the combined chat and Cowork experience.

**ChatGPT** (web): add the connector as in the first trial, ask the same question, and use the expand control the host offers. Record which display mode the host reports.

**Compact layout**: with the panel narrow, the queue lists one row to a line with no horizontal scrolling.

## Live verification after the release that removes the named tools

Run this once on the MoM site after the release, in each of Antigravity, ChatGPT and Claude, and record the results without tokens. Nothing here is verified until it is run.

1. Refresh each host's tool list first (reconnect the server in Antigravity, refresh the connector in ChatGPT, start a new session in Claude); the server sends no list-changed notice and a stale call to a removed tool name is refused.
2. `tools/list` for a staff identity shows exactly `papyrus` (with `readOnlyHint`) and `papyrus_write`. A reader identity shows exactly `reader_comment` and `reader_submit`, or nothing when the reader plugin is off.
3. In each host run `help`, `stories show <id>`, `references show <id>`, one write on `papyrus_write` (`references set-rating` or `reviews answer`), a stale-revision retry, and a write sent to `papyrus`, which must come back as `wrong_tool`.
4. `stories procedure show <id>`: every step `command` and every hint's `command` runs as given, and none names a tool.
5. With Apps on, in Claude and ChatGPT: the Story or Reference view renders for `stories show` and `references show`, and the queue for `today`; Accept, Reject and Stars go through `papyrus_write` with `argv`; a refresh after a stale revision works. `help` or `stories list` renders no visible card, or only an empty frame of zero height. If a host draws a frame for every `papyrus` call and that is not acceptable, put it to the product owner (turn Apps off for that host, or reconsider one tool with one UI resource); do not add a named tool to work around it.
6. Tenant behaviour is unchanged: on a tenant-scoped backend, `references --help` lists only what the switches allow.
7. `system config show` (an admin) works and no longer reports the old unified-tools setting under `mcp`.
8. In the Amplify branch variables the old unified-tools variable is gone, and the tools function role carries the system-read statements.
