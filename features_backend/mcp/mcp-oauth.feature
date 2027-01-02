Feature: A person grants an MCP client access to one publication
  A person connects an MCP client to one publication by signing in as themselves: a reader with their verified identity on that
  site, a staff member with their own newsroom credentials. The grant is bound to that client and that publication, lasts a fixed
  seven days, and never outlives the sign-in behind it. Refresh tokens rotate, and replaying a spent one revokes the grant.

  Scenario: Authorization codes bind the client, redirect, resource and PKCE verifier
    Given a signed-in person authorizes a registered client for a publication
    When the client exchanges the code with a different redirect, resource or verifier
    Then the exchange is refused and the code remains unusable by that request

  Scenario: Reader identity requires the verified per-site subject
    Given a person has signed in through Prospectus
    When Prospectus has not returned a verified site subject
    Then reader authorization is unavailable

  Scenario: Staff authorization uses the person's own credentials
    Given an authenticated newsroom staff member
    When the member authorizes a client
    Then the grant carries that member's user-scoped credentials
    And no operator credentials are substituted

  Scenario: Refresh tokens rotate and replay revokes the grant
    Given a client holds a valid refresh token
    When it refreshes and then replays the old token
    Then the replay is refused and the grant is revoked

  Scenario: Grants cannot outlive upstream authorization
    Given upstream authorization expires in one hour
    When the person authorizes a client
    Then the grant expires no later than that upstream authorization
    And no grant lasts more than seven days

  Scenario: Revocation and publication isolation
    Given a client holds a grant for one publication
    When the grant is revoked or presented to another publication
    Then the grant cannot authorize access

  Scenario: Malformed bearer values never reach grant storage
    Given a client holds a grant for one publication
    When malformed tokens are presented
    Then they are refused without looking them up

  Scenario: A client refreshes throughout the fixed seven-day grant
    Given a client holds a grant with a seven-day deadline
    When it refreshes every fifteen minutes until the deadline
    Then each previous access token fails immediately after rotation
    And the deadline never moves and the grant fails at the deadline

  Scenario: A spent refresh cannot be replayed by an unrelated client or publication
    Given a client holds a valid refresh token
    When the token is rotated and an unrelated client or publication replays it
    Then the successor remains usable until a real replay revokes it

  Scenario: A staff grant needs both credentials from the verified session
    Given an authenticated newsroom staff member
    When the member's ID credential is absent
    Then no staff grant is issued

  Scenario: Access rotates only until the browser authorization expires
    Given a client holds a grant backed by a one-hour browser session
    When access expires and the client refreshes it until that session expires
    Then access works after rotation but no refresh extends the original deadline

  Scenario: Two refresh calls present the same token
    Given a client holds a valid refresh token
    When the refresh token is submitted twice at the same moment
    Then at most one successor is issued
    And detected replay makes every successor unusable

  Scenario: Grants issued before renewable sessions must be authorized again
    Given a client holds a grant recorded before renewable sessions
    When it verifies, refreshes or exchanges using that grant
    Then none of them succeeds and the grant is never upgraded
    And the person can still revoke it

  Scenario: Refresh frequency is bounded
    Given a client holds a valid refresh token
    When it refreshes again within seconds of its last refresh
    Then the request is retryable and changes nothing

  Scenario: Audit events never contain secrets
    Given a client holds a valid refresh token
    When it exchanges, refreshes and replays a spent token
    Then the audit events record only stage, outcome and an opaque grant identifier

  Scenario: Grant decisions are logged without secrets
    Given the grant function receives a pending authorization and an approval
    When each decision is logged
    Then every line is JSON with only the stage, outcome, opaque grant identifier, grant kind and expiry
    And no code, token or upstream credential appears in it

  Scenario: A started authorization waits ten minutes while the person signs in
    Given a host has started an authorization request in one browser
    When the person signs in as a reader and approves it from that browser
    Then the host receives one code that only the original verifier can redeem
    And the same pending request cannot be approved again

  Scenario: A pending authorization belongs to one browser and ten minutes
    Given a host has started an authorization request in one browser
    When another browser, a forged handle or an expired handle tries to use it
    Then every attempt is refused and no code or grant exists

  Scenario: Provider sign-in values are independent and used once
    Given a host has started an authorization request in one browser
    When the staff provider sign-in is started and completed twice
    Then the state, nonce, challenge and consent check value are all different
    And the second completion and a completion with another state are refused

  Scenario: Denying discards what sign-in escrowed
    Given a host has started an authorization request in one browser
    And staff sign-in escrowed a provider authorization code
    When the person denies the pending request
    Then the unredeemed code is discarded and no copy remains
    And no grant exists and the request cannot be approved

  Scenario: Only the identity the person chose becomes the grant
    Given a host has started an authorization request in one browser
    And staff sign-in escrowed a provider authorization code
    When the person chooses the reader identity instead
    Then the grant carries the reader identity and none of the staff credentials
    And approving staff without a staff sign-in is refused

  Scenario: Approval moves escrowed credentials into the durable grant
    Given a host has started an authorization request in one browser
    And staff sign-in escrowed a provider authorization code
    When the person approves the staff identity
    Then the code is exchanged only now and the grant carries the verified staff identity
    And the pending record no longer holds the code

  Scenario: A grant answers only to the client it was issued to
    Given a signed-in person authorizes a registered client for a publication
    When another client presents the code, or later the refresh token
    Then each is refused as the wrong client and the right client still succeeds
