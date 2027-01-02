Feature: An agent is caught up on a Story it never heard about
  A change that happened before an agent could listen is never sent again by the Item change feed. The catch-up command builds the wakes the feed would have
  sent from the Story's records as they stand now, with the feed's own keys, so catching up twice is the same as catching up once.

  Scenario: A dry run says what would be sent and sends nothing
    Given a ruling whose fact check was closed by an agent before the copy edit agent listened for it
    When the copy edit agent is caught up on the ruling without sending
    Then the catch-up lists one wake for the closed fact check
    And the catch-up sent no wake

  Scenario: Sending puts the wake on the queue once
    Given a ruling whose fact check was closed by an agent before the copy edit agent listened for it
    When the copy edit agent is caught up on the ruling and the wakes are sent
    Then the catch-up sent one wake
    And the wake has the key the change feed would have made

  Scenario: A wake the agent already ran for is not sent again
    Given a ruling whose fact check was closed by an agent before the copy edit agent listened for it
    And the copy edit agent already has a run for that wake
    When the copy edit agent is caught up on the ruling and the wakes are sent
    Then the catch-up reports the wake as already run
    And the catch-up sent no wake

  Scenario: A switched-off agent is refused
    Given a ruling whose fact check was closed by an agent before the copy edit agent listened for it
    And the copy edit agent is switched off
    When the copy edit agent is caught up on the ruling and the wakes are sent
    Then the catch-up is refused because the agent is switched off
    And the catch-up sent no wake
