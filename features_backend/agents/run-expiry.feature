Feature: A run with no outcome after its time is closed, and a freed slot starts the next deferred item
  The wake queue settles a run whose first attempt died on the message's second delivery. When settling dies too, the message goes to the
  dead-letter queue and the run's record would stay started for ever, still looking as if it runs, and its trigger row still holding a place
  under the automation's concurrency limit. On 2026-12-10 that happened to a TTAB ruling analysis on Distinctive Mark: the site's backend
  refused the runner's writes, both deliveries failed, and seventeen rulings waited behind a run that had ended hours before.

  So a trigger row still in flight after its timeout, the grace and the queue's settling delivery is closed. The monitoring router, which owns the
  trigger rows, asks the runner once to close the run; the runner, which owns run records, records it failed with the outcome unknown through the
  same path as any outcome, so the record and its stored body agree, and runs nothing. A run that already has an outcome is left as it is and its
  outcome goes to the row. Nothing is edited by hand.

  A deferred item waits for a slot, not for the router's next scheduled pass: when a run that started ends, or a dead run is closed, the runner
  starts the oldest deferred item of the same trigger through the router's own gate, once. A wake the site's policy refused frees nothing, because
  the next item would be refused the same way.

  Background:
    Given the TTAB monitor delivers three new decisions to Distinctive Mark, whose automation has room for 1 at a time
    And the router has started one ruling analysis and deferred the other two

  Scenario: A run that never recorded an outcome is closed when its time is up
    Given the started run died and its outcome was never recorded
    When the router sweeps after the run's timeout, the grace and the queue's settling delivery
    Then the router asks the runner to close that run, with the run's own wake key, as expired
    And its trigger row records when the router asked

  Scenario: A run still inside its time is left alone
    Given the started run died and its outcome was never recorded
    When the router sweeps after the run's timeout and the grace but before the queue's settling delivery
    Then the router asks the runner to close nothing

  Scenario: The router asks once, not on every sweep
    Given the started run died and its outcome was never recorded
    And the router has asked the runner to close it
    When the router sweeps again a minute later
    Then the router asks the runner to close nothing

  Scenario Outline: A run started another way is closed when its time is up, as a monitor's run is
    Given a <kind> began long ago and its row still says started
    When the router sweeps once more
    Then the router asks the runner to close that <kind>'s run, with the key it was started with, as expired
    And that row records when the router asked

    Examples:
      | kind               |
      | run started by hand |
      | Stage Bot claim    |

  Scenario Outline: A run started another way and still inside its time is left alone
    Given a <kind> began just now and its row still says started
    When the router sweeps once more
    Then the router asks the runner to close nothing

    Examples:
      | kind               |
      | run started by hand |
      | Stage Bot claim    |

  Scenario: The runner closes the dead run as failed with the outcome unknown and runs nothing
    Given the run's record is still started with no outcome
    When the runner receives the request to close it
    Then the procedure ran 0 times
    And the run record is failed with the outcome "unknown" and the reason "expired"
    And the run is on the list of runs that need a person
    And the reply frees the run's slot

  Scenario: A run that has an outcome is not closed again
    Given the run's record is completed with the outcome "acted"
    When the runner receives the request to close it
    Then the procedure ran 0 times
    And the run record is still completed with the outcome "acted"
    And the reply names the outcome "acted" for the trigger row
    And the reply frees no slot

  Scenario: Closing the dead run starts the oldest deferred item, once
    Given the started run's trigger row now says failed
    When the runner starts the next deferred item for that trigger
    Then one wake is sent, for the oldest deferred ruling, with its own wake key and the automation's timeout
    And that ruling's trigger row says started
    And the other ruling's trigger row still says deferred

  Scenario: An item the router's sweep claimed first is not started again
    Given the started run's trigger row now says failed
    And the router's sweep has just claimed the oldest deferred ruling
    When the runner starts the next deferred item for that trigger
    Then no wake is sent

  Scenario: A wake the site's policy refused frees no slot
    Then a run refused for no site policy frees no slot
    And a run the policy skipped as not adopted frees no slot
    And a run that loaded its procedure and failed frees its slot
