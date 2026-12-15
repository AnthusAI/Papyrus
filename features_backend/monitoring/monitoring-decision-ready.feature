Feature: A decision-ready event rings the router's doorbell
  When the Cyclotron lab finishes a decision job it sends a "Decision Ready" event to the Papyrus
  doorbell bus. The event is only a doorbell. It never carries a decision, and nothing in it is
  delivered. It names the job that finished. The router finds the one route that holds that job by a
  pointer written when the job was posted (a key read, never a scan), asks the lab about that job
  with the signed request, exactly as it always does, and delivers that one story. It does not take the
  monitor's router lock, which a collect pass holds for minutes: the route's own claim keeps the bell and
  a pass from writing the same route at once. A job no route points at (or a job another account
  owns) is ignored with one log line. Held monitors with a cyclotron block are rung like any other (monitoring-held-settles-posted-jobs.feature). The doorbell does not trust the
  lab's item names to pick a monitor: it rings every monitor whose router configuration is bound to the
  event's Account and run. Events for another run or Account are ignored, malformed events are dropped
  quietly, and the scheduled runs, which stay the safety net, behave exactly as before.

  Background:
    Given a router that may take up to three stories per run, with a combined Cyclotron endpoint
    And the monitor has collected three stories
    And the lab takes longer than the run's collect window to answer
    And the route task has run once

  Scenario: A decision-ready event delivers the finished job
    Given the lab has answered every job
    When a decision-ready event arrives for the first story's job
    Then the doorbell delivered the story
    And only the first story is routed and delivered to every publication

  Scenario: Only the monitors on the roster in the table are rung
    The roster is the monitors' own records in the table (the MONITORS partition), not a file shipped with the release.
    Given the lab has answered every job
    And another monitor has a router config bound to the same run but is not on the roster
    When a decision-ready event arrives for the first story's job
    Then the doorbell delivered the story
    And the monitor that is not on the roster was not rung

  Scenario: A bell during a running collect pass delivers its one finished job
    Given a collect pass is running and holds the router lock
    And the lab has answered every job
    When a decision-ready event arrives for the first story's job
    Then the doorbell delivered the story
    And only the first story is routed and delivered to every publication
    And the lab was asked only about that job
    And the collect pass still holds the router lock

  Scenario: A bell for a job no route holds is ignored
    Given the lab has answered every job
    When a decision-ready event arrives for a job no route holds
    Then the doorbell ignored the event
    And nothing was delivered
    And the lab received no requests

  Scenario: A bell for a route another writer is working on changes nothing
    Given the lab has answered every job
    And another writer holds the first story's route
    When a decision-ready event arrives for the first story's job
    Then the doorbell found the route busy
    And nothing was delivered
    And the lab received no requests

  Scenario: A duplicate event is harmless
    Given the lab has answered every job
    When a decision-ready event arrives for the first story's job
    And the same decision-ready event arrives again
    Then only the first story is routed and delivered to every publication
    And each delivered story was delivered to each publication only once
    And the lab was asked only about that job

  Scenario: Jobs posted before pointers existed get their pointers from a one-time backfill that is safe to repeat
    Given the lab has answered every job
    And the jobs were posted before pointers existed
    When the job pointer backfill runs twice
    Then the first run wrote a pointer for each of the three jobs
    And the second run wrote nothing and changed nothing
    And a decision-ready event for the first story's job delivers it

  Scenario: An event for an old run is ignored
    Given the lab has answered every job
    When a decision-ready event arrives for an old run
    Then the doorbell ignored the event
    And nothing was delivered

  Scenario: A malformed event is dropped without an error
    Given the lab has answered every job
    When a malformed decision-ready event arrives
    Then the doorbell dropped the event as malformed
    And nothing was delivered

  Scenario: Scheduled events are unchanged
    When a scheduled collect event arrives
    Then it is not treated as a decision-ready event
