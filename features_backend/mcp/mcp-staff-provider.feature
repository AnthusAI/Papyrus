Feature: Verify the staff provider's tokens against one configured pool and client
  The grant service trusts one Cognito pool, one MCP app client and one callback, all from its own configuration. A token is accepted
  only when its signature, issuer, token use, app client, expiry, subject, username and authentication time all agree and the person
  is staff. The first ID token also carries the nonce, and a reconnect must prove a newer sign-in.

  Scenario: A matching ID and access token are one verified staff identity
    Given tokens from the configured pool and client signed by its key
    When the pair is verified with the nonce of the authorization request
    Then one staff identity with the signed subject and authentication time is returned

  Scenario: A token that is not the configured pool, client and use is refused
    Given tokens from the configured pool and client signed by its key
    When the issuer, client, token use, expiry, nonce, subject, username, authentication time or group differs
    Then verification is refused

  Scenario: The signature and algorithm are pinned
    Given tokens from the configured pool and client signed by its key
    When a token is signed by another key, uses another algorithm, names an unknown key or is altered
    Then verification is refused

  Scenario: Incomplete or mismatched provider settings leave the staff lane closed
    Given the grant service's provider environment
    When the pool, region, client, callback or token endpoint is missing or does not match
    Then the settings are refused
