Feature: The check queue says on the pull request what failed, in one comment it keeps up to date
  Ryan's agents and the people reviewing their work had to ask for the failing test names after every failed run. The queue worker already has the group
  results and the kept logs, so after a run that failed it writes one comment on the pull request: each failing test, scenario or file with its first
  error line, and the machine's peak load, so a busy machine is told apart from a real failure. Later runs edit that comment instead of adding more,
  and a run that passes edits it to say so. The repository is public, so nothing specific to a machine or an account is written.

  Scenario: A failed run leaves one comment with the failing tests, their first error lines and the peak load
    Given a run that failed in all three test groups
    When the worker posts the result
    Then the pull request has one comment marked as the queue's summary
    And it names the failing unit test with its first error line
    And it names the failing scenario with its first error line
    And it names the failing script file with its error line
    And it says the peak load

  Scenario: The next run edits the same comment
    Given a run that failed in all three test groups
    And the worker has already posted its summary for an earlier run
    When the worker posts the result
    Then the pull request still has one comment marked as the queue's summary

  Scenario: A run that passes edits the comment to say so and adds none when there was none
    Given a run that failed in all three test groups
    And the worker has already posted its summary for an earlier run
    When a later run of the same pull request passes
    Then the one comment says the run passed
    And a pull request that never failed gets no comment

  Scenario: Nothing specific to a machine or an account is written
    Given a log line with a home folder, an e-mail address, a token and an account number
    When the line is cleaned for the comment
    Then none of them is left

  Scenario: A comment that cannot be written never changes the result
    Given a run that failed in all three test groups
    And GitHub refuses comments
    When the worker posts the result
    Then the statuses are posted as failure
