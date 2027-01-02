Feature: A procedure file is registered from the hosted tools
  The hosted tools carry no Tactus, so they send the file to the procedure runner to be checked. Nothing is registered until the check has passed.

  Scenario: An admin registers a procedure file
    Given a B02 hosted site whose checker accepts the file
    When a B02 hosted admin registers the file
    Then the B02 hosted file is published as "digest" by "ada@example.test"

  Scenario: An agent quotes the person who instructed it
    Given a B02 hosted site whose checker accepts the file
    When a B02 hosted agent registers the file without quoting anyone
    Then the B02 hosted call is refused mentioning "on-instruction-of"
    And the B02 hosted site was not written to

  Scenario: A file Tactus refuses is not registered
    Given a B02 hosted site whose checker finds "unexpected symbol" in the file
    When a B02 hosted admin registers the file
    Then the B02 hosted call is refused mentioning "unexpected symbol"
    And the B02 hosted site was not written to

  Scenario: A check that cannot run registers nothing
    Given a B02 hosted site that may not reach its checker
    When a B02 hosted admin registers the file
    Then the B02 hosted call is refused mentioning "nothing was registered"
    And the B02 hosted site was not written to
