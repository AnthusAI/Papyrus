Feature: A held monitor settles the Cyclotron jobs it already posted
  A monitor whose router config says decisions "hold" never posts a new decision and its schedules stay off. But jobs it posted before the
  hold are still running or finished at the Cyclotron, and their decisions belong in the newsroom as References. So hold with a cyclotron
  block means "settle only": the collector, the Decision Ready doorbell and the job pointer backfill work for it exactly as for a
  Cyclotron monitor, and nothing else runs. Hold with no cyclotron block means the monitor has no Cyclotron at all and nothing changes.

  Scenario: A held monitor delivers a decision on a job it posted before the hold
    Given a monitor that posted three Cyclotron jobs and then was held
    When the held monitor's collect task runs after the lab has answered
    Then every story the monitor posted is delivered as a Reference to every publication
    And the held monitor posted no new decision

  Scenario: A held monitor posts nothing
    Given a held monitor with a cyclotron block and three collected stories
    When the held monitor routes, collects and routes again with the hold override
    Then the held monitor made no call to the Cyclotron
    And no story was posted or routed

  Scenario: A bell for a held monitor's job delivers it
    Given a monitor that posted three Cyclotron jobs and then was held
    When a decision-ready event arrives for the second job
    Then the doorbell delivered only the second story of the held monitor
    And the held monitor posted no new decision

  Scenario: The doorbell rings the web and papers monitors too
    Given held monitors named web-shipped, papers-arxiv-security and web-distinctive have router configs
    When a decision-ready event arrives for the run they are bound to
    Then the doorbell rang all three held monitors

  Scenario: The job pointer backfill covers a held monitor
    Given a monitor that posted three Cyclotron jobs and then was held
    And the jobs have no pointers
    When the job pointer backfill runs for the held monitor
    Then a pointer was written for each of the three jobs
    And a decision-ready event for the first job delivers it

  Scenario: A held monitor with no Cyclotron is unchanged
    Given web-distinctive is held and has no cyclotron block
    When its collect task and its doorbell run
    Then no Cyclotron client was built
    And nothing was posted or delivered

  Scenario: Hold with a cyclotron block validates as settle only
    When a router config that holds decisions with a cyclotron block is validated
    Then the config keeps the validated cyclotron block
    And decisions are held and feedback is off

  Scenario: Hold without a cyclotron block validates with no Cyclotron
    When a router config that holds decisions with no cyclotron block is validated
    Then the config has no cyclotron block
    And decisions are held and feedback is off

  Scenario: Hold with an invalid cyclotron block is refused
    When a router config that holds decisions with a cyclotron endpoint outside execute-api is validated
    Then validation refuses the config
