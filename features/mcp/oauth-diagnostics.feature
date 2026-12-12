Feature: Diagnose MCP authorization failures
  When MCP sign-in is unavailable, operators can see which step failed without any secret being logged.

  Scenario: An unavailable authorization step is logged by name
    Given an MCP site whose authorization steps fail
    When a person approves a client, a client exchanges, refreshes or revokes a grant, or a route fails
    Then each failure logs one line naming the step, error and a redacted message
    And the client still receives a temporarily unavailable response

  Scenario: Protected-resource discovery is served at every well-known path
    Given an MCP site with a configured public client
    When a client reads the root and path-inserted protected-resource metadata
    Then both answer exactly as the resource route does and are never cached

  Scenario: A site with the newsroom at the root serves the MCP routes at the root
    Given an MCP site whose newsroom is mounted at the site root
    When a client opens the OAuth discovery documents or a person opens the consent and sign-in pages
    Then those paths are served where they are and are not rewritten under the newsroom
