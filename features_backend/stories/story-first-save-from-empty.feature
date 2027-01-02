Feature: A Story created with no text accepts its first save
  A Story made through the hosted tools has one version, written as a draft with no text. Saving its text from that version must work, and a save from a version that is no longer the Story's working version is refused with the expected and actual version and the command to read it again.

  Scenario: The first save of a Story created with no text is accepted
    Given a Story created with no text whose only version is its draft first version
    When an editor's agent saves a body from that first version
    Then the save is accepted and writes the second version
    And the first version is superseded

  Scenario: A really stale version is still refused and says what to do
    Given a Story whose working version is the second version
    When an editor's agent saves a body from the first version
    Then the save is refused as a stale version
    And the refusal names the expected version, the actual version and the command to read the Story again
    And the refusal does not mention a card
