Feature: Each machine tests one pull request at a time, and no two machines test the same one
  Ryan, 2026-12-12: "Whichever machine we are using for coding at the time is the one that we use for CI." He has two Macs, and both may test at
  once. The suite takes about twenty minutes and many agents push at once; running it several times over on one Mac caused the 99-minute timeouts. So
  agents only join the queue, and the worker of each machine runs one pull request at a time at background priority so interactive work stays usable.
  A worker takes the first waiting pull request that no other worker is testing. The queue and who tests what live on GitHub (the open pull requests
  without a result, and one lease for each pull request), not on any machine, so a worker can be started or stopped anywhere and the queue goes on.
  A fork's code never runs here. Statuses are the same ts and python the branch rules require.

  Scenario: Three pull requests queue and run one at a time
    Given three pull requests of this repository waiting for a run
    When the worker polls once
    Then the oldest pull request was run and the other two are pending at positions 1 and 2

  Scenario: Two machines test different pull requests at the same time
    Given two workers on two machines and two pull requests waiting for a run
    When the first starts a run and the second polls during it
    Then each has run another pull request and both pull requests have their results
    And during the runs neither pull request is called queued

  Scenario: The second machine finds nothing when the only pull request is being tested
    Given two workers on two machines and one pull request waiting for a run
    When the first starts a run and the second polls during it
    Then the second runs nothing and says that the pull request is being tested elsewhere

  Scenario: Two machines reach for the same pull request at the same moment
    Given two workers on two machines that both read the lease of one pull request as free
    When both try to take it
    Then exactly one gets it and the other goes on to the next pull request

  Scenario: A pull request that was finished a moment ago is not run again
    Given a worker that read the queue just before another worker finished the first pull request in it
    When it takes the first pull request
    Then it runs nothing for it, leaves its result alone and tests the next one

  Scenario: A second worker on the same machine does not start
    Given a worker running on this machine
    When another worker is started on it
    Then the second is refused, and it can start once the first has ended

  Scenario: The lease of a closed pull request is cleared away
    Given a released lease of a pull request that has been merged and one of a pull request still open
    When the worker polls once
    Then only the lease of the merged pull request is deleted

  Scenario: The queue survives a change of machine
    Given a run was started on one machine that then stopped without finishing
    When a worker on another machine polls before and after the lease expires
    Then it leaves the pull request alone at first and after the lease expires it runs it with no state copied

  Scenario: A machine that lost its lease stops its run
    Given a run in progress on one machine
    When its lease expires and another machine takes it over
    Then the first machine stops its run at the next heartbeat and leaves the statuses to the other

  Scenario: A lost answer from GitHub does not cost a machine its lease
    Given a machine whose last heartbeat reached GitHub but whose answer was lost
    When the next heartbeat is due
    Then it still holds the lease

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

  Scenario: A pull request merged during its run is not tested to the end
    Given a run in progress for a pull request into develop
    When the pull request is merged during the run
    Then the run is stopped, no result is posted and the commit says it was not tested

  Scenario: A commit that got its results some other way is not tested to the end
    Given a run in progress for a pull request into develop
    When an admin posts final ts and python for the commit during the run
    Then the run is stopped and those results stay as they are

  Scenario: GitHub not answering does not end a run
    Given a run in progress for a pull request into develop
    When GitHub does not answer for a while during the run
    Then the run finishes and its result is posted

  Scenario: A worker that is stopped gives its pull request back
    Given a run in progress for a pull request into develop
    When the worker is told to stop during the run
    Then the lease is released and the pull request is first in the queue again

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

  Scenario: A machine that cannot run the suite leaves the pull request queued for another machine
    Given a run that leaves no report
    When the worker polls once
    Then the pull request is queued again and not failed, and this worker does not take it again

  Scenario: A run that cannot start is a failure, not a skip
    Given a run that cannot be prepared
    When the worker polls once
    Then ts and python are failure and say why
