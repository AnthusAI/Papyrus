Feature: The decision collector waits for the doorbell and gives up on jobs that never finish
  From 2026-11-13 to 2026-12-08 the collector asked the lab about every pending job on every pass and rewrote each story on every
  answer, even an unchanged "still running". One lab job wedged, nothing finished, and the collector made about 250,000 calls a day
  and paid for the writes. Now a finished decision arrives by the Decision Ready bell, and the router fetches that one decision. The
  scheduled collect is a safety net for a bell that never came: it asks only about jobs that are overdue, an answer that is still
  "running" writes no story, and a job still running three days after it was posted is given up. Its story ends `undecided` with the
  reason, and nothing asks the lab about it again. Giving up stops only the questions: the job stays recorded, so a bell that comes
  later still delivers the decision. The safety net covers every live Cyclotron monitor, held or not, and invokes a monitor's collect
  only when one of its jobs is due.

  Background:
    Given a router with three stories whose lab jobs are still running

  Scenario: A decision is collected when the lab announces it
    Given the lab has finished the first story's job
    When the bell rings for the first job
    Then the lab was asked about only that job
    And the first story is routed and the other two are still waiting

  Scenario: Only overdue jobs are polled
    When the scheduled collect runs just before the jobs become overdue
    Then the lab received no call

  Scenario: An unchanged pending answer writes nothing
    When the scheduled collect runs once the jobs are overdue
    Then each job was asked about once
    And no story was written and only the pointers moved

  Scenario: A job that never finishes is given up
    Given the jobs were last asked about just before their give-up deadline
    When the scheduled collect runs once their next check is due
    Then every story is undecided with the reason, and its job is still recorded
    And no job is in the due index any more
    And neither the collect nor the route pass asks the lab about them again in the following weeks

  Scenario: A bell that comes after the give-up still delivers the decision
    Given the jobs were last asked about just before their give-up deadline
    And the scheduled collect runs once their next check is due
    When the lab finishes the first story's job two days later and rings the bell
    Then the first story is routed and no longer undecided
    And the other two stories are still undecided

  Scenario: The safety net collects every live Cyclotron monitor that has a job due
    Given live Cyclotron monitors, one held and one not, each with an overdue job
    And a live Cyclotron monitor whose only job is not yet due
    And a held monitor with no cyclotron block
    When the safety-net schedule fires
    Then one collect is started for each monitor with an overdue job, held or not
    And no collect is started for the monitor with nothing due or the one with no cyclotron block
