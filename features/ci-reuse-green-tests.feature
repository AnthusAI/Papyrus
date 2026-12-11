Feature: A green tests run is reused when the code is identical
  Ryan saw the whole suite run about four times per change: on the pull request into develop, on develop after the merge, on the release pull
  request, and on main before the stack deploy. When an earlier run of the tests workflow passed on a byte-identical git tree, the heavy jobs
  are skipped and the run says which earlier run it relied on. The push to develop and the release pull request for it start within a minute of
  each other, so the earlier run is usually still going when the later one asks: the later run waits for it instead of testing the same tree
  beside it. The package smoke test, the other slow gate before a release is published, reuses an earlier green run the same way.
  These scenarios are checked by procedures/newsroom/tests/test_reuse_green_tests.py.

  Scenario: The same tree already passed
    Given a successful tests run on develop whose tree is T
    When the release pull request or the push to main is tested on tree T
    Then the heavy jobs are skipped, ts and python pass without being skipped, and the summary links the earlier run

  Scenario: A board-only change keeps the reuse key
    Given a successful tests run whose code tree, the tree without project/, is T
    When only files under project/ change and the release pull request is tested again
    Then the code tree is still T and the earlier run is reused

  Scenario: A different tree runs everything
    Given no earlier successful run tested this tree
    Then the full suite runs

  Scenario: Looking for an earlier run does not hold the suite back
    Given a pull request whose tree no earlier run tested
    When the earlier runs are looked up
    Then they are looked up side by side, so the test jobs start within seconds and not after two minutes

  Scenario: A failed run is never reused
    Given the only earlier run on this tree failed or was cancelled
    Then the full suite runs

  Scenario: A lookup problem runs everything
    Given the GitHub API call fails
    Then the full suite runs

  Scenario: Runs from forks are not believed
    Given a green run from a fork's pull request on the same tree
    Then it is ignored, because the fork supplied its own copy of the workflow

  Scenario: Stack deploy keeps its gate
    Given a push to main
    Then the deploy job still needs the tests job, which passes only when the suite passed or a green run on the same tree was reused

  Scenario: A run waits for an older run that is testing the same tree now
    Given a push to develop is running the suite on tree T
    When the release pull request starts on tree T
    Then it waits for that run and, when that run passes, skips the heavy jobs and links it

  Scenario: A run never waits for a newer run
    Given two runs on tree T that are both looking for an earlier run
    Then only the one that started later waits, so they cannot wait for each other

  Scenario: A run that waited for a failure tests the tree itself
    Given the older run on tree T failed, was cancelled, or did not finish within twenty minutes
    Then the full suite runs

  Scenario: The package smoke test is not repeated on a tree that already passed it
    Given the Release workflow's run on develop, or a package smoke pull request run, passed on tree T
    When the push to main starts the smoke test on tree T
    Then the install and consumer build jobs are skipped and the cheap registry and pin checks still run

  Scenario: The publish job keeps its credentials away from restored files
    Given the job that publishes to npm
    Then it caches only the npm download cache, which is verified against the lockfile, and installs node_modules itself
