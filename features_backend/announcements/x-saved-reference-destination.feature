Feature: Read saved X links only after verifying the Reference library

  Scenario: A dedicated newsroom's library has a name of its own
    Given a saved-X monitor with a verified canonical library that differs from the publication name
    When the shared saved-X worker runs once
    Then the public link is accepted into the configured library

  Scenario: The configured library is not the newsroom's canonical library
    Given a saved-X monitor with the wrong configured library
    When the shared saved-X worker runs once
    Then the worker refuses the destination before reserving or reading from X
