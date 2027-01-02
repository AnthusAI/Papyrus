Feature: A pull request with no result yet is pending with its queue position, never green
  The checks ts and python are posted by a run on our own hardware, one pull request on each machine. Until that run has finished on the exact head
  commit, both checks are pending and say where the pull request stands: its position among those that wait, or that it is running and since when. So
  it cannot merge and nobody wonders whether anything is happening. A skipped check would count as passing a required one, so nothing is ever skipped, a documentation-only change included.
  A draft pull request does not join either (it cannot merge, and no limit on age or count is used: only the draft state), and marking it ready queues it. A pull request from a fork never joins the queue: its code does not run on our hardware.

  Scenario: A new pull request is pending with its position
    Given three open pull requests from this repository with no results
    When the queue is marked
    Then ts and python are pending on each of them
    And their descriptions say position 1 of 3, 2 of 3 and 3 of 3 in the order the oldest update runs first

  Scenario: The release pull request goes first
    Given a pull request into develop updated long ago and a pull request into main updated just now
    When the queue is marked
    Then the pull request into main is position 1

  Scenario: A finished pull request leaves the queue
    Given a pull request whose head commit already has success for ts and python
    When the queue is marked
    Then it is not in the queue and nothing is posted to it

  Scenario: Marking again changes nothing
    Given a pull request already pending at its position
    When the queue is marked again
    Then no new status is posted

  Scenario: A new push starts over
    Given a pull request with results on its old head commit
    When its head commit changes
    Then the new head commit is pending at its position

  Scenario: A fork pull request is never queued
    Given an open pull request whose head repository is a fork
    When the queue is marked
    Then it is not in the queue and nothing is posted to it

  Scenario: An agent joins the queue without running anything
    Given an open pull request from this repository with no results
    When an agent enqueues that pull request
    Then it is pending at its position and no suite was started

  Scenario: A draft pull request does not hold the queue
    Given a draft pull request from this repository with no results
    When the queue is marked
    Then it is not in the queue and nothing is posted to it
    When it is marked ready for review
    Then it is in the queue at position 1

  Scenario: Pull requests being tested are not counted in the queue
    Given three open pull requests from this repository of which two machines are testing the first two
    When the queue is marked
    Then the first two say they are running and since when, and the third is position 1 of 1

  Scenario: The status command shows what is running
    Given three open pull requests from this repository of which two machines are testing the first two
    When someone runs the queue's status command
    Then it lists the two runs with how long each has run and its last heartbeat, then the third as waiting

  Scenario: A run whose machine went away is waiting again
    Given a pull request that says it is running on a machine whose lease has expired
    When the queue is marked
    Then it is pending at its position again

  Scenario: Marking never replaces a result
    Given a pull request that gets its results between the reading of the queue and the marking
    When that queue is marked
    Then its results stay as they are
