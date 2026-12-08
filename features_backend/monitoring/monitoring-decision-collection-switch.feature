Feature: The decision collector has its own switch, apart from the monitors
  The monitors' schedules start work: routing posts new items to the Cyclotron, and the other passes read and write
  on every publication. The decision collector only finishes work already started: the decision-ready doorbell and
  the 2-minute collect schedule deliver the Cyclotron's decisions on jobs the router posted earlier, and post nothing.
  So the monitors can stay off while the decisions already made still reach the newsroom as References.

  Background:
    Given the monitoring stack template with its parameters

  Scenario: The doorbell and the collect schedule follow the collector's switch
    Then the decision-ready rule's state is the DecisionCollectionState parameter
    And the 2-minute collect schedule's state is the DecisionCollectionState parameter
    And the held monitors' 15-minute collect schedule's state is the DecisionCollectionState parameter

  Scenario: Every monitor schedule that starts work follows the monitors' switch
    Then every other monitor schedule and rule in the stack has the ScheduleState parameter for its state
    And the operator alert listener's schedules keep their own states

  Scenario: The collector stays off while the Cyclotron's jobs never finish
    The collector polls every pending job on every pass. While the Cyclotron leaves its jobs pending, that is about
    250,000 polls a day and a route row rewritten on each, and no decision ever arrives. It is turned back on only
    once the Cyclotron is shown to finish the pending jobs.
    When the release pipeline's parameters for the monitoring stack are read
    Then ScheduleState is DISABLED
    And DecisionCollectionState is DISABLED

  Scenario: The HN router holds its decisions
    When the HN router config in the repository is validated
    Then its decisions are held
