Feature: Release and deploy rely on the statuses the local gate posts
  The cutover is made: the hosted tests workflow is dispatch only; the worker posts the real `ts` and `python` on every pull request's head
  commit with the code tree in the description. A release and a stack deploy used to call the hosted suite first; now each looks for a success for the
  code tree of the commit it is about to ship, and stops with a message that names the missing result when there is none. Reverting the
  cutover pull request restores hosted gating; no ruleset changes.

  Scenario: A release deploys on a tested tree
    Given a merged release whose code tree has ts and python success on the pull request's head
    When the release and the stack deploy check the gate
    Then both proceed without running the hosted suite

  Scenario: A release with no result does not deploy
    Given a merged release whose code tree has no success status
    When the release and the stack deploy check the gate
    Then both stop and the message names the code tree and the way to get a result

  Scenario: A success for other code does not count
    Given a merged release whose code tree differs from the tree the successes name
    When the release and the stack deploy check the gate
    Then both stop

  Scenario: A python failure for the tree is not a result
    Given a merged release whose ts is success and whose python is failure for its code tree
    When the release and the stack deploy check the gate
    Then both stop

  Scenario: The stack deploy and the release both run the check and neither waits for hosted tests
    Given the release workflow and the stack deploy workflow
    Then the stack deploy has a tests job that runs infra/pipeline/require_tested_tree.py with read access to statuses and calls no workflow
    And the release publishes only after a gate job that runs infra/pipeline/require_tested_tree.py with read access to statuses and calls no workflow
    And neither starts tests.yml

  Scenario: Only one ts check exists on a pull request
    Given the workflows of this repository
    Then no workflow other than the worker's statuses produces a check named ts or python on a pull request
    And the worker posts ts and python by default

  Scenario: A board-only pull request reuses the result of the code it shares
    Given a pull request that changes only the board, and a merged pull request with success for the same code tree
    When the worker looks for an earlier success
    Then it finds the merged pull request's head and runs no suite
