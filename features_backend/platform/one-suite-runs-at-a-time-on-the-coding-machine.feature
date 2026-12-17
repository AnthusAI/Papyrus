Feature: One suite runs at a time, on whichever machine is in use for coding
  Ryan, 2026-12-12: "Whichever machine we are using for coding at the time is the one that we use for CI." The suite takes about twenty minutes
  and many agents push at once; running it in parallel on one Mac caused the 99-minute timeouts. So agents only join the queue, and a worker
  runs one pull request at a time at background priority so interactive work stays usable. The queue and the one-run-at-a-time rule live on
  GitHub (the open pull requests without a result, and a lease), not on any machine, so the worker can be started on another machine and the
  queue goes on. A fork's code never runs here. Statuses are the same ts and python the branch rules require.

  Scenario: Three pull requests queue and run one at a time
    Given three pull requests of this repository waiting for a run
    When the worker polls once
    Then the oldest pull request was run and the other two are pending at positions 1 and 2

  Scenario: Two machines never run at once
    Given two workers on two machines polling the same queue
    When the first starts a run and the second polls during it
    Then the second reports that another machine holds the lease and runs nothing

  Scenario: The queue survives a change of machine
    Given a run was started on one machine that then stopped without finishing
    When a worker on another machine polls before and after the lease expires
    Then it waits at first and after the lease expires it runs the queue with no state copied

  Scenario: A machine that lost its lease stops its run
    Given a run in progress on one machine
    When its lease expires and another machine takes it over
    Then the first machine stops its run at the next heartbeat

  Scenario: The suite yields to interactive work
    When the suite command is made for a Mac with ten cores
    Then it runs niced and at background priority and sizes the suite to the cores
    And on a machine without the background class it is niced only

  Scenario: An explicitly dedicated Mac worker stays niced without background throttling
    When the suite command is made for a dedicated Mac with ten cores
    Then it keeps nice and core scaling without the background class

  Scenario: A newer push replaces a queued or running run
    Given a run in progress for a pull request into develop
    When the author pushes a newer commit during the run
    Then the run is stopped, nothing is posted as its result and the pull request is queued again

  Scenario: The release pull request is not cancelled by develop pushes
    Given a run in progress for a pull request into main
    When a newer commit lands on its head during the run
    Then the run finishes and its result is posted

  Scenario: A tested tree is not run again
    Given a commit whose ts and python are success for code tree T and another pull request whose test merge has code tree T
    When the worker polls once
    Then no suite is run and that pull request gets success naming tree T

  Scenario: A fork pull request never runs here
    Given a pull request from a fork waiting for a run
    When the worker polls once
    Then nothing is run or fetched

  Scenario: A failing group is named
    Given a run in which the group python-behave fails
    When the worker polls once
    Then python is failure naming python-behave and ts is success

  Scenario: A run that cannot start is a failure, not a skip
    Given a run that cannot be prepared
    When the worker polls once
    Then ts and python are failure and say why
