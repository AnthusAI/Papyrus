Feature: A red change cannot be merged to the release branches or published as a package
  Agents merge their own pull requests, so nothing but the automatic checks stands between a broken change and the packages every site pins.
  The repository ruleset requires a pull request with the checks ts and python passing before anything reaches main or develop, and the
  release workflow runs the whole test suite on the commit it is about to publish, not only the package smoke test. Nobody is asked to
  approve anything: a green change merges by itself and a red one waits for a fix.

  Scenario: The release job waits for the full test suite as well as the package smoke test
    Given the release workflow
    When its release job is read
    Then it needs the jobs smoke and tests
    And the tests job calls the test workflow tests.yml

  Scenario: The test suite called by a release does not cancel the one started by the push
    Given the test workflow tests.yml
    When its concurrency group is read
    Then the group includes the name of the calling workflow

  Scenario: Both branch rulesets require a pull request and the two test checks without asking a person
    Given the branch rulesets the protect-branches script would create
    Then there is one ruleset for main and one for develop
    And each requires the checks ts and python
    And each requires a pull request with no approving reviews
    And each refuses force pushes and deletion

  Scenario: Nobody bypasses main, and repository admins may push board commits straight to develop
    Given the branch rulesets the protect-branches script would create
    Then nobody may bypass the main ruleset
    And only the repository admin role may bypass the develop ruleset

  Scenario: Back-merge pull requests into develop merge on green tests, while main still holds unattributed changes
    Given the branch rulesets the protect-branches script would create
    Then develop does not hold pull requests whose commits no person authored
    And main holds pull requests whose commits no person authored

  Scenario: The release back-merge goes up as a pull request whose tests are dispatched, because it runs as GitHub Actions, which bypasses nothing
    Given the release workflow
    When its back-merge job is read
    Then it pushes a back-merge branch and opens a pull request into develop instead of pushing develop
    And it dispatches the tests workflow on that branch and turns on auto-merge
    And tests.yml can be started by a dispatch

  Scenario: A pull request that changes only the board still gets the checks the ruleset requires
    Given the workflow tests-board-only.yml
    When its jobs are read
    Then it reports checks named ts and python
    And it names them ts and python only for pull requests whose every changed file is under project

  Scenario: The release pull request cannot merge on skipped board-only checks
    Given the workflow tests-board-only.yml
    When its jobs are read
    Then no job that carries the name ts or python can be skipped
    And on a pull request that also changes code its jobs are named "ts (not board-only)" and "python (not board-only)"

  Scenario: The test workflow's ts and python checks are never skipped
    Given the workflow tests.yml
    Then its ts and python jobs run unless the run is cancelled
    And they pass only when every test job passed or an earlier green run on the same code tree was reused

  Scenario: Board-only pushes to develop do not cancel the release pull request's tests
    Given the workflow tests.yml
    Then a newer push cancels an older run except on a pull request into main
    And the reuse key leaves out the board, so the waiting run reuses the green run when only the board changed
