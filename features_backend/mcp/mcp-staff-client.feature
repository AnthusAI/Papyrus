Feature: A site opts in to a distinct MCP staff sign-in client
  A site that wants connected agents to renew beyond the first sign-in token opts in, on top of MCP itself. The site's existing publication
  user pool then gets one more app client, used only by the private grant service. It is public, Google-only and code-grant-only, with one
  exact HTTPS callback on the console origin, rotating refresh tokens and fifteen minute tokens. It never becomes an AWS credential source,
  and a site that has not opted in synthesizes exactly as before. The provider settings live in the grant service's own configuration.

  Scenario: The opt-in is off unless a site turns it on
    Given a site that has MCP enabled and no renewable staff setting
    When the backend feature flags are resolved
    Then no MCP staff client is planned
    And the user pool has only its existing clients

  Scenario: The opt-in needs MCP, Google sign-in and the console origin
    Given a site that turns renewable staff access on
    When MCP is off, or Google sign-in is disabled, or the console origin is not HTTPS
    Then the backend refuses to build
    And with all three present the callback is the console origin's exact /mcp/callback

  Scenario: The client is public, Google-only and rotates its refresh token
    Given a site that opted in
    When the user pool is synthesized
    Then the MCP staff client has no secret, only Google, only the code grant and the one exact callback
    And it has no password, SRP, custom, implicit, client-credentials or legacy refresh-token flow
    And its refresh tokens rotate with no grace, access and ID tokens last fifteen minutes and refresh lasts seven days

  Scenario: No other client changes and the identity pool never trusts it
    Given a site that opted in
    When the user pool and identity pool are synthesized
    Then the web and federation clients are unchanged
    And the identity pool providers and role mappings are unchanged

  Scenario: Duplicated or incomplete client settings are refused
    Given a site that opted in
    When the agent client equals the web client or the CLI client, or a client ID is missing
    Then the backend refuses to build

  Scenario: The grant service holds the reviewed provider configuration
    Given a site that opted in
    When the grant function is synthesized
    Then its environment names the exact pool, region, client, callback and token endpoint
    And a site that did not opt in has none of those settings

  Scenario: A site's site.json can opt in and defaults off
    Given a site with cms.mcp enabled
    When the app shell template is synthesized with and without cms.mcp.renewableStaff
    Then the production branch gets the opt-in variable only when it is true
