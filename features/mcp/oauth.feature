Feature: Authorize an MCP client
  A person can grant a known client access using their verified site session.

  Scenario: A client discovers the authorization server
    Given an MCP site with a configured public client
    When the client reads OAuth metadata
    Then the metadata names the configured site and its endpoints

  Scenario: Consent binds a public client to an exact redirect
    Given an MCP site with a configured public client
    When a request has an unregistered redirect or does not use S256
    Then authorization is refused without issuing a code
    When a valid request is approved by a signed-in person
    Then the client receives a code at its registered redirect

  Scenario: A forged consent request cannot issue a code
    Given an MCP site with a configured public client
    When a consent submission has an invalid transaction or origin
    Then authorization is refused without issuing a code

  Scenario: Staff and reader identities come from verified sessions
    Given signed-in staff and reader sessions
    When each approves a valid client
    Then the server sends its verified identity and expiry to the token service

  Scenario: A signed-out reader can sign in and return to the pending consent
    Given an MCP site with a configured public client
    When a signed-out reader attempts to approve the client
    Then the reader can sign in and return to the pending consent

  Scenario: Discovery survives a consent configuration outage
    Given an MCP site with a configured public client
    When the consent sealing secret is unavailable
    Then metadata remains discoverable and consent reports how to recover

  Scenario: Authorization responses identify their issuer
    Given an MCP site with a configured public client
    When a person approves or denies a client request with state
    Then the redirect carries the configured issuer and the original state

  Scenario: A same-origin browser form can submit consent
    Given a valid authorization request and a signed-in person
    When the consent form is submitted from the configured origin
    Then the form permits the browser to send its origin without exposing cross-origin referrers
    And a null or foreign origin cannot issue a code

  Scenario: The browser reaches the registered client after consent
    Given a client has a registered HTTPS callback
    When a signed-in person submits consent
    Then the browser may follow the response to that callback
    And foreign origins and invalid CSRF tokens remain refused

  Scenario: Allow checks the signed-in identity after reading the consent form
    Given a valid authorization request and a signed-in person
    When the person clicks Allow and the site has already read the consent form
    Then the site still verifies who is signed in instead of reporting authorization unavailable

  Scenario: A connected client stays signed in when it refreshes without resending the resource
    Given a client has a registered HTTPS callback
    When the client refreshes its access token without the resource indicator, as standard OAuth clients do
    Then the refresh succeeds for the resource the grant was issued for
    And a refresh that names a different resource is refused with a description of what was wrong

  Scenario: Public clients may authenticate the way common OAuth libraries do
    Given a client has a registered HTTPS callback
    When the client sends an empty client secret or HTTP Basic with an empty secret
    Then the token request is accepted
    And a real secret, a mismatched client or another authorization scheme is refused with a description

  Scenario: A reader starts sign-in from a pending authorization
    Given a pending client authorization and a signed-out reader
    When the reader follows the clean sign-in link
    Then the site starts sign-in and returns to the pending consent
    And an expired transaction or disabled reader sign-in cannot start it

  Scenario: A signed-out staff member signs in in the same tab and approves once
    Given a host has started a valid authorization request
    When the member signs in through the newsroom's normal sign-in and returns to consent
    Then the consent page shows the client, the publication, the real callback and the verified identity
    And one approval sends the browser to the registered callback with the code, issuer and state

  Scenario: An attacker changes the sign-in flow
    Given a pending connection in one browser
    When a different browser, an expired pending request or a foreign origin tries to complete it
    Then no code is issued and the authorized browser sees a safe way to restart

  Scenario: The member declines the connection
    Given the verified identity is shown for a pending connection
    When the member denies it
    Then the host gets access_denied at its exact callback with the issuer
    And nothing can approve that pending connection afterwards

  Scenario: The pending handle is opaque and browser-bound
    Given a host has started a valid authorization request
    When the browser receives its pending handle
    Then the cookie is host-only, secure, HttpOnly, SameSite Lax and lasts ten minutes
    And it contains nothing about the client, callback or state

  Scenario: Both identities require an explicit choice
    Given a browser signed in as both a staff member and a reader
    When the consent page is shown and one identity is approved
    Then no identity is preselected and only the chosen identity is sent

  Scenario: Renewable staff sign-in is opt-in
    Given a site that has not opted in to renewable staff sign-in
    When a browser reaches the provider callback
    Then the callback does not exist and the ordinary newsroom sign-in is used
    And an opted-in site completes the provider sign-in once through a fixed return

  Scenario: A site with renewable staff sessions signs staff in through the agent sign-in client
    Given a site whose outputs record a complete renewable staff client
    When a signed-in newsroom staff member reaches consent
    Then they are sent to the agent sign-in client rather than given a short browser-session grant
    And a site whose outputs lack that record or name a different callback keeps the ordinary newsroom sign-in

  Scenario: Callback destinations are labelled but never trusted
    Given hosts with known and unknown callbacks
    When the consent page describes each destination
    Then known hosts are labelled and any other destination is marked unverified
    And the real callback address is always shown
