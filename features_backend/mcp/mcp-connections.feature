Feature: A person manages their agent connections
  The private grant service lists the connections a verified person approved on one publication and revokes any one of them
  for that person alone. Revocation is immediate and durable, never touches the person's other connections or browser
  sign-in, and never reveals another person's connections.

  Scenario: A person disconnects one of two connections
    Given two active connections owned by the same verified person
    When the person disconnects the first
    Then its next access and refresh fail
    And the second connection remains active

  Scenario: One person attempts to disconnect another person's grant
    Given a member knows another connection's public identifier
    When the member submits Disconnect
    Then the other connection remains active
    And no private connection information is returned

  Scenario: The list shows only this person's connections on this site and identity kind
    Given connections owned by a staff member, a reader and another site
    When the staff member lists their connections
    Then only the staff member's connections on this site are shown
    And each shows the client, approval time, deadline and state without any token

  Scenario: Disconnecting twice succeeds and leaves no usable credential
    Given two active connections owned by the same verified person
    When the person disconnects the first twice
    Then both requests succeed
    And the stored record keeps no upstream credential

  Scenario: A refresh racing a disconnect cannot bring the connection back
    Given two active connections owned by the same verified person
    When the first connection refreshes while the person disconnects it
    Then the refresh is refused and the connection stays disconnected

  Scenario: A failed provider revocation does not restore access
    Given a provider that fails to revoke upstream credentials
    When the person disconnects their connection
    Then the disconnect succeeds and the connection is unusable
    And the audit event records the failure without any credential
