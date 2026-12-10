Feature: Staff MCP sign-in needs its consent secret, never Prospectus reader accounts
  The consent page and the staff sign-in seal their state with the site's sealing secret. The app shell creates that secret whenever
  cms.mcp is on (infra/amplify-app-shell/features/mcp-site-switch.feature), with or without Prospectus reader accounts, and a site
  build refuses MCP without it instead of shipping a consent page that answers "Authorization unavailable".

  Scenario: A backend build refuses MCP without the consent sealing secret
    Given a site with MCP on whose branch has no consent sealing secret
    When the site backend is planned
    Then the build stops, naming PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER and saying to redeploy the app-shell stack

  Scenario: Staff MCP works on a site without Prospectus reader accounts
    Given a site with MCP on, the consent sealing secret and no Prospectus accounts endpoint
    When the site backend is planned and a person opens the consent page
    Then the MCP service is planned
    And the consent page offers staff sign-in and says reader authorization is unavailable
