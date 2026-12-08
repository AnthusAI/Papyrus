Feature: A newsroom reads one story's private editing history
  Scenario: Read two pages of one publication's history
    Given two publications with interleaved spime events and matching story names
    When an editor reads two consecutive pages of the first story's spime
    Then both pages contain its events newest first, including every event tied on time
    And the storage read evaluates only the requested story's events
    And the page cursor cannot be used for another story or publication
    And an ordinary member cannot read private story events
