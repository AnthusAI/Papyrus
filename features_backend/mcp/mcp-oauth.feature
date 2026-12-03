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
