Feature: The local gate runs in shadow beside the hosted one before it is required
  Before anything required changes (PPY-b02495) the worker checks every pull request and posts `ts (local, shadow)` and `python (local, shadow)`
  while the hosted tests still gate. Those names are in no ruleset, so a wrong local result cannot merge or block anything. Then
  `scripts/ci-shadow-compare --since <time>` compares them with the hosted `ts` and `python` per commit, and the cutover waits until every
  pair agrees. A disagreement is never rounded away: each one is listed with what the local status said.

  Scenario: The worker posts shadow names and never the required ones
    Given a pull request waiting for a run and a worker in shadow mode
    When the worker polls once
    Then ts (local, shadow) and python (local, shadow) are success and no status named ts or python was posted

  Scenario: A failing pull request fails the shadow check
    Given a pull request with a deliberately failing test and a worker in shadow mode
    When the worker polls once
    Then the shadow python status is failure naming python-behave and the shadow ts status is success

  Scenario: Hosted results do not stand in for shadow results
    Given a pull request whose real ts and python are already success and a worker in shadow mode
    When the worker polls once
    Then the pull request is still run and given shadow results

  Scenario: Matching results agree
    Given a commit whose local shadow results and hosted results are both success
    When the results are compared
    Then the commit agrees and no disagreement is listed

  Scenario: A local pass against a hosted failure is a disagreement
    Given a commit whose local python is success and whose hosted python is failure
    When the results are compared
    Then the commit disagrees on python, the report lists it with the local description, and the exit status is 1

  Scenario: A failure on both sides agrees
    Given a commit whose local python and hosted python are both failure
    When the results are compared
    Then the commit agrees

  Scenario: A side with no final result is incomplete, not agreement
    Given a commit whose local results are pending and whose hosted results are success
    When the results are compared
    Then the commit is incomplete and counts as neither agreeing nor disagreeing

  Scenario: The renamed hosted checks are read as well
    Given a commit whose hosted checks are named ts (hosted) and python (hosted)
    When the results are compared
    Then they are compared like the hosted ts and python

  Scenario: The time can be a date or an age
    When the times 2026-12-12T08:00:00Z and 90m and 2d are read
    Then they are those moments counted from the date, or back from now

  Scenario: Both clocks are reported
    Given two commits with both sides final
    When the results are compared
    Then the report gives the median and 90th percentile minutes for hosted and local
