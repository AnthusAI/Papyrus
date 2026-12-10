Feature: The decision collector has its own switch, apart from the monitors
  The monitors' schedules start work: routing posts new items to the Cyclotron, and the other passes read and write
  on every publication. The decision collector only finishes work already started: the decision-ready doorbell and
  the collect schedules (HN every 2 minutes, every live Cyclotron monitor every 15) deliver the Cyclotron's decisions on jobs the router posted earlier, and post nothing.
  So the monitors can stay off while the decisions already made still reach the newsroom as References.

  Background:
    Given the monitoring stack template with its parameters

  Scenario: The doorbell and the collect schedule follow the collector's switch
    Then the decision-ready rule's state is the DecisionCollectionState parameter
    And the 2-minute collect schedule's state is the DecisionCollectionState parameter
    And every live monitor's 15-minute collect schedule's state is the DecisionCollectionState parameter

  Scenario: Every monitor schedule that starts work follows the monitors' switch
    Then every other monitor schedule and rule in the stack has the ScheduleState parameter for its state
    And the operator alert listener's schedules keep their own states

  Scenario: The collector and the monitors both run
    The collector was off while the Cyclotron left its jobs pending and every pass polled every job. The Cyclotron
    now finishes its jobs. The collector records a finished job once, writes a route row only when it changes, polls
    only jobs that are overdue, and finishes the work already started. So it is on. The monitors' schedules, which
    start new work, are on too, and they fire only in the 3 AM and 3 PM Eastern windows
    (monitoring-twice-daily-windows.feature; Ryan, 2026-12-10).
    When the release pipeline's parameters for the monitoring stack are read
    Then ScheduleState is ENABLED
    And DecisionCollectionState is ENABLED

  Scenario: The HN router asks the Cyclotron and posts only recent items
    The Cyclotron finishes its jobs again, so hn went back to `decisions: cyclotron` with its decide posts held for
    a canary (2026-12-10). The hand-run canaries (`holdOverride: false`, `maxDecisions: 4`) completed 8 of 8
    decisions after the Cyclotron was fixed, on backlog and new items, and the keeps arrived as References. So the hold is
    lifted, and `postSinceHours: 48` keeps the old backlog from being posted.
    When the HN router config in the repository is validated
    Then it asks the Cyclotron for its decisions
    And its decide posts are not held and reach back only 48 hours
