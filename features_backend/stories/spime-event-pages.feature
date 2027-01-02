Feature: A newsroom reads one story's private editing history
  Editors investigating a change can page through the history of one story in their
  publication. Each page keeps its place when several events share a timestamp, and
  fetching it reads only events belonging to that story.

  Scenario: Read two pages of one publication's history
    Given two publications with interleaved spime events and matching story names
    When an editor reads two consecutive pages of the first story's spime
    Then both pages contain its events newest first, including every event tied on time
    And the storage read evaluates only the requested story's events
    And the page cursor cannot be used for another story or publication
    And an ordinary member cannot read private story events

  Scenario: The operator's IAM profile reads the same history the Lambda's projection reads
    Given two publications with interleaved spime events and matching story names
    When the platform operator's IAM profile reads the first story's spime naming its publication
    Then the page holds that story's events and nothing of the other publication
    And an IAM principal of another account, or one that names no publication, is refused
