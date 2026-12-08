Feature: A site turns on its MCP service with cms.mcp in site.json
  `cms.mcp` is the switch for a site's MCP service (docs/mcp.md), the way `cms.cliRemoteLogin` is for CLI remote login. When it is
  enabled the app shell sets PAPYRUS_ENABLE_MCP, PAPYRUS_MCP_INVOKER_ROLE_ARN (this app's own compute role, never typed by hand),
  PAPYRUS_MCP_OAUTH_CLIENTS and the optional PAPYRUS_MCP_APPS and PAPYRUS_MCP_REFERENCE_SINGLE_TENANT on the production branch. The
  site's backend build reads them from the branch environment. No account ID or role ARN is written in Git. A site without the
  block synthesizes exactly as before. Executable by scripts/test-mcp-site-switch.ts.

  Scenario: Enabled MCP sets the variables, with the invoker equal to the compute role
    Given a site with a console origin and cms.mcp enabled with one OAuth client and one exact redirect
    When the app shell template is synthesized
    Then the production branch has PAPYRUS_ENABLE_MCP "true"
    And PAPYRUS_MCP_INVOKER_ROLE_ARN is the compute role's ARN
    And PAPYRUS_MCP_OAUTH_CLIENTS is the JSON of the configured clients
    And PAPYRUS_MCP_APPS and PAPYRUS_MCP_REFERENCE_SINGLE_TENANT are set only when their flags are true

  Scenario: An invalid redirect is refused
    Given cms.mcp has a redirect that is a wildcard, plain HTTP off loopback, or not a URL
    When the site config is validated
    Then validation fails naming the redirect

  Scenario: Empty client IDs and clients without redirects are refused
    Given cms.mcp has an empty client ID or a client with no redirects
    When the site config is validated
    Then validation fails naming cms.mcp.oauthClients

  Scenario: Enabling without a console origin is refused with a clear message
    Given cms.mcp is enabled on a site with no cms.consoleOrigin, cms.siteOrigin or cms.domainName
    When the site config is validated
    Then validation fails saying it needs a console origin and how to set one

  Scenario: The managed variables cannot be set by hand
    Given cms.environment sets PAPYRUS_MCP_INVOKER_ROLE_ARN
    When the site config is validated
    Then validation fails because the template manages it

  Scenario: Disabled sets nothing
    Given a site without cms.mcp, or with cms.mcp enabled false
    When the app shell template is synthesized
    Then no MCP variable is set on any branch

  Scenario: Renewable staff access is a separate opt-in that defaults off
    Given a site with cms.mcp enabled and no renewableStaff setting
    When the app shell template is synthesized
    Then PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF is not set on any branch
    And a site that sets cms.mcp.renewableStaff true gets it "true" on the production branch only
    And renewableStaff without cms.mcp.enabled is refused

  Scenario: Unified tools are a separate opt-in that defaults off
    Given a site with cms.mcp enabled and no unifiedTools setting
    When the app shell template is synthesized
    Then PAPYRUS_MCP_UNIFIED_TOOLS is not set on any branch
    And a site that sets cms.mcp.unifiedTools true gets it "true" on the production branch only
    And a non-boolean unifiedTools is refused
    And the template manages the variable so it cannot be set by hand

  Scenario: Split-origin reader sign-in is a separate opt-in that defaults off
    Given a site with cms.mcp enabled and a console origin on its own host
    When the app shell template is synthesized
    Then PAPYRUS_MCP_SPLIT_READER is not set on any branch
    And a site that sets cms.mcp.splitReader true gets it "true" on the production branch
    And splitReader without cms.mcp.enabled or without a console origin is refused
    And the template manages the variable so it cannot be set by hand
