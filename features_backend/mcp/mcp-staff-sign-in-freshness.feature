Feature: Connecting an AI client as staff does not fail on a reused sign-in
  The sign-in service for the site pools keeps a browser session for an hour and ignores a request to ask again. Approving a connection right
  after a recent sign-in must therefore work, and when a sign-in cannot be used the person is told so and can sign in again.

  Scenario: A reused provider session still connects
    Given a person signed in to the newsroom nineteen minutes ago and the provider skips the sign-in
    When they approve the connection
    Then the connection is created from that sign-in
    And a sign-in older than the provider's session is still refused

  Scenario: A small clock difference between the provider and the service does not refuse a good sign-in
    Given the provider stamps a sign-in one second after the service's clock
    When they approve the connection
    Then the connection is created from that sign-in

  Scenario: A refused approval says why in the audit line and never logs a token
    Given an approval whose sign-in is stale, replayed or mismatched
    When the service refuses it
    Then the audit line names the reason
    And no token or code appears in the audit line

  Scenario: A refused sign-in can be retried on the same request
    Given an approval refused because the sign-in could not be used
    When the person chooses to sign in again
    Then the same pending connection starts the provider again and the second sign-in succeeds
    And the person sees a page that offers to sign in again rather than a generic expiry
