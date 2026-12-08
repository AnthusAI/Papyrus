Feature: A story published outside the console still has a public history
  Importers publish through the data API. The publication feed records their public changes once and refreshes the affected page.

  Scenario: A raw public revision arrives twice and the transactional publisher updates it
    Given a publication ledger and a published town budget story
    When the publication stream delivers a direct revision twice
    Then the public timeline records the direct revision just once and queues its page refresh
    When a protected publisher corrects the amount and the stream delivers its transaction
    Then the correction keeps its evidence and the stream adds no second event
