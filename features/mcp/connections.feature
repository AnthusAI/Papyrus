Feature: Manage my agent connections
  A signed-in editor or reader can see the agents connected to the publication as them, and disconnect any one of them from
  a clean page. Disconnecting ends only that connection; the browser stays signed in.

  Scenario: The owner sees only their own connections
    Given an MCP site where a signed-in person has connected agents
    When the person opens the connections page
    Then only that person's connections are listed with their client, approval time and deadline
    And no token or credential appears on the page

  Scenario: Staff and reader connections are listed separately
    Given an MCP site where a signed-in person has connected agents
    When the person is signed in as both staff and reader
    Then the page shows a staff section and a reader section

  Scenario: Disconnect needs the same origin, a valid form token and a fresh session
    Given an MCP site where a signed-in person has connected agents
    When a disconnect is submitted from another origin, with a bad token, or without a session
    Then the connection service is never called

  Scenario: Disconnect uses the signed-in person, never submitted identity
    Given an MCP site where a signed-in person has connected agents
    When the person disconnects one connection
    Then the connection service is asked to revoke it for the person from the session
    And repeating the request still succeeds

  Scenario: Another person's connection is not found
    Given an MCP site where a signed-in person has connected agents
    When the person submits another connection's identifier
    Then the answer is not found and shows nothing private

  Scenario: An unreachable service leaves the connection unchanged
    Given an MCP site where a signed-in person has connected agents
    When the connection service cannot be reached during disconnect
    Then the person is told nothing was changed
