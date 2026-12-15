Feature: The runner closes the runs that passed their time, whoever started them
  The monitoring router closes the runs it holds a row for: a monitor's trigger row, a run started by hand and a Stage Bot's claim. A schedule's
  tick and an agent definition's change wake leave no row there, so a run that died stayed started for ever (a probe run stayed started for 20.6
  hours against an 840 second timeout).

  So every wake the runner starts first looks at the runs still started. It reads the run status index for the oldest ones past their timeout, the
  grace and the queue's settling delivery, a few per wake, and records each as failed with the outcome unknown and the reason expired. It reads by
  index only and never scans the table. A run that is still inside its time is never touched.

  Scenario: A schedule-tick run past its timeout is recorded expired on the next wake
    Given a schedule tick started a run 20 hours ago and its record still says started
    When the runner starts its next wake
    Then that run's record is failed with the outcome "unknown" and the reason "expired"

  Scenario: A run within its time is left alone
    Given a schedule tick started a run 5 minutes ago and its record still says started
    When the runner starts its next wake
    Then that run's record is still started

  Scenario: The runs are found by index and a few at a time
    Given 8 schedule-tick runs began 20 hours ago and their records still say started
    When the runner starts its next wake
    Then the runner read the started runs by the status index, oldest first, at most 5
    And no table was scanned
    And 5 runs are recorded expired
