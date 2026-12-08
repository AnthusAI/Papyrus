Feature: A story published outside the console still has a public history
  Readers can follow a published change even when an importer writes it through the data API. The
  newsroom records it once and refreshes the public page after recording it.

  Scenario: A raw public revision arrives twice and the transactional publisher updates it
    Given a publication ledger and a published town budget story
    When the publication stream delivers a direct revision twice
    Then the public timeline records the direct revision just once and queues its page refresh
    When a protected publisher corrects the amount and the stream delivers its transaction
    Then the correction keeps its evidence and the stream adds no second event

  Scenario: An importer replaces the text in place twice
    Given a publication ledger and a published town budget story
    When two direct public changes use the very same item ID
    Then each change resolves to the exact public text it showed
    And another tenant and another story cannot open its snapshots

  Scenario: Sensitive text is reintroduced after an editor suppresses it
    Given a publication ledger and a published town budget story
    When the publication stream delivers a direct revision twice
    And a protected publisher corrects the amount and the stream delivers its transaction
    And a signed-in editor withdraws the old budget text from the public history
    Then the withdrawal records the old paragraph fingerprint and exact snapshot IDs
    When another publisher reintroduces the withdrawn paragraph on that story
    Then a reader can still find the dated correction and neither affected comparison can reveal the paragraph

  Scenario Outline: A correction cannot target a publication that changed after the editor read it
    Given a publication ledger and a published town budget story
    When its <field> changes directly before the dated correction commits
    Then the stale correction is refused and no correction entry is published

    Examples:
      | field          |
      | reader version |
      | public body    |
