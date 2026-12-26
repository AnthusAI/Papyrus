Feature: A red change cannot be merged to the release branches or published as a package
  Agents merge their own pull requests, so nothing but the automatic checks stands between a broken change and the packages every site pins.
  The repository ruleset requires a pull request with the checks ts and python passing before anything reaches main or develop, and the
  stack deploy and the release each require the local gate's success for the commit they are about to ship. A release does not wait for the GitHub-hosted tests (the hosted suite is
  dispatch-only), because the local gate tests every change before it merges. Nobody is asked to approve anything: a green change merges by itself and a red one waits for a fix.

  Scenario: The release job waits for the local gate's result and not for the hosted tests
    Given the release workflow
    When its release job is read
    Then it waits only for the check of the local gate's result
    And the workflow has no tests job and starts no hosted suite

  Scenario: Both branch rulesets require a pull request and the two test checks without asking a person
    Given the branch rulesets the protect-branches script would create
    Then there is one ruleset for main and one for develop
    And each requires the checks ts and python
    And each requires a pull request with no approving reviews
    And each refuses force pushes and deletion

  Scenario: Repository admins may bypass both branches, so board commits go straight to develop and a release can be merged by break-glass
    Given the branch rulesets the protect-branches script would create
    Then only the repository admin role may bypass the main ruleset
    And only the repository admin role may bypass the develop ruleset

  Scenario: Back-merge pull requests into develop merge on green tests, while main still holds unattributed changes
    Given the branch rulesets the protect-branches script would create
    Then develop does not hold pull requests whose commits no person authored
    And main holds pull requests whose commits no person authored

  Scenario: The release back-merge goes up as a pull request that the local gate checks
    Given the release workflow
    When its back-merge job is read
    Then it pushes a back-merge branch and opens a pull request into develop instead of pushing develop
    And it dispatches nothing and turns on auto-merge, because the worker queues every open pull request of this repository

  Scenario: The hosted workflow is dispatch only and its checks carry other names
    Given the workflow tests.yml
    Then it can only be started by a dispatch
    And its aggregates are named "ts (hosted)" and "python (hosted)"
    And its ts and python jobs run unless the run is cancelled
    And they pass only when every test job passed or an earlier green run on the same code tree was reused
