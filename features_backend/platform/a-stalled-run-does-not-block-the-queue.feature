Feature: A stalled run ends and the queue goes on
  On 2026-12-21 a run on the M1 hung with every child process at 0% CPU. Its worker kept the lease alive, so nothing else was tested for over twelve
  hours, until somebody stopped it. Now a run has to show progress, by CPU use or by new output, and has a maximum time. A run that does neither is
  ended with everything it started, the pull request gets a failure that says why, and the worker takes the next one. Time in which the Mac sleeps
  does not count. The temp folders of a run go with it (leftovers of past runs helped fill the disk), and only its logs are kept.

  Scenario: A run that hangs is ended and reported
    Given a pull request whose suite hangs in the group ts-test, with a child process in a process group of its own
    When the worker polls once
    Then ts and python are failure and say that the run stalled in ts-test
    And no process of the run is left, its temp folder and worktree are gone and its logs are kept
    And the lease is released and the next poll tests the next pull request

  Scenario: A run that is busy for too long is ended
    Given a pull request whose suite writes output without end
    When the worker polls once
    Then ts and python are failure and say that the run was over the time limit
    And no process of the run is left, its temp folder and worktree are gone and its logs are kept

  Scenario: A run that ends by itself leaves nothing behind either
    Given a pull request whose suite passes and leaves a process and temp files behind
    When the worker polls once
    Then ts and python are success
    And no process of the run is left, its temp folder and worktree are gone and its logs are kept

  Scenario: Quiet work and quiet waiting are both progress for a while
    Given a watched run with a stall limit of 10 minutes
    Then 9 quiet minutes do not end it
    And CPU use without output for an hour does not end it
    And output without CPU use for an hour does not end it
    And a few hundredths of a second of CPU a minute from idle timers do not count as progress

  Scenario: A worker that died is cleaned up after by the next one
    Given a worker that was killed in the middle of a run on this machine
    When a worker starts on this machine
    Then no process of the run is left, its temp folder and worktree are gone
    And a folder that no worker marked is left alone

  Scenario: A model key in the worker's terminal does not reach the suite
    Given a pull request whose suite passes only when it finds no model key
    And the worker's own environment has a model key
    When the worker polls once
    Then ts and python are success
