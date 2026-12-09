Feature: Renew a connected staff identity
  A staff member's connection outlives the first sign-in token because the private grant service renews the upstream credentials itself.
  They never reach the host, one renewal is in flight at a time, the person's current publication permission is checked on every use, and
  whenever the outcome is unknown the connection ends and the member reconnects.

  Scenario: The original staff JWT expires during a grant
    Given the connection is within its fixed deadline and the editor still has access
    When the host refreshes
    Then Papyrus uses a fresh JWT for the same verified editor
    And the host receives only the replacement MCP pair

  Scenario: Renewal continues through seven days and then ends
    Given a connection renewed every fourteen minutes
    When it passes thirty-three hours and then the seven day deadline
    Then each refresh before the deadline succeeds with a fresh JWT
    And a refresh at the deadline is refused
    And connecting again needs a fresh sign-in

  Scenario: Provider rotation succeeds without a confirmed local commit
    Given a renewal was reserved and the provider outcome is ambiguous
    When another request tries to use the connection
    Then the service cannot mint another pair or run a tool
    And the member must reconnect

  Scenario: A provider response is lost
    Given a renewal was reserved
    When the provider's answer never arrives
    Then the connection is revoked and the spent provider secret is not sent again

  Scenario: Only one request renews at a time
    Given a renewal is in flight
    When a second request refreshes the same connection
    Then it is told to retry and the provider is called once

  Scenario: A revoke during renewal wins
    Given a renewal is in flight
    When the connection is revoked before the provider answers
    Then the late response cannot reopen it and its replacement credential is revoked

  Scenario: Storage fails after the provider succeeded
    Given a renewal is in flight
    When the replacement credentials cannot be stored
    Then the orphaned provider credential is revoked and the member must reconnect

  Scenario: A provider failure that did not consume the credential is retryable
    Given a renewal is reserved
    When the provider is unreachable or throttles
    Then the service answers unavailable, clears the reservation and keeps the connection

  Scenario: The editor is disabled or loses the required role
    Given a formerly authorized connection still has an unexpired bearer token
    When the host attempts a protected operation
    Then the operation is refused without changing data
    And restoring the role does not reactivate a revoked grant

  Scenario: A directory outage never elevates or converts the caller
    Given the site user pool cannot be read
    When the host uses or refreshes the connection
    Then the service answers unavailable and revokes nothing

  Scenario: A new connection must be a fresh, verified staff sign-in
    Given an upstream authorization code
    When its sign-in is old, its nonce differs, it carries no refresh token, or the person is not staff
    Then no connection is created and the provider credential is revoked

  Scenario: Sites without the opt-in keep the shorter grant
    Given a site with no staff provider configured
    When a connection is approved from the browser session
    Then it ends at the browser token's expiry and renewable staff connections are refused

  Scenario: Approving a newsroom sign-in redeems it with the staff provider
    Given a person has signed in to the newsroom for a connection that is waiting for approval
    When they allow the connection
    Then the grant service is started with the staff provider for the approval
    And the host is given an authorization code
