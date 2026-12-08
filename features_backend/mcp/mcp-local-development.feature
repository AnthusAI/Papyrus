Feature: A developer runs the hosted MCP server on their own machine
  A developer working on the MCP server or its sign-in does not wait for a deploy to try a change. The local server runs the deployed grant and
  tools handlers behind stand-ins on this machine, so an agent connects, lists the two papyrus tools and runs a command in seconds, without
  creating or changing anything in the cloud. Connections last only as long as the stand-ins do, and a developer who asks for a real site's
  data is run as the person signed in to that site.

  Scenario: A connected agent is offered papyrus and papyrus_write and can ask for help
    Given the local MCP stand-ins are running
    When a developer connects an agent without a browser
    Then the grant service accepts the agent's token for this site's MCP endpoint
    And the tools function offers only papyrus and papyrus_write to that agent
    And running "help" on papyrus answers with the commands the agent can use

  Scenario: A token is accepted only for the endpoint it was granted for
    Given the local MCP stand-ins are running
    When a developer connects an agent without a browser
    Then the grant service refuses the agent's token for another site's MCP endpoint

  Scenario: Restarting the stand-ins forgets every connection
    Given the local MCP stand-ins are running
    And a developer has connected an agent without a browser
    When the stand-ins are restarted
    Then the grant service no longer accepts the agent's earlier token

  Scenario: A developer who names a site they have not signed in to is told how to sign in
    When a developer asks the local stand-ins to run as the person signed in to "not-signed-in.example"
    Then the stand-ins refuse to start and say to run "papyrus login not-signed-in.example"
