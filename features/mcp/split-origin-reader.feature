Feature: Readers connect an agent when the public site and the CMS use different origins
  A reader signs in on the public site, where the reader's session lives, and approves the connection on the CMS origin that hosts MCP.
  The public site hands the CMS only the reader's per-site subject and the original sign-in expiry. The feature is off unless the site opts in.

  Scenario: A site that has not opted in is unchanged
    Given a site whose public origin differs from its MCP origin and has not opted in
    When a browser asks for the reader handoff or lands a ticket
    Then the handoff route does not exist and no ticket is accepted
    And reader sign-in stays unavailable on the MCP origin

  Scenario: A reader signs in on the public site and approves on the MCP origin
    Given an opted-in site and a pending connection in the reader's browser
    When the reader chooses reader sign-in on the consent page and finishes the site's normal sign-in
    Then the browser returns to consent on the MCP origin showing only the reader identity
    And one approval sends the host a code for that site's reader subject with the reader's original sign-in expiry
    And the address, the cookies and the grant carry no session token

  Scenario: The handoff ticket is single-purpose and short-lived
    Given an opted-in site with two pending connections
    When a ticket is replayed for another connection, after two minutes, for another origin pair or after tampering
    Then the MCP origin refuses it and keeps no reader identity
    And a Prospectus session cookie or the console's own request is never accepted as a ticket

  Scenario: A reader never reaches editorial identity or tools
    Given a reader who has completed the handoff
    When the browser tries to approve as staff
    Then no staff identity is offered or accepted and nothing is granted

  Scenario: The reader's session deadline is never extended
    Given a reader whose sign-in expires soon
    When the ticket and the MCP-origin cookie are issued
    Then neither outlives the reader's original expiry or the pending connection

  Scenario: Failures are logged by step and answered safely
    Given an opted-in site whose handoff cannot be built, opened or signed
    When a person starts or finishes reader sign-in
    Then each failure logs one redacted line naming its step and the person sees a safe unavailable page
    And an opted-in site with unusable origins offers no reader sign-in
