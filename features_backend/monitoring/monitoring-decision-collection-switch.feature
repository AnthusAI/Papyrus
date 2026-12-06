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

  Scenario: The collector is on while the monitors are off
    When the release pipeline's parameters for the monitoring stack are read
    Then ScheduleState is DISABLED
    And DecisionCollectionState is ENABLED

  Scenario: The HN router takes its decisions from the Cyclotron again
    When the HN router config in the repository is validated
    Then its decisions come from the Cyclotron
