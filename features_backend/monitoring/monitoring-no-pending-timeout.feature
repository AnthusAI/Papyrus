Feature: Stories an old age limit made errors are reopened for the collector
  An older limit turned a story into an error once its lab job had been pending for a while, even while the lab was still working on
  it. The reopen-stale-finals task puts those stories back, with their jobs, so the collector can deliver them. That limit is gone. Its
  replacement only stops asking: a job still running three days after it was posted ends its story `undecided`, never `error`, and keeps
  the job, so a later Decision Ready bell still delivers it (monitoring-decision-give-up.feature).

  Background:
    Given a router that may take up to three stories per run, with a combined Cyclotron endpoint
    And the monitor has collected three stories

  Scenario: Reopening restores stories an age limit finalized and the collector then delivers them
    Given the lab takes longer than the run's collect window to answer
    And the route task has run once
    And an earlier age limit finalized the first story as an error with its job still recorded
    And the second story was finalized as an error for another reason
    When the reopen-stale-finals task runs
    Then the task reports one story reopened
    And the first story is waiting for the router again with its job kept
    And the second story is still finalized as an error
    When the lab has answered and the collector runs
    Then the first story is routed

  Scenario: Reopening twice changes nothing the second time
    Given the lab takes longer than the run's collect window to answer
    And the route task has run once
    And an earlier age limit finalized the first story as an error with its job still recorded
    When the reopen-stale-finals task runs
    And the reopen-stale-finals task runs
    Then the task reports no story reopened
